"""拉取参考源码到 ref/（不进 git）。

产出：
  ref/coco-ww               https://github.com/wk321425/coco-ww，检出 25c80da
  ref/upstream              完整克隆 https://github.com/ok-oldking/ok-wuthering-waves
  ref/upstream-v3.8.0       git worktree，tag v3.8.0
  ref/upstream-v3.8.26      git worktree，tag v3.8.26

幂等：目标已存在且已检出正确提交就跳过。用系统 git。
ref/ 里的源码只当作数据和参考，不在里面执行任何脚本。

检出统一用 core.autocrlf=false（显式写进各仓库本地配置），保证 ref/ 里的
工作区字节和 git 对象库里的字节一致；从 coco 搬代码进 merged 时不会带进 \r。
已有的克隆不会删除重建：改完配置后用 git rm --cached + git reset --hard
（显式带 -c core.autocrlf=false）让工作区按不转换换行重新检出。

用法（仓库根）：
  "$PY" -X utf8 tools/fetch_refs.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REF = REPO / "ref"

COCO_URL = "https://github.com/wk321425/coco-ww.git"
COCO_COMMIT = "25c80da"
UPSTREAM_URL = "https://github.com/ok-oldking/ok-wuthering-waves.git"
UPSTREAM_TAGS = ["v3.8.0", "v3.8.26"]
# 检查工作区是否按不转换换行检出用的抽查文件（各仓库都存在）
PROBE_SAMPLE = "src/char/CharFactory.py"


def git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if r.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} 失败（{cwd or os.getcwd()}）:\n"
            f"stdout:\n{r.stdout}\nstderr:\n{r.stderr}"
        )
    return r.stdout


def has_commit(repo: Path, rev: str) -> bool:
    r = subprocess.run(
        ["git", "rev-parse", "--verify", f"{rev}^{{commit}}"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return r.returncode == 0


def head_is(repo: Path, rev: str) -> bool:
    try:
        head = git("rev-parse", "HEAD", cwd=repo).strip()
        want = git("rev-parse", f"{rev}^{{commit}}", cwd=repo).strip()
    except RuntimeError:
        return False
    return head == want


def clone(url: str, dst: Path) -> None:
    # 新克隆直接按不转换换行检出
    git("-c", "core.autocrlf=false", "clone", url, str(dst))


def _config_flag(worktree: Path, name: str) -> str | None:
    r = subprocess.run(
        ["git", "config", "--local", name],
        cwd=str(worktree),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if r.returncode != 0:
        return None
    return r.stdout.strip()


def _recheckout(worktree: Path) -> None:
    # 清掉索引后重新检出，让全部文件按当前设置重新写出。
    # 必须显式带 -c core.autocrlf=false：git rm --cached 会按命令行生效的
    # 配置把文件内容写进索引，写错以后 reset --hard 会把错误换行写回工作区。
    git("-c", "core.autocrlf=false", "rm", "-r", "-q", "--cached", ".", cwd=worktree)
    git("-c", "core.autocrlf=false", "reset", "-q", "--hard", cwd=worktree)


def _checkout_matches_objects(worktree: Path, rel: str, timeout: float = 60) -> bool:
    """工作区里 rel 的字节是否和 git 对象库里的字节完全一致。

    rel 不存在（或该提交里没有这个文件）时返回 False。
    """
    path = worktree / rel
    if not path.is_file():
        return False
    r = subprocess.run(
        ["git", "show", f"HEAD:{rel}"],
        cwd=str(worktree),
        capture_output=True,
        timeout=timeout,
    )
    return r.returncode == 0 and path.read_bytes() == r.stdout


def ensure_no_eol_conversion(worktree: Path) -> None:
    """仓库的本地配置 core.autocrlf=false，且工作区按不转换换行重新检出过。

    幂等：配置已对、抽查文件字节也和对象库一致时什么都不做。
    """
    if _config_flag(worktree, "core.autocrlf") != "false":
        git("config", "--local", "core.autocrlf", "false", cwd=worktree)
        print(f"已设置 core.autocrlf=false：{worktree}")
    if _checkout_matches_objects(worktree, PROBE_SAMPLE):
        return
    _recheckout(worktree)
    print(f"已按 core.autocrlf=false 重新检出：{worktree}")


def fetch_coco() -> Path:
    dst = REF / "coco-ww"
    if not dst.exists():
        clone(COCO_URL, dst)
    if not has_commit(dst, COCO_COMMIT):
        git("fetch", "origin", COCO_COMMIT, cwd=dst)
        if not has_commit(dst, COCO_COMMIT):
            # 部分服务器不允许按 sha 取；拉全量历史再找
            git("fetch", "origin", cwd=dst)
    if not has_commit(dst, COCO_COMMIT):
        raise RuntimeError(f"ref/coco-ww 里找不到提交 {COCO_COMMIT}")
    ensure_no_eol_conversion(dst)
    if not head_is(dst, COCO_COMMIT):
        git("checkout", "--force", "--detach", COCO_COMMIT, cwd=dst)
    print(f"coco-ww: {git('rev-parse', 'HEAD', cwd=dst).strip()} @ {dst}")
    return dst


def fetch_upstream() -> Path:
    main = REF / "upstream"
    if not main.exists():
        clone(UPSTREAM_URL, main)
    ensure_no_eol_conversion(main)
    git("fetch", "origin", "--tags", cwd=main)
    worktrees = []
    for tag in UPSTREAM_TAGS:
        if not has_commit(main, tag):
            raise RuntimeError(f"ref/upstream 里找不到 tag {tag}")
        dst = REF / f"upstream-{tag}"
        if dst.exists():
            if not head_is(dst, tag):
                # 已有工作区但不在该 tag 上（可能被改动过）：强制对齐到 tag
                git("checkout", "--force", "--detach", tag, cwd=dst)
        else:
            git("worktree", "add", "--detach", str(dst), tag, cwd=main)
        worktrees.append((tag, dst))
    # worktree 和主仓库共享 config（extensions.worktreeConfig 未开）：上面
    # 改了主仓库的 --local，各 worktree 也会看到。它们的工作区需要各自重新
    # 检出一次，所以统一跑同一套幂等检查和重检出。
    for tag, dst in worktrees:
        ensure_no_eol_conversion(dst)
        print(f"upstream-{tag}: {git('rev-parse', 'HEAD', cwd=dst).strip()} @ {dst}")
    return main


def main() -> int:
    REF.mkdir(parents=True, exist_ok=True)
    fetch_coco()
    fetch_upstream()
    return 0


if __name__ == "__main__":
    sys.exit(main())