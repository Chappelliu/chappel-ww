"""Task 4：启动时自动合并、校验、重新合并工具。

沙盒用 tests/unit/support.make_sandbox 构造，用真实 git，但设
COCO_MERGE_VALIDATION_TESTS="" 跳过快速单测子集（沙盒里没有 tests.feature）。
"""

import json
import os
import subprocess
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

AUTOCOMBAT_REL = "src/task/AutoCombatTask.py"


def no_validation_env(extra=None):
    env = {"COCO_MERGE_VALIDATION_TESTS": ""}
    if extra:
        env.update(extra)
    return env


class MergeCase(unittest.TestCase):
    conflicting = False
    eol = "\n"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.sb = make_sandbox(self.tmp, conflicting=self.conflicting, eol=self.eol)
        self.version_dir = self.sb.root / "versions" / self.sb.version

    # --- 沙盒操作 --------------------------------------------------------

    def probe(self, env=None):
        e = no_validation_env()
        if env:
            e.update(env)
        return run_probe(self.sb, env=e)

    def set_upstream_version(self, version):
        app_file = self.sb.app_dir / "pyappify-package.json"
        app_file.write_text(json.dumps({"version": version}), encoding="utf-8")

    def append_to_working(self, rel, line, eol="\n"):
        path = self.sb.working / rel
        data = path.read_bytes()
        if not data.endswith(eol.encode()):
            data += eol.encode()
        path.write_bytes(data + line.encode() + eol.encode())

    def replace_in_working(self, rel, old, new):
        path = self.sb.working / rel
        data = path.read_bytes()
        assert old.encode() in data, f"{rel} 里找不到 {old!r}"
        path.write_bytes(data.replace(old.encode(), new.encode()))

    def state(self):
        return json.loads((self.sb.root / "state.json").read_text(encoding="utf-8"))

    def set_state(self, **values):
        st = self.state()
        st.update(values)
        (self.sb.root / "state.json").write_text(
            json.dumps(st, ensure_ascii=False), encoding="utf-8"
        )

    def promote_v2(self):
        """把当前沙盒 v1 的 base 变成 v2 的基础（模拟上游发了 v2）。"""
        self.set_upstream_version("v2")

    def merge_log_dirs(self):
        logs = self.sb.root / "logs"
        if not logs.is_dir():
            return []
        return sorted(p for p in logs.glob("merge-v2-*") if p.is_dir())


class CleanMergeTest(MergeCase):
    def test_clean_merge_promotes_new_version(self):
        self.append_to_working(AUTOCOMBAT_REL, "UPSTREAM_NEW = 1")
        self.promote_v2()
        out = self.probe()
        self.assertEqual(out["modules"]["src.task.AutoCombatTask"]["MARK"], "merged")
        merged_text = (
            self.sb.root / "versions" / "v2" / "merged" / AUTOCOMBAT_REL
        ).read_text(encoding="utf-8")
        self.assertIn("UPSTREAM_NEW = 1", merged_text)

        meta = json.loads(
            (self.sb.root / "versions" / "v2" / "meta.json").read_text(encoding="utf-8")
        )
        self.assertEqual(meta["source"], "auto")
        self.assertEqual(meta["from_version"], "v1")

        st = self.state()
        self.assertEqual(st["active_version"], "v2")
        self.assertEqual(st["last_event"]["type"], "merged")
        self.assertEqual(st["last_event"]["files"], [AUTOCOMBAT_REL])
        self.assertIs(st["acknowledged"], False)
        self.assertFalse((self.sb.root / "versions" / "v2.tmp").exists())

    def test_merged_output_keeps_base_eol(self):
        for eol in ("\n", "\r\n"):
            with self.subTest(eol=repr(eol)):
                sub = make_sandbox(self.tmp / f"eol{len(eol)}", eol=eol)
                path = sub.working / AUTOCOMBAT_REL
                data = path.read_bytes()
                if not data.endswith(eol.encode()):
                    data += eol.encode()
                path.write_bytes(data + b"UPSTREAM_NEW = 1" + eol.encode())
                (sub.app_dir / "pyappify-package.json").write_text(
                    json.dumps({"version": "v2"}), encoding="utf-8"
                )
                run_probe(sub, env=no_validation_env())
                merged = (sub.root / "versions" / "v2" / "merged" / AUTOCOMBAT_REL).read_bytes()
                self.assertIn(b"UPSTREAM_NEW = 1", merged)
                if eol == "\r\n":
                    self.assertEqual(merged.count(b"\n"), merged.count(b"\r\n"))
                    self.assertNotIn(b"\n", merged.replace(b"\r\n", b""))
                else:
                    self.assertEqual(merged.count(b"\r"), 0, "base 是 LF，不得混入 \\r")


