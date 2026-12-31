"""Four-way split, gestures, duplicates, whole-page capture, sound menu, archiving, settings for the new features."""
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication

from driver import drive, serve
from khoj.ui.tools import other_browsers

web = serve()
U = web.base


def steps(app, check):
    w = app.windows[0]
    home = w.current
    tabs = [w.new_tab(U + p, activate=False) for p in ("/", "/two", "/article", "/long", "/login")]
    a, b, c, d, e = tabs
    w.activate(a)
    yield lambda: a.title == "One" and not a.loading
    for t in (b, c, d):
        w.open_split(t)
        yield 250
    yield lambda: all(t.title and not t.loading for t in (b, c, d))
    rects = [t.pane.mapTo(w, QPoint(0, 0)) for t in w.shown_tabs]
    check("four tabs share the window", len(w.shown_tabs) == 4 and all(t.pane.isVisible() for t in w.shown_tabs))
    check("four tabs make a grid", len({p.x() for p in rects}) == 2 and len({p.y() for p in rects}) == 2, rects)
    w.open_split(e)
    check("a fifth is refused", len(w.shown_tabs) == 4 and not e.split)
    yield 300
    w.grab().save(str(app.test_root / "split.png"))
    w.run("split_layout")
    yield 200
    check("layout changes to rows", len({t.pane.mapTo(w, QPoint(0, 0)).y() for t in w.shown_tabs}) == 4)
    w.run("split_focus")
    check("next pane takes over", w.current is not a and len(w.shown_tabs) == 4)
    a.view.setFocus()
    yield 200
    check("clicking into a pane selects its tab", w.current is a or not w.isActiveWindow(), w.current.url)
    w.activate(e)
    yield 200
    check("another tab shows alone", e.pane.isVisible() and not a.pane.isVisible())
    w.activate(b)
    yield 200
    check("the split is still there", len(w.shown_tabs) == 4 and a.pane.isVisible() and not e.pane.isVisible())
    saved = w.state()
    check("split is saved with the session", sum(bool(t["split"]) for t in saved["tabs"]) == 4 and saved["splits"])
    w.close_tab(b)
    yield 200
    check("closing one keeps the rest", len(w.shown_tabs) == 3 and w.current in (a, c, d))
    w.leave_split(d)
    check("a tab can leave", not d.split and len(w.shown_tabs) >= 1)
    w.activate(a)
    w.run("split")
    check("split undone", w.shown_tabs == [w.current] and not w.splits)

    # drag a tab onto the right half of the page
    w.activate(a)
    yield 100
    area = w.split
    at = area.mapToGlobal(QPoint(area.width() - 60, area.height() // 2))
    w.strip.dragged_out.emit(e, at)
    check("drop target is shown", w.drop_hint.isVisible() and w.drop_hint.side == "right", w.drop_hint.side)
    w.strip.dropped_out.emit(e, at)
    yield 200
    check("dropping makes a split on that side", w.shown_tabs == [a, e] and not w.drop_hint.isVisible(), [t.url for t in w.shown_tabs])
    w.run("split")

    # gestures
    app.settings.set("web.gestures", True)
    w.activate(a)
    a.load(U + "/two")
    yield lambda: a.title == "Two" and not a.loading
    target = a.view.focusProxy() or a.view

    def mouse(kind, x, y, button, held):
        p = QPointF(x, y)
        QApplication.sendEvent(target, QMouseEvent(kind, p, QPointF(target.mapToGlobal(p.toPoint())), button, held, Qt.KeyboardModifier.NoModifier))
    R, N = Qt.MouseButton.RightButton, Qt.MouseButton.NoButton
    mouse(QEvent.Type.MouseButtonPress, 400, 200, R, R)
    for x in range(390, 200, -10):
        mouse(QEvent.Type.MouseMove, x, 200, N, R)
    check("gesture draws a trail", w.gestures.trail.isVisible())
    mouse(QEvent.Type.MouseButtonRelease, 200, 200, R, N)
    yield lambda: a.title == "One"
    check("drag left goes back", a.title == "One")
    app.settings.set("web.gestures", False)

    # tidy up
    w.new_tab(U + "/two", activate=False), w.new_tab(U + "/two", activate=False)
    yield 600
    w.run("close_duplicates")
    urls = [t.url for t in w.tabs]
    check("duplicates closed", len(urls) == len(set(urls)), urls)

    w.activate(d)
    yield lambda: not d.loading
    w.resize(900, 700)
    yield 500
    size = d.view.size()
    QGuiApplication.clipboard().clear()
    w.run("full_screenshot")
    yield 1600
    shot = QGuiApplication.clipboard().image()
    ratio = w.devicePixelRatioF()
    check("whole page captured", abs(shot.height() / ratio - 3040) < 4, (shot.width(), shot.height(), ratio))
    if not shot.isNull():
        end = shot.pixelColor(20, shot.height() - 10)
        check("including its end", end.red() > 200 and end.green() < 60, end.name())
    check("view is put back", d.view.size() == size)

    w.run("copy_clean_link")
    check("clean address copied", QGuiApplication.clipboard().text() == d.url)
    d.last_active = e.last_active = time.time() - 9 * 3600
    app.settings.set("tabs.archive_hours", 8)
    app._sleep_idle()
    check("unused tab archived, visible one kept", e not in w.tabs and d in w.tabs)
    app.settings.set("tabs.archive_hours", 0)
    w.run("reopen_tab")
    yield 300
    check("archived tab can come back", w.current.url.endswith("/login"), w.current.url)

    found = other_browsers()
    check("finds other browsers", isinstance(found, list), found)
    if found:
        n = w.bars.count()
        w._offered.clear()
        w.offer_other_browser(w.current, "Test")
        check("offers another browser for unplayable media", w.bars.count() == n + 1)
        w.offer_other_browser(w.current, "Test")
        check("but only once", w.bars.count() == n + 1)

    w.open_page("settings", "privacy")
    yield 1200
    out = []
    w.current.page.runJavaScript("document.body.innerText", 0, out.append)
    yield lambda: out
    check("new privacy settings are shown", all(x in out[0] for x in ("Skip redirect trackers", "Blur browser fingerprints", "Gambling sites", "Other filter lists", "Sites I never want")), out[0][:300])
    w.resize(1100, 850)
    yield 500
    w.grab().save(str(app.test_root / "settings.png"))
    import shutil, tempfile, pathlib
    for f in ("split.png", "settings.png"):
        shutil.copy(app.test_root / f, pathlib.Path(tempfile.gettempdir()) / ("khoj-" + f))


drive(steps)
