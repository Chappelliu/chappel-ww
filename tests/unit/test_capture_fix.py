"""capture_fix 单元测试：WGC 新会话重试、HDR 关时跳过 WGC_HDR、hdr_state、幂等与签名核对。"""

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
RUNTIME = REPO / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from coco_merge import capture_fix  # noqa: E402
from coco_merge import hook  # noqa: E402


class FakeHwnd:
    def __init__(self, exists=True, hwnd=4242):
        self.exists = exists
        self.hwnd = hwnd


class ExplodingExistsHwnd:
    hwnd = 777

    @property
    def exists(self):
        raise RuntimeError("exists boom")


def make_fake_module(get_results=(), update_return="orig-result"):
    mod = types.SimpleNamespace()
    get_calls = []
    update_calls = []
    results = list(get_results)

    def get_win_graphics_capture(capture_method, hwnd, exit_event, hdr=False):
        get_calls.append(
            {
                "capture_method": capture_method,
                "hwnd": hwnd,
                "exit_event": exit_event,
                "hdr": hdr,
            }
        )
        if results:
            item = results.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item
        return None

    def update_capture_method(config, capture_method, hwnd, exit_event=None, selected_method=None):
        update_calls.append(
            {
                "config": config,
                "capture_method": capture_method,
                "hwnd": hwnd,
                "exit_event": exit_event,
                "selected_method": selected_method,
            }
        )
        return update_return

    mod.get_win_graphics_capture = get_win_graphics_capture
    mod.update_capture_method = update_capture_method
    return mod, get_calls, update_calls


class CaptureFixCase(unittest.TestCase):
    def setUp(self):
        self.log_patch = mock.patch.object(hook, "log")
        self.mock_log = self.log_patch.start()
        self.addCleanup(self.log_patch.stop)
        reset = getattr(capture_fix, "_reset_skip_log_state", None)
        if reset is not None:
            reset()

    def log_texts(self):
        return [str(c.args[0]) if c.args else "" for c in self.mock_log.call_args_list]


class GetWrapperRetryTest(CaptureFixCase):
    def test_retry_with_fresh_session_returns_second_instance(self):
        sentinel = object()
        existing = object()
        hwnd = FakeHwnd()
        mod, calls, _ = make_fake_module(get_results=[None, sentinel])
        self.assertTrue(capture_fix.apply(mod))

        result = mod.get_win_graphics_capture(existing, hwnd, None, hdr=False)

        self.assertIs(result, sentinel)
        self.assertEqual(len(calls), 2)
        self.assertIs(calls[0]["capture_method"], existing)
        self.assertIsNone(calls[1]["capture_method"])
        self.assertIs(calls[1]["hwnd"], hwnd)
        self.assertFalse(calls[1]["hdr"])
        self.assertTrue(any("重试" in t and "成功" in t for t in self.log_texts()))

    def test_both_fail_only_two_calls_returns_none(self):
        mod, calls, _ = make_fake_module(get_results=[None, None])
        self.assertTrue(capture_fix.apply(mod))
        result = mod.get_win_graphics_capture(object(), FakeHwnd(), None, hdr=False)
        self.assertIsNone(result)
        self.assertEqual(len(calls), 2)
        self.assertIsNone(calls[1]["capture_method"])
        self.assertTrue(any("重试" in t and "失败" in t for t in self.log_texts()))

    def test_no_retry_when_window_not_exists(self):
        sentinel = object()
        mod, calls, _ = make_fake_module(get_results=[None, sentinel])
        self.assertTrue(capture_fix.apply(mod))
        result = mod.get_win_graphics_capture(object(), FakeHwnd(exists=False), None, hdr=False)
        self.assertIsNone(result)
        self.assertEqual(len(calls), 1)

    def test_no_retry_when_hwnd_is_none(self):
        sentinel = object()
        mod, calls, _ = make_fake_module(get_results=[None, sentinel])
        self.assertTrue(capture_fix.apply(mod))
        result = mod.get_win_graphics_capture(object(), None, None, hdr=False)
        self.assertIsNone(result)
        self.assertEqual(len(calls), 1)

    def test_no_retry_when_hdr_true(self):
        sentinel = object()
        mod, calls, _ = make_fake_module(get_results=[None, sentinel])
        self.assertTrue(capture_fix.apply(mod))
        result = mod.get_win_graphics_capture(object(), FakeHwnd(), None, hdr=True)
        self.assertIsNone(result)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0]["hdr"])

    def test_no_retry_when_first_succeeds(self):
        sentinel = object()
        mod, calls, _ = make_fake_module(get_results=[sentinel])
        self.assertTrue(capture_fix.apply(mod))
        result = mod.get_win_graphics_capture(object(), FakeHwnd(), None)
        self.assertIs(result, sentinel)
        self.assertEqual(len(calls), 1)

    def test_original_exception_propagates(self):
        mod, calls, _ = make_fake_module(get_results=[RuntimeError("boom")])
        self.assertTrue(capture_fix.apply(mod))
        with self.assertRaises(RuntimeError):
            mod.get_win_graphics_capture(object(), FakeHwnd(), None, hdr=False)
        self.assertEqual(len(calls), 1)

    def test_retry_exception_propagates(self):
        mod, calls, _ = make_fake_module(get_results=[None, RuntimeError("retry boom")])
        self.assertTrue(capture_fix.apply(mod))
        with self.assertRaises(RuntimeError):
            mod.get_win_graphics_capture(object(), FakeHwnd(), None, hdr=False)
        self.assertEqual(len(calls), 2)

    def test_fallback_when_exists_check_raises(self):
        sentinel = object()
        mod, calls, _ = make_fake_module(get_results=[None, sentinel])
        self.assertTrue(capture_fix.apply(mod))
        result = mod.get_win_graphics_capture(object(), ExplodingExistsHwnd(), None, hdr=False)
        self.assertIsNone(result)
        self.assertEqual(len(calls), 1)


