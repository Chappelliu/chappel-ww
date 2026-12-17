"""Task 3：import finder、模式判定、config 追加。

全部基于 tests/unit/support.py 的沙盒，子进程探针 cwd 设为沙盒的 working，
脚本名默认 main.py（模拟 ok-ww 进程）。
"""

import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.unit import support
from tests.unit.support import make_sandbox, run_probe

REPO = Path(__file__).resolve().parents[2]
RUNTIME = REPO / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from coco_merge import paths  # noqa: E402


def import_hook():
    import coco_merge.hook as hook

    return hook


class SandboxCase(unittest.TestCase):
    conflicting = False
    eol = "\n"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.sb = make_sandbox(self.tmp, conflicting=self.conflicting, eol=self.eol)

    def probe(self, **kwargs):
        return run_probe(self.sb, **kwargs)

    def merged_dir(self):
        return self.sb.root / "versions" / self.sb.version / "merged"

    def modify_working_mark(self, rel, value):
        path = self.sb.working / rel
        text = path.read_bytes().decode("utf-8")
        path.write_bytes(text.replace('MARK = "upstream"', f'MARK = "{value}"').encode("utf-8"))


class ActiveModeTest(SandboxCase):
    def test_active_when_base_matches(self):
        out = self.probe()
        merged = self.merged_dir()
        for fullname, rel in support.TARGETS.items():
            with self.subTest(module=fullname):
                info = out["modules"][fullname]
                self.assertEqual(info["MARK"], "merged")
                self.assertEqual(Path(info["file"]).resolve(), (merged / rel).resolve())
        self.assertEqual(out["status"]["mode"], "active")

    def test_reload_keeps_merged(self):
        out = self.probe()
        self.assertEqual(out["reload_MARK"], "merged")
        self.assertTrue(
            Path(out["reload_file"]).resolve().is_relative_to(self.merged_dir().resolve())
        )


class PausedModeTest(SandboxCase):
    conflicting = True

    def test_paused_when_any_target_differs_all_or_nothing(self):
        out = self.probe()
        for fullname in support.TARGETS:
            with self.subTest(module=fullname):
                # 全部放行给上游版本：working 里就是被改过的那个 MARK
                self.assertEqual(out["modules"][fullname]["MARK"], "conflict")
        self.assertEqual(out["status"]["mode"], "paused")

    def test_config_patched_paused_tab_only(self):
        out = self.probe()
        self.assertEqual(out["config"]["custom_tabs"], [paths.TAB_ENTRY])
        self.assertEqual(out["config"]["trigger_tasks"], [])


class OverlayTest(SandboxCase):
    def test_overlay_served_in_both_modes(self):
        active = self.probe()
        self.assertEqual(active["modules"]["src.char.Extra"]["MARK"], "overlay")
        self.assertEqual(active["modules"]["src.newpkg.mod"]["MARK"], "overlay")

        paused_sb = make_sandbox(self.tmp / "paused", conflicting=True)
        paused = run_probe(paused_sb)
        self.assertEqual(paused["status"]["mode"], "paused")
        self.assertEqual(paused["modules"]["src.char.Extra"]["MARK"], "overlay")
        self.assertEqual(paused["modules"]["src.newpkg.mod"]["MARK"], "overlay")

    def test_overlay_in_existing_regular_package(self):
        out = self.probe()
        self.assertEqual(out["modules"]["src.gui.Extra2"]["MARK"], "overlay")
        self.assertTrue(
            Path(out["modules"]["src.gui.Extra2"]["file"])
            .resolve()
            .is_relative_to((self.sb.root / "overlay").resolve())
        )

    def test_overlay_not_served_when_src_not_from_working(self):
        # src 不在这个 working 下（比如更新器把另一个目录放进 sys.path）时不接管
        hook = import_hook()
        hook._reset_caches()
        finder = hook.CocoFinder()
        fake_src = mock.Mock()
        fake_src.__path__ = [str(self.sb.root / "somewhere-else" / "src")]
        with mock.patch.object(
            hook.paths, "force_version_dir", lambda: self.sb.root / "versions" / "v1"
        ):
            with mock.patch.dict(sys.modules, {"src": fake_src}):
                self.assertIsNone(finder.find_spec("src.char.Extra", None))
        hook._reset_caches()

    def test_overlay_wins_over_working_with_warning(self):
        conflict = self.sb.working / "src" / "char" / "Extra.py"
        conflict.write_text('MARK = "upstream"\n', encoding="utf-8")
        out = self.probe()
        self.assertEqual(out["modules"]["src.char.Extra"]["MARK"], "overlay")
        log_text = (self.sb.root / "logs" / "hook.log").read_text(encoding="utf-8")
        self.assertIn("src.char.Extra", log_text)


