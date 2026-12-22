"""把 coco-ww 的 overlay 模块和 data 按字节拷进本仓库（Task 5）。

源：ref/coco-ww（core.autocrlf=false 检出，字节和上游仓库一致）
目标：overlay/、data/

幂等：目标已存在就跳过（不覆盖），方便以后手工改过的文件不被冲掉。

用法（仓库根）：
  "$PY" -X utf8 tools/sync_overlay.py
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
COCO = REPO / "ref" / "coco-ww"
OVERLAY = REPO / "overlay"
DATA = REPO / "data"

OVERLAY_FILES = [
    "src/char/CustomCharLoader.py",
    "src/char/builtin_code_history.json",
    "src/char/Workshop.py",
    "src/char/TeamDetails.py",
    "src/char/TeamVariants.py",
    "src/combat/MacroKit.py",
    "src/combat/AxisWatch.py",
    "src/combat/FKeyStart.py",
    "src/net_ssl.py",
    "src/endgame/__init__.py",
    "src/endgame/characters.py",
    "src/endgame/axis_catalog.py",
    "src/gui/team_details_i18n.py",
]

DATA_DIRS = [
    ("configs/custom_teams", "custom_teams"),
    ("assets/char_heads", "char_heads"),
]


def copy_file(src: Path, dst: Path) -> bool:
    if dst.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    return True


def copy_tree(src: Path, dst: Path) -> tuple[int, int]:
    copied = skipped = 0
    for path in sorted(src.rglob("*")):
        if not path.is_file():
            continue
        target = dst / path.relative_to(src)
        if copy_file(path, target):
            copied += 1
        else:
            skipped += 1
    return copied, skipped


def main() -> int:
    if not COCO.is_dir():
        print(f"缺少 {COCO}，先运行 tools/fetch_refs.py")
        return 1

    for rel in OVERLAY_FILES:
        src = COCO / rel
        if not src.is_file():
            print(f"缺少源文件：{src}")
            return 1
        copy_file(src, OVERLAY / rel)

    for src_rel, dst_rel in DATA_DIRS:
        copy_tree(COCO / src_rel, DATA / dst_rel)

    for locale in sorted((COCO / "i18n").iterdir()):
        mo = locale / "LC_MESSAGES" / "ok.mo"
        if mo.is_file():
            copy_file(mo, OVERLAY / "i18n" / locale.name / "LC_MESSAGES" / "ok.mo")

    print("overlay 与 data 同步完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())