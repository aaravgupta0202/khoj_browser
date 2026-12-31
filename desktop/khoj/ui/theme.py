"""One palette drives both the Qt chrome and the khoj:// pages."""
import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).resolve().parent.parent / "assets"

PRESETS = [
    {"name": "Dusk", "accent": "#7c6af7", "a": "#2b2350", "b": "#15343f"},
    {"name": "Saffron", "accent": "#e8892b", "a": "#4a2413", "b": "#3b1330"},
    {"name": "Monsoon", "accent": "#2f9ec4", "a": "#12303f", "b": "#1d2a4d"},
    {"name": "Neem", "accent": "#4f9d5d", "a": "#16352a", "b": "#2e3317"},
    {"name": "Gulmohar", "accent": "#e0524d", "a": "#4a1a24", "b": "#46280f"},
    {"name": "Jamun", "accent": "#c25bb0", "a": "#3a1840", "b": "#1f1d4d"},
    {"name": "Slate", "accent": "#7d8ba1", "a": "#232a33", "b": "#1b2027"},
    {"name": "Ink", "accent": "#d9d9de", "a": "#0e0e10", "b": "#0e0e10"},
]


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * t) for x, y in
                    ((a.red(), b.red()), (a.green(), b.green()), (a.blue(), b.blue()))))


def luminance(c):
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    c = QColor(c)
    return 0.2126 * lin(c.red()) + 0.7152 * lin(c.green()) + 0.0722 * lin(c.blue())


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def rgba(c, alpha):
    c = QColor(c)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def pastel(c):
    """The light-mode version of a dark tint: same hue, pale, still clearly coloured."""
    h, s, _, _ = QColor(c).getHslF()
    return QColor.fromHslF(max(h, 0), min(s * 1.2, 0.75), 0.86)


def build(settings, private=False):
    mode = settings["look.mode"]
    if mode == "system":
        mode = "light" if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light else "dark"
    if private:
        mode = "dark"
    dark = mode == "dark"
    accent = QColor(settings["look.accent"])
    if not accent.isValid():
        accent = QColor("#7c6af7")
    strength = settings["look.tint_strength"] / 100
    base = QColor("#131316" if dark else "#f3f3f5")
    tints = ("#2a1f3d", "#101014") if private else (settings["look.tint_a"], settings["look.tint_b"])
    if dark:
        a, b = (mix(base, t, strength) for t in tints)
    else:       # the same hue, washed out
        a, b = (mix(base, pastel(t), strength) for t in tints)
    text = QColor("#f2f2f5" if dark else "#1b1b20")
    page = QColor("#18181c" if dark else "#fbfbfc")
    # accent used as text or icon colour must stay readable on the page background
    accent_text = QColor(accent)
    for _ in range(12):
        if contrast(accent_text, page) >= 4.5:
            break
        accent_text = mix(accent_text, "#ffffff" if dark else "#000000", 0.15)
    return {
        "dark": dark, "a": a, "b": b, "text": text, "page": page,
        "muted": mix(text, page, 0.36), "accent": accent, "accent_text": accent_text,
        "on_accent": QColor("#ffffff" if contrast("#ffffff", accent) >= 3.6 else "#121214"),
        "card": QColor("#212126" if dark else "#ffffff"),
        "raised": QColor("#2a2a30" if dark else "#ffffff"),
        "line": rgba(text, 0.10), "hover": rgba(text, 0.08), "press": rgba(text, 0.14),
        "field": rgba("#000000" if dark else "#ffffff", 0.24 if dark else 0.75),
        "danger": QColor("#ff7b72" if dark else "#c22f2a"), "good": QColor("#63c58a" if dark else "#1d7a45"),
        "warn": QColor("#e5b454" if dark else "#8a5a00"),
        "radius": settings["look.radius"], "font": settings["look.font_size"],
        "row": {"compact": 30, "cozy": 36, "roomy": 42}.get(settings["look.density"], 36),
        "motion": settings["look.motion"],
    }


def css_variables(p):
    names = ("text", "page", "muted", "accent", "accent_text", "on_accent", "card", "raised", "danger", "good", "warn", "a", "b")
    out = [f"--{n.replace('_', '-')}:{p[n].name()}" for n in names]
    out += [f"--{n}:{p[n]}" for n in ("line", "hover", "press")]
    out += [f"--radius:{p['radius']}px", f"--font:{p['font'] + 1}px", f"--row:{p['row']}px",
            f"color-scheme:{'dark' if p['dark'] else 'light'}"]
    css = ":root{" + ";".join(out) + "}"
    if not p["motion"]:
        css += "*,*::before,*::after{animation:none!important;transition:none!important}"
    return css


def font_family():
    return '"Segoe UI Variable Text","Segoe UI","SF Pro Text","Inter","Noto Sans",sans-serif'


