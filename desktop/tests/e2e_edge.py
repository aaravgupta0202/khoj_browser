"""The Windows engine (Edge WebView2) in tabs, and tabs that move between windows."""
import sys

import driver
from driver import drive, serve

driver.PAGES["/media"] = ("<title>Media</title><body style='background:#0a0;height:3000px'><div class='ad-banner' id='ad_top' style='height:50px'>AD</div><p>needle in a haystack, needle</p>"
                          "<script src='https://www.google-analytics.com/analytics.js' onerror=\"window.ga='blocked'\" onload=\"window.ga='loaded'\"></script>"
                          "<script>window.aac=MediaSource.isTypeSupported('audio/mp4; codecs=\"mp4a.40.2\"');window.n=0;setInterval(()=>n++,50)</script>")
driver.PAGES["/opener"] = "<title>Opener</title><script>window.go=(u,f)=>window.open(u,'',f)</script>"
driver.PAGES["/child"] = "<title>Child</title><script>document.title='opener:'+!!window.opener</script>"
web = serve()
U = web.base
E = U.replace("localhost", "clips.localhost")   # one server under two names: this one opens in the Windows engine


def loaded(t, title):
    return lambda: t.title == title and not t.loading


def steps(app, check):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QGuiApplication
    w = app.windows[0]
    if not app.edge.ready():
        print("ok    skipped: this computer has no WebView2 runtime")
        return
    app.store.set_site("clips.localhost", "engine", "edge")
    check("known video sites are recognised", app.edge.wants("https://www.youtube.com/watch?v=x") and app.edge.wants("https://open.spotify.com/") and not app.edge.wants("https://notyoutube.com/"))
    yield lambda: app.shields.status != "updating"
    a = w.new_tab(U + "/two")
    yield loaded(a, "Two")
    out = []

    def ask(t, code):
        out.clear()
        t.page.runJavaScript(code, 0, out.append)
        return lambda: out
    yield ask(a, f"location.href='{E}/media'")
    yield loaded(a, "Media")
    yield 500
    check("a link to such a site changes engine", a.edge and a.url == E + "/media" and a.view.isVisible(), a.url)
    yield ask(a, "[window.aac, window.ga, getComputedStyle(ad_top).display].join()")
    check("it has the licensed formats, and blocks and hides ads", out[0] == "true,blocked,none", out)
    check("the blocked count shows it", app.shields.page_counts["clips.localhost"] >= 1)
    check("visit is in the history", bool(app.store.one("SELECT 1 FROM history WHERE title='Media'")))
    shot = a.view.grab()
    c = shot.toImage().pixelColor(shot.width() // 2, shot.height() // 2) if not shot.isNull() else None
    check("pictures of the page work", c is not None and c.green() > 120 and c.red() < 60, c and c.name())

    # surfaces of Khoj over it
    w.toast("Over the page")
    yield 300
    at = a.view.mapFrom(w, w.toaster.geometry().center())
    check("a message is not hidden behind the page", not a.view.mask().contains(at) and a.view.mask().contains(QPoint(a.view.width() // 2, 200)))
    w.toaster.hide()
    yield 100
    check("the hole closes again", a.view.mask().contains(at))
    w.run("palette")
    yield 250
    check("the palette is in front, over a picture of the page", not a.view.mask().contains(QPoint(100, 100)) and a.view.shot is not None)
    w.palette_box.close_()
    yield 150
    check("then the live page is back", a.view.shot is None)

    found = []
    a.page.findText("needle", None, lambda r: found.append(r.numberOfMatches()))
    yield lambda: found
    check("find in page", found[0] == 2, found)
    a.page.findText("")
    w.run("zoom_in")
    yield 200
    check("zoom", abs(a.view.zoomFactor() - 1.1) < 0.01, a.view.zoomFactor())
    w.run("zoom_reset")
    w.run("mute_tab")
    yield lambda: a.muted and a.view.core.IsMuted
    w.run("mute_tab")
    QGuiApplication.clipboard().clear()
    w.run("full_screenshot")
    yield lambda: QGuiApplication.clipboard().image().height() > 2500
    yield ask(a, "new Promise(r=>0),1")

    # back and forth between the engines
    check("back is offered", a.can_back)
    w.run("back")
    yield 400
    check("back returns to the page before, in Khoj's engine", not a.edge and a.url.endswith("/two") and a.title == "Two" and a.view.isVisible(), (a.url, a.title))
    yield 300
    a.load(E + "/media")
    yield loaded(a, "Media")
    a.load(U + "/article")
    yield loaded(a, "Story")
    app.settings.set("web.popups", True)
    check("an ordinary address goes back to Khoj's engine", not a.edge)
    w.run("back")
    yield loaded(a, "Media")
    check("and back from there finds the video page again", a.edge)
    w.run("back")
    yield loaded(a, "Two")
    check("and once more the page before that", not a.edge and a.url.endswith("/two"))
    a.load(E + "/media")
    yield loaded(a, "Media")

    yield ask(a, f"go2=document.createElement('a'),go2.href='{E}/opener',document.body.append(go2),go2.click(),1")
    yield loaded(a, "Opener")
    check("links inside the engine have history", a.view.core.CanGoBack)
    n = len(w.tabs)
    yield ask(a, f"go('{E}/child','width=400,height=300')?1:0")
    yield lambda: len(w.tabs) == n + 1
    yield lambda: w.tabs[w.tabs.index(a) + 1].title.startswith("opener")
    check("a sign-in window can talk to the page that opened it", w.current.title == "opener:true", w.current.title)
    w.close_tab(w.current)
    app.settings.set("web.popups", False)
    a.load(U + "/two")
    yield loaded(a, "Two")
    a.load(E + "/popup")
    yield loaded(a, "Pop")
    yield 400
    check("pop-ups nobody asked for stay shut", len(w.tabs) == n)

    # a crash of the page is reported and can be undone
    a.load(E + "/media")
    yield loaded(a, "Media")

    # moving live tabs between windows
    b = w.new_tab(U + "/long")
    yield loaded(b, "Long")
    yield ask(b, "window.kept='yes';scrollTo(0,500);1")
    yield ask(a, "window.kept='yes',n")
    before = out[0]
    w2 = app.open_window()
    yield 400
    w2.resize(1000, 700)
    w2.take_tabs(w, [b])
    yield 500
    check("a tab moves to another window", b in w2.tabs and b not in w.tabs and b.window is w2 and w2.current is b and b.view.isVisible())
    check("which had only a blank tab, so that one goes", len(w2.tabs) == 1, [t.url for t in w2.tabs])
    yield ask(b, "window.kept+scrollY")
    check("without reloading", out[0] == "yes500", out)
    w2.take_tabs(w, [a], 0)
    yield 700
    check("a tab in the Windows engine moves too", w2.tabs[0] is a and a.view.isVisible() and a.view.window() is w2)
    yield ask(a, "window.kept+','+n+','+innerWidth")
    kept = str(out[0]).split(",")
    check("and its page keeps running at the new size", kept[0] == "yes" and int(kept[1]) > before and abs(float(kept[2]) - a.view.width()) < 3, (out, before, a.view.width()))
    shot = a.view.grab().toImage()
    check("and is drawn there", shot.pixelColor(shot.width() // 2, shot.height() // 2).green() > 120)
    gid = w2.add_group("Trip", [a, b])
    w3 = w2.tear_off([b])
    yield 400
    check("a tab can get its own window", w3.tabs == [b] and b.group is None and w2.tabs == [a])
    w2.take_tabs(w3, [b])
    yield 300
    check("an emptied window closes", w3 not in app.windows and len(w2.tabs) == 2)
    w2._join(b, gid)
    w.run("merge_windows")
    yield 400
    check("all windows into one, groups included", app.windows == [w] and {a, b} <= set(w.tabs) and a.group == b.group == gid and w.groups[gid]["name"] == "Trip", w.groups)
    w4 = app.open_window()
    yield 300
    w.showNormal()
    w4.showNormal()
    screen = w.screen().availableGeometry()
    w.resize(760, 560)
    w4.resize(760, 560)
    w.move(screen.topLeft() + QPoint(10, 10))
    w4.move(screen.topLeft() + QPoint(420, 160))
    yield 400
    tip = w.strip.mapToGlobal(QPoint(60, 60))
    c = w4.new_tab(U + "/two")
    yield loaded(c, "Two")
    w4._drag_out(c, tip)
    check("dragging a tab over another window's tabs marks them", w4._target is w and w.drop_hint.isVisible())
    w4._drop_out(c, tip)
    yield 400
    check("dropping it there moves it", c in w.tabs and c.window is w and not w.drop_hint.isVisible())
    away = w4.frameGeometry().bottomRight() + QPoint(60, -100)
    if w4 in app.windows:
        d = w4.new_tab(U + "/two")
        w4._drag_out(d, away)
        w4._drop_out(d, away)
        yield 400
        check("dropping it outside opens a window there", d.window not in (w, w4) and d.window in app.windows)
    private = app.open_window(private=True)
    yield 200
    before = len(w.tabs)
    w.take_tabs(private, list(private.tabs))
    check("private tabs never join a normal window", len(w.tabs) == before and private in app.windows)
    p = private.new_tab(E + "/cookie")
    yield lambda: p.title.startswith("seen:") and not p.loading
    check("private tabs work in the Windows engine", p.edge and p.view.core.Profile.IsInPrivateModeEnabled)
    private.close()

    w.activate(a)
    yield 300
    w.activate(c)
    check("a hidden video tab can sleep", a.sleep() and a.asleep and a.view is None)
    w.activate(a)
    yield loaded(a, "Media")
    check("and wakes up", a.edge)

    # cookies come along once
    jar = app.cookies(app.profile(False, "main"))
    store = [t for t in w.tabs if t is c][0]
    app.store.set_site("clips.localhost", "engine", "khoj")
    yield lambda: a.view and a.view.core and a.view.core.DocumentTitle == "Media"      # really awake, not just its remembered title
    app.store.set_kv("edge.moved", [])
    c.load(E + "/cookie")
    yield lambda: c.title.startswith("seen:")
    yield lambda: any(k.domain() == "clips.localhost" for k in jar.items.values())
    app.store.set_site("clips.localhost", "engine", "edge")
    d = w.new_tab(E + "/cookie")
    yield lambda: d.title.startswith("seen:")
    check("a login made in Khoj's engine still counts", d.title == "seen:who=me", d.title)
    app.edge.delete_host("clips.localhost")
    yield 400
    d.view.reload()
    yield 700
    check("deleting a site's cookies works there as well", d.title == "seen:", d.title)

    d.load(E + "/file.bin")
    yield lambda: app.store.one("SELECT 1 FROM downloads WHERE state='done'")
    row = app.store.one("SELECT * FROM downloads WHERE state='done'")
    import os
    check("downloads arrive in Khoj's list and folder", os.path.getsize(row["path"]) == 3_000_000 and str(app.test_root) in row["path"], row["path"])
    check("nothing was logged as an error", not [x for x in app.test_logs if x.startswith("edge")], app.test_logs[:4])


sys.exit(drive(steps, limit=75))
