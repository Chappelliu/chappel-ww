"""Task 12：安装、卸载、启动钩子。

全部在 tempfile 沙盒里：假的 working / app_dir / site-packages / data。
真实安装步骤不在单测里做。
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
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from tests.unit.support import make_sandbox  # noqa: E402


def make_data(tmp: Path) -> Path:
    data = tmp / "data"
    team = data / "custom_teams" / "Aemeath__Chisa__Denia"
    team.mkdir(parents=True)
    (team / "team.json").write_text('{"name": "test"}', encoding="utf-8")
    (team / "Aemeath.py").write_text("MARK = 'team'\n", encoding="utf-8")

    heads = data / "char_heads"
    heads.mkdir(parents=True)
    (heads / "Aemeath.png").write_bytes(b"new-aemeath")
    (heads / "cards").mkdir()
    (heads / "cards" / "Hiyuki__skin1.png").write_bytes(b"card")
    (heads / "variants").mkdir()
    (heads / "variants" / "Changli__skin1.png").write_bytes(b"variant")
    return data


class InstallCase(unittest.TestCase):
    conflicting = False

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.sb = make_sandbox(self.tmp, conflicting=self.conflicting)
        (self.sb.working / "main.py").write_text("# dummy\n", encoding="utf-8")
        self.site = self.tmp / "site-packages"
        self.site.mkdir()
        self.data = make_data(self.tmp)
        self.env = {
            "COCO_MERGE_ROOT": str(self.sb.root),
            "COCO_MERGE_WORKING": str(self.sb.working),
            "COCO_MERGE_APP_DIR": str(self.sb.app_dir),
            "COCO_MERGE_SITE_PACKAGES": str(self.site),
            "COCO_MERGE_DATA": str(self.data),
            "COCO_MERGE_VALIDATION_TESTS": "",
        }
        self._patcher = mock.patch.dict(os.environ, self.env, clear=False)
        self._patcher.start()
        self.addCleanup(self._patcher.stop)
        for key in ("COCO_MERGE_FORCE_VERSION", "COCO_MERGE_GIT"):
            os.environ.pop(key, None)

    def run_install(self):
        import install

        return install.main([])

    def run_uninstall(self, *args):
        import uninstall

        return uninstall.main(list(args))

    def state(self):
        return json.loads((self.sb.root / "state.json").read_text(encoding="utf-8"))


class InstallTest(InstallCase):
    def test_install_writes_pth_and_boot(self):
        self.assertEqual(self.run_install(), 0)
        pth = (self.site / "coco_merge.pth").read_text(encoding="utf-8")
        self.assertEqual(pth.strip(), "import coco_merge_boot")
        boot = (self.site / "coco_merge_boot.py").read_text(encoding="utf-8")
        self.assertNotIn("__COCO_MERGE_ROOT__", boot)
        self.assertIn(str(self.sb.root), boot)
        self.assertTrue(self.state()["installed"])

    def test_install_copies_data_and_records_files(self):
        self.assertEqual(self.run_install(), 0)
        team = self.sb.working / "configs" / "custom_teams" / "Aemeath__Chisa__Denia"
        self.assertTrue((team / "team.json").is_file())
        self.assertTrue((self.sb.working / "assets" / "char_heads" / "Aemeath.png").is_file())
        self.assertTrue((self.sb.working / "assets" / "char_heads" / "cards" / "Hiyuki__skin1.png").is_file())
        self.assertTrue(
            (self.sb.working / "assets" / "char_heads" / "variants" / "Changli__skin1.png").is_file()
        )
        recorded = set(self.state()["installed_files"])
        self.assertIn("configs/custom_teams/Aemeath__Chisa__Denia", recorded)
        self.assertIn("assets/char_heads/Aemeath.png", recorded)
        self.assertIn("assets/char_heads/cards/Hiyuki__skin1.png", recorded)

    def test_install_never_overwrites_team_dirs(self):
        team = self.sb.working / "configs" / "custom_teams" / "Aemeath__Chisa__Denia"
        team.mkdir(parents=True)
        (team / "mine.txt").write_text("user data", encoding="utf-8")

        self.assertEqual(self.run_install(), 0)
        self.assertEqual((team / "mine.txt").read_text(encoding="utf-8"), "user data")
        self.assertFalse((team / "team.json").exists())
        self.assertEqual(self.run_install(), 0)
        self.assertEqual((team / "mine.txt").read_text(encoding="utf-8"), "user data")
        self.assertFalse((team / "team.json").exists())
        self.assertNotIn(
            "configs/custom_teams/Aemeath__Chisa__Denia",
            set(self.state()["installed_files"]),
        )

    def test_install_copies_heads_without_overwrite(self):
        existing = self.sb.working / "assets" / "char_heads" / "Aemeath.png"
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"old-head")

        self.assertEqual(self.run_install(), 0)
        self.assertEqual(existing.read_bytes(), b"old-head")
        self.assertTrue(
            (self.sb.working / "assets" / "char_heads" / "cards" / "Hiyuki__skin1.png").is_file()
        )
        recorded = set(self.state()["installed_files"])
        self.assertNotIn("assets/char_heads/Aemeath.png", recorded)
        self.assertIn("assets/char_heads/cards/Hiyuki__skin1.png", recorded)


class ConflictInstallTest(InstallCase):
    conflicting = True

    def test_install_aborts_when_merge_fails(self):
        self.assertNotEqual(self.run_install(), 0)
        self.assertEqual(list(self.site.iterdir()), [])
        self.assertFalse(self.state().get("installed"))


class UninstallTest(InstallCase):
    def test_uninstall_removes_hook_keeps_data(self):
        self.assertEqual(self.run_install(), 0)
        user_team = self.sb.working / "configs" / "custom_teams" / "MyOwnTeam"
        user_team.mkdir(parents=True)
        (user_team / "team.json").write_text("{}", encoding="utf-8")

        self.assertEqual(self.run_uninstall(), 0)
        self.assertFalse((self.site / "coco_merge.pth").exists())
        self.assertFalse((self.site / "coco_merge_boot.py").exists())
        self.assertFalse(self.state()["installed"])
        self.assertTrue(
            (self.sb.working / "configs" / "custom_teams" / "Aemeath__Chisa__Denia").is_dir()
        )

        self.assertEqual(self.run_uninstall("--purge"), 0)
        self.assertFalse(
            (self.sb.working / "configs" / "custom_teams" / "Aemeath__Chisa__Denia").exists()
        )
        self.assertFalse((self.sb.working / "assets" / "char_heads" / "Aemeath.png").exists())
        self.assertFalse(
            (self.sb.working / "assets" / "char_heads" / "cards" / "Hiyuki__skin1.png").exists()
        )
        # 用户自己的队伍保留
        self.assertTrue(user_team.is_dir())
        self.assertEqual(self.state()["installed_files"], [])


class BootTest(InstallCase):
    def test_boot_never_raises(self):
        import install

        missing = self.tmp / "does-not-exist"
        boot_dir = self.tmp / "boot-only"
        boot_dir.mkdir()
        (boot_dir / "coco_merge_boot.py").write_text(install.render_boot(missing), encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(boot_dir)
        r = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", "import coco_merge_boot"],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=str(self.tmp),
        )
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stderr, "")


if __name__ == "__main__":
    unittest.main()