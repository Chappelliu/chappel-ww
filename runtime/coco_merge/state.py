"""state.json、meta.json 与文件哈希。

state.json 字段（全部可选，缺省时由调用方按默认值处理）：

  working          str   ok-ww 的 working 目录
  app_dir          str   ok-ww 应用目录
  active_version   str   现行版本目录名，例如 "v3.8.26"
  disabled         bool  用户手动关闭
  mode             str   "active" / "paused"
  last_event       dict  最近一次事件，或 null
  acknowledged     bool  用户是否已经点过「知道了」
  failed           dict  {版本: {"reason", "fingerprint", "log_dir"}}
  installed        bool  是否已安装（Task 12 用）

本模块不缓存任何东西：每次调用都重新读文件，保证多进程之间看到的是一致的。
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from . import paths


class StateError(Exception):
    """state.json 或 meta.json 内容不合法。"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_json_atomic(path: Path, data) -> None:
    """写到同目录的临时文件，再 os.replace，失败时不留残留文件。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, str(path))
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _read_json(path: Path) -> dict:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise
    try:
        data = json.loads(text)
    except ValueError as e:
        raise StateError(f"{path} 不是合法 JSON：{e}") from e
    if not isinstance(data, dict):
        raise StateError(f"{path} 的顶层必须是对象")
    return data


def load_state() -> dict:
    try:
        return _read_json(paths.state_path())
    except FileNotFoundError:
        return {}


def save_state(state: dict) -> None:
    if not isinstance(state, dict):
        raise StateError("state 必须是 dict")
    _write_json_atomic(paths.state_path(), state)


def read_meta(version_dir: Path) -> dict:
    try:
        return _read_json(Path(version_dir) / "meta.json")
    except FileNotFoundError as e:
        raise StateError(f"缺少 meta.json：{version_dir}") from e


def write_meta(version_dir: Path, meta: dict) -> None:
    if not isinstance(meta, dict):
        raise StateError("meta 必须是 dict")
    _write_json_atomic(Path(version_dir) / "meta.json", meta)


def upstream_version(app_dir: Path) -> str:
    path = Path(app_dir) / "pyappify-package.json"
    try:
        data = _read_json(path)
    except FileNotFoundError as e:
        raise StateError(f"缺少 {path}") from e
    version = data.get("version")
    if not version or not isinstance(version, str):
        raise StateError(f"{path} 里没有 version")
    return version