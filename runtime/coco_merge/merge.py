"""启动时自动三方合并（spec §7.7）。

流程：读上游版本号 V → versions/V 已存在且 base 一致就直接切过去 → 同一输入
失败过就不重试 → 找 git → 逐个文件 git merge-file → 写到 versions/V.tmp →
子进程校验 → 通过就改名成 versions/V，失败就把过程存到 logs/merge-V-<时间>/。

本模块不写 state.json：auto_merge 只把结果返回给调用方（hook / remerge 工具），
由它们决定怎么写。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import paths
from . import state as state_mod

STALE_LOCK_SECONDS = 10 * 60
GIT_EXE_FALLBACK = r"C:\Program Files\Git\cmd\git.exe"

# git merge-file 退出码：0 干净；1..127 冲突数；>=128 或负数是错误
EXIT_CLEAN = 0
EXIT_CONFLICT_MAX = 127


@dataclass
class MergeResult:
    ok: bool
    version_dir: Path | None = None
    reason: str = ""
    changed: list[str] = field(default_factory=list)
    log_dir: Path | None = None
    details: str = ""


# ---------------------------------------------------------------------------
# git


def find_git() -> str | None:
    override = paths.git_override()
    if override is not None:
        return None if override == "__none__" else override
    found = shutil.which("git")
    if found:
        return found
    if os.path.isfile(GIT_EXE_FALLBACK):
        return GIT_EXE_FALLBACK
    return None


def _git_merge_file(git: str, ours: Path, base: Path, theirs: Path) -> tuple[bytes, int]:
    """跑 git merge-file -p；返回合并结果字节和原始退出码。全部二进制模式。"""
    cmd = [
        git,
        "-c",
        "core.autocrlf=false",
        "-c",
        "core.safecrlf=false",
        "merge-file",
        "-p",
        "--diff3",
        str(ours),
        str(base),
        str(theirs),
    ]
    proc = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return proc.stdout, proc.returncode


def _merge_exit_ok(rc: int) -> bool:
    return rc == EXIT_CLEAN


def _merge_exit_conflict(rc: int) -> bool:
    return EXIT_CLEAN < rc <= EXIT_CONFLICT_MAX


# ---------------------------------------------------------------------------
# 指纹


def fingerprint(old_dir: Path, cur_hashes: dict[str, str]) -> str:
    """旧 base、旧 merged、当前上游 5 个文件哈希的指纹。"""
    h = hashlib.sha256()
    for rel in paths.TARGETS.values():
        h.update(rel.encode())
        h.update(b"\0")
        base_file = Path(old_dir) / "base" / rel
        merged_file = Path(old_dir) / "merged" / rel
        try:
            old_base = state_mod.sha256_file(base_file)
        except OSError:
            old_base = "-"
        try:
            old_merged = state_mod.sha256_file(merged_file)
        except OSError:
            old_merged = "-"
        h.update(old_base.encode())
        h.update(b"\0")
        h.update(old_merged.encode())
        h.update(b"\0")
        h.update(str(cur_hashes.get(rel, "-")).encode())
        h.update(b"\0")
    return h.hexdigest()


# ---------------------------------------------------------------------------
# 锁


class MergeLock:
    """logs/merge.lock；超过 10 分钟的锁视为失效，删掉后重试一次。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.held = False

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if self._is_stale():
                    try:
                        os.unlink(str(self.path))
                    except OSError:
                        return False
                    continue
                return False
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(f"{os.getpid()} {datetime.now().isoformat()}\n")
            self.held = True
            return True
        return False

    def _is_stale(self) -> bool:
        try:
            age = datetime.now().timestamp() - self.path.stat().st_mtime
        except OSError:
            return True
        return age > STALE_LOCK_SECONDS

    def release(self) -> None:
        if not self.held:
            return
        self.held = False
        try:
            os.unlink(str(self.path))
        except OSError:
            pass


# ---------------------------------------------------------------------------
# 版本目录切换


