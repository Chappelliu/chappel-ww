"""真实 ok.device.capture_methods.update + 假 WGC 类：静止画面下旧会话不送帧时，
未打补丁第二次落到 WGC_HDR，打补丁后第二次仍得到新鲜的 WGC 实例。
"""

import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
RUNTIME = REPO / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

import ok.device.capture_methods.update as update_module  # noqa: E402

from coco_merge import capture_fix  # noqa: E402


class FakeHwndWindow:
    def __init__(self):
        self.hwnd = 918273
        self.exists = True


def make_fake_classes():
    class FakeWGC:
        _created = []

        def __init__(self, hwnd_window):
            self.hwnd_window = hwnd_window
            self.exit_event = None
            self.probe_calls = 0
            self.closed = False
            FakeWGC._created.append(self)

        def start_or_stop(self):
            return True

        def get_frame_for_probe(self, timeout):
            # 新会话的第一帧立刻到；之后画面静止，再也等不到新帧。
            self.probe_calls += 1
            return object() if self.probe_calls == 1 else None

        def get_name(self):
            return type(self).__name__

        def get_capture_hwnd(self):
            return getattr(self.hwnd_window, "hwnd", 0) or 0

        def close(self):
            self.closed = True

    class FakeHDR(FakeWGC):
        pass

    return FakeWGC, FakeHDR


class CaptureFixFeatureTest(unittest.TestCase):
    def setUp(self):
        self._orig_update = getattr(
            update_module.update_capture_method,
            "_coco_capture_fix_orig",
            update_module.update_capture_method,
        )
        self._orig_get = getattr(
            update_module.get_win_graphics_capture,
            "_coco_capture_fix_orig",
            update_module.get_win_graphics_capture,
        )
        self._orig_wgc = update_module.WindowsGraphicsCaptureMethod
        self._orig_hdr = update_module.WindowsGraphicsCaptureHDRMethod
        self._orig_timeout = update_module.WGC_FIRST_FRAME_TIMEOUT
        self._orig_available = update_module.windows_graphics_available

        # 从未打补丁的函数出发，类换成假的，等待缩短。
        update_module.update_capture_method = self._orig_update
        update_module.get_win_graphics_capture = self._orig_get
        self.FakeWGC, self.FakeHDR = make_fake_classes()
        update_module.WindowsGraphicsCaptureMethod = self.FakeWGC
        update_module.WindowsGraphicsCaptureHDRMethod = self.FakeHDR
        update_module.windows_graphics_available = lambda: True
        update_module.WGC_FIRST_FRAME_TIMEOUT = 0.05
        self.addCleanup(self._restore)

    def _restore(self):
        update_module.WindowsGraphicsCaptureMethod = self._orig_wgc
        update_module.WindowsGraphicsCaptureHDRMethod = self._orig_hdr
        update_module.WGC_FIRST_FRAME_TIMEOUT = self._orig_timeout
        update_module.windows_graphics_available = self._orig_available
        update_module.update_capture_method = self._orig_update
        update_module.get_win_graphics_capture = self._orig_get
        capture_fix.apply(update_module)

    def _run_two_calls(self):
        config = {"capture_method": ["WGC", "WGC_HDR", "BitBlt_RenderFull"]}
        hwnd = FakeHwndWindow()
        exit_event = threading.Event()
        first = update_module.update_capture_method(
            config, None, hwnd, exit_event, selected_method="WGC"
        )
        second = update_module.update_capture_method(
            config, first, hwnd, exit_event, selected_method="WGC"
        )
        return first, second, config

    def test_unpatched_second_call_falls_back_to_hdr(self):
        first, second, _config = self._run_two_calls()
        self.assertIs(type(first), self.FakeWGC)
        self.assertIs(
            type(second),
            self.FakeHDR,
            f"未打补丁应复现落到 WGC_HDR，实际 first={first!r} second={second!r}",
        )

    def test_patched_second_call_stays_on_wgc(self):
        with mock.patch.object(capture_fix, "hdr_state", return_value=False):
            self.assertTrue(capture_fix.apply(update_module))
            first, second, config = self._run_two_calls()
        self.assertIs(type(first), self.FakeWGC)
        self.assertIs(type(second), self.FakeWGC)
        self.assertIsNot(type(second), self.FakeHDR)
        self.assertIsNot(second, first)
        self.assertEqual(config["capture_method"], ["WGC", "WGC_HDR", "BitBlt_RenderFull"])


if __name__ == "__main__":
    unittest.main()
