"""角色代码页的外壳（spec §7.5）。

3.8.26 的 MainWindow 对 custom_tabs 里的每一项直接实例化，外面没有 try/except；
页面构造只要抛一次异常，主窗口就起不来。所以登记的是这个外壳：
- 自身只依赖 3.8.26 一定有的 CustomTab / QLabel / 布局；
- 在自己的构造函数里 try/except 地导入并创建真正的 CharacterCodeTab，嵌进布局；
- 失败时显示中文说明（异常摘要 + 两个日志位置），并写完整堆栈到日志。
"""

import traceback

from PySide6.QtWidgets import QLabel, QSizePolicy

from ok.ui.qt.kit.icons import icon
from ok.ui.qt.widget.CustomTab import CustomTab
from src.gui import coco_tr

LOG_DIR_FALLBACK = r"H:\ok-ww\coco-merge\logs"


def _log_dir():
    try:
        from coco_merge import paths

        return str(paths.logs_dir())
    except BaseException:
        return LOG_DIR_FALLBACK


class SafeCharacterCodeTab(CustomTab):
    def __init__(self):
        super().__init__()
        self.inner = None
        self.error_text = ""
        try:
            self._log_status()
            from src.gui.CharacterCodeTab import CharacterCodeTab

            self.inner = CharacterCodeTab()
            # 外壳本身是滚动区，内层也是滚动区：给足高度并允许撑满，避免被压成很矮
            self.inner.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            self.inner.setMinimumHeight(560)
            self.add_widget(self.inner, 1)
            if self.executor is not None:
                self.inner.executor = self.executor
        except BaseException as e:  # noqa: BLE001 页面构造绝不能让主窗口起不来
            self._show_error(e)

    @property
    def executor(self):
        return getattr(self, "_executor", None)

    @executor.setter
    def executor(self, value):
        self._executor = value
        inner = getattr(self, "inner", None)
        if inner is not None:
            inner.executor = value

    def _log_status(self):
        try:
            import coco_merge

            status = coco_merge.status()
            mode = status.get("mode")
            active = status.get("active_version")
            upstream = status.get("upstream_version")
            reason = status.get("reason")
        except BaseException:
            mode, active, upstream, reason = "unknown", None, None, None
        try:
            self.logger.info(
                f"coco-merge: mode={mode} active={active} upstream={upstream} reason={reason}"
            )
        except BaseException:
            pass

    def _show_error(self, error):
        self.inner = None
        log_dir = _log_dir()
        self.error_text = (
            f"角色代码页加载失败：{type(error).__name__}: {error}\n"
            f"详细堆栈见 ok-ww 日志（working\\logs）和 {log_dir}\\hook.log"
        )
        stack = traceback.format_exc()
        try:
            self.logger.exception("coco-merge: CharacterCodeTab 创建失败")
        except BaseException:
            pass
        try:
            from coco_merge import hook

            hook.log(f"CharacterCodeTab 创建失败：\n{stack}")
        except BaseException:
            pass
        try:
            label = QLabel(self.error_text)
            label.setWordWrap(True)
            self.add_widget(label)
        except BaseException:
            pass

    @property
    def name(self):
        return coco_tr.tr("Character Code")

    @property
    def icon(self):
        try:
            return icon("code")
        except BaseException:
            return "code"