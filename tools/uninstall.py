"""卸载 coco-merge（卸载.cmd 调这个）。

默认只删除 site-packages 里的两个启动文件，保留队伍目录和头像。
加 --purge 时，再删除安装时记录在 state["installed_files"] 里的文件/目录
（用户自己已有的目录不在记录里，不会被删）。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUNTIME = REPO / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from coco_merge import paths  # noqa: E402
from coco_merge import state as state_mod  # noqa: E402

PTH_NAME = "coco_merge.pth"
BOOT_NAME = "coco_merge_boot.py"
DEFAULT_WORKING = Path(r"H:\ok-ww\data\apps\ok-ww\working")


def app_dir() -> Path:
    value = os.environ.get("COCO_MERGE_APP_DIR")
    if value:
        return Path(value)
    return working_dir().parent


def working_dir() -> Path:
    value = os.environ.get("COCO_MERGE_WORKING")
    if value:
        return Path(value)
    try:
        st = state_mod.load_state()
    except state_mod.StateError:
        st = {}
    if st.get("working"):
        return Path(st["working"])
    return DEFAULT_WORKING


def site_packages() -> Path:
    value = os.environ.get("COCO_MERGE_SITE_PACKAGES")
    if value:
        return Path(value)
    return app_dir() / "python" / "Lib" / "site-packages"


def remove_empty_heads_dirs(working: Path) -> None:
    for rel in ("assets/char_heads/cards", "assets/char_heads/variants"):
        try:
            (working / rel).rmdir()
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    purge = "--purge" in args
    working = working_dir()
    site = site_packages()

    print(f"卸载 coco-merge（working={working}，site-packages={site}）")
    removed = 0
    for name in (PTH_NAME, BOOT_NAME):
        target = site / name
        try:
            target.unlink()
            removed += 1
            print(f"已删除 {target}")
        except FileNotFoundError:
            pass
        except OSError as e:
            print(f"删除 {target} 失败：{e!r}")
            return 1

    try:
        st = state_mod.load_state()
    except state_mod.StateError as e:
        print(f"state.json 损坏，跳过清理：{e}")
        st = {}

    if purge:
        for rel in st.get("installed_files") or []:
            target = working / rel
            try:
                if target.is_dir():
                    import shutil

                    shutil.rmtree(target)
                elif target.is_file():
                    target.unlink()
                else:
                    continue
                removed += 1
            except OSError as e:
                print(f"删除 {target} 失败：{e!r}")
        remove_empty_heads_dirs(working)
        st["installed_files"] = []
        print("已删除安装时创建的队伍目录和头像（--purge）")
    else:
        print("队伍目录和头像保留（要一起删除请用 卸载.cmd --purge）")

    st["installed"] = False
    try:
        state_mod.save_state(st)
    except OSError as e:
        print(f"写 state.json 失败：{e!r}")
        return 1

    print(f"卸载完成，共删除 {removed} 个文件/目录。")
    return 0


if __name__ == "__main__":
    sys.exit(main())