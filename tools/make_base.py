"""从本地 working 按字节记录 versions/<上游版本>/{base,merged} 和 meta.json。

Task 1 只是初始基线：merged 是 base 的逐字节副本，之后的 Task 6–9 才在 merged
里手工移植 coco 的功能。

步骤：
1. 读 WORKING/../pyappify-package.json 的 version，作为版本目录名。
2. 按字节拷贝 paths.TARGETS 的 5 个文件到 base/ 和 merged/。
3. 核对 working 和 ref/upstream-<version> 忽略换行后一致（spec §7.9）：
   5 个目标文件要求完全一致；config.py 允许以 "version =" 开头的那一行不同
   （上游 tag 是 "dev"，打包时替换成版本号）。不一致时只警告，最终由
   tests/unit/test_base_version.py 判定。
4. 写 meta.json：{"upstream_version", "source": "manual", "from_version": null,
   "created": ISO8601, "base_sha256": {rel: hex}}。

字节级要求：拷贝不做任何解码，换行和 BOM 保持 working 原样。

用法（仓库根）：
  "$PY" -X utf8 tools/make_base.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKING = Path(r"H:\ok-ww\data\apps\ok-ww\working")
APP_DIR = WORKING.parent
PACKAGE_JSON = APP_DIR / "pyappify-package.json"
REF_DIR = REPO / "ref"

# 相对 working，正斜杠，顺序固定（=== paths.TARGETS）
TARGETS = [
    "src/char/CharFactory.py",
    "src/char/BaseChar.py",
    "src/task/BaseCombatTask.py",
    "src/combat/CombatCheck.py",
    "src/task/AutoCombatTask.py",
]
# 只用于和上游比对，不参与 base 记录；允许 "version =" 行不同
UPSTREAM_CHECK_EXTRA = ["config.py"]
VERSION_LINE_PREFIX = "version ="


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _lines(data: bytes) -> list[bytes]:
    return data.replace(b"\r", b"").split(b"\n")


def same_ignoring_eol(local: bytes, upstream: bytes) -> bool:
    """去掉 \\r 后逐字节比较。"""
    return local.replace(b"\r", b"") == upstream.replace(b"\r", b"")


def same_except_version_line(local: bytes, upstream: bytes) -> bool:
    """config.py 用：去掉 \\r 后逐行比较，只允许 "version =" 开头的行不同。"""
    a = _lines(local)
    b = _lines(upstream)
    if len(a) != len(b):
        return False
    prefix = VERSION_LINE_PREFIX.encode()
    for la, lb in zip(a, b):
        if la == lb:
            continue
        if la.startswith(prefix) and lb.startswith(prefix):
            continue
        return False
    return True


def upstream_version() -> str:
    data = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))
    version = data.get("version")
    if not version:
        raise RuntimeError(f"{PACKAGE_JSON} 里没有 version")
    return version


def main() -> int:
    version = upstream_version()
    version_dir = REPO / "versions" / version
    if version_dir.exists():
        # 不覆盖已存在的版本目录（可能是自动合并留下的）
        print(f"{version_dir} 已存在，不覆盖。要重建请先手工删除。")
        return 0

    base_dir = version_dir / "base"
    merged_dir = version_dir / "merged"
    hashes: dict[str, str] = {}

    for rel in TARGETS:
        src = WORKING / rel
        if not src.is_file():
            raise SystemExit(f"缺少文件：{src}")
        data = src.read_bytes()
        for where in (base_dir, merged_dir):
            dst = where / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        hashes[rel] = sha256(data)
        print(f"base/merged <- {rel} ({len(data)} bytes)")

    # spec §7.9：先确认 working 和上游 tag 一致（忽略换行）
    tag_dir = REF_DIR / f"upstream-{version}"
    if not tag_dir.is_dir():
        print(f"警告：{tag_dir} 不存在，跳过上游比对（先跑 tools/fetch_refs.py）")
    else:
        for rel in TARGETS:
            if not same_ignoring_eol((WORKING / rel).read_bytes(), (tag_dir / rel).read_bytes()):
                print(f"警告：{rel} 与上游 {version} 不一致（忽略换行后）")
        for rel in UPSTREAM_CHECK_EXTRA:
            if not same_except_version_line(
                (WORKING / rel).read_bytes(), (tag_dir / rel).read_bytes()
            ):
                print(f"警告：{rel} 与上游 {version} 不一致（除 version 行、忽略换行后）")
        print("上游比对完成")

    meta = {
        "upstream_version": version,
        "source": "manual",
        "from_version": None,
        "created": datetime.now(timezone.utc).isoformat(),
        "base_sha256": hashes,
    }
    (version_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"meta.json 写入 {version_dir / 'meta.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())