def qss(p):
    r = p["radius"]
    small = max(4, r - 4)
    return f"""
* {{ font-family: {font_family()}; font-size: {p['font']}px; color: {p['text'].name()}; outline: none; }}
QToolTip {{ background: {p['raised'].name()}; color: {p['text'].name()}; border: 1px solid {p['line']}; padding: 5px 8px; }}
QToolButton {{ background: transparent; border: none; border-radius: {small}px; padding: 0; }}
QToolButton:hover {{ background: {p['hover']}; }}
QToolButton:pressed, QToolButton:checked {{ background: {p['press']}; }}
QToolButton:focus, QPushButton:focus {{ border: 1px solid {p['accent'].name()}; }}
QToolButton#winclose:hover {{ background: #d13438; }}
QLineEdit {{ background: {p['field']}; border: 1px solid {p['line']}; border-radius: {small}px; padding: 0 10px;
  min-height: {p['row'] - 4}px; selection-background-color: {p['accent'].name()}; selection-color: {p['on_accent'].name()}; }}
QLineEdit:focus {{ border: 1px solid {p['accent'].name()}; background: {p['card'].name()}; }}
QPushButton {{ background: {p['hover']}; border: 1px solid {p['line']}; border-radius: {small}px; padding: 5px 14px; min-height: 20px; }}
QPushButton:hover {{ background: {p['press']}; }}
QPushButton#primary {{ background: {p['accent'].name()}; color: {p['on_accent'].name()}; border-color: transparent; }}
QPushButton#danger {{ color: {p['danger'].name()}; }}
QFrame#popup, QDialog {{ background: {p['raised'].name()}; border: 1px solid {p['line']}; border-radius: {r}px; }}
QDialog {{ border-radius: 0; }}
QFrame#infobar {{ background: {p['raised'].name()}; border: 1px solid {p['line']}; border-radius: {r}px; }}
QLabel {{ background: transparent; }}
QLabel#muted {{ color: {p['muted'].name()}; }}
QLabel#title {{ font-size: {p['font'] + 3}px; font-weight: 600; }}
QMenu {{ background: {p['raised'].name()}; border: 1px solid {p['line']}; padding: 6px; }}
QMenu::item {{ padding: 6px 28px 6px 12px; border-radius: {small}px; }}
QMenu::item:selected {{ background: {p['press']}; }}
QMenu::item:disabled {{ color: {p['muted'].name()}; }}
QMenu::separator {{ height: 1px; background: {p['line']}; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 8px; }}
QCheckBox {{ spacing: 8px; }}
QPlainTextEdit {{ background: {p['field']}; border: 1px solid {p['line']}; border-radius: {small}px; padding: 6px;
  font-family: "Cascadia Code", Consolas, Menlo, monospace; }}
QSplitter::handle {{ background: transparent; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: {p['press']}; border-radius: 5px; min-height: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; width: 0; }}
QListWidget {{ background: transparent; border: none; }}
QComboBox {{ background: {p['field']}; border: 1px solid {p['line']}; border-radius: {small}px; padding: 4px 10px; }}
QComboBox QAbstractItemView {{ background: {p['raised'].name()}; selection-background-color: {p['press']}; }}
"""


def paint_backdrop(painter, palette, window_size):
    g = QLinearGradient(0, 0, window_size.width() * 0.6, window_size.height())
    g.setColorAt(0, palette["a"])
    g.setColorAt(1, palette["b"])
    return g


@lru_cache(maxsize=2048)
def pixmap(name, color, size=18, ratio=2.0):
    path = ASSETS / "icons" / f"{name}.svg"
    px = QPixmap(round(size * ratio), round(size * ratio))
    px.fill(Qt.GlobalColor.transparent)
    if path.exists():
        svg = re.sub(r"<!--.*?-->", "", path.read_text("utf8")).replace("currentColor", color)
        painter = QPainter(px)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(px.rect()))
        painter.end()
    px.setDevicePixelRatio(ratio)
    return px


def icon(name, color, size=18):
    return QIcon(pixmap(name, QColor(color).name(), size))


_legible = {}


def legible(ico, dark):
    """A site's icon, on a small plate if it would vanish against the window: a black logo in dark mode, a white one in light mode."""
    if ico is None or ico.isNull():
        return ico
    key = (ico.cacheKey(), dark)
    if key not in _legible:
        small = ico.pixmap(16, 16).toImage()
        tones = sorted(luminance(c) for y in range(small.height()) for x in range(small.width()) if (c := small.pixelColor(x, y)).alpha() > 100)
        lost = tones and (tones[int(len(tones) * 0.9)] < 0.08 if dark else tones[int(len(tones) * 0.1)] > 0.85)
        if lost:
            out = QPixmap(64, 64)
            out.fill(Qt.GlobalColor.transparent)
            q = QPainter(out)
            q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor("#ffffff" if dark else "#2a2a30"))
            q.drawRoundedRect(out.rect(), 16, 16)
            q.drawPixmap(9, 9, ico.pixmap(64, 64).scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            q.end()
        if len(_legible) > 600:
            _legible.clear()
        _legible[key] = QIcon(out) if lost else ico
    return _legible[key]


def brand(name):
    path = ASSETS / "brand" / f"{name}.png"
    if not path.exists():
        return QIcon()
    # some of these logos have opaque white corners, so clip them to a rounded tile
    src = QPixmap(str(path)).scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(src.size())
    out.fill(Qt.GlobalColor.transparent)
    q = QPainter(out)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(out.rect(), 24, 24)
    q.setClipPath(clip)
    q.drawPixmap(0, 0, src)
    q.end()
    return QIcon(out)
