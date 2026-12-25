"""Task 10：角色代码页（外壳页、头像、翻译、横幅）。

GUI 测试统一 offscreen；QApplication 只创建一次。
"""

import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

REPO = Path(__file__).resolve().parents[2]

_APP = None


def app():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


WORKSHOP_CODES = [
    {
        "name": "Aemeath_Chisa_Denia",
        "description": "样例工坊队伍",
        "author": "样例作者",
        "version": "1.0.0",
        "members": ["Aemeath", "Chisa", "Denia"],
        "modified": "2026-12-11T00:00:00Z",
    },
    {
        "name": "Hsin_Lily_Mornye",
        "description": "第二份样例",
        "author": "样例作者",
        "version": "1.0.1",
        "members": ["Hsin", "Lily", "Mornye"],
        "modified": "2026-12-10T00:00:00Z",
    },
]


class DialogWidthTest(unittest.TestCase):
    """ok-script 3.0.26 的 Dialog._fit 会把面板改回构造参数 width（默认 440）。"""

    def setUp(self):
        app()
        from PySide6.QtWidgets import QWidget

        self.window = QWidget()
        self.window.resize(1400, 900)

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()

    def workshop(self):
        from src.gui.CharacterCodeTab import WorkshopDialog

        return WorkshopDialog(WORKSHOP_CODES, parent=self.window)

    def test_workshop_dialog_keeps_width(self):
        dialog = self.workshop()
        dialog.show()
        dialog._fit()
        self.assertEqual(dialog.panel.width(), 1100)
        self.assertGreaterEqual(dialog.panel.width(), 1000, "工坊对话框不能缩成 440")

    def test_export_dialog_keeps_width(self):
        from src.gui.CharacterCodeTab import ExportTeamDialog

        dialog = ExportTeamDialog(
            ["Danjin", "Rover", "ShoreKeeper"],
            {"name": "n", "author": "a", "version": "1.0.1", "details": None},
            self.window,
        )
        dialog.show()
        dialog._fit()
        self.assertEqual(dialog.panel.width(), 720)

    def test_dialog_shrinks_in_narrow_window(self):
        self.window.resize(900, 900)
        dialog = self.workshop()
        dialog.show()
        dialog._fit()
        self.assertEqual(dialog.panel.width(), 900 - 48)

    def test_confirm_switch_dialog_width(self):
        from src.gui.CharacterCodeTab import confirmation_dialog, set_dialog_width

        box = confirmation_dialog("Unsaved Changes", "Save before switching?", self.window)
        try:
            box.ok_button.setText("Save and Switch")
            box.cancel_button.setText("Cancel")
            discard_button = box.add_button("discard", "Discard and Switch")
            buttons = [box.ok_button, discard_button, box.cancel_button]
            text_width = max(box.title_label.sizeHint().width(), box.message_label.sizeHint().width()) + 48
            button_width = max(button.sizeHint().width() for button in buttons) * len(buttons) + 96
            width = max(text_width, button_width)
            set_dialog_width(box, width)
            box.show()
            box._fit()
            self.assertEqual(box.panel.width(), min(width, 1400 - 48))
        finally:
            box.deleteLater()

    def test_set_dialog_width_without_fit_support(self):
        from src.gui.CharacterCodeTab import set_dialog_width

        class LegacyDialog:
            def __init__(self):
                self.panel = mock.Mock()

        legacy = LegacyDialog()
        set_dialog_width(legacy, 560)
        legacy.panel.setFixedWidth.assert_called_once_with(560)


class WorkspaceScreenshotTest(unittest.TestCase):
    def test_workshop_screenshot(self):
        app()
        from PySide6.QtWidgets import QWidget
        from src.gui.CharacterCodeTab import WorkshopDialog

        window = QWidget()
        window.resize(1400, 900)
        dialog = WorkshopDialog(WORKSHOP_CODES, parent=window)
        dialog.show()
        dialog._fit()
        app().processEvents()
        try:
            out = REPO / "docs" / "verification" / "workshop-dialog.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            self.assertTrue(dialog.grab().save(str(out), "PNG"))
        finally:
            dialog.close()
            window.close()


