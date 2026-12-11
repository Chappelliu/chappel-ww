"""Task 7：按键记录、松键、perform 包装的异常/暂停行为。

不依赖真实 ok-ww 实例：用 object.__new__ 构造 BaseCombatTask 的裸对象，或给
BaseChar 一个只记录调用的假 task。
"""

import inspect
import unittest
from types import SimpleNamespace
from unittest import mock

from ok.task.task import BaseTask
from src.char.BaseChar import BaseChar, PRECISE_WAIT_SLICE
from src.task import BaseCombatTask as bct_module
from src.task.BaseCombatTask import BaseCombatTask, NotInCombatException
from src.task.BaseWWTask import BaseWWTask

BaseCombatTaskClass = bct_module.BaseCombatTask


class InputInteraction:
    def __init__(self):
        self.sent = []

    def send_key_up(self, key):
        self.sent.append(("key", key))

    def mouse_up(self, key="left"):
        self.sent.append(("mouse", key))


class HeldTask:
    """给 BaseChar 用的假 task，记录按下的键并在 release 时真的松开。"""

    def __init__(self):
        self.held = set()
        self.downs = []
        self.ups = []
        self.release_waits = []
        self.executor = SimpleNamespace(pause_start=None, next_frames=0)

        def next_frame():
            self.executor.next_frames += 1

        self.executor.next_frame = next_frame

    def mouse_down(self, *args, **kwargs):
        self.downs.append((args, kwargs))
        self.held.add(("mouse", kwargs.get("key", "left")))

    def mouse_up(self, *args, **kwargs):
        self.ups.append((args, kwargs))
        self.held.discard(("mouse", kwargs.get("key", "left")))

    def send_key_down(self, key, after_sleep=0):
        self.downs.append(("key", key))
        self.held.add(("key", str(key).lower()))

    def send_key_up(self, key, after_sleep=0):
        self.ups.append(("key", key))
        self.held.discard(("key", str(key).lower()))

    def release_held_inputs(self, wait_pause=True):
        self.release_waits.append(wait_pause)
        for kind, key in list(self.held):
            if kind == "mouse":
                self.mouse_up(key=key)
            else:
                self.send_key_up(key)
        return []

    def check_combat(self):
        pass

    def sleep(self, sec):
        pass

    @property
    def paused(self):
        return False


class SignalChar(BaseChar):
    def __init__(self, task, steps=()):
        super().__init__(task, 0, char_name="signal")
        self.steps = list(steps)
        self.finished = False
        self.do_perform_calls = 0

    def do_perform(self):
        self.do_perform_calls += 1
        for step in self.steps:
            step(self)
        self.finished = True


class HeldInputTrackingTest(unittest.TestCase):
    def bare_task(self):
        task = object.__new__(BaseCombatTaskClass)
        task._held_inputs = set()
        return task

    def test_tracks_and_releases_only_own_keys(self):
        task = self.bare_task()
        with mock.patch.object(BaseTask, "send_key_down", return_value=None), \
             mock.patch.object(BaseTask, "send_key_up", return_value=None), \
             mock.patch.object(BaseTask, "mouse_down", return_value=None):
            BaseCombatTaskClass.send_key_down(task, "e")
            BaseCombatTaskClass.mouse_down(task)
            BaseCombatTaskClass.send_key_up(task, "e")
        self.assertEqual(task._held(), {("mouse", "left")})

        released = []

        def fake_mouse_up(name=None, key="left"):
            released.append(("mouse", key))
            task._held().discard(("mouse", key))

        def fake_send_key_up(key, after_sleep=0):
            released.append(("key", key))
            task._held().discard(("key", str(key).lower()))

        task.mouse_up = fake_mouse_up
        task.send_key_up = fake_send_key_up
        result = BaseCombatTaskClass.release_held_inputs(task)
        self.assertEqual(result, [("mouse", "left")])
        self.assertEqual(released, [("mouse", "left")])
        self.assertEqual(task._held(), set())

    def test_release_without_waiting_pause_uses_interaction(self):
        task = self.bare_task()
        task._held_inputs.update({("key", "w"), ("mouse", "left")})
        interaction = InputInteraction()
        task._executor = SimpleNamespace(interaction=interaction)
        task.validate_key = lambda key: key

        def fail(*args, **kwargs):
            raise AssertionError("wait_pause=False 不能走会等暂停的 task 松键函数")

        task.mouse_up = fail
        task.send_key_up = fail

        released = BaseCombatTaskClass.release_held_inputs(task, wait_pause=False)
        self.assertEqual(sorted(interaction.sent), [("key", "w"), ("mouse", "left")])
        self.assertEqual(len(released), 2)
        self.assertEqual(task._held(), set())

    def test_input_signatures_match_parent(self):
        for name in ("send_key_down", "send_key_up", "mouse_down", "mouse_up"):
            with self.subTest(method=name):
                self.assertEqual(
                    inspect.signature(getattr(BaseCombatTaskClass, name)),
                    inspect.signature(getattr(BaseWWTask, name)),
                )


class PerformWrapperTest(unittest.TestCase):
    def test_perform_releases_on_exception(self):
        task = HeldTask()

        def down_then_boom(char):
            char.task.mouse_down()
            raise NotInCombatException("boom")

        char = SignalChar(task, [down_then_boom])
        with self.assertRaises(NotInCombatException):
            char.perform()
        self.assertEqual(task.release_waits, [True])
        self.assertEqual(task.held, set(), "异常抛出后鼠标必须已经松开")
        self.assertEqual(char.do_perform_calls, 1)

    def test_heavy_attack_releases_mouse_when_sleep_raises(self):
        task = HeldTask()

        def boom(sec):
            raise RuntimeError("sleep failed")

        char = SignalChar(task)
        char.sleep = boom
        with self.assertRaises(RuntimeError):
            char.heavy_attack()
        self.assertEqual(len(task.downs), 1)
        self.assertEqual(len(task.ups), 1, "sleep 抛异常也要松开鼠标")
        self.assertEqual(task.held, set())

    def test_perform_no_pause_matches_original(self):
        # 没有异常、没有暂停：do_perform 调用次数、返回值、额外动作都和 3.8.26 一样
        task = HeldTask()
        char = SignalChar(task)

        result = char.perform()
        self.assertIsNone(result)
        self.assertEqual(char.do_perform_calls, 1)
        self.assertTrue(char.finished)
        self.assertEqual(task.release_waits, [])
        self.assertEqual(task.executor.next_frames, 0)
        self.assertEqual(task.downs, [])
        self.assertEqual(task.ups, [])
        self.assertIsNone(getattr(task, "precise_perform", None))

    def test_precise_wait_slice_value(self):
        self.assertEqual(PRECISE_WAIT_SLICE, 0.05)


if __name__ == "__main__":
    unittest.main()