class UpdateWrapperHdrStripTest(CaptureFixCase):
    def make_config(self):
        methods = ["WGC", "WGC_HDR", "BitBlt_RenderFull"]
        config = {"capture_method": methods, "other": 1}
        return config, methods

    def test_strips_wgc_hdr_when_hdr_off_without_mutating(self):
        sentinel = object()
        mod, _, update_calls = make_fake_module(update_return=sentinel)
        self.assertTrue(capture_fix.apply(mod))
        config, methods = self.make_config()
        hwnd = FakeHwnd()

        with mock.patch.object(capture_fix, "hdr_state", return_value=False) as hdr_mock:
            result = mod.update_capture_method(config, "cap", hwnd, "exit", selected_method="WGC")

        self.assertIs(result, sentinel)
        hdr_mock.assert_called_once_with(hwnd.hwnd)
        received = update_calls[0]["config"]
        self.assertIsNot(received, config)
        self.assertEqual(received["capture_method"], ["WGC", "BitBlt_RenderFull"])
        self.assertIsNot(received["capture_method"], methods)
        self.assertEqual(received["other"], 1)
        self.assertIs(config["capture_method"], methods)
        self.assertEqual(methods, ["WGC", "WGC_HDR", "BitBlt_RenderFull"])
        self.assertIs(update_calls[0]["capture_method"], "cap")
        self.assertIs(update_calls[0]["hwnd"], hwnd)

    def test_keeps_list_when_hdr_on(self):
        sentinel = object()
        mod, _, update_calls = make_fake_module(update_return=sentinel)
        self.assertTrue(capture_fix.apply(mod))
        config, methods = self.make_config()
        with mock.patch.object(capture_fix, "hdr_state", return_value=True):
            result = mod.update_capture_method(config, None, FakeHwnd(), None, selected_method=None)
        self.assertIs(result, sentinel)
        self.assertEqual(update_calls[0]["config"]["capture_method"], methods)
        self.assertIs(update_calls[0]["config"]["capture_method"], methods)

    def test_keeps_list_when_hdr_unknown(self):
        sentinel = object()
        mod, _, update_calls = make_fake_module(update_return=sentinel)
        self.assertTrue(capture_fix.apply(mod))
        config, methods = self.make_config()
        with mock.patch.object(capture_fix, "hdr_state", return_value=None):
            result = mod.update_capture_method(config, None, FakeHwnd(), None, selected_method=None)
        self.assertIs(result, sentinel)
        self.assertIs(update_calls[0]["config"]["capture_method"], methods)

    def test_keeps_list_when_user_selected_wgc_hdr(self):
        sentinel = object()
        mod, _, update_calls = make_fake_module(update_return=sentinel)
        self.assertTrue(capture_fix.apply(mod))
        config, methods = self.make_config()
        with mock.patch.object(capture_fix, "hdr_state", return_value=False) as hdr_mock:
            result = mod.update_capture_method(
                config, None, FakeHwnd(), None, selected_method="WGC_HDR"
            )
        self.assertIs(result, sentinel)
        hdr_mock.assert_not_called()
        self.assertIs(update_calls[0]["config"]["capture_method"], methods)
        self.assertEqual(update_calls[0]["selected_method"], "WGC_HDR")

    def test_no_strip_when_no_wgc_hdr_in_list(self):
        sentinel = object()
        mod, _, update_calls = make_fake_module(update_return=sentinel)
        self.assertTrue(capture_fix.apply(mod))
        methods = ["WGC", "BitBlt_RenderFull"]
        config = {"capture_method": methods}
        with mock.patch.object(capture_fix, "hdr_state", return_value=False) as hdr_mock:
            result = mod.update_capture_method(config, None, FakeHwnd(), None, selected_method=None)
        self.assertIs(result, sentinel)
        hdr_mock.assert_not_called()
        self.assertIs(update_calls[0]["config"]["capture_method"], methods)

    def test_fallback_when_hdr_state_raises(self):
        sentinel = object()
        mod, _, update_calls = make_fake_module(update_return=sentinel)
        self.assertTrue(capture_fix.apply(mod))
        config, methods = self.make_config()
        with mock.patch.object(
            capture_fix, "hdr_state", side_effect=RuntimeError("hdr boom")
        ):
            result = mod.update_capture_method(config, None, FakeHwnd(), None, selected_method=None)
        self.assertIs(result, sentinel)
        self.assertIs(update_calls[0]["config"], config)
        self.assertIs(update_calls[0]["config"]["capture_method"], methods)

    def test_skip_log_only_first_and_on_state_change(self):
        mod, _, _ = make_fake_module()
        self.assertTrue(capture_fix.apply(mod))
        config, _methods = self.make_config()
        states = [False, False, True, False]
        with mock.patch.object(capture_fix, "hdr_state", side_effect=states):
            for _ in states:
                mod.update_capture_method(config, None, FakeHwnd(), None, selected_method=None)
        skip_logs = [t for t in self.log_texts() if "跳过 WGC_HDR" in t]
        self.assertEqual(len(skip_logs), 2)


