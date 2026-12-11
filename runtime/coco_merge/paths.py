"""coco-merge 的所有路径与常量。

所有路径都可以用环境变量覆盖（spec §7.11b），供单测、合并沙盒和上游回归
测试在不碰真实安装的情况下运行：

  COCO_MERGE_ROOT              coco-merge 仓库根目录
  COCO_MERGE_WORKING           ok-ww 的 working 目录
  COCO_MERGE_APP_DIR           ok-ww 应用目录（含 pyappify-package.json）
  COCO_MERGE_FORCE_VERSION     强制使用某个版本目录（相对路径按 versions/ 解析）
  COCO_MERGE_GIT               git 可执行文件；__none__ 表示当作没有 git
  COCO_MERGE_VALIDATION_TESTS  逗号分隔的校验测试模块名；空串表示不跑
  COCO_MERGE_SITE_PACKAGES     要写入 .pth / boot 的 site-packages 目录

本模块只做路径计算，不读 state.json 以外的东西；不做任何文件写入。
"""

from __future__ import annotations

import os
from pathlib import Path

# 5 个目标模块 → 相对 working 的路径（正斜杠）。顺序固定。
TARGETS: dict[str, str] = {
    "src.char.CharFactory": "src/char/CharFactory.py",
    "src.char.BaseChar": "src/char/BaseChar.py",
    "src.task.BaseCombatTask": "src/task/BaseCombatTask.py",
    "src.combat.CombatCheck": "src/combat/CombatCheck.py",
    "src.task.AutoCombatTask": "src/task/AutoCombatTask.py",
}

# config.py 里要追加的登记项（spec §7.5）
TAB_ENTRY = ["src.gui.SafeCharacterCodeTab", "SafeCharacterCodeTab"]
FSTART_ENTRY = ["src.combat.FKeyStart", "FStartCombatTask"]

# 自动合并时用到的锁文件和日志前缀（spec §7.7）
LOCK_NAME = "merge.lock"

RUNTIME_DIR = Path(__file__).resolve().parent.parent


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None:
        return None
    value = value.strip()
    return value or None


def root() -> Path:
    override = _env("COCO_MERGE_ROOT")
    if override:
        return Path(override)
    # 默认：runtime/ 的上一级（仓库根）
    return RUNTIME_DIR.parent


def versions_dir() -> Path:
    return root() / "versions"


def overlay_dir() -> Path:
    return root() / "overlay"


def logs_dir() -> Path:
    return root() / "logs"


def state_path() -> Path:
    return root() / "state.json"


def _state_value(key: str) -> Path | None:
    # 延迟导入：state 依赖本模块，避免循环导入在模块加载期出问题
    from . import state as state_mod

    try:
        value = state_mod.load_state().get(key)
    except state_mod.StateError:
        return None
    if not value:
        return None
    return Path(value)


def working() -> Path | None:
    override = _env("COCO_MERGE_WORKING")
    if override:
        return Path(override)
    return _state_value("working")


def app_dir() -> Path | None:
    override = _env("COCO_MERGE_APP_DIR")
    if override:
        return Path(override)
    return _state_value("app_dir")


def force_version_dir() -> Path | None:
    value = _env("COCO_MERGE_FORCE_VERSION")
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = versions_dir() / path
    return path


def git_override() -> str | None:
    return _env("COCO_MERGE_GIT")


def validation_tests() -> list[str] | None:
    """返回校验用的测试模块名列表。

    环境变量不存在 → None（用默认列表）；存在但为空 → []（不跑测试）。
    """
    if "COCO_MERGE_VALIDATION_TESTS" not in os.environ:
        return None
    raw = os.environ["COCO_MERGE_VALIDATION_TESTS"]
    return [item.strip() for item in raw.split(",") if item.strip()]


def site_packages() -> Path | None:
    value = _env("COCO_MERGE_SITE_PACKAGES")
    if not value:
        return None
    return Path(value)