"""角色代码页顶部的 coco-ww 版本检查：版本比较、影响范围、界面显示。全程不联网。"""

import json
import os
import unittest
from unittest import mock
from urllib.error import URLError

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.feature.test_gui import app

SHA = "4bbc02ace3193a8c4be7dc60bbbe34934cc1f0fb"


def release(version, notes="* 改动", **extra):
    item = {
        "version": version,
        "published_at": "2026-12-23T11:46:52Z",
        "prerelease": False,
        "manifest_ref": SHA,
        "body": f"小更新。\n\n## 下载和启动\n\n1. 略\n\n## 更新内容\n\n{notes}\n\n## ⚠️ 注意\n\n免费开源\n",
    }
    item.update(extra)
    return item


def manifest(**files):
    return {"files": {path: {"sha256": sha, "size": 1} for path, sha in files.items()}}


class CheckUpdateTest(unittest.TestCase):
    def check(self, releases, manifests=None, synced="v2.0.9"):
        from src import coco_version

        def fetch(path, max_bytes, ref=coco_version.INDEX_BRANCH):
            if path == "releases.json":
                return {"format": 1, "releases": releases}
            self.assertEqual(ref, SHA)
            try:
                return (manifests or {})[path]
            except KeyError:
                raise ValueError("没有清单")

        with mock.patch.object(coco_version, "SYNCED_VERSION", synced), \
             mock.patch.object(coco_version, "_fetch_json", side_effect=fetch):
            return coco_version.check_update()

    def test_counts_versions_numerically_newest_first(self):
        update = self.check([release("v2.0.9"), release("v2.0.10"), release("v2.1.0"), release("v2.0.8")])
        self.assertEqual([item.version for item in update.behind], ["v2.1.0", "v2.0.10"])
        self.assertEqual(update.latest, "v2.1.0")

    def test_up_to_date(self):
        update = self.check([release("v2.0.9"), release("v2.0.8")])
        self.assertEqual(update.behind, [])
        self.assertIn("已是最新", update.text())

    def test_prerelease_and_bad_versions_ignored(self):
        update = self.check([release("v2.0.11", prerelease=True), release("../x"), "junk", release("v2.0.9")])
        self.assertEqual(update.behind, [])

    def test_notes_only_keep_change_section(self):
        update = self.check([release("v2.0.10", "* 甲\n* 乙")])
        self.assertEqual(update.behind[0].notes, "* 甲\n* 乙")

    def test_only_merged_files_count_as_relevant(self):
        old = manifest(**{"src/char/Suisui.py": "1", "src/combat/MacroKit.py": "1", "configs/custom_teams/A/a.py": "1"})
        new = manifest(**{"src/char/Suisui.py": "2", "src/combat/MacroKit.py": "2", "configs/custom_teams/B/b.py": "1"})
        update = self.check([release("v2.0.10"), release("v2.0.9")],
                            {"manifests/v2.0.9.json": old, "manifests/v2.0.10.json": new})
        self.assertEqual(update.changed_files, [
            "configs/custom_teams/A/a.py", "configs/custom_teams/B/b.py", "src/combat/MacroKit.py"])
        self.assertIn("落后 1 个版本", update.text())
        self.assertIn("3 个", update.text())

    def test_unrelated_changes_say_no_need_to_sync(self):
        old = manifest(**{"src/char/Suisui.py": "1"})
        new = manifest(**{"src/char/Suisui.py": "2"})
        update = self.check([release("v2.0.10"), release("v2.0.9")],
                            {"manifests/v2.0.9.json": old, "manifests/v2.0.10.json": new})
        self.assertEqual(update.changed_files, [])
        self.assertIn("没有改动", update.text())

    def test_missing_manifest_is_unknown_not_zero(self):
        update = self.check([release("v2.0.10"), release("v2.0.9")])
        self.assertIsNone(update.changed_files)
        self.assertIn("落后 1 个版本", update.text())
        self.assertNotIn("没有改动", update.text())

    def test_invalid_index_raises(self):
        from src import coco_version

        for payload in ([], {}, {"releases": []}, {"releases": [release("bad")]}):
            with mock.patch.object(coco_version, "_fetch_json", return_value=payload):
                with self.assertRaises(ValueError):
                    coco_version.check_update()


