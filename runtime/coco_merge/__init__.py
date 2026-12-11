"""coco-merge 运行时包。

只导出界面需要的 status/acknowledge；导入失败时给安全替身，绝不让 ok-ww 起不来。
"""

try:
    from .hook import acknowledge, status
except BaseException:  # .pth / 界面导入都不允许抛异常

    def status() -> dict:
        return {"mode": "unknown"}

    def acknowledge() -> None:
        return None