class HdrStateTest(CaptureFixCase):
    def _fake_modules(self, state_fn):
        gpu = types.ModuleType("ok.util.gpu_driver_settings")
        gpu._windows_hdr_enabled_state = state_fn
        ok_pkg = types.ModuleType("ok")
        ok_pkg.__path__ = []
        util_pkg = types.ModuleType("ok.util")
        util_pkg.__path__ = []
        return {
            "ok": ok_pkg,
            "ok.util": util_pkg,
            "ok.util.gpu_driver_settings": gpu,
        }

    def test_true_false_none_details(self):
        cases = [
            ((True, "x: enabled=True, supported=True"), True),
            ((False, r"\DISPLAY1: enabled=False, supported=True, bits=10"), False),
            ((False, "check failed: boom"), None),
            ((False, "no active HDR display info"), None),
            ((False, r"no active HDR display info for \DISPLAY1"), None),
            ((False, "not Windows"), None),
        ]
        for state, expected in cases:
            with self.subTest(state=state):
                seen = []

                def state_fn(hwnd, _state=state):
                    seen.append(hwnd)
                    return _state

                with mock.patch.dict(sys.modules, self._fake_modules(state_fn)):
                    self.assertIs(capture_fix.hdr_state(123), expected)
                self.assertEqual(seen, [123])

    def test_zero_and_none_hwnd_pass_none(self):
        seen = []

        def state_fn(hwnd):
            seen.append(hwnd)
            return (False, "enabled=False")

        with mock.patch.dict(sys.modules, self._fake_modules(state_fn)):
            self.assertIs(capture_fix.hdr_state(0), False)
            self.assertIs(capture_fix.hdr_state(None), False)
        self.assertEqual(seen, [None, None])

    def test_exception_returns_none(self):
        def state_fn(hwnd):
            raise RuntimeError("boom")

        with mock.patch.dict(sys.modules, self._fake_modules(state_fn)):
            self.assertIsNone(capture_fix.hdr_state(123))

    def test_import_failure_returns_none(self):
        modules = self._fake_modules(lambda hwnd: (True, "enabled=True"))
        modules["ok.util.gpu_driver_settings"] = None
        with mock.patch.dict(sys.modules, modules):
            self.assertIsNone(capture_fix.hdr_state(123))


