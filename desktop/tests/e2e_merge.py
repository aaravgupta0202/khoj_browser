"""Dragging a whole window onto the tabs of another, with the messages Windows sends while a window is moved."""
import ctypes
import sys

from PySide6.QtCore import QPoint, QSize
from PySide6.QtGui import QResizeEvent

from driver import drive, serve
from khoj.ui import merge

web = serve()
U = web.base
at = QPoint()


class Pointer:
    """Stands in for the mouse, so that the test leaves the real one alone."""
    pos = staticmethod(lambda: QPoint(at))


def steps(app, check):
    global at
    if sys.platform != "win32":
        return
    merge.QCursor = Pointer
    send = ctypes.windll.user32.SendMessageW
    send.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    area = (ctypes.c_long * 4)()

    def move(win, point):
        global at
        at = point
        r = win.geometry()
        area[:] = [r.left(), r.top(), r.right(), r.bottom()]
        send(int(win.winId()), 0x0216, 0, ctypes.addressof(area))

    w = app.windows[0]
    w.setGeometry(40, 60, 900, 620)
    a = w.new_tab(U + "/two")
    w2 = app.open_window(url=U + "/article")
    w2.setGeometry(420, 200, 900, 620)
    b = w2.new_tab(U + "/long")
    yield lambda: a.title == "Two" and b.title == "Long" and not b.loading
    view, n, m = b.view, len(w.tabs), len(w2.tabs)

    # over the page of the other window nothing happens
    move(w2, w.mapToGlobal(QPoint(w.width() - 200, w.height() - 60)))
    send(int(w2.winId()), 0x0232, 0, 0)
    yield 200
    check("dropping a window over a page leaves both", len(app.windows) == 2 and len(w.tabs) == n)

    strip = w.strip.mapToGlobal(w.strip.rect().center())
    w.raise_()
    move(w2, strip)
    yield 100
    check("the other window shows that it would take the tabs", w2._target is w)
    send(int(w2.winId()), 0x0232, 0, 0)
    yield lambda: len(app.windows) == 1
    check("one window is left, with all the tabs", app.windows == [w] and len(w.tabs) == n + m, [t.url for t in w.tabs])
    check("pages moved without loading again", b.view is view and not b.loading and b.window is w)


    # a small screen: Windows shrinks the window while it is still being made
    from khoj.ui import window
    real = window.adopt
    for size in ((1000, 640), (600, 420)):
        def adopt(widget, size=size):
            widget.resize(*size)
            widget.winId()
            app.qt.sendEvent(widget, QResizeEvent(QSize(*size), QSize(1320, 860)))
            real(widget)
        window.adopt = adopt
        try:
            small = app.open_window()
            ok = True
        except Exception as e:
            small, ok = None, repr(e)[-160:]
        window.adopt = real
        check(f"a window made smaller during its start still opens at {size[0]} px", ok is True, ok)
        if small:
            yield 500
            check("and its toolbar fits", small.slim and small.narrow == (size[0] < 780) and small.address.width() > 100, (small.width(), small.slim, small.narrow, small.address.width()))
            small.close()
            yield 200
    room = w.screen().availableGeometry()
    fresh = app.open_window()
    yield 200
    check("a new window is never larger than the screen", fresh.width() <= room.width() and fresh.height() <= room.height(), (fresh.size(), room))
    fresh.close()
    yield 200

sys.exit(drive(steps))