def _superseded_name(version_dir: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    base = version_dir.name
    n = 0
    while True:
        name = f"{base}.superseded-{stamp}" if n == 0 else f"{base}.superseded-{stamp}-{n}"
        candidate = version_dir.parent / name
        if not candidate.exists():
            return candidate
        n += 1


def _base_matches(version_dir: Path, cur_hashes: dict[str, str]) -> bool:
    try:
        meta = state_mod.read_meta(version_dir)
    except Exception:
        return False
    base_hashes = meta.get("base_sha256")
    return isinstance(base_hashes, dict) and dict(base_hashes) == cur_hashes


# ---------------------------------------------------------------------------
# 校验（子进程）


def _python_exe() -> str:
    exe = Path(sys.executable)
    name = "python.exe" if exe.name.lower() == "pythonw.exe" else exe.name
    candidate = exe.with_name(name)
    return str(candidate)


def run_validation(candidate_dir: Path, working: Path, timeout: int = 180) -> tuple[bool, str]:
    """spec §7.7 第 7 步：用 python.exe 子进程跑 coco_merge.validate。"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("COCO_MERGE_")}
    env["PYTHONPATH"] = os.pathsep.join(
        [str(paths.RUNTIME_DIR), str(paths.root())]
    )
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["COCO_MERGE_FORCE_VERSION"] = str(candidate_dir)
    env["COCO_MERGE_WORKING"] = str(working)
    env["COCO_MERGE_ROOT"] = str(paths.root())
    app = paths.app_dir()
    if app is not None:
        env["COCO_MERGE_APP_DIR"] = str(app)
    # 校验测试清单要显式传给子进程（空串表示不跑）
    if "COCO_MERGE_VALIDATION_TESTS" in os.environ:
        env["COCO_MERGE_VALIDATION_TESTS"] = os.environ["COCO_MERGE_VALIDATION_TESTS"]

    cmd = [_python_exe(), "-X", "utf8", "-m", "coco_merge.validate"]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(working),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as e:
        details = f"校验超时（{timeout} 秒）"
        if e.stdout:
            details += "\n" + _decode(e.stdout)
        if e.stderr:
            details += "\n" + _decode(e.stderr)
        return False, details
    except OSError as e:
        return False, f"无法启动校验子进程：{e!r}"

    out = _decode(proc.stdout)
    err = _decode(proc.stderr)
    ok = proc.returncode == 0
    details = out if ok else (out + "\n" + err).strip()
    return ok, details


def _decode(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", "replace")
    return data


# ---------------------------------------------------------------------------
# 主流程


def _prepare_candidate(
    version_dir: Path, old_dir: Path | None, working: Path, git: str
) -> tuple[Path | None, list[str], str, str]:
    """生成 versions/V.tmp。返回 (tmp_dir, changed, reason, details)。

    reason 为空表示成功；否则是 conflict / git_error。
    """
    tmp_dir = version_dir.parent / f"{version_dir.name}.tmp"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    (tmp_dir / "base").mkdir(parents=True)
    (tmp_dir / "merged").mkdir(parents=True)

    changed: list[str] = []
    details = []

    def cleanup(reason: str) -> tuple[None, list[str], str, str]:
        # 保留 V.tmp：_record_failure 要把带冲突标记的候选文件拷进 logs
        return None, changed, reason, "\n".join(details)

    for rel in paths.TARGETS.values():
        upstream_file = working / rel
        base_file = tmp_dir / "base" / rel
        merged_file = tmp_dir / "merged" / rel
        base_file.parent.mkdir(parents=True, exist_ok=True)
        merged_file.parent.mkdir(parents=True, exist_ok=True)
        if not upstream_file.is_file():
            details.append(f"{rel}: 上游文件不存在")
            return cleanup("git_error")
        upstream = upstream_file.read_bytes()
        base_file.write_bytes(upstream)

        old_base = old_dir / "base" / rel if old_dir else None
        old_merged = old_dir / "merged" / rel if old_dir else None
        if (
            old_base is not None
            and old_merged is not None
            and old_base.is_file()
            and old_merged.is_file()
            and old_base.read_bytes() == upstream
        ):
            # 上游没动这个文件：直接沿用旧 merged
            merged_file.write_bytes(old_merged.read_bytes())
            continue

        changed.append(rel)
        if old_base is None or old_merged is None or not old_base.is_file() or not old_merged.is_file():
            # 没有旧 merged 可合并：结果先等于上游，交给校验兜底
            merged_file.write_bytes(upstream)
            details.append(f"{rel}: 没有旧 merged，直接用上游内容")
            continue

        with tempfile.TemporaryDirectory(
            prefix="coco-merge-", dir=str(tmp_dir)
        ) as work:
            ours = Path(work) / "ours"
            base = Path(work) / "base"
            theirs = Path(work) / "theirs"
            ours.write_bytes(old_merged.read_bytes())
            base.write_bytes(old_base.read_bytes())
            theirs.write_bytes(upstream)
            out, rc = _git_merge_file(git, ours, base, theirs)
        if _merge_exit_ok(rc):
            merged_file.write_bytes(out)
        elif _merge_exit_conflict(rc):
            merged_file.write_bytes(out)
            details.append(f"{rel}: 冲突（{rc} 处）")
            return cleanup("conflict")
        else:
            details.append(f"{rel}: git merge-file 出错（退出码 {rc}）")
            return cleanup("git_error")

    meta = {
        "upstream_version": version_dir.name,
        "source": "auto",
        "from_version": old_dir.name if old_dir else None,
        "created": datetime.now().isoformat(timespec="seconds"),
        "base_sha256": {
            rel: state_mod.sha256_file(tmp_dir / "base" / rel)
            for rel in paths.TARGETS.values()
        },
    }
    state_mod.write_meta(tmp_dir, meta)
    return tmp_dir, changed, "", "\n".join(details)


def auto_merge(state: dict, cur_hashes: dict[str, str]) -> MergeResult:
    """spec §7.7 第 1–10 步。不写 state.json，只返回结果。"""
    try:
        return _auto_merge(state, cur_hashes)
    except Exception as e:  # 任何意外都按 git_error 处理，不影响启动
        return MergeResult(False, None, "git_error", details=repr(e))


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _auto_merge(st: dict, cur_hashes: dict[str, str]) -> MergeResult:
    app = paths.app_dir()
    working = paths.working()
    if app is None or working is None:
        return MergeResult(False, None, "git_error", details="缺少 app_dir 或 working")

    version = state_mod.upstream_version(app)
    version_dir = paths.versions_dir() / version
    current = st.get("active_version")
    old_dir = paths.versions_dir() / current if current else None
    if old_dir is not None and not (old_dir / "merged").is_dir():
        old_dir = None

    # 2. versions/V 已经存在且 base 一致 → 直接切过去
    if version_dir.is_dir() and _base_matches(version_dir, cur_hashes):
        switched = current != version
        return MergeResult(
            True,
            version_dir,
            "switched" if switched else "merged",
            [],
            details="已存在的版本目录与当前上游一致",
        )

    # 3. 同样的输入失败过就不重试
    if old_dir is not None:
        fp = fingerprint(old_dir, cur_hashes)
        failed = (st.get("failed") or {}).get(version)
        if isinstance(failed, dict) and failed.get("fingerprint") == fp:
            return MergeResult(
                False,
                None,
                "skip_failed",
                log_dir=Path(failed["log_dir"]) if failed.get("log_dir") else None,
                details="同样的输入已经失败过，不重试（运行「重新合并.cmd」可清除）",
            )

    # 4. 找 git
    git = find_git()
    if git is None:
        result = MergeResult(False, None, "no_git", details="找不到 git")
        _record_failure(st, version, result, old_dir, cur_hashes)
        return result

    # 10. 锁
    lock = MergeLock(paths.logs_dir() / paths.LOCK_NAME)
    if not lock.acquire():
        return MergeResult(False, None, "locked", details="另一个进程正在合并")
    try:
        tmp_dir, changed, reason, details = _prepare_candidate(
            version_dir, old_dir, working, git
        )
        if tmp_dir is None:
            result = MergeResult(
                False, None, reason or "git_error", changed=changed, details=details
            )
            return _record_failure(st, version, result, old_dir, cur_hashes)

        # 7. 校验
        ok, vdetails = run_validation(tmp_dir, working)
        if not ok:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            result = MergeResult(
                False,
                None,
                "validation",
                changed=changed,
                details=(details + "\n" + vdetails).strip(),
            )
            return _record_failure(st, version, result, old_dir, cur_hashes)

        # 8. 通过：旧目录（同版本号但 base 不同）先改名留档，再换上新的
        if version_dir.exists():
            version_dir.rename(_superseded_name(version_dir))
        tmp_dir.rename(version_dir)
        if isinstance(st, dict):
            st["active_version"] = version
        return MergeResult(
            True, version_dir, "merged", changed=changed, details=details
        )
    finally:
        lock.release()


def _record_failure(
    st: dict,
    version: str,
    result: MergeResult,
    old_dir: Path | None,
    cur_hashes: dict[str, str],
) -> MergeResult:
    """把失败过程存到 logs/merge-V-<时间>/，并把 failed[V] 写进传进来的 st。"""
    tmp_dir = paths.versions_dir() / f"{version}.tmp"
    log_dir = None
    try:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        log_dir = paths.logs_dir() / f"merge-{version}-{stamp}"
        n = 1
        while log_dir.exists():
            log_dir = paths.logs_dir() / f"merge-{version}-{stamp}-{n}"
            n += 1
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / "reason.txt").write_text(
            f"reason: {result.reason}\nchanged: {result.changed}\n\n{result.details}\n",
            encoding="utf-8",
            newline="\n",
        )
        # 冲突时把带冲突标记的候选文件也存一份
        if tmp_dir.is_dir():
            shutil.copytree(tmp_dir / "merged", log_dir / "merged", dirs_exist_ok=True)
    except Exception:
        log_dir = None
    finally:
        # 无论成功与否都删掉 V.tmp（spec §7.7 第 9 步）
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if isinstance(st, dict):
        failed = st.get("failed")
        if not isinstance(failed, dict):
            failed = {}
            st["failed"] = failed
        # no_git 不写指纹：用户之后装好 git 时，下次启动应该直接重试，
        # 而不是被 skip_failed 挡住、非要手动运行「重新合并.cmd」。
        if result.reason == "no_git":
            fp = ""
        else:
            fp = fingerprint(old_dir, cur_hashes) if old_dir else ""
        failed[version] = {
            "reason": result.reason,
            "fingerprint": fp,
            "log_dir": str(log_dir) if log_dir else "",
            "details": result.details[:4000],
        }
    result.log_dir = log_dir
    return result


def log(msg: str) -> None:
    try:
        logs = paths.logs_dir()
        logs.mkdir(parents=True, exist_ok=True)
        with open(logs / "hook.log", "a", encoding="utf-8", newline="\n") as f:
            f.write(f"{_now()} [merge] {msg}\n")
    except BaseException:
        pass