class ConfigPatchTest(SandboxCase):
    def test_config_patched_active(self):
        out = self.probe()
        self.assertEqual(out["config"]["custom_tabs"], [paths.TAB_ENTRY])
        self.assertEqual(out["config"]["trigger_tasks"], [paths.FSTART_ENTRY])
        # config 不替换：__file__ 仍指向 working/config.py
        self.assertEqual(
            Path(out["config_file"]).resolve(), (self.sb.working / "config.py").resolve()
        )

    def test_patch_config_idempotent_and_creates_keys(self):
        hook = import_hook()
        cfg = {}
        hook.patch_config(cfg, "active")
        hook.patch_config(cfg, "active")
        self.assertEqual(cfg["custom_tabs"], [paths.TAB_ENTRY])
        self.assertEqual(cfg["trigger_tasks"], [paths.FSTART_ENTRY])

    def test_patch_config_paused_only_adds_tab(self):
        hook = import_hook()
        cfg = {}
        hook.patch_config(cfg, "paused")
        self.assertEqual(cfg["custom_tabs"], [paths.TAB_ENTRY])
        self.assertEqual(cfg["trigger_tasks"], [])


class InertTest(SandboxCase):
    def test_inert_when_not_main(self):
        state_path = self.sb.root / "state.json"
        before = state_path.stat().st_mtime_ns
        time.sleep(0.02)
        out = self.probe(script_name="other.py")
        for fullname in support.TARGETS:
            with self.subTest(module=fullname):
                self.assertEqual(out["modules"][fullname]["MARK"], "upstream")
        self.assertEqual(out["config"]["custom_tabs"], [])
        self.assertEqual(out["config"]["trigger_tasks"], [])
        self.assertEqual(state_path.stat().st_mtime_ns, before)

    def test_not_ok_ww_process_status_does_not_write_state(self):
        # 非 ok-ww 进程里读 status 也不能触发判定、不能写 state.json
        state_path = self.sb.root / "state.json"
        before = state_path.stat().st_mtime_ns
        time.sleep(0.02)
        out = self.probe(script_name="other.py")
        self.assertEqual(out["status"]["mode"], "paused")
        self.assertEqual(state_path.stat().st_mtime_ns, before)

    def test_force_version_skips_decision(self):
        # working 与 merged 冲突，但强制版本时仍启用 merged，且不写 state.json
        sb = make_sandbox(self.tmp / "forced", conflicting=True)
        state_path = sb.root / "state.json"
        before = state_path.stat().st_mtime_ns
        out = run_probe(sb, env={"COCO_MERGE_FORCE_VERSION": sb.version})
        for fullname in support.TARGETS:
            with self.subTest(module=fullname):
                self.assertEqual(out["modules"][fullname]["MARK"], "merged")
        self.assertEqual(out["status"]["mode"], "active")
        self.assertEqual(state_path.stat().st_mtime_ns, before)

    def test_disabled_flag_pauses(self):
        state = json.loads((self.sb.root / "state.json").read_text(encoding="utf-8"))
        state["disabled"] = True
        (self.sb.root / "state.json").write_text(json.dumps(state), encoding="utf-8")
        out = self.probe()
        for fullname in support.TARGETS:
            with self.subTest(module=fullname):
                self.assertEqual(out["modules"][fullname]["MARK"], "upstream")
        self.assertEqual(out["status"]["mode"], "paused")
        self.assertEqual(out["status"]["reason"], "disabled")

    def test_corrupt_state_falls_back_to_upstream(self):
        (self.sb.root / "state.json").write_text("{bad", encoding="utf-8")
        out = self.probe()
        for fullname in support.TARGETS:
            with self.subTest(module=fullname):
                self.assertEqual(out["modules"][fullname]["MARK"], "upstream")


