"""启动钩子：import finder、模式判定、config 追加（spec §7.3–§7.6）。

设计要点：
- `install()` 只往 `sys.meta_path` 最前面插一个 finder，不读任何文件；重复调用无副作用。
- `find_spec` 第一步只做字符串判断（config / TARGETS / capture 模块 / 以 "src." 开头），
  其余模块立即返回 None，不碰文件系统，也不读 state。capture 模块的修复与
  active/paused 无关：它在 `_in_decision()` 判断之前处理，不触发模式判定。
- 本进程是不是 ok-ww、working 在哪、overlay 索引、模式判定都只在第一次需要时算一次
  并缓存；state.json 每个进程只读一次（除非 decide() 要写回）。
- 判定、建 overlay 索引本身会触发 import，这些 import 又会进 find_spec。用一个
  线程局部的「正在判定」标记让它们直接返回 None，避免递归；用 RLock 串行化判定。
- find_spec 整体包在 try/except 里：任何异常记日志并返回 None，交回正常导入。
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import importlib.util
import os
import sys
import threading
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import paths
from . import state as state_mod

PathFinder = importlib.machinery.PathFinder

# 和 paths.TARGETS 共用（顺序固定）
TARGETS = paths.TARGETS

CONFIG_MODULE = "config"
CAPTURE_MODULE = "ok.device.capture_methods.update"


@dataclass
class Decision:
    mode: str  # "active" / "paused"
    version_dir: Path | None
    reason: str
    event: dict | None = None
    details: str = ""


# 自动合并（Task 4 接上 merge.auto_merge）。失败时退回暂停，绝不影响启动。
def try_auto_merge(st: dict, cur_hashes: dict[str, str]) -> "Decision":
    """在传进来的 st 上原地记录结果（只改 failed/active_version/acknowledged），
    把 last_event 放进 decision.event；不调用 save_state。
    """
    from . import merge as merge_mod

    current = st.get("active_version")
    try:
        result = merge_mod.auto_merge(st, cur_hashes)
    except BaseException as e:
        log(f"auto_merge 出错：{e!r}")
        return Decision("paused", None, "git_error")

    now = datetime.now().isoformat(timespec="seconds")
    if result.ok:
        to = Path(result.version_dir).name if result.version_dir else None
        event_type = "switched" if result.reason == "switched" else "merged"
        st["active_version"] = to
        if event_type == "merged":
            st["acknowledged"] = False
        event = {
            "type": event_type,
            "from": current,
            "to": to,
            "files": list(result.changed),
            "reason": result.reason,
            "time": now,
        }
        return Decision("active", result.version_dir, result.reason, event=event)

    event = {
        "type": "paused",
        "from": current,
        "to": None,
        "files": list(result.changed),
        "reason": result.reason,
        "time": now,
    }
    return Decision("paused", None, result.reason, event=event, details=result.details[:4000])


# ---------------------------------------------------------------------------
# 日志

_log_lock = threading.Lock()


def log(msg: str) -> None:
    """追加到 logs/hook.log；自身吞掉所有异常。"""
    try:
        line = f"{datetime.now().isoformat(timespec='seconds')} [{os.getpid()}] {msg}\n"
        with _log_lock:
            logs = paths.logs_dir()
            logs.mkdir(parents=True, exist_ok=True)
            with open(logs / "hook.log", "a", encoding="utf-8", newline="\n") as f:
                f.write(line)
    except BaseException:
        pass


# ---------------------------------------------------------------------------
# 进程判定

_argv_cache_lock = threading.Lock()
_argv_cache_value: str | None = None  # None = 还没算过（argv0 也可能是空串）
_argv_cache_result: bool = False


def _reset_argv_cache() -> None:
    global _argv_cache_value
    with _argv_cache_lock:
        _argv_cache_value = None


def _norm(path: str | os.PathLike) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def is_ok_ww_process() -> bool:
    """设了 COCO_MERGE_FORCE_VERSION，或者 sys.argv[0] 是 working 下的 main*.py。

    结果按 sys.argv[0] 的值缓存，argv 变了重新算。
    """
    global _argv_cache_value, _argv_cache_result
    try:
        if paths.force_version_dir() is not None:
            return True
        argv0 = sys.argv[0] if sys.argv else ""
        with _argv_cache_lock:
            if _argv_cache_value is not None and _argv_cache_value == argv0:
                return _argv_cache_result
        result = False
        working = cached_working()
        if argv0 and working is not None:
            target = _norm(Path(os.getcwd()) / argv0)
            for name in ("main.py", "main_debug.py"):
                if target == _norm(working / name):
                    result = True
                    break
        with _argv_cache_lock:
            _argv_cache_value = argv0
            _argv_cache_result = result
        return result
    except BaseException as e:  # 绝不抛出
        log(f"is_ok_ww_process 出错：{e!r}")
        return False


# ---------------------------------------------------------------------------
# 模式判定


_decision_lock = threading.RLock()
_decision: Decision | None = None
_tls = threading.local()


def _in_decision() -> bool:
    return getattr(_tls, "busy", False)


class _DecisionGuard:
    def __enter__(self):
        self._prev = getattr(_tls, "busy", False)
        _tls.busy = True
        return self

    def __exit__(self, *exc):
        _tls.busy = self._prev
        return False


def _hash_targets(working: Path) -> dict[str, str]:
    hashes = {}
    for rel in TARGETS.values():
        hashes[rel] = state_mod.sha256_file(working / rel)
    return hashes


def decide() -> Decision:
    """spec §7.6 第 1–4 步。整个函数不抛异常。"""
    try:
        forced = paths.force_version_dir()
        if forced is not None:
            # 校验子进程 / 测试用：直接启用，不写 state.json
            return Decision("active", Path(forced), "forced")

        working = cached_working()
        if working is None:
            return Decision("paused", None, "no_working")

        st = state_mod.load_state()
        if st.get("disabled"):
            decision = Decision("paused", None, "disabled")
        else:
            try:
                cur_hashes = _hash_targets(working)
            except OSError as e:
                return Decision("paused", None, f"error: {type(e).__name__}")
            active = st.get("active_version")
            version_dir = paths.versions_dir() / active if active else None
            base_hashes = None
            if version_dir is not None:
                try:
                    base_hashes = state_mod.read_meta(version_dir).get("base_sha256")
                except state_mod.StateError:
                    base_hashes = None
            if base_hashes and dict(base_hashes) == cur_hashes:
                decision = Decision("active", version_dir, "base_match")
            else:
                decision = _guarded_call(try_auto_merge, st, cur_hashes)
                if not isinstance(decision, Decision):
                    decision = Decision("paused", None, "error: merge")

        _record_decision(st, decision)
        version = Path(decision.version_dir).name if decision.version_dir else None
        log(f"decision: mode={decision.mode} version={version} reason={decision.reason}")
        return decision
    except BaseException as e:
        log(f"decide 出错：{e!r}\n{traceback.format_exc()}")
        return Decision("paused", None, f"error: {type(e).__name__}")


def _guarded_call(fn, *args):
    with _DecisionGuard():
        return fn(*args)


def _record_decision(st: dict, decision: Decision) -> None:
    """把 mode 和 last_event 写回 state.json。失败只记日志。

    - decision.event 不为 None：写入它（try_auto_merge 的 merged/switched/paused）。
    - 否则暂停：写通用 paused；启用：不动 last_event。
    """
    try:
        if not st:
            st = state_mod.load_state()
        st["mode"] = decision.mode
        if decision.event is not None:
            st["last_event"] = dict(decision.event)
        elif decision.mode == "active":
            if decision.version_dir is not None:
                st["active_version"] = Path(decision.version_dir).name
        else:
            st["last_event"] = {
                "type": "paused",
                "reason": decision.reason,
                "time": datetime.now().isoformat(timespec="seconds"),
            }
        state_mod.save_state(st)
    except BaseException as e:
        log(f"写 state.json 失败：{e!r}")


_NOT_OK_WW = Decision("paused", None, "not_ok_ww_process")


def current_decision() -> Decision:
    """每个进程只算一次（加锁缓存）。

    非 ok-ww 进程（更新器等）直接返回不写 state 的暂停决策：这些进程里
    finder 本来就不生效，绝不能因为读了 status 就去判定、写 state.json。

    decide() 整体包在 _DecisionGuard 里：判定期间同一线程再触发 src.* /
    config 的导入时，find_spec 会看到标记直接返回 None，不会重入 decide()。
    """
    global _decision
    if _decision is not None:
        return _decision
    with _decision_lock:
        if _decision is None:
            if is_ok_ww_process():
                with _DecisionGuard():
                    _decision = decide()
            else:
                _decision = _NOT_OK_WW
        return _decision


def _reset_decision_cache() -> None:
    global _decision
    with _decision_lock:
        _decision = None


def _reset_caches() -> None:
    """清掉本进程的全部永久缓存（只在测试里用）。"""
    global _decision
    with _decision_lock:
        _decision = None
    _forever_cache.clear()
    _reset_argv_cache()


# ---------------------------------------------------------------------------
# config 追加


def _append_entry(lst: list, entry: list) -> None:
    if list(entry) in lst:
        return
    lst.append(list(entry))


def patch_config(config: dict, mode: str) -> None:
    """按 spec §7.5 追加登记项；幂等。"""
    if not isinstance(config, dict):
        return
    tabs = config.get("custom_tabs")
    if not isinstance(tabs, list):
        tabs = []
        config["custom_tabs"] = tabs
    _append_entry(tabs, paths.TAB_ENTRY)

    triggers = config.get("trigger_tasks")
    if not isinstance(triggers, list):
        triggers = []
        config["trigger_tasks"] = triggers
    if mode == "active":
        _append_entry(triggers, paths.FSTART_ENTRY)


class _PostExecLoaderWrapper(importlib.abc.Loader):
    """执行真实模块，然后回调 callback(module)。回调失败只记日志，不影响导入。"""

    def __init__(self, inner, callback):
        self._inner = inner
        self._callback = callback

    def create_module(self, spec):
        return self._inner.create_module(spec)

    def exec_module(self, module):
        self._inner.exec_module(module)
        try:
            self._callback(module)
        except BaseException as e:
            log(f"模块执行后回调失败：{e!r}")

    def __getattr__(self, name):
        return getattr(self._inner, name)


def _config_after_exec(module, mode: str) -> None:
    try:
        cfg = getattr(module, "config", None)
        if isinstance(cfg, dict):
            patch_config(cfg, mode)
    except BaseException as e:
        log(f"config 追加登记项失败：{e!r}")


class _ConfigLoaderWrapper(_PostExecLoaderWrapper):
    """执行真实的 config.py，然后追加登记项。"""

    def __init__(self, inner, mode: str):
        self._mode = mode
        super().__init__(inner, lambda module: _config_after_exec(module, mode))


def _capture_after_exec(module) -> None:
    from . import capture_fix

    if capture_fix.apply(module):
        log("capture_fix: 已应用到 ok.device.capture_methods.update")


class _CaptureLoaderWrapper(_PostExecLoaderWrapper):
    """执行真实的 capture update 模块，然后打 WGC/HDR 补丁。"""

    def __init__(self, inner):
        super().__init__(inner, _capture_after_exec)


# ---------------------------------------------------------------------------
# finder 需要的缓存：working 判定、overlay 索引

def _module_under_working(module, working: Path) -> bool:
    """src 包的 __path__ 是否就是这个 working 的 src（overlay 只在这种进程里生效）。"""
    try:
        mod_paths = getattr(module, "__path__", None)
        if mod_paths is None:
            return False
        want = _norm(working / "src")
        return any(_norm(p) == want for p in mod_paths)
    except BaseException:
        return False


_forever_cache = {}


def _cached(key, factory):
    if key in _forever_cache:
        return _forever_cache[key]
    value = factory()
    _forever_cache[key] = value
    return value


def cached_working() -> Path | None:
    """本进程的 working：第一次取到之后就固定，不再读 state.json。"""
    return _cached(("working",), paths.working)


def _overlay_index(working: Path) -> dict[str, dict]:
    """扫描 overlay/src/**/*.py 得到 {fullname: {"file", "is_pkg"}}。

    不包括 overlay/src/__init__.py 本身。
    """
    index = {}
    base = paths.overlay_dir() / "src"
    if not base.is_dir() or working is None:
        return index
    working_src = working / "src"
    for path in base.rglob("*.py"):
        rel = path.relative_to(base)
        parts = list(rel.parts)
        if parts[-1] == "__init__.py":
            parts = parts[:-1]
            is_pkg = True
            if not parts:
                continue  # overlay/src/__init__.py：不能替换 working 的 src 包
        else:
            parts[-1] = parts[-1][:-3]
            is_pkg = False
        fullname = "src." + ".".join(parts)
        index[fullname] = {"file": path, "is_pkg": is_pkg}
        # working 里也有同名模块：记一条警告（索引只建一次，所以只记一次）
        shadow = working_src.joinpath(*parts)
        if is_pkg:
            shadow_candidates = [shadow / "__init__.py", shadow]
        else:
            shadow_candidates = [shadow.with_suffix(".py"), shadow]
        if any(c.exists() for c in shadow_candidates):
            log(f"警告：{fullname} 在 working 里也存在同名模块，仍使用 overlay 的版本")
    return index


# ---------------------------------------------------------------------------
# finder


class CocoFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        # 第一步：只做字符串判断，不碰文件系统、不读 state
        is_config = fullname == CONFIG_MODULE
        is_capture = fullname == CAPTURE_MODULE
        is_target = fullname in TARGETS
        if not (is_config or is_capture or is_target or fullname.startswith("src.")):
            return None
        if is_capture:
            # 截图修复与 active/paused 无关：只看是不是 ok-ww 进程，
            # 放在 _in_decision() 之前，也不调用 current_decision()。
            try:
                if not is_ok_ww_process():
                    return None
                return self._capture_spec(fullname, path)
            except BaseException as e:
                log(f"find_spec({fullname}) 出错，交回正常导入：{e!r}")
                return None
        if _in_decision():
            return None
        try:
            # is_ok_ww_process 自己按 argv[0] 缓存，这里不再包一层永久缓存
            if not is_ok_ww_process():
                return None
            decision = _cached(("decision",), current_decision)
            if is_config:
                return self._config_spec(fullname, decision)
            if is_target:
                return self._target_spec(fullname, path, decision)
            return self._overlay_spec(fullname)
        except BaseException as e:
            log(f"find_spec({fullname}) 出错，交回正常导入：{e!r}")
            return None

    # --- 目标模块 ---------------------------------------------------------

    def _target_spec(self, fullname, path, decision: Decision):
        if decision.mode != "active" or decision.version_dir is None:
            return None
        working = cached_working()
        if working is None:
            return None
        # 导入 src.char.CharFactory 之前一定已经导入了 src.char，path 就是它的
        # __path__；用它做正常查找，确认结果确实来自 working（spec §7.4）。
        real = PathFinder.find_spec(fullname, path)
        origin = getattr(real, "origin", None) if real is not None else None
        if not origin or not _norm(origin).startswith(_norm(working) + os.sep):
            log(f"目标模块 {fullname} 的正常查找结果不在 working 下，放行：{origin}")
            return None
        merged = Path(decision.version_dir) / "merged" / TARGETS[fullname]
        if not merged.is_file():
            log(f"合并版缺少文件 {merged}，放行上游版本")
            return None
        return importlib.util.spec_from_file_location(fullname, str(merged))

    # --- config -----------------------------------------------------------

    def _config_spec(self, fullname, decision: Decision):
        working = cached_working()
        if working is None:
            return None
        real = PathFinder.find_spec(fullname, None)
        origin = getattr(real, "origin", None) if real is not None else None
        if not origin or _norm(origin) != _norm(working / "config.py"):
            return None
        if real.loader is None:
            return None
        # 沿用真实 spec：origin、__file__、cached 都保持原样，只换 loader
        real.loader = _ConfigLoaderWrapper(real.loader, decision.mode)
        return real

    # --- capture 修复 -----------------------------------------------------

    def _capture_spec(self, fullname, path):
        working = cached_working()
        if working is None:
            return None
        real = PathFinder.find_spec(fullname, path)
        origin = getattr(real, "origin", None) if real is not None else None
        if not origin or not _norm(origin).startswith(_norm(working) + os.sep):
            return None
        if real.loader is None:
            return None
        # 沿用真实 spec：origin、__file__、cached 都保持原样，只换 loader
        real.loader = _CaptureLoaderWrapper(real.loader)
        return real

    # --- overlay ----------------------------------------------------------

    def _overlay_spec(self, fullname):
        working = cached_working()
        if working is None:
            return None
        src = sys.modules.get("src")
        if src is None or not _module_under_working(src, working):
            return None
        index = _cached(("overlay",), lambda: _overlay_index(working))
        entry = index.get(fullname)
        if entry is None:
            return None
        file = Path(entry["file"])
        if entry["is_pkg"]:
            return importlib.util.spec_from_file_location(
                fullname, str(file), submodule_search_locations=[str(file.parent)]
            )
        return importlib.util.spec_from_file_location(fullname, str(file))


# 本进程里已经插进去的 finder
_installed: list = []


def install() -> None:
    """把 CocoFinder() 插到 sys.meta_path[0]；重复调用无副作用。"""
    try:
        if _installed and _installed[0] in sys.meta_path:
            return
        finder = CocoFinder()
        sys.meta_path.insert(0, finder)
        _installed[:] = [finder]
    except BaseException as e:
        log(f"install 出错：{e!r}")


# ---------------------------------------------------------------------------
# 对外状态


def _status_upstream_version() -> str | None:
    try:
        app = paths.app_dir()
        if app is None:
            return None
        return state_mod.upstream_version(app)
    except BaseException:
        return None


def status() -> dict:
    try:
        decision = current_decision()
    except BaseException:
        decision = Decision("paused", None, "error")
    try:
        st = state_mod.load_state()
    except BaseException:
        st = {}
    active = st.get("active_version")
    if decision.mode == "active" and decision.version_dir is not None:
        active = Path(decision.version_dir).name
    return {
        "mode": decision.mode,
        "active_version": active,
        "upstream_version": _status_upstream_version(),
        "last_event": st.get("last_event"),
        "acknowledged": bool(st.get("acknowledged")),
        "reason": decision.reason,
    }


def acknowledge() -> None:
    try:
        st = state_mod.load_state()
        st["acknowledged"] = True
        state_mod.save_state(st)
    except BaseException as e:
        log(f"acknowledge 出错：{e!r}")