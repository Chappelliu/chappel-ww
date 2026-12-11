"""立即重新合并（重新合并.cmd 调这个）。

清掉 state["failed"][当前上游版本]，用和启动时同一套 auto_merge 立即重试，
把过程打印到控制台。成功返回 0，失败返回 1。
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUNTIME = REPO / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from coco_merge import merge as merge_mod  # noqa: E402
from coco_merge import paths  # noqa: E402
from coco_merge import state as state_mod  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help"):
        print("用法：重新合并.cmd（清掉失败记录后立即重试自动合并）")
        return 0

    app = paths.app_dir()
    working = paths.working()
    if app is None or working is None:
        print("找不到 ok-ww 的 working/app_dir，先运行一次安装.cmd。")
        return 1

    try:
        version = state_mod.upstream_version(app)
    except state_mod.StateError as e:
        print(f"读取上游版本失败：{e}")
        return 1

    try:
        st = state_mod.load_state()
    except state_mod.StateError as e:
        print(f"state.json 损坏：{e}")
        return 1

    failed = st.get("failed")
    if isinstance(failed, dict) and version in failed:
        failed.pop(version, None)
        print(f"已清除 {version} 的失败记录")

    try:
        cur_hashes = {
            rel: state_mod.sha256_file(working / rel) for rel in paths.TARGETS.values()
        }
    except OSError as e:
        print(f"读取 working 文件失败：{e}")
        return 1

    print(f"开始合并上游 {version}（working={working}）...")
    result = merge_mod.auto_merge(st, cur_hashes)

    now = datetime.now().isoformat(timespec="seconds")
    from_version = st.get("active_version")
    if result.ok:
        to = Path(result.version_dir).name if result.version_dir else version
        st["active_version"] = to
        st["mode"] = "active"
        event_type = "switched" if result.reason == "switched" else "merged"
        st["last_event"] = {
            "type": event_type,
            "from": from_version,
            "to": to,
            "files": list(result.changed),
            "reason": result.reason,
            "time": now,
        }
        if event_type == "merged":
            st["acknowledged"] = False
    else:
        st["mode"] = "paused"
        st["last_event"] = {
            "type": "paused",
            "from": from_version,
            "to": None,
            "files": list(result.changed),
            "reason": result.reason,
            "time": now,
        }

    try:
        state_mod.save_state(st)
    except Exception as e:
        print(f"写 state.json 失败：{e!r}")
        return 1

    print(f"结果：{'成功' if result.ok else '失败'}（{result.reason}）")
    print(f"改动的文件：{', '.join(result.changed) if result.changed else '无'}")
    if result.log_dir:
        print(f"日志目录：{result.log_dir}")
    if result.details:
        print("详情：")
        print(result.details)
    if result.ok:
        print("请重启 ok-ww 使新版本生效。")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())