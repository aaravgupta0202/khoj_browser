"""Custom window frame that keeps native Windows behaviour: snapping, resizing, shadows and animations."""
import sys

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import QWidget

from . import theme

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.GetWindow.argtypes, user32.GetWindow.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    user32.GetTopWindow.argtypes, user32.GetTopWindow.restype = [wintypes.HWND], wintypes.HWND
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]

    def window_below(widget, at, among):
        """Which of these windows is seen at this point once `widget` is taken away. None if another program covers it."""
        handles = {int(w.winId()): w for w in among}
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        if not widget.cursor().pos() == at:         # not where the pointer is: work it out from Qt's coordinates
            return next((w for w in among if w.frameGeometry().contains(at)), None)
        hwnd, own, cloaked = user32.GetTopWindow(None), int(widget.winId()), ctypes.c_int()
        while hwnd:
            r = wintypes.RECT()
            if hwnd != own and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                if r.left <= point.x < r.right and r.top <= point.y < r.bottom:
                    ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
                    see_through = user32.GetWindowLongPtrW(hwnd, -20) & 0x20
                    if hwnd in handles:
                        return handles[hwnd]
                    if not cloaked.value and not see_through:
                        return None
            hwnd = user32.GetWindow(hwnd, 2)
        return None

    def adopt(widget):
        """Give a frameless window the style bits Windows needs for snap, shadow and maximise."""
        hwnd = int(widget.winId())
        style = user32.GetWindowLongPtrW(hwnd, -16)
        user32.SetWindowLongPtrW(hwnd, -16, style | 0x00C00000 | 0x00040000 | 0x00020000 | 0x00010000)
        user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0020)

    def handle(widget, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x0216:                                   # WM_MOVING: the window follows the pointer
            widget.window_moving()
        elif msg.message == 0x0232:                                 # WM_EXITSIZEMOVE; joining another window has to wait until this message is done
            QTimer.singleShot(0, widget.window_dropped)
        if msg.message == 0x0083 and msg.wParam:                    # WM_NCCALCSIZE: no native frame
            if user32.IsZoomed(msg.hWnd) and not widget.isFullScreen():
                rect = wintypes.RECT.from_address(msg.lParam)
                pad = user32.GetSystemMetrics(32) + user32.GetSystemMetrics(92)
                rect.left += pad
                rect.right -= pad
                rect.top += pad
                rect.bottom -= pad
            return 0
        if msg.message == 0x0084 and not user32.IsZoomed(msg.hWnd) and not widget.isFullScreen():   # WM_NCHITTEST
            x, y = ctypes.c_short(msg.lParam & 0xFFFF).value, ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
            r = wintypes.RECT()
            user32.GetWindowRect(msg.hWnd, ctypes.byref(r))
            edge = round(6 * widget.devicePixelRatioF())
            col = 0 if x < r.left + edge else 2 if x >= r.right - edge else 1
            row = 0 if y < r.top + edge else 2 if y >= r.bottom - edge else 1
            return ((13, 12, 14), (10, None, 11), (16, 15, 17))[row][col]
        return None
else:
    def window_below(widget, at, among):
        return next((w for w in among if w.frameGeometry().contains(at)), None)

    def adopt(widget):
        pass

    def handle(widget, message):
        return None


class DragArea(QWidget):
    """Empty parts of the toolbar and sidebar move the window."""
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        w = self.window()
        w.showNormal() if w.isMaximized() else w.showMaximized()


class Corners(QWidget):
    """Rounds the web content by painting the window backdrop over its four corners."""
    def __init__(self, window, target):
        super().__init__(window)
        self.win, self.target, self.radius = window, target, 12
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        target.installEventFilter(self)

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show):
            self.sync()
        return False

    def sync(self):
        rect = self.target.rect().translated(self.target.mapTo(self.win, self.target.rect().topLeft()))
        self.setGeometry(rect)
        r = self.radius
        w, h = self.width(), self.height()
        mask = QRegion()
        for x, y in ((0, 0), (w - r, 0), (0, h - r), (w - r, h - r)):
            mask += QRegion(x, y, r, r)
        self.setVisible(r > 0 and not self.win.isFullScreen())
        self.setMask(mask)
        self.raise_()

    def paintEvent(self, e):
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        hole = QPainterPath()
        hole.addRoundedRect(QRectF(self.rect()), self.radius, self.radius)
        brush = theme.paint_backdrop(q, self.win.palette_, self.win.size())
        offset = QPointF(self.pos())
        q.translate(-offset)
        q.fillPath(path.subtracted(hole).translated(offset), brush)
