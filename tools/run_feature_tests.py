"""在本地 ok-ww 的 working 环境下跑 tests/feature（Task 5 起）。

运行器做这些事：
- sys.dont_write_bytecode = True（并给子进程设 PYTHONDONTWRITEBYTECODE=1），
  防止导入 working 里模块时写 __pycache__，把字节写进 H:\\ok-ww\\data。
- 安装 Task 3 的 finder，强制使用 versions/<version> 的合并版。
- cwd 设为 WORKING，QT_QPA_PLATFORM=offscreen。
- 运行前后对**整个 WORKING** 递归记录（路径、类型、大小、mtime），
  有任何差异就以失败退出。

用法（仓库根）：
  "$PY" -X utf8 tools/run_feature_tests.py [模块名...] [--version v3.8.26]
"""

from __future__ import annotations

import argparse
import os
import sys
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


def snapshot(root: Path) -> dict[str, tuple[bool, int, int]]:
    result: dict[str, tuple[bool, int, int]] = {}
    for path in root.rglob("*"):
        try:
            st = path.stat()
        except OSError:
            continue
        result[path.relative_to(root).as_posix()] = (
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("modules", nargs="*", help="要运行的测试模块；不写则 discover tests/feature")
    parser.add_argument("--version", default=DEFAULT_VERSION, help="强制使用的版本目录")
    args = parser.parse_args(argv)

    working = working_dir()
    if not (working / "main.py").is_file():
        print(f"找不到 ok-ww working：{working}")
        return 1

    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["COCO_MERGE_ROOT"] = str(REPO)
    os.environ["COCO_MERGE_WORKING"] = str(working)
    os.environ["COCO_MERGE_APP_DIR"] = str(working.parent)
    os.environ["COCO_MERGE_FORCE_VERSION"] = args.version
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

    for path in (str(working), str(RUNTIME), str(REPO)):
        if path not in sys.path:
            sys.path.insert(0, path)

    before = snapshot(working)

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
        return 1

    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())