class CaptureFixHookTest(SandboxCase):
    def test_capture_module_wrapped_in_ok_ww_process(self):
        out = self.probe()
        self.assertTrue(out["capture"]["applied"], out["capture"])
        self.assertTrue(out["capture"]["update_wrapped"])
        self.assertTrue(out["capture"]["get_wrapped"])
        self.assertTrue(
            Path(out["capture"]["file"]).resolve().is_relative_to(self.sb.working.resolve())
        )

    def test_capture_module_wrapped_when_paused(self):
        sb = make_sandbox(self.tmp / "paused-capture", conflicting=True)
        out = run_probe(sb)
        self.assertEqual(out["status"]["mode"], "paused")
        self.assertTrue(out["capture"]["applied"], out["capture"])
        self.assertTrue(out["capture"]["update_wrapped"])
        self.assertTrue(out["capture"]["get_wrapped"])

    def test_capture_module_not_wrapped_outside_ok_ww_process(self):
        out = self.probe(script_name="other.py")
        self.assertFalse(out["capture"]["applied"], out["capture"])
        self.assertFalse(out["capture"]["update_wrapped"])
        self.assertFalse(out["capture"]["get_wrapped"])

    def test_capture_spec_wraps_loader_without_decision(self):
        hook = import_hook()
        hook._reset_caches()
        finder = hook.CocoFinder()
        cap_dir = self.sb.working / "ok" / "device" / "capture_methods"
        try:
            with mock.patch.object(hook, "log"):
                with mock.patch.object(hook, "is_ok_ww_process", lambda: True):
                    with mock.patch.object(hook, "cached_working", lambda: self.sb.working):
                        with mock.patch.object(
                            hook, "current_decision", side_effect=AssertionError("不应判定")
                        ) as decision_mock:
                            with hook._DecisionGuard():
                                spec = finder.find_spec(
                                    "ok.device.capture_methods.update", [str(cap_dir)]
                                )
                            self.assertIsNotNone(spec)
                            decision_mock.assert_not_called()
                            self.assertTrue(
                                _norm_for_test(spec.origin).startswith(
                                    _norm_for_test(self.sb.working) + os.sep
                                )
                            )
                            module = importlib.util.module_from_spec(spec)
                            spec.loader.exec_module(module)
        finally:
            hook._reset_caches()
        self.assertTrue(getattr(module, "_coco_capture_fix_applied", False))
        self.assertTrue(
            getattr(module.update_capture_method, "_coco_capture_fix_wrapped", False)
        )
        self.assertTrue(
            getattr(module.get_win_graphics_capture, "_coco_capture_fix_wrapped", False)
        )

    def test_capture_not_wrapped_when_origin_outside_working(self):
        hook = import_hook()
        hook._reset_caches()
        finder = hook.CocoFinder()
        outside_dir = self.tmp / "outside" / "ok" / "device" / "capture_methods"
        outside_dir.mkdir(parents=True, exist_ok=True)
        (outside_dir / "update.py").write_text(support.CAPTURE_UPDATE_TEXT, encoding="utf-8")
        try:
            with mock.patch.object(hook, "is_ok_ww_process", lambda: True):
                with mock.patch.object(hook, "cached_working", lambda: self.sb.working):
                    spec = finder.find_spec(
                        "ok.device.capture_methods.update", [str(outside_dir)]
                    )
        finally:
            hook._reset_caches()
        self.assertIsNone(spec)


def _norm_for_test(path):
    return os.path.normcase(os.path.abspath(str(path)))


class HookUnitTest(SandboxCase):
    def test_targets_matches_paths(self):
        hook = import_hook()
        self.assertEqual(hook.TARGETS, paths.TARGETS)

    def test_install_is_idempotent(self):
        hook = import_hook()
        hook.install()
        hook.install()
        finders = [f for f in sys.meta_path if type(f) is hook.CocoFinder]
        self.assertEqual(len(finders), 1)
        self.assertIs(sys.meta_path[0], finders[0])

    def test_decision_dataclass(self):
        hook = import_hook()
        d = hook.Decision("active", Path("x"), "reason")
        self.assertEqual(d.mode, "active")
        self.assertEqual(d.version_dir, Path("x"))
        self.assertEqual(d.reason, "reason")

    def test_decide_reentry_is_blocked(self):
        # decide 整体在 _DecisionGuard 里：替身 decide 内部再触发 find_spec
        # 必须直接返回 None，且 decide 只被调用一次（不会递归）。
        hook = import_hook()
        hook._reset_caches()
        calls = []

        def fake_decide():
            calls.append(1)
            spec = hook.CocoFinder().find_spec("src.char.Extra", None)
            self.assertIsNone(spec)
            spec2 = hook.CocoFinder().find_spec("config", None)
            self.assertIsNone(spec2)
            return hook.Decision("active", self.sb.root / "versions" / "v1", "fake")

        with mock.patch.object(hook, "decide", fake_decide):
            with mock.patch.object(
                hook.paths, "force_version_dir", lambda: self.sb.root / "versions" / "v1"
            ):
                d = hook.current_decision()
        self.assertEqual(d.mode, "active")
        self.assertEqual(len(calls), 1)
        hook._reset_caches()

    def test_acknowledge_writes_flag(self):
        hook = import_hook()
        state_path = self.sb.root / "state.json"
        with mock.patch.dict(
            os.environ, {"COCO_MERGE_ROOT": str(self.sb.root)}, clear=False
        ):
            hook.acknowledge()
        saved = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertTrue(saved["acknowledged"])

    def test_log_swallows_errors(self):
        hook = import_hook()
        with mock.patch.object(hook.paths, "logs_dir") as logs:
            logs.return_value = Path("Z:/nonexistent dir for log")
            hook.log("should not raise")


if __name__ == "__main__":
    unittest.main()