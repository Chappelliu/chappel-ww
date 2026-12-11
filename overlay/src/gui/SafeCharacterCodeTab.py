"""角色代码页的外壳（spec §7.5）。

3.8.26 的 MainWindow 对 custom_tabs 里的每一项直接实例化，外面没有 try/except；
页面构造只要抛一次异常，主窗口就起不来。所以登记的是这个外壳：
- 自身只依赖 3.8.26 一定有的 CustomTab / QLabel / 布局；
- 在自己的构造函数里 try/except 地导入并创建真正的 CharacterCodeTab，嵌进布局；
- 失败时显示中文说明（异常摘要 + 日志位置），并写完整堆栈到日志。
"""

from PySide6.QtWidgets import QLabel, QVBoxLayout

from ok.ui.qt.kit.icons import icon
from ok.ui.qt.widget.CustomTab import CustomTab
from src.gui import coco_tr

LOG_DIR = r"H:\ok-ww\coco-merge\logs"


class SafeCharacterCodeTab(CustomTab):
    def __init__(self):
        super().__init__()
        self.inner = None
        self.error_text = ""
        try:
            self._log_status()
            from src.gui.CharacterCodeTab import CharacterCodeTab

            self.inner = CharacterCodeTab()
            self.add_widget(self.inner)
        except BaseException as e:  # noqa: BLE001 页面构造绝不能让主窗口起不来
            self._show_error(e)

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
        self.error_text = (
            f"角色代码页加载失败：{type(error).__name__}: {error}\n"
            f"详细堆栈见日志：{LOG_DIR}"
        )
        try:
            self.logger.exception("coco-merge: CharacterCodeTab 创建失败")
        except BaseException:
            pass
        try:
            label = QLabel(self.error_text, self)
            label.setWordWrap(True)
            layout = QVBoxLayout(self)
            layout.addWidget(label)
        except BaseException:
            pass

    @property
    def name(self):
        return coco_tr.tr("Character Code")

    @property
    def icon(self):
        return icon("code")