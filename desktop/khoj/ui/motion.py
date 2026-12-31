"""Animation for the browser's own surfaces.

One rule: a web page is never resized frame by frame, because sites lay themselves out again at every step. Layout
changes happen at once, underneath a picture of the old state that fades away.
"""
import sys

import shiboken6
from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QRect, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QDialog, QGraphicsOpacityEffect, QMenu, QToolButton, QWidget

FAST, NORMAL = 130, 190
OUT = QEasingCurve.Type.OutCubic
allowed = True          # follows the "Animations" setting


def system_allows():
    """Windows' own "Animation effects" switch."""
    if sys.platform != "win32":
        return True
    import ctypes
    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


def configure(setting):
    global allowed
    allowed = bool(setting) and system_allows()


def run(owner, step, done=None, ms=NORMAL, start=0.0, end=1.0, curve=OUT):
    """Call step(value) from start to end. Without animations it jumps straight to the end."""
    if not allowed:
        step(end)
        if done:
            done()
        return None
    a = QVariantAnimation(owner)
    a.setDuration(ms)
    a.setStartValue(float(start))
    a.setEndValue(float(end))
    a.setEasingCurve(curve)
    a.valueChanged.connect(step)
    if done:
        a.finished.connect(done)
    a.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)
    return a


def _stop(w):
    old = getattr(w, "_motion", None)
    w._motion = None
    if old and shiboken6.isValid(old):
        old.blockSignals(True)
        old.stop()


def appear(w, rise=8, ms=NORMAL):
    """Fade a floating widget in while it settles into place. Call after move() and show()."""
    _stop(w)
    if not allowed:
        w.setGraphicsEffect(None)
        return
    home, effect = w.pos(), QGraphicsOpacityEffect(w)
    effect.setOpacity(0)
    w.setGraphicsEffect(effect)

    def step(v):
        if shiboken6.isValid(effect):
            effect.setOpacity(v)
            w.move(home + QPoint(0, round(rise * (1 - v))))

    def done():
        w._motion = None
        w.move(home)
        w.setGraphicsEffect(None)
    w.move(home + QPoint(0, rise))
    w._motion = run(w, step, done, ms)


def vanish(w, done=None, ms=FAST):
    """Fade a floating widget out, then hide it."""
    _stop(w)

    def end():
        w._motion = None
        w.hide()
        w.setGraphicsEffect(None)
        if done:
            done()
    if not allowed or not w.isVisible():
        end()
        return
    effect = QGraphicsOpacityEffect(w)
    w.setGraphicsEffect(effect)
    w._motion = run(w, lambda v: shiboken6.isValid(effect) and effect.setOpacity(v), end, ms, 1.0, 0.0)


class Veil(QWidget):
    """A picture of how part of the window just looked, fading out over how it looks now."""
    def __init__(self, window):
        super().__init__(window)
        self.shot, self.alpha, self._motion = None, 0.0, None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def cover(self, rect, ms=NORMAL):
        """Take the picture now; the fade starts once the change that follows has been drawn."""
        window = self.parentWidget()
        if not allowed or not window.isVisible() or window.isMinimized() or rect.width() < 40 or rect.height() < 40:
            return
        _stop(self)
        self.hide()
        self.lay(window.grab(rect), rect, ms)

    def lay(self, shot, rect, ms=NORMAL):
        if not allowed or shot.isNull():
            return
        _stop(self)
        self.shot, self.alpha = shot, 1.0
        self.setGeometry(rect)
        self.show()
        self.raise_()
        QTimer.singleShot(16, self, lambda: self._fade(ms))

    def _fade(self, ms):
        _stop(self)
        if self.shot:
            self._motion = run(self, self._step, self._end, ms, 1.0, 0.0, QEasingCurve.Type.InOutQuad)

    def _step(self, v):
        self.alpha = v
        self.update()

    def _end(self):
        self.shot = self._motion = None
        self.hide()

    def paintEvent(self, e):
        if self.shot:
            q = QPainter(self)
            q.setOpacity(self.alpha)
            q.drawPixmap(0, 0, self.shot)


class IconButton(QToolButton):
    """A toolbar button whose highlight fades and whose icon gives a little when pressed."""
    def __init__(self):
        super().__init__()
        self.glow, self.push, self._timer = 0.0, 0.0, QTimer(self, interval=15)
        self._timer.timeout.connect(self._tick)

    def event(self, e):
        if e.type() in (QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.EnabledChange):
            self._timer.start()
        return super().event(e)

    def _tick(self):
        want = (float(self.isEnabled() and (self.underMouse() or self.isChecked())), float(self.isDown()))
        rate = 0.3 if allowed else 1.0
        moved = [b if abs(b - a) < 0.03 else a + (b - a) * rate for a, b in zip((self.glow, self.push), want)]
        self.glow, self.push = moved
        if tuple(moved) == want:
            self._timer.stop()
        self.update()

    def paintEvent(self, e):
        window = self.window()
        p = getattr(window, "palette_", None)
        if p is None or self.toolButtonStyle() != Qt.ToolButtonStyle.ToolButtonIconOnly:
            super().paintEvent(e)
            return
        from .tabstrip import tint
        q = QPainter(self)
        q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        q.setPen(Qt.PenStyle.NoPen)
        radius = max(4, p["radius"] - 4)
        strength = max(self.glow, 1.0 if self.isChecked() else 0.0)
        close = self.objectName() == "winclose"
        if strength:
            q.setBrush(tint("#d13438", int(255 * strength)) if close else tint(p["text"], int((34 if self.isChecked() else 22) * strength + 14 * self.push)))
            q.drawRoundedRect(self.rect(), radius, radius)
        if self.hasFocus():
            q.setPen(p["accent"])
            q.setBrush(Qt.BrushStyle.NoBrush)
            q.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), radius, radius)
        size = self.iconSize()
        q.translate(self.width() / 2, self.height() / 2)
        scale = 1 - 0.12 * self.push
        q.scale(scale, scale)
        pm = self.icon().pixmap(size, self.devicePixelRatioF())
        q.drawPixmap(QRect(-size.width() // 2, -size.height() // 2, size.width(), size.height()), pm)


def _menu_opens(window):
    from .edge import take_keyboard         # not at the top: edge needs the theme first
    if hasattr(window, "cutouts"):
        take_keyboard(window)


class Surfaces(QObject):
    """Every menu and dialog gets rounded corners and a short fade, wherever it was made."""
    def __init__(self, qt):
        super().__init__(qt)
        qt.installEventFilter(self)

    def eventFilter(self, obj, e):
        kind = e.type()
        if kind == QEvent.Type.Polish and isinstance(obj, QMenu):
            obj.setWindowFlags(obj.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
            obj.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        elif kind == QEvent.Type.Show and isinstance(obj, QMenu) and obj.parentWidget():
            _menu_opens(obj.parentWidget().window())
        if kind == QEvent.Type.Show and allowed and obj.isWidgetType() and obj.isWindow() and (isinstance(obj, (QMenu, QDialog)) or obj.objectName() == "popup"):
            obj.setWindowOpacity(0)
            run(obj, obj.setWindowOpacity, ms=FAST)
        return False