class FetchTest(unittest.TestCase):
    def test_falls_back_to_mirror(self):
        from src import coco_version

        good = mock.MagicMock()
        good.__enter__.return_value.read.return_value = json.dumps({"ok": 1}).encode()
        with mock.patch.object(coco_version, "open_url", side_effect=[URLError("x"), good]) as opened:
            self.assertEqual(coco_version._fetch_json("releases.json", 1000), {"ok": 1})
        self.assertIn("raw.githubusercontent.com", opened.call_args_list[0].args[0].full_url)
        self.assertIn("jsdelivr.net", opened.call_args_list[1].args[0].full_url)

    def test_all_mirrors_down(self):
        from src import coco_version

        with mock.patch.object(coco_version, "open_url", side_effect=URLError("x")):
            with self.assertRaises(ValueError):
                coco_version._fetch_json("releases.json", 1000)


class VersionRowTest(unittest.TestCase):
    def setUp(self):
        app()
        import src.gui.CharacterCodeTab as tab_mod
        from src import coco_version

        self.mod = tab_mod
        self.tab = tab_mod.CharacterCodeTab()
        # 后台线程换成当场执行
        self.tab._run_in_background = self.run_now
        self.update = coco_version.CocoUpdate("v2.0.9", "v2.0.10", [
            coco_version.CocoRelease("v2.0.10", "2026-12-23", "* 悬浮按键框")], ["src/combat/MacroKit.py"])

    def tearDown(self):
        self.tab.deleteLater()

    @staticmethod
    def run_now(work, done):
        try:
            result, error = work(), None
        except Exception as e:
            result, error = None, e
        done(result, error)

    def check(self, **patch):
        with mock.patch.object(self.mod.coco_version, "check_update", **patch) as called:
            self.tab.coco_check_button.click()
        return called

    def test_shows_synced_version_before_checking(self):
        self.assertIn(self.mod.coco_version.SYNCED_VERSION, self.tab.coco_version_label.text())
        self.assertFalse(self.tab.coco_notes_button.isVisibleTo(self.tab))

    def test_behind_shows_count_and_notes_button(self):
        self.check(return_value=self.update)
        self.assertIn("落后 1 个版本", self.tab.coco_version_label.text())
        self.assertTrue(self.tab.coco_notes_button.isVisibleTo(self.tab))
        self.assertTrue(self.tab.coco_check_button.isEnabled())

    def test_failure_is_shown_as_plain_text_and_can_retry(self):
        from PySide6.QtCore import Qt

        self.check(side_effect=ValueError("<urlopen error timed out>"))
        self.assertIn("<urlopen error timed out>", self.tab.coco_version_label.text())
        self.assertEqual(self.tab.coco_version_label.textFormat(), Qt.PlainText)
        self.assertTrue(self.tab.coco_check_button.isEnabled())

    def test_auto_check_runs_once_until_stale(self):
        with mock.patch.object(self.mod.coco_version, "check_update", return_value=self.update) as called:
            self.tab._auto_check_coco_version()
            self.tab._auto_check_coco_version()
            self.assertEqual(called.call_count, 1)
            self.tab.coco_checked_at -= self.mod.COCO_CHECK_INTERVAL + 1
            self.tab._auto_check_coco_version()
            self.assertEqual(called.call_count, 2)

    def test_notes_dialog_lists_versions_and_files(self):
        from PySide6.QtWidgets import QWidget

        window = QWidget()
        window.resize(1400, 900)
        dialog = self.mod.CocoUpdateDialog(self.update, window)
        try:
            text = dialog.notes_text.toPlainText()
            for expected in ("v2.0.10", "2026-12-23", "悬浮按键框", "src/combat/MacroKit.py"):
                self.assertIn(expected, text)
        finally:
            dialog.deleteLater()
            window.deleteLater()
