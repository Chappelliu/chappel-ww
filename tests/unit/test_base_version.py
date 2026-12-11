"""Task 1：验证 versions/v3.8.26 基线是从本地 working 按字节记录的。

目标模块路径以本文件的常量 TARGETS 为准（Task 2 的 runtime/coco_merge/paths.py
产出同样的 5 条，顺序固定）。
"""

import hashlib
import json
import os
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKING = Path(r"H:\ok-ww\data\apps\ok-ww\working")
VERSION_DIR = REPO / "versions" / "v3.8.26"
UPSTREAM_TAG_DIR = REPO / "ref" / "upstream-v3.8.26"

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


class BaseVersionTest(unittest.TestCase):
    def test_base_bytes_equal_working(self):
        for rel in TARGETS:
            with self.subTest(rel=rel):
                self.assertEqual(
                    (VERSION_DIR / "base" / rel).read_bytes(),
                    (WORKING / rel).read_bytes(),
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

    def test_merged_starts_as_copy_of_base(self):
        for rel in TARGETS:
            with self.subTest(rel=rel):
                self.assertEqual(
                    (VERSION_DIR / "merged" / rel).read_bytes(),
                    (VERSION_DIR / "base" / rel).read_bytes(),
                )

    def test_working_matches_upstream_tag_ignoring_eol(self):
        for rel in TARGETS:
            with self.subTest(rel=rel):
                local = (WORKING / rel).read_bytes()
                upstream = (UPSTREAM_TAG_DIR / rel).read_bytes()
                self.assertEqual(
                    strip_cr(local),
                    strip_cr(upstream),
                    "working 与上游 v3.8.26 tag 内容不一致（忽略换行后）",
                )
        for rel in EXTRA_FILES:
            with self.subTest(rel=rel):
                local_lines = strip_cr((WORKING / rel).read_bytes()).split(b"\n")
                upstream_lines = strip_cr((UPSTREAM_TAG_DIR / rel).read_bytes()).split(b"\n")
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

    def test_gitattributes_pins_byte_files(self):
        # spec §7.9 字节级要求：git 不得改写这些文件的换行
        text = (REPO / ".gitattributes").read_text(encoding="utf-8")
        for pattern in ("versions/**", "overlay/**", "data/**"):
            with self.subTest(pattern=pattern):
                self.assertIn(f"{pattern} -text", text)


if __name__ == "__main__":
    unittest.main()
