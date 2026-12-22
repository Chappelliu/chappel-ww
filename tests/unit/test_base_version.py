"""Task 1：验证 versions/v3.8.26 基线是从本地 working 按字节记录的。

目标模块路径以本文件的常量 TARGETS 为准（Task 2 的 runtime/coco_merge/paths.py
产出同样的 5 条，顺序固定）。
"""

import hashlib
import json
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKING = Path(r"H:\ok-ww\data\apps\ok-ww\working")
VERSION_DIR = REPO / "versions" / "v3.8.26"
REF = REPO / "ref"
UPSTREAM_TAG_DIR = REF / "upstream-v3.8.26"

# 相对 working，正斜杠，顺序固定（=== paths.TARGETS 的值）
TARGETS = [
    "src/char/CharFactory.py",
    "src/char/BaseChar.py",
    "src/task/BaseCombatTask.py",
    "src/combat/CombatCheck.py",
    "src/task/AutoCombatTask.py",
]
# 另外还要和上游比对的清单内文件，不参与 base 记录。
# 上游 tag 里是 version = "dev"，打包时替换成本地版本号，所以只允许这一行不同。
EXTRA_FILES = ["config.py"]
VERSION_LINE_PREFIX = b"version ="


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def strip_cr(data: bytes) -> bytes:
    return data.replace(b"\r", b"")


def git_bytes(*args: str, cwd: Path) -> bytes:
    r = subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True
    )
    if r.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} 失败：{r.stderr.decode('utf-8', 'replace')}"
        )
    return r.stdout


