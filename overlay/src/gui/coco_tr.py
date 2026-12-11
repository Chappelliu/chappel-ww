"""overlay 模块共用的翻译兜底（spec §7.12）。

查找顺序：
1. `og.app.tr(key)`；
2. 结果等于 key 时，按 `og.app.locale.name()` 查 overlay/i18n/<locale>/LC_MESSAGES/ok.mo；
3. 还没有就返回 key。

.mo 用 gettext 加载并缓存。路径按本文件位置定位（overlay/src/gui/coco_tr.py 往上
两级就是 overlay），不依赖 coco_merge.paths，保证 overlay 可以单独 import。
"""

import gettext
from pathlib import Path

from ok import og

OVERLAY_DIR = Path(__file__).resolve().parents[2]
I18N_DIR = OVERLAY_DIR / 'i18n'

_translations = {}


def locale_name():
    """当前语言名（zh_CN 这种）；拿不到返回空串。"""
    app = getattr(og, 'app', None)
    locale = getattr(app, 'locale', None)
    name = getattr(locale, 'name', None)
    if callable(name):
        try:
            return str(name())
        except Exception:
            return ''
    return str(locale or '')


def _translation(locale):
    if locale in _translations:
        return _translations[locale]
    try:
        translation = gettext.translation('ok', localedir=str(I18N_DIR), languages=[locale])
    except Exception:
        translation = None
    _translations[locale] = translation
    return translation


def tr(key):
    app = getattr(og, 'app', None)
    if app is not None:
        try:
            translated = app.tr(key)
        except Exception:
            translated = key
        if translated and translated != key:
            return translated
    locale = locale_name()
    if locale:
        translation = _translation(locale)
        if translation is not None:
            translated = translation.gettext(key)
            if translated:
                return translated
    return key