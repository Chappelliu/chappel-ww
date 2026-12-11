"""Task 2：paths 与 state 的单元测试。

所有测试都在 tempfile 建的临时目录里，用环境变量把 coco-merge 根目录指过去，
并在 tearDown 里恢复环境变量，绝不读写真实的 state.json / logs / H:\ok-ww\data。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
RUNTIME = REPO / "runtime"

# 测试里自己设定、结束时必须恢复的环境变量
ENV_VARS = [
    "COCO_MERGE_ROOT",
    "COCO_MERGE_WORKING",
    "COCO_MERGE_APP_DIR",
    "COCO_MERGE_FORCE_VERSION",
    "COCO_MERGE_GIT",
    "COCO_MERGE_VALIDATION_TESTS",
    "COCO_MERGE_SITE_PACKAGES",
]

# 和 Task 1 测试里 TARGETS 列表一致（模块名 → 相对 working 的正斜杠路径）
EXPECTED_TARGETS = [
    ("src.char.CharFactory", "src/char/CharFactory.py"),
    ("src.char.BaseChar", "src/char/BaseChar.py"),
    ("src.task.BaseCombatTask", "src/task/BaseCombatTask.py"),
    ("src.combat.CombatCheck", "src/combat/CombatCheck.py"),
    ("src.task.AutoCombatTask", "src/task/AutoCombatTask.py"),
]


def import_paths():
    if str(RUNTIME) not in sys.path:
        sys.path.insert(0, str(RUNTIME))
    import coco_merge.paths as paths

    return paths


def import_state():
    if str(RUNTIME) not in sys.path:
        sys.path.insert(0, str(RUNTIME))
    import coco_merge.state as state

    return state


class TempRootCase(unittest.TestCase):
    """每个测试一个临时根目录，环境变量在 patch.dict 里改，结束后自动恢复。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.root = self.tmp / "coco-merge"
        self.root.mkdir()
        self._patcher = mock.patch.dict(os.environ, {}, clear=False)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)
        for var in ENV_VARS:
            os.environ.pop(var, None)
        os.environ["COCO_MERGE_ROOT"] = str(self.root)

    def write_state(self, data):
        path = self.root / "state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, (dict, list)):
            path.write_text(json.dumps(data), encoding="utf-8")
        else:
            path.write_text(data, encoding="utf-8")
        return path


class PathsTest(TempRootCase):
    def test_targets_order(self):
        paths = import_paths()
        self.assertIsInstance(paths.TARGETS, dict)
        self.assertEqual(list(paths.TARGETS.items()), EXPECTED_TARGETS)

    def test_root_env_override(self):
        paths = import_paths()
        self.assertEqual(paths.root(), self.root)
        self.assertEqual(paths.state_path(), self.root / "state.json")

    def test_root_default_is_runtime_parent(self):
        os.environ.pop("COCO_MERGE_ROOT", None)
        paths = import_paths()
        self.assertEqual(paths.root(), RUNTIME.parent)

    def test_derived_dirs(self):
        paths = import_paths()
        self.assertEqual(paths.versions_dir(), self.root / "versions")
        self.assertEqual(paths.overlay_dir(), self.root / "overlay")
        self.assertEqual(paths.logs_dir(), self.root / "logs")

    def test_working_from_state_then_env(self):
        paths = import_paths()
        a = self.tmp / "workingA"
        b = self.tmp / "workingB"
        self.write_state({"working": str(a)})
        self.assertEqual(paths.working(), a)
        os.environ["COCO_MERGE_WORKING"] = str(b)
        self.assertEqual(paths.working(), b)

    def test_working_none_when_unknown(self):
        paths = import_paths()
        self.assertIsNone(paths.working())

    def test_app_dir_from_state_then_env(self):
        paths = import_paths()
        a = self.tmp / "appA"
        b = self.tmp / "appB"
        self.write_state({"app_dir": str(a)})
        self.assertEqual(paths.app_dir(), a)
        os.environ["COCO_MERGE_APP_DIR"] = str(b)
        self.assertEqual(paths.app_dir(), b)

    def test_force_version_relative(self):
        paths = import_paths()
        os.environ["COCO_MERGE_FORCE_VERSION"] = "v9.tmp"
        self.assertEqual(paths.force_version_dir(), paths.versions_dir() / "v9.tmp")

    def test_force_version_absolute(self):
        paths = import_paths()
        other = self.tmp / "elsewhere"
        os.environ["COCO_MERGE_FORCE_VERSION"] = str(other)
        self.assertEqual(paths.force_version_dir(), other)

    def test_force_version_unset(self):
        paths = import_paths()
        os.environ.pop("COCO_MERGE_FORCE_VERSION", None)
        self.assertIsNone(paths.force_version_dir())

    def test_git_override(self):
        paths = import_paths()
        self.assertIsNone(paths.git_override())
        os.environ["COCO_MERGE_GIT"] = "__none__"
        self.assertEqual(paths.git_override(), "__none__")

    def test_validation_tests_unset_means_default(self):
        paths = import_paths()
        os.environ.pop("COCO_MERGE_VALIDATION_TESTS", None)
        self.assertIsNone(paths.validation_tests())

    def test_validation_tests_empty_means_run_none(self):
        paths = import_paths()
        os.environ["COCO_MERGE_VALIDATION_TESTS"] = ""
        self.assertEqual(paths.validation_tests(), [])

    def test_validation_tests_split(self):
        paths = import_paths()
        os.environ["COCO_MERGE_VALIDATION_TESTS"] = " tests.a , tests.b,"
        self.assertEqual(paths.validation_tests(), ["tests.a", "tests.b"])

    def test_site_packages_override(self):
        paths = import_paths()
        self.assertIsNone(paths.site_packages())
        sp = self.tmp / "site-packages"
        os.environ["COCO_MERGE_SITE_PACKAGES"] = str(sp)
        self.assertEqual(paths.site_packages(), sp)

    def test_package_exports_status_and_acknowledge(self):
        import coco_merge
        import coco_merge.hook as hook

        self.assertTrue(callable(coco_merge.status))
        self.assertTrue(callable(coco_merge.acknowledge))
        self.assertIs(coco_merge.status, hook.status)