class BaseVersionTest(unittest.TestCase):
    def test_base_bytes_match_upstream_tag_ignoring_eol(self):
        tag = "v3.8.26"
        if not self._has_upstream_tag(tag):
            self.skipTest(f"ref/upstream 缺少 tag {tag}，先 git -C ref/upstream fetch origin tag {tag}")
        for rel in TARGETS:
            with self.subTest(rel=rel):
                upstream = git_bytes("-c", "core.autocrlf=false", "show", f"{tag}:{rel}", cwd=REF / "upstream")
                self.assertEqual(
                    strip_cr((VERSION_DIR / "base" / rel).read_bytes()),
                    strip_cr(upstream),
                    f"versions/{tag}/base 与上游 {tag} tag 不一致（忽略换行后）",
                )

    def test_working_bytes_equal_active_base(self):
        state_file = REPO / "state.json"
        if not state_file.is_file():
            self.skipTest("缺少 state.json，还没有生效版本")
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            self.skipTest(f"state.json 读不了：{e!r}")
        active = state.get("active_version") if isinstance(state, dict) else None
        if not active:
            self.skipTest("state.json 没有 active_version")
        base_dir = REPO / "versions" / active / "base"
        if not base_dir.is_dir():
            self.skipTest(f"versions/{active}/base 不存在")
        for rel in TARGETS:
            with self.subTest(rel=rel):
                self.assertEqual(
                    (base_dir / rel).read_bytes(),
                    (WORKING / rel).read_bytes(),
                    f"{rel} 与当前生效版本 {active} 的 base 不一致：ok-ww 更新后还没重新合并"
                    "（重启 ok-ww 触发自动合并，或运行 重新合并.cmd）",
                )

    def test_meta_hashes_match_base(self):
        meta = json.loads((VERSION_DIR / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["upstream_version"], "v3.8.26")
        self.assertEqual(meta["source"], "manual")
        self.assertEqual(sorted(meta["base_sha256"]), sorted(TARGETS))
        for rel in TARGETS:
            with self.subTest(rel=rel):
                self.assertEqual(
                    meta["base_sha256"][rel],
                    sha256((VERSION_DIR / "base" / rel).read_bytes()),
                )

    def test_working_matches_upstream_tag_ignoring_eol(self):
        # 跟着当前安装的上游版本走：用户升级后（例如 v3.8.28）这个比较要换 tag，
        # 不能写死 v3.8.26。versions/v3.8.26/base 的固定基线比较在别的用例里，不受影响。
        app_dir = WORKING.parent
        version = json.loads((app_dir / "pyappify-package.json").read_text(encoding="utf-8"))["version"]
        if not self._has_upstream_tag(version):
            self.skipTest(f"ref/upstream 缺少 tag {version}，先 git -C ref/upstream fetch origin tag {version}")

        def upstream_bytes(rel):
            return git_bytes("-c", "core.autocrlf=false", "show", f"{version}:{rel}", cwd=REF / "upstream")

        for rel in TARGETS:
            with self.subTest(rel=rel):
                local = (WORKING / rel).read_bytes()
                upstream = upstream_bytes(rel)
                self.assertEqual(
                    strip_cr(local),
                    strip_cr(upstream),
                    f"working 与上游 {version} tag 内容不一致（忽略换行后）",
                )
        for rel in EXTRA_FILES:
            with self.subTest(rel=rel):
                local_lines = strip_cr((WORKING / rel).read_bytes()).split(b"\n")
                upstream_lines = strip_cr(upstream_bytes(rel)).split(b"\n")
                self.assertEqual(
                    len(local_lines), len(upstream_lines), "行数不同（忽略换行后）"
                )
                for no, (a, b) in enumerate(zip(local_lines, upstream_lines), start=1):
                    if a == b:
                        continue
                    self.assertTrue(
                        a.startswith(VERSION_LINE_PREFIX)
                        and b.startswith(VERSION_LINE_PREFIX),
                        f"{rel} 第 {no} 行不一致（忽略换行后）：\n"
                        f"  working : {a!r}\n  upstream: {b!r}",
                    )

    @staticmethod
    def _has_upstream_tag(tag: str) -> bool:
        r = subprocess.run(
            ["git", "-C", str(REF / "upstream"), "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"],
            capture_output=True,
        )
        return r.returncode == 0

    def test_gitattributes_pins_byte_files(self):
        # spec §7.9 字节级要求：git 不得改写这些文件的换行
        text = (REPO / ".gitattributes").read_text(encoding="utf-8")
        for pattern in ("versions/**", "overlay/**", "data/**"):
            with self.subTest(pattern=pattern):
                self.assertIn(f"{pattern} -text", text)

    def test_merged_eol_matches_base(self):
        # 长期保留：Task 6 起 merged 会被手工修改，但换行必须跟 base 一致，
        # 否则 git merge-file 会把每一行都当成冲突。
        for rel in TARGETS:
            with self.subTest(rel=rel):
                base = (VERSION_DIR / "base" / rel).read_bytes()
                merged = (VERSION_DIR / "merged" / rel).read_bytes()
                if b"\r\n" not in base:
                    self.assertEqual(
                        merged.count(b"\r"), 0, "base 是 LF，merged 里不得出现 \\r"
                    )
                else:
                    self.assertEqual(
                        merged.count(b"\n"),
                        merged.count(b"\r\n"),
                        "base 是 CRLF，merged 里每个 \\n 前都必须有 \\r",
                    )

    def test_refs_checked_out_without_eol_conversion(self):
        # ref/ 的克隆必须 core.autocrlf=false，工作区字节 == git 对象库里的字节，
        # 否则从 coco 搬代码进 merged 会带进 \r。
        for name in ("coco-ww", "upstream"):
            with self.subTest(repo=name):
                repo = REF / name
                value = git_bytes("config", "core.autocrlf", cwd=repo).decode().strip()
                self.assertEqual(value, "false")

        cases = [
            (REF / "upstream", "v3.8.26:src/char/CharFactory.py",
             REF / "upstream-v3.8.26" / "src" / "char" / "CharFactory.py"),
            (REF / "coco-ww", "25c80da:src/char/CustomCharLoader.py",
             REF / "coco-ww" / "src" / "char" / "CustomCharLoader.py"),
        ]
        for repo, rev_path, worktree_file in cases:
            with self.subTest(file=str(worktree_file.relative_to(REF))):
                self.assertEqual(
                    worktree_file.read_bytes(),
                    git_bytes("show", rev_path, cwd=repo),
                )


if __name__ == "__main__":
    unittest.main()
