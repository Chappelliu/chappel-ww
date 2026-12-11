"""按 F 开战的保护期（f_grace_hold）与 3.8.26 行为兼容性测试。"""

import importlib.util
import time
import unittest
from unittest import mock

from src.combat import FKeyStart
from src.combat.CombatCheck import CombatCheck
from src.combat.FKeyStart import FKeyWatcher
from src.task import BaseCombatTask
from src.task.AutoCombatTask import AutoCombatTask


class FakeScene:
    def __init__(self):
        self.combat = None

    def in_combat(self):
        return None

    def set_in_combat(self):
        self.combat = True
        return True

    def reset_abyss_start(self):
        pass


def load_base_combat_check():
    """3.8.26 上游原版 CombatCheck（未合并），用来做行为对比。"""
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "versions" / "v3.8.26" / "base" / "src" / "combat" / "CombatCheck.py"
    spec = importlib.util.spec_from_file_location("coco_merge_test_base_combat_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CombatCheck


class GraceHoldTest(unittest.TestCase):
    def bare(self):
        task = object.__new__(CombatCheck)
        task._in_combat = True
        task._f_grace_since = time.time()
        task._f_grace_log = 0.0
        task.clicks = []
        task.logs = []
        task.middle_click = lambda *a, **k: task.clicks.append(k)
        task.log_info = lambda message, *a, **k: task.logs.append(message)
        return task

    def test_defaults(self):
        with mock.patch.object(BaseCombatTask.BaseCombatTask, "__init__", lambda self, *a, **k: None):
            task = AutoCombatTask()
        self.assertIs(task.default_config[AutoCombatTask.F_START_KEY], True)
        self.assertEqual(task.default_config[AutoCombatTask.F_DELAY_KEY], 0.0)
        self.assertEqual(task.default_config[AutoCombatTask.F_GRACE_KEY], 10.0)

    def test_f_start_delay_and_grace_limits(self):
        with mock.patch.object(BaseCombatTask.BaseCombatTask, "__init__", lambda self, *a, **k: None):
            task = AutoCombatTask()
        task.config = {AutoCombatTask.F_DELAY_KEY: 99, AutoCombatTask.F_GRACE_KEY: 99999}
        self.assertEqual(task.f_start_delay, 10.0)
        self.assertEqual(task.f_grace_limit, 600.0)

    def test_target_enemy_holds_during_grace(self):
        task = self.bare()
        task.target_visible = lambda: False
        task.target_enemy_time_out = 3
        self.assertTrue(CombatCheck.target_enemy(task, wait=True))
        self.assertEqual(len(task.clicks), 1, '保护期内只补点一次中键, 不进入重锁循环')

    def test_grace_ends_when_target_visible(self):
        task = self.bare()
        task.is_browser = lambda: False
        task.has_target = lambda double_check=False: True
        self.assertTrue(CombatCheck.target_visible(task))
        self.assertEqual(task._f_grace_since, -1.0)

    def test_grace_ends_when_cloud_health_bar_visible(self):
        task = self.bare()
        task.is_browser = lambda: True
        task.has_target = lambda double_check=False: False
        task.check_health_bar = lambda: True
        self.assertTrue(CombatCheck.target_visible(task))
        self.assertEqual(task._f_grace_since, -1.0)

    def test_grace_expires_after_limit(self):
        task = self.bare()
        task._f_grace_since = time.time() - 11
        task.f_grace_limit_seconds = lambda: 10
        self.assertFalse(CombatCheck.f_grace_hold(task))
        self.assertEqual(task._f_grace_since, -1.0)

    def test_do_check_in_combat_starts_by_key(self):
        task = object.__new__(CombatCheck)
        task._in_combat = False
        task.should_start_combat_by_key = lambda: True
        task.start_combat_by_key = lambda: True
        task.check_health_bar = mock.Mock(return_value=True)
        self.assertTrue(CombatCheck.do_check_in_combat(task, None))
        task.check_health_bar.assert_not_called()

    def test_base_combat_check_never_starts_by_key(self):
        task = object.__new__(CombatCheck)
        self.assertFalse(CombatCheck.should_start_combat_by_key(task))
        self.assertFalse(CombatCheck.start_combat_by_key(task))
        self.assertEqual(CombatCheck.f_grace_limit_seconds(task), 0.0)

    def test_watcher_start_is_idempotent(self):
        created = []

        class FakeThread:
            def __init__(self, target=None, name=None, daemon=None):
                self.target = target
                self.name = name
                self.daemon = daemon
                self.started = 0
                created.append(self)

            def start(self):
                self.started += 1

            def is_alive(self):
                return self.started > 0

        with mock.patch.object(FKeyStart.threading, "Thread", FakeThread):
            watcher = FKeyWatcher()
            watcher.start(lambda: True)
            watcher.start(lambda: True)
        self.assertEqual(len(created), 1, '重复 start 只会有一个线程')


class DisabledParityTest(unittest.TestCase):
    """f_start_enabled=False 时，do_check_in_combat / target_enemy 和 3.8.26 一致。"""

    @classmethod
    def setUpClass(cls):
        cls.BaseCombatCheck = load_base_combat_check()

    def make_stub(self, cls, calls, in_combat, disabled_auto=False):
        task = object.__new__(cls)
        task._in_combat = in_combat
        task._in_liberation = False
        task._f_grace_since = -1.0
        task._f_grace_log = 0.0
        task.scene = FakeScene()
        task.target_enemy_time_out = 0
        task.last_in_realm_not_combat = 0
        task.config = {'Auto Target': True}
        task.has_lavitator = False
        task.target_enemy_error_notified = False
        task.combat_end_condition = None
        task.check_f_break = lambda: calls.append('check_f_break')
        task.get_current_char = lambda raise_exception=False: None
        task.on_combat_check = lambda: True
        task.has_target = lambda double_check=False: (calls.append('has_target'), False)[1]
        task.check_health_bar = lambda: (calls.append('check_health_bar'), False)[1]
        task.is_browser = lambda: False
        task.target_visible = lambda: (calls.append('target_visible'), False)[1]
        task.middle_click = lambda *a, **k: calls.append('middle_click')
        task.next_frame = lambda: calls.append('next_frame')
        task.load_chars = lambda: (calls.append('load_chars'), True)[1]
        task.should_check_monthly_card = lambda: False
        task.reset_to_false = lambda reason='': (calls.append('reset_to_false'), False)[1]
        task.log_debug = lambda *a, **k: None
        task.log_info = lambda *a, **k: None
        task.log_error = lambda *a, **k: None
        task.tr = lambda text: text
        task.find_one = lambda *a, **k: None
        if disabled_auto:
            def should_start():
                calls.append('should_start_combat_by_key')
                return False

            task.should_start_combat_by_key = should_start
            task.start_combat_by_key = lambda: calls.append('start_combat_by_key') or True
        return task

    def test_do_check_in_combat_matches_upstream_when_not_starting(self):
        for in_combat in (True, False):
            with self.subTest(in_combat=in_combat):
                merged_calls, base_calls = [], []
                merged = self.make_stub(CombatCheck, merged_calls, in_combat, disabled_auto=True)
                base = self.make_stub(self.BaseCombatCheck, base_calls, in_combat)
                merged_result = CombatCheck.do_check_in_combat(merged, None)
                base_result = self.BaseCombatCheck.do_check_in_combat(base, None)
                self.assertEqual(merged_result, base_result)
                self.assertEqual(
                    [c for c in merged_calls if c != 'should_start_combat_by_key'],
                    base_calls,
                    '除了 F 开战的探测本身, 调用路径必须和 3.8.26 一样',
                )
                self.assertNotIn('start_combat_by_key', merged_calls)
                self.assertNotIn('middle_click', merged_calls)

    def test_target_enemy_matches_upstream_when_grace_inactive(self):
        for in_combat in (True, False):
            with self.subTest(in_combat=in_combat):
                merged_calls, base_calls = [], []
                merged = self.make_stub(CombatCheck, merged_calls, in_combat, disabled_auto=True)
                base = self.make_stub(self.BaseCombatCheck, base_calls, in_combat)
                merged._f_grace_since = -1.0
                merged_result = CombatCheck.target_enemy(merged, wait=True, time_out=0)
                base_result = self.BaseCombatCheck.target_enemy(base, wait=True, time_out=0)
                self.assertEqual(merged_result, base_result)
                self.assertEqual(
                    [c for c in merged_calls if c not in ('should_start_combat_by_key',)],
                    base_calls,
                )


if __name__ == "__main__":
    unittest.main()