class ConflictTest(MergeCase):
    conflicting = True

    def test_conflict_pauses_and_records(self):
        self.promote_v2()
        start = time.time()
        out = self.probe()
        self.assertEqual(out["status"]["mode"], "paused")
        st = self.state()
        failed = st["failed"]["v2"]
        self.assertEqual(failed["reason"], "conflict")
        log_dir = Path(failed["log_dir"])
        self.assertTrue(log_dir.is_dir())
        conflict_files = [
            p for p in log_dir.rglob("*") if p.is_file() and b"<<<<<<<" in p.read_bytes()
        ]
        self.assertTrue(conflict_files, "合并记录里应有带冲突标记的文件")
        self.assertFalse((self.sb.root / "versions" / "v2").exists())
        self.assertFalse((self.sb.root / "versions" / "v2.tmp").exists())
        self.assertLess(time.time() - start, 60)

    def test_failed_fingerprint_not_retried(self):
        self.promote_v2()
        self.probe()
        first = self.merge_log_dirs()
        self.assertEqual(len(first), 1)
        out = self.probe()
        self.assertEqual(out["status"]["mode"], "paused")
        self.assertEqual(out["status"]["reason"], "skip_failed")
        self.assertEqual(len(self.merge_log_dirs()), 1)

    def test_remerge_clears_failure_and_retries(self):
        self.promote_v2()
        self.probe()
        st = self.state()
        self.assertIn("v2", st["failed"])

        # 把 working 改成和 merged 一样的干净版本
        for fullname, rel in support.TARGETS.items():
            text = support.TARGET_TEMPLATES[fullname].replace(
                'MARK = "upstream"', 'MARK = "merged"'
            )
            (self.sb.working / rel).write_bytes(text.encode())

        sys.path.insert(0, str(REPO / "tools"))
        try:
            import remerge
        finally:
            sys.path.remove(str(REPO / "tools"))

        env = {
            "COCO_MERGE_ROOT": str(self.sb.root),
            "COCO_MERGE_WORKING": str(self.sb.working),
            "COCO_MERGE_APP_DIR": str(self.sb.app_dir),
            "COCO_MERGE_VALIDATION_TESTS": "",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            rc = remerge.main([])
        self.assertEqual(rc, 0)
        self.assertTrue((self.sb.root / "versions" / "v2").is_dir())
        self.assertNotIn("v2", self.state().get("failed", {}))


class FailureModesTest(MergeCase):
    def test_no_git_pauses(self):
        self.append_to_working(AUTOCOMBAT_REL, "UPSTREAM_NEW = 1")
        self.promote_v2()
        out = self.probe(env={"COCO_MERGE_GIT": "__none__"})
        self.assertEqual(out["status"]["mode"], "paused")
        self.assertEqual(self.state()["last_event"]["reason"], "no_git")

    def test_no_git_retries_when_git_available_later(self):
        # no_git 不写指纹：之后 git 可用时，下次启动要直接重试合并
        self.append_to_working(AUTOCOMBAT_REL, "UPSTREAM_NEW = 1")
        self.promote_v2()
        first = self.probe(env={"COCO_MERGE_GIT": "__none__"})
        self.assertEqual(first["status"]["mode"], "paused")
        st = self.state()
        self.assertEqual(st["last_event"]["reason"], "no_git")
        self.assertEqual(st["failed"]["v2"]["fingerprint"], "")
        self.assertFalse((self.sb.root / "versions" / "v2").exists())

        second = self.probe()
        self.assertEqual(second["status"]["mode"], "active")
        st2 = self.state()
        self.assertEqual(st2["last_event"]["type"], "merged")
        self.assertTrue((self.sb.root / "versions" / "v2").is_dir())

    def test_validation_failure_pauses(self):
        self.append_to_working(AUTOCOMBAT_REL, 'raise RuntimeError("boom")')
        self.promote_v2()
        # 上游文件本身带 raise，暂停后不能再导入上游版本，所以只触发判定
        out = support.run_decision_probe(self.sb, env={"COCO_MERGE_VALIDATION_TESTS": ""})
        self.assertEqual(out["mode"], "paused")
        self.assertEqual(out["reason"], "validation")
        self.assertIn("boom", out["details"])
        st = self.state()
        self.assertEqual(st["last_event"]["type"], "paused")
        self.assertEqual(st["failed"]["v2"]["reason"], "validation")
        self.assertFalse((self.sb.root / "versions" / "v2").exists())

    def test_existing_version_dir_reused(self):
        # 上游变了：working 与 v1 base 不一致；预先放好 base 和当前一致的 versions/v2
        import hashlib
        import shutil

        self.append_to_working(AUTOCOMBAT_REL, "UPSTREAM_NEW = 1")
        v2 = self.sb.root / "versions" / "v2"
        shutil.copytree(self.version_dir, v2)
        meta = json.loads((v2 / "meta.json").read_text(encoding="utf-8"))
        meta["upstream_version"] = "v2"
        for rel in support.TARGETS.values():
            (v2 / "base" / rel).write_bytes((self.sb.working / rel).read_bytes())
            meta["base_sha256"][rel] = hashlib.sha256(
                (self.sb.working / rel).read_bytes()
            ).hexdigest()
        (v2 / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        self.set_upstream_version("v2")
        out = self.probe(env={"COCO_MERGE_GIT": "__none__"})
        self.assertEqual(out["status"]["mode"], "active")
        st = self.state()
        self.assertEqual(st["last_event"]["type"], "switched")
        self.assertEqual(st["active_version"], "v2")

    def test_same_version_different_base_supersedes(self):
        self.append_to_working(AUTOCOMBAT_REL, "UPSTREAM_NEW = 1")
        # 版本号仍是 v1：upstream 重新发布了同名版本但文件变了
        out = self.probe()
        merged = (self.sb.root / "versions" / "v1" / "merged" / AUTOCOMBAT_REL).read_text(
            encoding="utf-8"
        )
        self.assertIn("UPSTREAM_NEW = 1", merged)
        superseded = sorted((self.sb.root / "versions").glob("v1.superseded-*"))
        self.assertEqual(len(superseded), 1)
        self.assertEqual(out["status"]["mode"], "active")


class LockTest(MergeCase):
    def test_stale_lock_is_broken(self):
        self.append_to_working(AUTOCOMBAT_REL, "UPSTREAM_NEW = 1")
        self.promote_v2()
        logs = self.sb.root / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        lock = logs / "merge.lock"
        lock.write_text("stale", encoding="utf-8")
        old = time.time() - 11 * 60
        os.utime(lock, (old, old))
        out = self.probe()
        self.assertEqual(out["status"]["mode"], "active")
        self.assertTrue((self.sb.root / "versions" / "v2").is_dir())
        self.assertFalse(lock.exists())

    def test_fresh_lock_pauses_without_waiting(self):
        self.append_to_working(AUTOCOMBAT_REL, "UPSTREAM_NEW = 1")
        self.promote_v2()
        logs = self.sb.root / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        lock = logs / "merge.lock"
        lock.write_text("fresh", encoding="utf-8")
        start = time.time()
        out = self.probe()
        elapsed = time.time() - start
        self.assertEqual(out["status"]["mode"], "paused")
        self.assertEqual(out["status"]["reason"], "locked")
        self.assertLess(elapsed, 10)
        self.assertTrue(lock.exists(), "新鲜锁不应被删掉")


class MergeUnitTest(unittest.TestCase):
    def test_try_auto_merge_mutates_state_but_does_not_save(self):
        import hashlib

        from coco_merge import hook

        with tempfile.TemporaryDirectory() as tmp:
            sb = make_sandbox(Path(tmp))
            p = sb.working / AUTOCOMBAT_REL
            p.write_bytes(p.read_bytes() + b"UPSTREAM_NEW = 1\n")
            (sb.app_dir / "pyappify-package.json").write_text(
                json.dumps({"version": "v2"}), encoding="utf-8"
            )
            env = {
                "COCO_MERGE_ROOT": str(sb.root),
                "COCO_MERGE_WORKING": str(sb.working),
                "COCO_MERGE_APP_DIR": str(sb.app_dir),
                "COCO_MERGE_VALIDATION_TESTS": "",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                hook._reset_caches()
                st = json.loads((sb.root / "state.json").read_text(encoding="utf-8"))
                cur = {
                    rel: hashlib.sha256((sb.working / rel).read_bytes()).hexdigest()
                    for rel in paths.TARGETS.values()
                }
                with mock.patch.object(
                    hook.state_mod,
                    "save_state",
                    side_effect=AssertionError("try_auto_merge 不能写 state"),
                ):
                    d = hook.try_auto_merge(st, cur)
                self.assertEqual(d.mode, "active")
                self.assertEqual(st["active_version"], "v2")
                self.assertIsNotNone(d.event)
                self.assertEqual(d.event["type"], "merged")
                self.assertEqual(d.event["files"], [AUTOCOMBAT_REL])
                # 文件没被改：由 decide 统一写
                saved = json.loads((sb.root / "state.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["active_version"], "v1")
                hook._reset_caches()

    def test_find_git_env_override(self):
        from coco_merge import merge

        with mock.patch.dict(os.environ, {"COCO_MERGE_GIT": "__none__"}, clear=False):
            self.assertIsNone(merge.find_git())
        with mock.patch.dict(os.environ, {"COCO_MERGE_GIT": "C:/fake/git.exe"}, clear=False):
            self.assertEqual(merge.find_git(), "C:/fake/git.exe")

    def test_fingerprint_is_stable_and_input_sensitive(self):
        from coco_merge import merge

        with tempfile.TemporaryDirectory() as tmp:
            vdir = Path(tmp) / "v1"
            (vdir / "base").mkdir(parents=True)
            (vdir / "merged").mkdir(parents=True)
            for rel in paths.TARGETS.values():
                (vdir / "base" / rel).parent.mkdir(parents=True, exist_ok=True)
                (vdir / "merged" / rel).parent.mkdir(parents=True, exist_ok=True)
                (vdir / "base" / rel).write_bytes(b"base\n")
                (vdir / "merged" / rel).write_bytes(b"merged\n")
            cur = {rel: "c" * 64 for rel in paths.TARGETS.values()}
            a = merge.fingerprint(vdir, cur)
            b = merge.fingerprint(vdir, cur)
            self.assertEqual(a, b)
            (vdir / "merged" / AUTOCOMBAT_REL).write_bytes(b"changed\n")
            self.assertNotEqual(a, merge.fingerprint(vdir, cur))

    def test_git_merge_file_exit_codes(self):
        from coco_merge import merge

        git = merge.find_git()
        if git is None:
            self.skipTest("没有 git")
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "ours").write_bytes(b"a\nb\nc\n")
            (d / "base").write_bytes(b"a\nb\nc\n")
            (d / "ours").write_bytes(b"a\nb\nc\n")
            (d / "base").write_bytes(b"a\nb\nc\n")
            (d / "theirs").write_bytes(b"a\nB\nc\n")
            out, rc = merge._git_merge_file(git, d / "ours", d / "base", d / "theirs")
            self.assertEqual(rc, 0)
            self.assertEqual(out, b"a\nB\nc\n")
            (d / "ours").write_bytes(b"a\nB\nc\n")
            (d / "theirs").write_bytes(b"a\nX\nc\n")
            out, rc = merge._git_merge_file(git, d / "ours", d / "base", d / "theirs")
            self.assertEqual(rc, 1)
            self.assertIn(b"<<<<<<<", out)


if __name__ == "__main__":
    unittest.main()