class StateTest(TempRootCase):
    def test_sha256_known_value(self):
        state = import_state()
        p = self.tmp / "abc.bin"
        p.write_bytes(b"abc")
        self.assertEqual(
            state.sha256_file(p),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )

    def test_load_state_missing_returns_empty(self):
        state = import_state()
        self.assertEqual(state.load_state(), {})

    def test_save_state_roundtrip_atomic(self):
        state = import_state()
        data = {"working": "W", "active_version": "v1", "disabled": False,
                "last_event": None, "failed": {}}
        state.save_state(data)
        self.assertEqual(state.load_state(), data)
        leftovers = [p.name for p in self.root.iterdir() if p.name != "state.json"]
        self.assertEqual(leftovers, [])

    def test_save_state_leaves_no_temp_on_failure(self):
        state = import_state()

        def boom(src, dst):
            raise OSError("replace failed")

        with mock.patch.object(state.os, "replace", boom):
            with self.assertRaises(OSError):
                state.save_state({"a": 1})
        leftovers = [p.name for p in self.root.iterdir() if p.name != "state.json"]
        self.assertEqual(leftovers, [])

    def test_load_state_corrupt_raises(self):
        state = import_state()
        self.write_state("{bad")
        with self.assertRaises(state.StateError):
            state.load_state()

    def test_load_state_non_object_raises(self):
        state = import_state()
        self.write_state([1, 2])
        with self.assertRaises(state.StateError):
            state.load_state()

    def test_write_and_read_meta(self):
        state = import_state()
        vdir = self.root / "versions" / "v1"
        meta = {"upstream_version": "v1", "source": "manual",
                "base_sha256": {"src/a.py": "00"}}
        state.write_meta(vdir, meta)
        self.assertEqual(state.read_meta(vdir), meta)
        self.assertTrue((vdir / "meta.json").is_file())
        leftovers = [p.name for p in vdir.iterdir() if p.name != "meta.json"]
        self.assertEqual(leftovers, [])

    def test_read_meta_corrupt_raises(self):
        state = import_state()
        vdir = self.root / "versions" / "v1"
        vdir.mkdir(parents=True)
        (vdir / "meta.json").write_text("{nope", encoding="utf-8")
        with self.assertRaises(state.StateError):
            state.read_meta(vdir)

    def test_upstream_version(self):
        state = import_state()
        app = self.tmp / "app"
        app.mkdir()
        (app / "pyappify-package.json").write_text(
            json.dumps({"version": "v3.9.1"}), encoding="utf-8"
        )
        self.assertEqual(state.upstream_version(app), "v3.9.1")

    def test_upstream_version_missing_key_raises(self):
        state = import_state()
        app = self.tmp / "app"
        app.mkdir()
        (app / "pyappify-package.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(state.StateError):
            state.upstream_version(app)

    def test_state_does_not_touch_real_install(self):
        # 双保险：COCO_MERGE_ROOT 已经被指向临时目录，仓库根的 state.json
        # （Task 12 安装后有真实的）必须原封不动：存在性和字节都不变。
        real = REPO / "state.json"
        before_exists = real.exists()
        before_bytes = real.read_bytes() if before_exists else None

        state = import_state()
        state.save_state({"probe": True})
        self.assertTrue((self.root / "state.json").is_file())

        self.assertEqual(real.exists(), before_exists)
        after_bytes = real.read_bytes() if real.exists() else None
        self.assertEqual(after_bytes, before_bytes)


class NoRealInstallWriteTest(unittest.TestCase):
    """在子进程里确认：设了 COCO_MERGE_ROOT 时 state 只写那里。"""

    def test_subprocess_writes_only_temp_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            code = (
                "import sys; sys.path.insert(0, r'%s');\n"
                "from coco_merge import state;\n"
                "state.save_state({'ok': 1});\n"
                "print(state.load_state())\n" % RUNTIME
            )
            env = dict(os.environ)
            env["COCO_MERGE_ROOT"] = str(tmp)
            env["PYTHONIOENCODING"] = "utf-8"
            r = subprocess.run(
                [sys.executable, "-X", "utf8", "-c", code],
                capture_output=True, text=True, encoding="utf-8", env=env,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("'ok': 1", r.stdout)
            self.assertTrue((tmp / "state.json").is_file())


if __name__ == "__main__":
    unittest.main()