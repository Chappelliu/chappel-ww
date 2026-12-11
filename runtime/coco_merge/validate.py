"""合并候选版本的校验入口：python -m coco_merge.validate（spec §7.7 第 7 步）。

在 COCO_MERGE_FORCE_VERSION 指向的候选目录下导入 config 和 5 个目标模块，
检查标记存在、overlay 可导入，再跑一组快速单测。退出码 0 表示通过。
"""

from __future__ import annotations

import importlib
import os
import sys
import traceback
import unittest

from . import paths

MARKERS: list[tuple[str, str]] = [
    ("src.char.CharFactory", "apply_team_char_classes"),
    ("src.char.BaseChar", "BaseChar.precise_wait"),
    ("src.char.BaseChar", "BaseChar.release_inputs"),
    ("src.task.BaseCombatTask", "BaseCombatTask.release_held_inputs"),
    ("src.task.BaseCombatTask", "BaseCombatTask.detect_team_changed"),
    ("src.combat.CombatCheck", "CombatCheck.f_grace_hold"),
    ("src.task.AutoCombatTask", "AutoCombatTask.should_start_combat_by_key"),
]

OVERLAY_IMPORTS = [
    "src.char.CustomCharLoader",
    "src.combat.MacroKit",
    "src.combat.FKeyStart",
    "src.char.Workshop",
]

DEFAULT_TESTS = [
    "tests.feature.test_precise_wait",
    "tests.feature.test_team_refresh",
    "tests.feature.test_f_key_start",
    "tests.feature.test_team_code",
]


class ValidationError(Exception):
    pass


def _find_attr(module, dotted: str):
    obj = module
    for part in dotted.split("."):
        obj = getattr(obj, part, None)
        if obj is None:
            return None
    return obj


def _check_config() -> None:
    import config

    cfg = getattr(config, "config", None)
    if not isinstance(cfg, dict):
        raise ValidationError("config.config 不是 dict")
    tabs = cfg.get("custom_tabs") or []
    if paths.TAB_ENTRY not in tabs:
        raise ValidationError(f"config.custom_tabs 里没有 {paths.TAB_ENTRY}")


def _check_targets(force_dir) -> None:
    root = str(force_dir)
    for fullname in paths.TARGETS:
        module = importlib.import_module(fullname)
        file = getattr(module, "__file__", None) or ""
        if not file:
            raise ValidationError(f"{fullname} 没有 __file__")
        want = os.path.join(root, "merged", paths.TARGETS[fullname])
        if os.path.normcase(os.path.abspath(file)) != os.path.normcase(
            os.path.abspath(want)
        ):
            raise ValidationError(f"{fullname} 的 __file__ 不在候选目录里：{file}")


def _check_markers() -> None:
    for fullname, dotted in MARKERS:
        module = importlib.import_module(fullname)
        if _find_attr(module, dotted) is None:
            raise ValidationError(f"{fullname} 缺少标记 {dotted}")


def _check_overlay() -> None:
    overlay = paths.overlay_dir() / "src"
    for fullname in OVERLAY_IMPORTS:
        rel = fullname.replace(".", "/") + ".py"
        if not (overlay / rel).is_file():
            # 沙盒里没有的 overlay 模块跳过，不算失败
            continue
        try:
            importlib.import_module(fullname)
        except Exception as e:
            raise ValidationError(f"导入 overlay 模块 {fullname} 失败：{e!r}") from e


def _run_tests() -> None:
    modules = paths.validation_tests()
    if modules is None:
        modules = DEFAULT_TESTS
    if not modules:
        return
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for name in modules:
        try:
            suite.addTests(loader.loadTestsFromName(name))
        except Exception as e:
            raise ValidationError(f"无法加载校验测试 {name}：{e!r}") from e
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=1)
    result = runner.run(suite)
    if not result.wasSuccessful():
        raise ValidationError(
            f"校验测试失败：{len(result.failures)} 个 failure，{len(result.errors)} 个 error"
        )


def main() -> int:
    force_dir = paths.force_version_dir()
    if force_dir is None:
        print("COCO_MERGE_FORCE_VERSION 没有设置")
        return 1
    try:
        # .pth 不在（安装前、沙盒测试）时也要能跑：校验进程自己装 finder
        from . import hook

        hook.install()
        _check_config()
        _check_targets(force_dir)
        _check_markers()
        _check_overlay()
        _run_tests()
    except BaseException as e:
        print(f"校验失败：{e}")
        traceback.print_exc(file=sys.stdout)
        return 1
    print("校验通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())