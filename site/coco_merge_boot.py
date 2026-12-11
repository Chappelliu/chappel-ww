# coco-merge 启动钩子；由 安装.cmd 生成，请不要手工修改。
# 整个文件包在 try/except BaseException 里：任何错误都只写日志，绝不向 ok-ww 抛出。
try:
    import os
    import sys

    _COCO_MERGE_ROOT = r"__COCO_MERGE_ROOT__"

    if os.path.isdir(_COCO_MERGE_ROOT):
        _runtime = os.path.join(_COCO_MERGE_ROOT, "runtime")
        if _runtime not in sys.path:
            sys.path.append(_runtime)
        import coco_merge.hook

        coco_merge.hook.install()
except BaseException:
    try:
        import os
        import traceback

        _root = r"__COCO_MERGE_ROOT__"
        if os.path.isdir(_root):
            _logs = os.path.join(_root, "logs")
            os.makedirs(_logs, exist_ok=True)
            with open(os.path.join(_logs, "boot.log"), "a", encoding="utf-8") as _log:
                _log.write(traceback.format_exc() + "\n")
    except BaseException:
        pass