class ApplyTest(CaptureFixCase):
    def test_apply_replaces_functions_and_returns_true(self):
        mod, _, _ = make_fake_module()
        before_update = mod.update_capture_method
        before_get = mod.get_win_graphics_capture
        self.assertTrue(capture_fix.apply(mod))
        self.assertIsNot(mod.update_capture_method, before_update)
        self.assertIsNot(mod.get_win_graphics_capture, before_get)
        self.assertTrue(getattr(mod.update_capture_method, "_coco_capture_fix_wrapped", False))
        self.assertTrue(getattr(mod.get_win_graphics_capture, "_coco_capture_fix_wrapped", False))

    def test_apply_twice_does_not_double_wrap_get(self):
        sentinel = object()
        mod, calls, _ = make_fake_module(get_results=[None, sentinel])
        self.assertTrue(capture_fix.apply(mod))
        self.assertTrue(capture_fix.apply(mod))
        result = mod.get_win_graphics_capture(object(), FakeHwnd(), None, hdr=False)
        self.assertIs(result, sentinel)
        self.assertEqual(len(calls), 2)

    def test_apply_twice_does_not_double_wrap_update(self):
        sentinel = object()
        mod, _, update_calls = make_fake_module(update_return=sentinel)
        self.assertTrue(capture_fix.apply(mod))
        self.assertTrue(capture_fix.apply(mod))
        config = {"capture_method": ["WGC", "WGC_HDR"]}
        with mock.patch.object(capture_fix, "hdr_state", return_value=True):
            result = mod.update_capture_method(config, None, FakeHwnd(), None)
        self.assertIs(result, sentinel)
        self.assertEqual(len(update_calls), 1)

    def test_signature_mismatch_returns_false_and_keeps_functions(self):
        def bad_get(cm, hw, ee, hdr=False):  # 参数名不对
            return None

        def good_update(config, capture_method, hwnd, exit_event=None, selected_method=None):
            return None

        mod = types.SimpleNamespace(
            get_win_graphics_capture=bad_get, update_capture_method=good_update
        )
        self.assertFalse(capture_fix.apply(mod))
        self.assertIs(mod.get_win_graphics_capture, bad_get)
        self.assertIs(mod.update_capture_method, good_update)

        def good_get(capture_method, hwnd, exit_event, hdr=False):
            return None

        def bad_update(cfg, capture_method, hwnd, exit_event=None, selected_method=None):
            return None

        mod2 = types.SimpleNamespace(
            get_win_graphics_capture=good_get, update_capture_method=bad_update
        )
        self.assertFalse(capture_fix.apply(mod2))
        self.assertIs(mod2.get_win_graphics_capture, good_get)
        self.assertIs(mod2.update_capture_method, bad_update)

    def test_missing_function_returns_false_and_keeps_functions(self):
        def good_update(config, capture_method, hwnd, exit_event=None, selected_method=None):
            return None

        mod = types.SimpleNamespace(update_capture_method=good_update)
        self.assertFalse(capture_fix.apply(mod))
        self.assertIs(mod.update_capture_method, good_update)
        self.assertFalse(hasattr(mod, "get_win_graphics_capture"))


if __name__ == "__main__":
    unittest.main()