class SafeTabTest(unittest.TestCase):
    def test_safe_tab_shows_error_when_inner_fails(self):
        import src.gui.SafeCharacterCodeTab as safe_mod

        app()
        boom = RuntimeError("x")
        with mock.patch("src.gui.CharacterCodeTab.CharacterCodeTab", side_effect=boom):
            tab = safe_mod.SafeCharacterCodeTab()
        self.assertIsNone(tab.inner)
        self.assertIn("x", tab.error_text)
        self.assertIn("logs", tab.error_text)
        self.assertIn("hook.log", tab.error_text)
        # 错误说明确实在滚动区的布局里，不只是存了个字符串
        labels = [
            tab.vBoxLayout.itemAt(i).widget()
            for i in range(tab.vBoxLayout.count())
            if tab.vBoxLayout.itemAt(i).widget() is not None
        ]
        matching = [w for w in labels if getattr(w, "text", lambda: "")() == tab.error_text]
        self.assertEqual(len(matching), 1, "失败说明 QLabel 必须在外壳布局里")

    def test_safe_tab_hosts_inner(self):
        import src.gui.SafeCharacterCodeTab as safe_mod
        from src.gui.CharacterCodeTab import CharacterCodeTab

        app()
        tab = safe_mod.SafeCharacterCodeTab()
        self.assertIsInstance(tab.inner, CharacterCodeTab)

    def test_executor_is_propagated_to_inner(self):
        import src.gui.SafeCharacterCodeTab as safe_mod

        app()
        tab = safe_mod.SafeCharacterCodeTab()
        self.assertIsNotNone(tab.inner)
        sentinel = object()
        tab.executor = sentinel
        self.assertIs(tab.executor, sentinel)
        self.assertIs(tab.inner.executor, sentinel)

    def test_icon_falls_back_to_string(self):
        import src.gui.SafeCharacterCodeTab as safe_mod

        app()
        tab = safe_mod.SafeCharacterCodeTab()
        with mock.patch.object(safe_mod, "icon", side_effect=RuntimeError("boom")):
            self.assertEqual(tab.icon, "code")

    def test_inner_fills_outer_and_screenshot(self):
        import src.gui.SafeCharacterCodeTab as safe_mod

        app()
        tab = safe_mod.SafeCharacterCodeTab()
        tab.inner._auto_check_coco_version = lambda: None  # 测试不联网
        tab.resize(1280, 800)
        tab.show()
        app().processEvents()
        try:
            self.assertGreater(tab.inner.height(), tab.height() / 2, "内层被压得太矮")
            out = Path(r"H:\ok-ww\coco-merge\docs\verification\character-code-tab.png")
            out.parent.mkdir(parents=True, exist_ok=True)
            pixmap = tab.grab()
            self.assertTrue(pixmap.save(str(out), "PNG"))
        finally:
            tab.close()

    def test_status_line_logged(self):
        import src.gui.SafeCharacterCodeTab as safe_mod
        from ok import Logger

        app()
        logger = mock.Mock()
        with mock.patch.object(Logger, "get_logger", return_value=logger):
            safe_mod.SafeCharacterCodeTab()
        messages = [call.args[0] for call in logger.info.call_args_list]
        self.assertTrue(any(str(m).startswith("coco-merge: mode=") for m in messages), messages)


class TranslateTest(unittest.TestCase):
    def parse_po(self, locale):
        path = REPO / "ref" / "coco-ww" / "i18n" / locale / "LC_MESSAGES" / "ok.po"
        entries = {}
        msgid = None
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith('msgid "'):
                msgid = line[len('msgid "'):-1]
            elif line.startswith('msgstr "') and msgid is not None:
                entries[msgid] = line[len('msgstr "'):-1]
                msgid = None
        return entries

    def test_tr_fallback_zh_cn(self):
        from src.gui import coco_tr

        expected = self.parse_po("zh_CN")["Create Team"]
        fake_app = mock.Mock()
        fake_app.tr.side_effect = lambda key: key
        fake_app.locale.name.return_value = "zh_CN"
        with mock.patch.object(coco_tr.og, "app", fake_app):
            self.assertEqual(coco_tr.tr("Create Team"), expected)

    def test_tr_fallback_unknown_locale_returns_key(self):
        from src.gui import coco_tr

        fake_app = mock.Mock()
        fake_app.tr.side_effect = lambda key: key
        fake_app.locale.name.return_value = "en_US"
        with mock.patch.object(coco_tr.og, "app", fake_app):
            self.assertEqual(coco_tr.tr("Create Team"), "Create Team")

    def test_tr_prefers_app_translation(self):
        from src.gui import coco_tr

        fake_app = mock.Mock()
        fake_app.tr.return_value = "已翻译"
        with mock.patch.object(coco_tr.og, "app", fake_app):
            self.assertEqual(coco_tr.tr("Create Team"), "已翻译")

    def test_tr_without_app(self):
        from src.gui import coco_tr

        with mock.patch.object(coco_tr.og, "app", None):
            self.assertEqual(coco_tr.tr("Create Team"), "Create Team")


