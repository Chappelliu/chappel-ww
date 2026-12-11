"""Task 6：队伍代码加载（merged CharFactory / BaseCombatTask.load_chars）。

队伍根目录由 CustomCharLoader 的 `Config.config_folder` 决定，测试把它指到
临时目录，不读写 working/configs。
"""

import inspect
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ok.util.config import Config

from src.char import CharFactory
from src.char.Chisa import Chisa
from src.char.Denia import Denia
from src.char.Aemeath import Aemeath
from src.Labels import Labels
from src.task import BaseCombatTask

REPO = Path(__file__).resolve().parents[2]
DATA_TEAMS = REPO / "data" / "custom_teams"
TEAM_DIR = "Aemeath__Chisa__Denia"


class TeamLoadingCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.saved_config_folder = Config.config_folder
        Config.config_folder = str(self.tmp)
        self.addCleanup(self._restore_config_folder)

    def _restore_config_folder(self):
        Config.config_folder = self.saved_config_folder

    def install_team(self):
        src = DATA_TEAMS / TEAM_DIR
        dst = self.tmp / "custom_teams" / TEAM_DIR
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst)

    def make_chars(self):
        task = SimpleNamespace(char_config={})
        return [
            Aemeath(task, 0, char_name=Labels.char_aemeath),
            Chisa(task, 1, char_name=Labels.char_chisa),
            Denia(task, 2, char_name=Labels.char_denia),
        ]


class ApplyTeamCharClassesTest(TeamLoadingCase):
    def test_apply_swaps_to_team_classes(self):
        self.install_team()
        task = SimpleNamespace(char_config={})
        chars = self.make_chars()
        result = CharFactory.apply_team_char_classes(task, chars)
        self.assertEqual(len(result), 3)
        for index, char in enumerate(result):
            with self.subTest(index=index):
                self.assertTrue(
                    type(char).__module__.startswith("coco_ww_team_"),
                    f"{type(char).__module__} 不是队伍代码模块",
                )
                self.assertEqual(char.index, index)
        self.assertEqual(result[0].char_name, Labels.char_aemeath)
        self.assertEqual(result[1].char_name, Labels.char_chisa)
        self.assertEqual(result[2].char_name, Labels.char_denia)

    def test_apply_same_team_keeps_state(self):
        self.install_team()
        task = SimpleNamespace(char_config={})
        chars = self.make_chars()
        chars = CharFactory.apply_team_char_classes(task, chars)
        chars[0].foo = 1
        again = CharFactory.apply_team_char_classes(task, chars)
        self.assertIs(again[0], chars[0])
        self.assertEqual(again[0].foo, 1)

    def test_apply_no_team_code_is_noop(self):
        # 不建队伍目录
        task = SimpleNamespace(char_config={})
        chars = self.make_chars()
        result = CharFactory.apply_team_char_classes(task, chars)
        self.assertIs(result, chars)
        for before, after in zip(chars, result):
            self.assertIs(before, after)

    def test_apply_incomplete_team_noop(self):
        self.install_team()
        task = SimpleNamespace(char_config={})
        chars = [self.make_chars()[0], None, self.make_chars()[2]]
        result = CharFactory.apply_team_char_classes(task, chars)
        self.assertIs(result, chars)
        self.assertIs(result[0], chars[0])
        self.assertIsNone(result[1])
        self.assertIs(result[2], chars[2])


class LoadCharsTest(TeamLoadingCase):
    def make_stub_task(self, calls):
        class DummyChar:
            def __init__(self, index):
                self.index = index
                self.is_current_char = False

            def reset_state(self):
                calls.append(("reset", self.index))

        class Stub:
            def __init__(self):
                self.chars = [None, None, None]
                self.support_chain_without_intro = 0
                self.combat_start = 0
                self.debug = False

            def load_hotkey(self):
                calls.append(("load_hotkey",))

            def in_team(self):
                return True, 0, 3

            def get_box_by_name(self, name):
                return None

            def _char_identity(self, chars):
                # 返回常量，跳过后面的名字翻译分支（那里需要真实 ok 的 _app）
                return None

            def log_info(self, *args, **kwargs):
                pass

            def tr(self, text):
                return text

        return Stub(), DummyChar

    def test_load_chars_calls_apply(self):
        calls = []
        task, DummyChar = self.make_stub_task(calls)
        spares = [DummyChar(0), DummyChar(1), DummyChar(2)]

        def fake_get_char_by_pos(_task, _box, index, old):
            return spares[index]

        def fake_apply(apply_task, chars):
            calls.append(("apply", apply_task, chars))
            return chars

        with mock.patch.object(BaseCombatTask, "get_char_by_pos", fake_get_char_by_pos):
            with mock.patch.object(BaseCombatTask, "apply_team_char_classes", fake_apply):
                BaseCombatTask.BaseCombatTask.load_chars(task)

        applies = [c for c in calls if c[0] == "apply"]
        self.assertEqual(len(applies), 1)
        _, apply_task, apply_chars = applies[0]
        self.assertIs(apply_task, task)
        self.assertIs(apply_chars, task.chars)

        apply_pos = calls.index(applies[0])
        reset_positions = [i for i, c in enumerate(calls) if c[0] == "reset"]
        self.assertTrue(reset_positions)
        self.assertLess(apply_pos, min(reset_positions), "apply 必须在 reset_state 循环之前")


class FindRegisteredCharTest(unittest.TestCase):
    def test_find_registered_char_default_threshold(self):
        default = inspect.signature(CharFactory._find_registered_char).parameters["threshold"].default
        self.assertEqual(default, 0.6)

    def test_find_registered_char_uses_threshold(self):
        task = mock.Mock()
        task.find_one.return_value = "found"
        info = {"template_names": ("one",)}
        self.assertEqual(CharFactory._find_registered_char(task, "box", info, threshold=0.85), "found")
        task.find_one.assert_called_once_with("one", box="box", threshold=0.85)


if __name__ == "__main__":
    unittest.main()