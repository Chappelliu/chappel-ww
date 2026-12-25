"""overlay 模块与数据文件的完整性检查（Task 5）。

这些测试需要 ok-ww 的 working 环境，用 tools/run_feature_tests.py 运行。
"""

import ast
import importlib
import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OVERLAY = REPO / "overlay"
DATA = REPO / "data"

# Task 10 会复用：不能出现在 overlay 里的模块
EXCLUDED = [
    "src.endgame.roster",
    "src.endgame.planner",
    "src.endgame.team_code",
    "src.endgame.settings",
    "src.endgame.formation",
    "src.endgame.matrix_run",
    "src.endgame.tower_run",
    "src.endgame.wastes_run",
    "src.gui.EndgameTab",
    "src.gui.HomeTab",
    "src.gui.DashboardTab",
    "src.recorder",
    "src.task.MatrixTask",
    "src.task.TowerTask",
    "src.task.WastesTask",
    "src.task.con_ring",
    "src.timer_precision",
    "src.foreground_input",
    "src.log_feed",
]

NON_GUI_OVERLAY_MODULES = [
    "src.char.CustomCharLoader",
    "src.char.Workshop",
    "src.char.TeamDetails",
    "src.char.TeamVariants",
    "src.combat.MacroKit",
    "src.combat.AxisWatch",
    "src.combat.FKeyStart",
    "src.net_ssl",
    "src.coco_version",
    "src.endgame",
    "src.endgame.characters",
    "src.endgame.axis_catalog",
    "src.gui.team_details_i18n",
    "src.gui.coco_tr",
    "src.gui.team_heads",
    "src.gui.CharacterCodeTab",
    "src.gui.SafeCharacterCodeTab",
]

LOCALES = ["es_ES", "ja_JP", "ko_KR", "zh_CN", "zh_TW"]


def _is_excluded(name: str) -> bool:
    return any(name == ex or name.startswith(ex + ".") for ex in EXCLUDED)


def _module_name(path: Path) -> str:
    rel = path.relative_to(OVERLAY).with_suffix("").as_posix()
    return rel.replace("/", ".")


def _imports_in_node(node):
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
        return [node.module]
    return []


def _handler_catches_import_error(handler) -> bool:
    if handler.type is None:
        return True  # 裸 except 也会捕获 ImportError
    if isinstance(handler.type, ast.Name):
        names = {handler.type.id}
    elif isinstance(handler.type, ast.Tuple):
        names = {e.id for e in handler.type.elts if isinstance(e, ast.Name)}
    else:
        names = set()
    return bool({"ImportError", "ModuleNotFoundError", "Exception"} & names)


def collect_imports(tree):
    """返回 [(module, in_guarded_try)]，遍历所有嵌套块（含函数体、if/for/with）。"""
    found = []

    def scan_body(body, guarded):
        for stmt in body:
            scan_node(stmt, guarded)

    def scan_node(node, guarded):
        for name in _imports_in_node(node):
            found.append((name, guarded))

        if isinstance(node, ast.Try):
            own_safe = any(_handler_catches_import_error(h) for h in node.handlers)
            scan_body(node.body, guarded or own_safe)
            for handler in node.handlers:
                scan_body(handler.body, guarded)
            scan_body(node.orelse, guarded)
            scan_body(node.finalbody, guarded)
            return

        for field in ("body", "orelse", "finalbody"):
            child = getattr(node, field, None)
            if isinstance(child, list):
                scan_body(child, guarded)

    scan_body(tree.body, False)
    return found


class ImportScannerTest(unittest.TestCase):
    """锁住扫描器本身：函数内部也要扫到；try/except ImportError 才豁免。"""

    def scan(self, source):
        return collect_imports(ast.parse(source))

    def test_detects_top_level_import(self):
        found = self.scan("import src.recorder.frames\n")
        self.assertIn(("src.recorder.frames", False), found)

    def test_detects_import_inside_function_and_if(self):
        source = (
            "def f():\n"
            "    if True:\n"
            "        from src.timer_precision import x\n"
        )
        self.assertIn(("src.timer_precision", False), self.scan(source))

    def test_guarded_import_is_exempt(self):
        source = (
            "try:\n"
            "    import src.foreground_input\n"
            "except ImportError:\n"
            "    pass\n"
        )
        self.assertIn(("src.foreground_input", True), self.scan(source))

    def test_guarded_import_without_matching_except_is_flagged(self):
        source = (
            "try:\n"
            "    import src.log_feed\n"
            "except ValueError:\n"
            "    pass\n"
        )
        self.assertIn(("src.log_feed", False), self.scan(source))


def _active_overlay() -> Path:
    """运行时实际加载 overlay 的根目录（feature 测试会把它拷到临时 COCO_MERGE_ROOT）。"""
    loader = importlib.import_module("src.char.CustomCharLoader")
    return Path(loader.__file__).resolve().parents[2]


class OverlayClosureTest(unittest.TestCase):
    def test_no_excluded_imports(self):
        offenders = []
        for path in sorted(OVERLAY.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for name, guarded in collect_imports(tree):
                if _is_excluded(name) and not guarded:
                    offenders.append(f"{path.relative_to(REPO).as_posix()}: {name}")
        self.assertEqual(offenders, [])

    def test_overlay_modules_import(self):
        for name in NON_GUI_OVERLAY_MODULES:
            with self.subTest(module=name):
                importlib.import_module(name)
        macro = importlib.import_module("src.combat.MacroKit")
        self.assertTrue(Path(macro.__file__).resolve().is_relative_to(_active_overlay().resolve()))

    def test_no_init_shadowing(self):
        inits = sorted(p.relative_to(OVERLAY).as_posix() for p in (OVERLAY / "src").rglob("__init__.py"))
        self.assertEqual(inits, ["src/endgame/__init__.py"])

    def test_data_counts(self):
        teams = [p for p in (DATA / "custom_teams").iterdir() if p.is_dir()]
        self.assertEqual(len(teams), 31)
        for team in teams:
            with self.subTest(team=team.name):
                self.assertTrue((team / "team.json").is_file())
        heads = [p for p in (DATA / "char_heads").iterdir() if p.is_file() and p.suffix.lower() == ".png"]
        self.assertEqual(len(heads), 59)
        all_heads = [p for p in (DATA / "char_heads").rglob("*.png")]
        self.assertEqual(len(all_heads), 74)  # 含 cards/、variants/ 的皮肤头像
        for locale in LOCALES:
            with self.subTest(locale=locale):
                self.assertTrue(
                    (OVERLAY / "i18n" / locale / "LC_MESSAGES" / "ok.mo").is_file()
                )

    def test_macrokit_path_resolves_in_overlay(self):
        loader = importlib.import_module("src.char.CustomCharLoader")
        path = loader.SHARED_TEAM_MODULES["src.combat.MacroKit"]
        self.assertTrue(path.is_file())
        self.assertTrue(path.resolve().is_relative_to(_active_overlay().resolve()))

    def test_team_manifests_are_readable(self):
        for team in sorted((DATA / "custom_teams").iterdir()):
            if not team.is_dir():
                continue
            with self.subTest(team=team.name):
                manifest = json.loads((team / "team.json").read_text(encoding="utf-8"))
                self.assertIsInstance(manifest, dict)


if __name__ == "__main__":
    unittest.main()