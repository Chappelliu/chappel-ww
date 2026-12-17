"""WGC 截图选择修复：给 ok.device.capture_methods.update 打补丁。

根因：ok 启动游戏后第二次选截图方式时沿用已开着的 WGC 会话；加载画面静止时
WGC 不送新帧，1.5 秒后上游关掉它返回 None，于是落到 WGC_HDR。HDR 未开时
WGC_HDR 把白色压暗，所有看白色的判断都失败。

修复两处：
- get_win_graphics_capture 返回 None（非 HDR、窗口还在）时，用 capture_method=None
  新建会话再试一次。新会话会立刻送第一帧。
- 游戏所在显示器确定没开 HDR 时，跳过 WGC_HDR（传去掉它的 config 浅拷贝）。

本模块绝不能让 ok-ww 启动失败：签名对不上就不打补丁；补丁自己的逻辑出错时
记日志并退回原函数行为。原函数抛出的异常照常往外抛。
"""

from __future__ import annotations

import functools
import inspect
import threading

_UPDATE_PARAMS = ["config", "capture_method", "hwnd", "exit_event", "selected_method"]
_GET_PARAMS = ["capture_method", "hwnd", "exit_event", "hdr"]

_UNSET = object()
_skip_log_lock = threading.Lock()
_skip_log_state = _UNSET


def _log(msg: str) -> None:
    """用 hook.log 记日志；延迟导入避免循环导入，自身失败静默。"""
    try:
        from . import hook

        hook.log(msg)
    except BaseException:
        pass


def _reset_skip_log_state() -> None:
    global _skip_log_state
    with _skip_log_lock:
        _skip_log_state = _UNSET


def hdr_state(hwnd_int):
    """游戏窗口所在显示器的 HDR 状态：True 开 / False 关 / None 不确定。"""
    try:
        from ok.util.gpu_driver_settings import _windows_hdr_enabled_state

        enabled, detail = _windows_hdr_enabled_state(hwnd_int or None)
    except Exception:
        return None
    try:
        if enabled:
            return True
        if detail and "enabled=False" in str(detail):
            return False
        return None
    except Exception:
        return None


def _note_hdr_state(state, will_skip: bool) -> None:
    """记录 HDR 状态；仅在第一次跳过或状态变化后再次跳过时记日志。"""
    global _skip_log_state
    should_log = False
    with _skip_log_lock:
        changed = _skip_log_state is _UNSET or _skip_log_state != state
        _skip_log_state = state
        should_log = bool(will_skip and changed)
    if should_log:
        _log("capture_fix: 跳过 WGC_HDR（游戏所在显示器未开启 HDR）")


def _make_get_wrapper(orig):
    @functools.wraps(orig)
    def get_win_graphics_capture(capture_method, hwnd, exit_event, hdr=False):
        result = orig(capture_method, hwnd, exit_event, hdr)
        if result is not None:
            return result
        try:
            if hdr:
                return result
            exists = getattr(hwnd, "exists", False) if hwnd is not None else False
            if not exists:
                return result
        except Exception as e:
            _log(f"capture_fix: WGC 重试前检查失败，退回原结果：{e!r}")
            return result
        retry_result = orig(None, hwnd, exit_event, hdr)
        _log(
            "capture_fix: WGC 首次返回 None，已用新会话重试（capture_method=None）："
            + ("成功" if retry_result is not None else "失败")
        )
        return retry_result

    get_win_graphics_capture._coco_capture_fix_wrapped = True
    get_win_graphics_capture._coco_capture_fix_orig = orig
    return get_win_graphics_capture


def _make_update_wrapper(orig):
    @functools.wraps(orig)
    def update_capture_method(config, capture_method, hwnd, exit_event=None, selected_method=None):
        effective_config = config
        try:
            if selected_method != "WGC_HDR" and isinstance(config, dict):
                methods = config.get("capture_method")
                if isinstance(methods, (list, tuple)) and "WGC_HDR" in methods:
                    if isinstance(hwnd, int) and not isinstance(hwnd, bool):
                        hwnd_int = hwnd
                    else:
                        hwnd_int = getattr(hwnd, "hwnd", None) if hwnd is not None else None
                    state = hdr_state(hwnd_int)
                    will_skip = state is False
                    _note_hdr_state(state, will_skip)
                    if will_skip:
                        new_config = dict(config)
                        new_config["capture_method"] = [
                            m for m in methods if m != "WGC_HDR"
                        ]
                        effective_config = new_config
        except Exception as e:
            _log(f"capture_fix: 跳过 WGC_HDR 判断失败，退回原始 config：{e!r}")
            effective_config = config
        return orig(effective_config, capture_method, hwnd, exit_event, selected_method)

    update_capture_method._coco_capture_fix_wrapped = True
    update_capture_method._coco_capture_fix_orig = orig
    return update_capture_method


def _params_match(fn, expected) -> bool:
    try:
        names = list(inspect.signature(fn).parameters.keys())
    except Exception:
        return False
    return names[: len(expected)] == expected


def apply(module) -> bool:
    """替换 module 里的两个函数；签名对不上或缺函数则不打补丁并返回 False。重复调用幂等。"""
    try:
        orig_update = getattr(module, "update_capture_method", None)
        orig_get = getattr(module, "get_win_graphics_capture", None)
        if orig_update is None or orig_get is None:
            _log("capture_fix: update 模块缺少目标函数，不打补丁")
            return False
        update_wrapped = bool(getattr(orig_update, "_coco_capture_fix_wrapped", False))
        get_wrapped = bool(getattr(orig_get, "_coco_capture_fix_wrapped", False))
        if update_wrapped and get_wrapped:
            return True
        if not _params_match(orig_update, _UPDATE_PARAMS) or not _params_match(
            orig_get, _GET_PARAMS
        ):
            _log("capture_fix: update 模块函数签名与预期不符，不打补丁")
            return False
        if not get_wrapped:
            module.get_win_graphics_capture = _make_get_wrapper(orig_get)
        if not update_wrapped:
            module.update_capture_method = _make_update_wrapper(orig_update)
        try:
            module._coco_capture_fix_applied = True
        except Exception:
            pass
        return True
    except Exception as e:
        _log(f"capture_fix: 打补丁失败：{e!r}")
        return False
