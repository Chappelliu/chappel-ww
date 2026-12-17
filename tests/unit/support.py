"""Task 3 起的单元测试沙盒：假的 working / app_dir / versions / overlay。

所有内容都在调用方给的临时目录里，不碰真实 ok-ww 安装。沙盒里的 5 个目标
文件同时定义 spec §7.7 第 7 步要求的标记名，保证 Task 4 的校验子进程能通过。
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RUNTIME = REPO / "runtime"

PROBE_SENTINEL = "@@PROBE_JSON@@"

# 相对 working，正斜杠，顺序固定（=== paths.TARGETS 的值）
TARGETS = {
    "src.char.CharFactory": "src/char/CharFactory.py",
    "src.char.BaseChar": "src/char/BaseChar.py",
    "src.task.BaseCombatTask": "src/task/BaseCombatTask.py",
    "src.combat.CombatCheck": "src/combat/CombatCheck.py",
    "src.task.AutoCombatTask": "src/task/AutoCombatTask.py",
}

# 每个目标文件都定义自己那部分标记（spec §7.7 第 7 步）
TARGET_TEMPLATES = {
    "src.char.CharFactory": '''MARK = "upstream"


def apply_team_char_classes(task, chars):
    return chars
''',
    "src.char.BaseChar": '''MARK = "upstream"


class BaseChar:
    def precise_wait(self, sec):
        return None

    def release_inputs(self, wait_pause=True):
        return None
''',
    "src.task.BaseCombatTask": '''MARK = "upstream"


class BaseCombatTask:
    def release_held_inputs(self, wait_pause=True):
        return []

    def detect_team_changed(self, force=False):
        return False
''',
    "src.combat.CombatCheck": '''MARK = "upstream"


class CombatCheck:
    def f_grace_hold(self):
        return False
''',
    "src.task.AutoCombatTask": '''MARK = "upstream"


class AutoCombatTask:
    def should_start_combat_by_key(self):
        return False
''',
}

OVERLAY_TEMPLATES = {
    "src/char/Extra.py": 'MARK = "overlay"\n',
    "src/gui/Extra2.py": 'MARK = "overlay"\n',
    "src/newpkg/__init__.py": 'MARK = "overlay"\n',
    "src/newpkg/mod.py": 'MARK = "overlay"\n',
}

CONFIG_TEXT = '''config = {
    "custom_tabs": [],
    "trigger_tasks": [],
}
'''

CAPTURE_UPDATE_TEXT = '''def get_win_graphics_capture(capture_method, hwnd, exit_event, hdr=False):
    return None


def update_capture_method(config, capture_method, hwnd, exit_event=None, selected_method=None):
    return None
'''

PROBE_TEMPLATE = '''import importlib
import json

import coco_merge.hook as hook

hook.install()
try:
    import ok.device.capture_methods.update as _capture_mod

    _capture = {
        "applied": bool(getattr(_capture_mod, "_coco_capture_fix_applied", False)),
        "update_wrapped": bool(
            getattr(_capture_mod.update_capture_method, "_coco_capture_fix_wrapped", False)
        ),
        "get_wrapped": bool(
            getattr(_capture_mod.get_win_graphics_capture, "_coco_capture_fix_wrapped", False)
        ),
        "file": getattr(_capture_mod, "__file__", None),
    }
except Exception as _capture_e:
    _capture = {
        "applied": False,
        "update_wrapped": False,
        "get_wrapped": False,
        "file": None,
        "error": repr(_capture_e),
    }
import config
names = [
    "src.char.CharFactory",
    "src.char.BaseChar",
    "src.task.BaseCombatTask",
    "src.combat.CombatCheck",
    "src.task.AutoCombatTask",
]
modules = {}
for name in names:
    mod = importlib.import_module(name)
    modules[name] = {
        "MARK": getattr(mod, "MARK", None),
        "file": getattr(mod, "__file__", None),
    }

# overlay 模块只在 ok-ww 进程里才会被 finder 接管；非 ok-ww 进程里沙盒里没有
# 这些模块，用可选导入，缺失时记为 None
for name in ["src.char.Extra", "src.gui.Extra2", "src.newpkg.mod"]:
    try:
        mod = importlib.import_module(name)
    except ImportError:
        modules[name] = {"MARK": None, "file": None}
    else:
        modules[name] = {
            "MARK": getattr(mod, "MARK", None),
            "file": getattr(mod, "__file__", None),
        }

import src.task.AutoCombatTask as _auto
importlib.reload(_auto)
out = {
    "modules": modules,
    "config": getattr(config, "config", None),
    "config_file": getattr(config, "__file__", None),
    "status": hook.status(),
    "capture": _capture,
    "reload_MARK": getattr(_auto, "MARK", None),
    "reload_file": getattr(_auto, "__file__", None),
}
print("@@PROBE_JSON@@" + json.dumps(out, ensure_ascii=False))
'''

# 只触发模式判定、不导入目标模块的探针（用于验证“合并/校验失败”本身）
DECISION_PROBE_TEMPLATE = '''import json

import coco_merge.hook as hook

hook.install()
d = hook.current_decision()
print("@@DECISION_JSON@@" + json.dumps({
    "mode": d.mode,
    "reason": d.reason,
    "details": d.details,
    "event": d.event,
}, ensure_ascii=False))
'''


@dataclass
class Sandbox:
    root: Path
    working: Path
    app_dir: Path
    version: str = "v1"


def _write(path: Path, text: str, eol: str = "\n") -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.replace("\n", eol).encode("utf-8")
    path.write_bytes(data)
    return data


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_sandbox(tmp: Path, conflicting: bool = False, eol: str = "\n") -> Sandbox:
    tmp = Path(tmp)
    root = tmp / "root"
    working = tmp / "working"
    app_dir = tmp / "app"
    version = "v1"

    root.mkdir(parents=True, exist_ok=True)
    working.mkdir(parents=True, exist_ok=True)
    app_dir.mkdir(parents=True, exist_ok=True)

    _write(working / "config.py", CONFIG_TEXT, eol)
    _write(working / "ok" / "__init__.py", "", eol)
    _write(working / "ok" / "device" / "__init__.py", "", eol)
    _write(working / "ok" / "device" / "capture_methods" / "__init__.py", "", eol)
    _write(
        working / "ok" / "device" / "capture_methods" / "update.py",
        CAPTURE_UPDATE_TEXT,
        eol,
    )
    _write(working / "src" / "__init__.py", "", eol)
    _write(working / "src" / "gui" / "__init__.py", "", eol)
    for d in ("src/char", "src/task", "src/combat"):
        (working / d).mkdir(parents=True, exist_ok=True)

    base_dir = root / "versions" / version / "base"
    merged_dir = root / "versions" / version / "merged"
    hashes = {}
    for fullname, rel in TARGETS.items():
        text = TARGET_TEMPLATES[fullname]
        if conflicting:
            text = text.replace('MARK = "upstream"', 'MARK = "conflict"')
        data = _write(working / rel, text, eol)
        if not conflicting:
            hashes[rel] = _sha256(data)
        else:
            hashes[rel] = _sha256(
                TARGET_TEMPLATES[fullname].replace("\n", eol).encode("utf-8")
            )
        _write(base_dir / rel, TARGET_TEMPLATES[fullname], eol)
        _write(merged_dir / rel, TARGET_TEMPLATES[fullname].replace(
            'MARK = "upstream"', 'MARK = "merged"'
        ), eol)

    meta = {
        "upstream_version": version,
        "source": "manual",
        "from_version": None,
        "created": datetime.now(timezone.utc).isoformat(),
        "base_sha256": hashes,
    }
    (root / "versions" / version).mkdir(parents=True, exist_ok=True)
    (root / "versions" / version / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    for rel, text in OVERLAY_TEMPLATES.items():
        _write(root / "overlay" / rel, text, eol)

    (app_dir / "pyappify-package.json").write_text(
        json.dumps({"version": version}), encoding="utf-8"
    )
    state = {
        "working": str(working),
        "app_dir": str(app_dir),
        "active_version": version,
        "disabled": False,
        "mode": "active",
        "last_event": None,
        "acknowledged": False,
        "failed": {},
        "installed": False,
    }
    (root / "state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return Sandbox(root=root, working=working, app_dir=app_dir, version=version)


def run_decision_probe(sb: Sandbox, env: dict | None = None) -> dict:
    """只让 finder 做一次模式判定，不导入目标模块。脚本名用 main.py。"""
    return _run_script(sb, "main.py", DECISION_PROBE_TEMPLATE, "@@DECISION_JSON@@", env)


def run_probe(sb: Sandbox, script_name: str = "main.py", env: dict | None = None) -> dict:
    return _run_script(sb, script_name, PROBE_TEMPLATE, PROBE_SENTINEL, env)


def _run_script(sb: Sandbox, script_name: str, template: str, sentinel: str, env: dict | None) -> dict:
    script = sb.working / script_name
    script.write_text(template, encoding="utf-8")

    child_env = {
        k: v for k, v in os.environ.items() if not k.startswith("COCO_MERGE_")
    }
    child_env.pop("PYTHONHOME", None)
    child_env["COCO_MERGE_ROOT"] = str(sb.root)
    child_env["PYTHONPATH"] = str(RUNTIME)
    child_env["PYTHONIOENCODING"] = "utf-8"
    if env:
        child_env.update(env)

    r = subprocess.run(
        [sys.executable, "-X", "utf8", script_name],
        cwd=str(sb.working),
        env=child_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if r.returncode != 0:
        raise AssertionError(
            f"探针退出码 {r.returncode}\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}"
        )
    for line in reversed(r.stdout.splitlines()):
        if line.startswith(sentinel):
            return json.loads(line[len(sentinel):])
    raise AssertionError(f"探针没有输出 JSON\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")