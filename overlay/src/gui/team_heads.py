"""角色头像绘制（从 coco-ww 的 EndgameTab.py 抽出，不引入 EndgameTab 的其他内容）。

行为与 coco EndgameTab 里的同名函数一致：按屏幕缩放倍率画 128x128 原图，
漂泊者带形态角标，三头像按号位排成一条。头像目录相对于 cwd（working）的
assets/char_heads。
"""

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPen, QPixmap

from src.char.BaseChar import Elements
from src.endgame.characters import ROVER

HEAD_FOLDER = Path('assets') / 'char_heads'
HEAD_SIZE = 56
TEAM_HEAD_SIZE = 32
TEAM_HEAD_GAP = 2
# 漂泊者形态角标: 元素色圆点 + 一个字
ELEMENT_COLORS = {
    Elements.SPECTRO: '#D9A520', Elements.WIND: '#2FA67A', Elements.HAVOC: '#B4306A', Elements.ELECTRIC: '#8457E0',
}
ROVER_BADGES = {Elements.SPECTRO: '光', Elements.WIND: '风', Elements.HAVOC: '暗', Elements.ELECTRIC: '雷'}

_pixmap_cache = {}
_icon_cache = {}


def screen_ratio(widget=None):
    """头像按这个倍率画: 所有屏幕里最大的缩放倍率(拖到别的屏也清楚), 至少 1。"""
    ratio = 1.0
    app = QGuiApplication.instance()
    if app is not None:
        ratio = max(ratio, float(app.devicePixelRatio()))
    if widget is not None:
        ratio = max(ratio, float(widget.devicePixelRatioF()))
    return ratio


def head_pixmap(class_name, size=HEAD_SIZE, ratio=1.0, rover_form=None):
    """size 是逻辑像素: 按 ratio 倍的物理像素从 128x128 原图缩下来再标上倍率, 高缩放屏上不会被放大发糊。"""
    key = (class_name, size, round(ratio, 3), rover_form)
    cached = _pixmap_cache.get(key)
    if cached is not None:
        return cached
    physical = max(1, round(size * ratio))
    source = QPixmap(str(HEAD_FOLDER / f'{class_name}.png'))
    if source.isNull():
        pixmap = QPixmap(physical, physical)
        pixmap.fill(Qt.GlobalColor.gray)
    else:
        pixmap = source.scaled(physical, physical, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
    pixmap.setDevicePixelRatio(ratio)
    if rover_form in ROVER_BADGES:
        _draw_rover_badge(pixmap, size, rover_form)
    _pixmap_cache[key] = pixmap
    return pixmap


def _draw_rover_badge(pixmap, size, form):
    """漂泊者形态: 右下角一个元素色圆点写「光/风/暗/雷」(坐标是逻辑像素, 画在带倍率的图上)。"""
    diameter = max(12.0, size * 0.42)
    rect = QRectF(size - diameter, size - diameter, diameter, diameter).adjusted(0.5, 0.5, -0.5, -0.5)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setPen(QPen(QColor('white'), max(1.0, size / 40)))
    painter.setBrush(QColor(ELEMENT_COLORS[form]))
    painter.drawEllipse(rect)
    font = painter.font()
    font.setPixelSize(max(8, round(diameter * 0.6)))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, ROVER_BADGES[form])
    painter.end()


def team_strip(members, rover_form=None, ratio=1.0, size=TEAM_HEAD_SIZE):
    """三个头像按号位排成一条(带倍率的图)。"""
    width = size * 3 + TEAM_HEAD_GAP * 2
    strip = QPixmap(max(1, round(width * ratio)), max(1, round(size * ratio)))
    strip.setDevicePixelRatio(ratio)
    strip.fill(Qt.GlobalColor.transparent)
    painter = QPainter(strip)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    for index, name in enumerate(members):
        head = head_pixmap(name, size, ratio, rover_form if name == ROVER else None)
        painter.drawPixmap(QPointF(index * (size + TEAM_HEAD_GAP), 0), head)
    painter.end()
    return strip