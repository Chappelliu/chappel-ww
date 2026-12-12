"""在本地 ok-ww 的 working 环境下跑 tests/feature（Task 5 起）。

运行器做这些事：
- sys.dont_write_bytecode = True（并给子进程设 PYTHONDONTWRITEBYTECODE=1），
  防止导入 working 里模块时写 __pycache__，把字节写进 H:\\ok-ww\\data。
- 安装 Task 3 的 finder，强制使用 versions/<version> 的合并版。
- cwd 设为 WORKING，QT_QPA_PLATFORM=offscreen。
- COCO_MERGE_ROOT 指向临时目录（把 versions/ overlay/ 拷进去），测试写的
  state.json / logs 都落在临时目录，不会污染仓库根（安装后那里是真实日志目录）。
- 运行前后对**整个 WORKING** 递归记录（路径、类型、大小、mtime），并记录仓库根
  logs/ 的内容，有任何差异就以失败退出。

用法（仓库根）：
  "$PY" -X utf8 tools/run_feature_tests.py [模块名...] [--version v3.8.26]
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[1]
RUNTIME = REPO / "runtime"
DEFAULT_WORKING = Path(r"H:\ok-ww\data\apps\ok-ww\working")
DEFAULT_VERSION = "v3.8.26"


def working_dir() -> Path:
    env = os.environ.get("COCO_MERGE_WORKING")
    if env:
        return Path(env)
    return DEFAULT_WORKING


def make_temp_root(base: Path) -> Path:
    """临时 COCO_MERGE_ROOT：versions/ 和 overlay/ 拷一份进去。"""
    root = base / "coco-merge-root"
    root.mkdir(parents=True, exist_ok=True)
    for name in ("versions", "overlay"):
        src = REPO / name
        if src.is_dir():
            shutil.copytree(src, root / name, dirs_exist_ok=True)
    return root


# ok-ww 运行时自己写的目录：用户开着 ok-ww 时快照会误报，排除掉。
# configs/ 保留在快照里（那是用户数据），变化时在报错信息里加提示。
RUNTIME_DIRS = {"logs", "cache", "screenshots"}
RUNTIME_PYCACHE = "__pycache__"


def _is_runtime_owned(rel: str) -> bool:
    parts = rel.split("/")
    return parts[0] in RUNTIME_DIRS or RUNTIME_PYCACHE in parts


def snapshot(root: Path) -> dict[str, tuple[bool, int, int]]:
    result: dict[str, tuple[bool, int, int]] = {}
    if not root.is_dir():
        return result
    for path in root.rglob("*"):
        rel = path.relative_to(root).as_posix()
        if _is_runtime_owned(rel):
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        result[rel] = (
            path.is_dir(),
            st.st_size,
            st.st_mtime_ns,
        )
    return result


def diff_snapshot(before: dict, after: dict) -> list[str]:
    changes = []
    for name in sorted(set(before) | set(after)):
        if name not in before:
            changes.append(f"+ {name}")
        elif name not in after:
            changes.append(f"- {name}")
        elif before[name] != after[name]:
            changes.append(f"~ {name}")
    return changes


def repo_logs_snapshot() -> tuple[bool, tuple[tuple[str, int], ...]]:
    logs = REPO / "logs"
    if not logs.is_dir():
        return False, ()
    entries = []
    for path in sorted(logs.rglob("*")):
        if path.is_file():
            entries.append((path.relative_to(logs).as_posix(), path.stat().st_size))
    return True, tuple(entries)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("modules", nargs="*", help="要运行的测试模块；不写则 discover tests/feature")
    parser.add_argument("--version", default=DEFAULT_VERSION, help="强制使用的版本目录")
    args = parser.parse_args(argv)

    working = working_dir()
    if not (working / "main.py").is_file():
        print(f"找不到 ok-ww working：{working}")
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="coco-merge-feature-"))
    root = make_temp_root(tmp)

    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["COCO_MERGE_ROOT"] = str(root)
    os.environ["COCO_MERGE_WORKING"] = str(working)
    os.environ["COCO_MERGE_APP_DIR"] = str(working.parent)
    os.environ["COCO_MERGE_FORCE_VERSION"] = args.version
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

    for path in (str(working), str(RUNTIME), str(REPO)):
        if path not in sys.path:
            sys.path.insert(0, path)

    before = snapshot(working)
    logs_before = repo_logs_snapshot()

    try:
        os.chdir(working)
        from coco_merge import hook

        hook.install()

        loader = unittest.TestLoader()
        if args.modules:
            suite = loader.loadTestsFromNames(args.modules)
        else:
            suite = loader.discover(str(REPO / "tests" / "feature"), top_level_dir=str(REPO))

        runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2)
        result = runner.run(suite)

        after = snapshot(working)
        changes = diff_snapshot(before, after)
        if changes:
            print("\nWORKING 目录在测试期间发生了变化（不允许）：")
            for line in changes[:200]:
                print("  " + line)
            if len(changes) > 200:
                print(f"  ...还有 {len(changes) - 200} 项")
            if any(line[2:].split("/", 1)[0] == "configs" for line in changes if len(line) > 2):
                print("如果 ok-ww 正在运行，configs 的变化可能来自 ok-ww 本身。")
            return 1

        logs_after = repo_logs_snapshot()
        if logs_after != logs_before:
            print("\n仓库根 logs/ 在测试期间发生了变化（不允许）：")
            print(f"  before: {logs_before}")
            print(f"  after : {logs_after}")
            return 1

        return 0 if result.wasSuccessful() else 1
    finally:
        os.chdir(REPO)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())