class BannerTest(unittest.TestCase):
    def tab(self):
        from src.gui.CharacterCodeTab import CharacterCodeTab

        app()
        # _status_banner_text 是纯静态逻辑，不需要真正构造整个页面
        return CharacterCodeTab

    def test_banner_paused(self):
        text = self.tab()._status_banner_text(
            {"mode": "paused", "reason": "conflict", "last_event": {"type": "paused", "reason": "conflict"}}
        )
        self.assertIsNotNone(text)
        level, message = text
        self.assertEqual(level, "warning")
        self.assertIn("暂停", message)
        self.assertIn("重新合并.cmd", message)

    def test_banner_merged_unacked(self):
        text = self.tab()._status_banner_text({
            "mode": "active",
            "last_event": {"type": "merged", "to": "v3.8.27", "files": ["src/task/BaseCombatTask.py"]},
            "acknowledged": False,
        })
        self.assertIsNotNone(text)
        level, message = text
        self.assertEqual(level, "info")
        self.assertIn("v3.8.27", message)
        self.assertIn("BaseCombatTask.py", message)

    def test_banner_none_when_acked_or_unknown(self):
        tab = self.tab()
        self.assertIsNone(tab._status_banner_text({
            "mode": "active",
            "last_event": {"type": "merged", "to": "v3.8.27", "files": []},
            "acknowledged": True,
        }))
        self.assertIsNone(tab._status_banner_text({"mode": "unknown"}))
        self.assertIsNone(tab._status_banner_text({"mode": "active", "last_event": None}))

    def test_ack_button_calls_acknowledge(self):
        import src.gui.CharacterCodeTab as tab_mod

        app()
        tab = tab_mod.CharacterCodeTab()
        tab._status_banner_text = lambda status: ("info", "已自动合并上游 v9 的改动")
        with mock.patch.object(tab_mod.coco_merge, "status", return_value={"mode": "active"}), \
             mock.patch.object(tab_mod.coco_merge, "acknowledge") as acknowledge:
            tab._apply_status_banner()
            self.assertTrue(tab.banner.isVisibleTo(tab))
            tab.ack_button.click()
        acknowledge.assert_called_once()
        self.assertFalse(tab.banner.isVisibleTo(tab))


class ImportToleranceTest(unittest.TestCase):
    def test_imports_when_charfactory_lacks_apply(self):
        import src.char.CharFactory as factory
        import src.gui.CharacterCodeTab as tab_mod

        had = hasattr(factory, "apply_team_char_classes")
        saved = getattr(factory, "apply_team_char_classes", None)
        try:
            if had:
                del factory.apply_team_char_classes
            reloaded = importlib.reload(tab_mod)
            self.assertTrue(callable(reloaded.apply_team_char_classes))
            self.assertEqual(reloaded.apply_team_char_classes(None, ["a"]), ["a"])
        finally:
            if had:
                factory.apply_team_char_classes = saved
            importlib.reload(tab_mod)


class TeamHeadsTest(unittest.TestCase):
    def test_team_heads_no_endgame(self):
        sys.modules.pop("src.gui.EndgameTab", None)
        import src.gui.team_heads as heads

        app()
        self.assertNotIn("src.gui.EndgameTab", sys.modules)

        with tempfile.TemporaryDirectory() as tmp:
            assets = Path(tmp) / "assets" / "char_heads"
            assets.mkdir(parents=True)
            source = REPO / "data" / "char_heads" / "Aemeath.png"
            (assets / "Aemeath.png").write_bytes(source.read_bytes())
            saved = heads.HEAD_FOLDER
            heads.HEAD_FOLDER = assets
            heads._pixmap_cache.clear()
            try:
                pixmap = heads.head_pixmap("Aemeath", 64)
                self.assertFalse(pixmap.isNull())
                self.assertEqual(pixmap.width(), 64)
            finally:
                heads.HEAD_FOLDER = saved
                heads._pixmap_cache.clear()


if __name__ == "__main__":
    unittest.main()