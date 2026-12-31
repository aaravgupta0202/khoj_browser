"""Tabs, groups, split view, sleep, workspaces, private windows, session restore."""
import sys

from PySide6.QtCore import QPointF

from driver import drive, serve

web = serve()
U = web.base


def loaded(t, title):
    return lambda: t.title == title and not t.loading


def steps(app, check):
    w = app.windows[0]
    first = w.current
    a = w.new_tab(U + "/")
    check("plain words go to the default search engine", app.settings.resolve("kite string").startswith("https://duckduckgo.com/"))
    yield loaded(a, "One")
    check("address bar shows the page", w.address.text() == U, w.address.text())
    check("history records the visit", bool(app.store.one("SELECT 1 FROM history WHERE title='One'")))
    b = w.new_tab(U + "/two", after=a)
    yield loaded(b, "Two")
    check("new tab opens beside its parent", w.tabs == [first, a, b])

    w.close_tab(b)
    check("closing selects a neighbour", w.current is a)
    w.run("reopen_tab")
    yield 600
    check("reopen restores address and place", w.current.url.endswith("/two") and w.tabs.index(w.current) == 2)
    b = w.current

    w.run("pin_tab")
    check("pin shows first in the strip", b.pinned and w.strip_order()[0] is b)
    w.run("pin_tab")
    gid = w.add_group("Work", [a, b])
    check("group holds both tabs", a.group == b.group == gid)
    w.activate(w.tabs[min(w.tabs.index(a), w.tabs.index(b))])
    w.open_page("history")
    order = w.tabs.index(w.current)
    check("a browser page opens below the group, not inside it", w.current.group is None and order > max(w.tabs.index(a), w.tabs.index(b)))
    w.close_tab(w.current)
    w.activate(b)
    w._toggle_group(w.groups[gid])
    check("collapsed group hides all but the current tab", a not in w.strip_order() and b in w.strip_order())
    w._toggle_group(w.groups[gid])

    w._reorder(b, w.visible_tabs().index(a))
    check("drag reorder", w.tabs.index(b) < w.tabs.index(a))

    w.activate(a)
    w.open_split(b)
    yield 300
    check("split shows two pages", a.pane.isVisible() and b.pane.isVisible() and min(a.pane.width(), b.pane.width()) > 250,
          (a.pane.width(), b.pane.width()))
    w.run("split")
    check("split closes", not b.pane.isVisible())
    yield 300
    check("background tab sleeps", b.sleep())
    yield 400
    check("sleeping tab is discarded", b.asleep)
    w.activate(b)
    yield loaded(b, "Two")
    check("waking reloads it", not b.asleep)

    # an isolated workspace has its own cookies
    c = w.new_tab(U + "/cookie")
    yield lambda: c.title.startswith("seen:")
    c.view.reload()
    yield lambda: c.title == "seen:who=me"
    app.workspaces.append({"id": "iso", "name": "Second", "icon": "code", "isolated": True})
    app.workspaces_changed()
    w.set_workspace("iso")
    yield 300
    check("workspace switch hides other tabs", len(w.visible_tabs()) == 1 and len(w.tabs) > 3)
    d = w.new_tab(U + "/cookie")
    yield lambda: d.title.startswith("seen:")
    check("isolated workspace starts signed out", d.title == "seen:", d.title)
    w.set_workspace("main")
    check("returns to the last tab there", w.current is c)

    p = app.open_window(private=True)
    before = app.store.one("SELECT count(*) n FROM visits")["n"]
    e = p.new_tab(U + "/cookie")
    yield lambda: e.title.startswith("seen:")
    yield 300
    check("private window has no cookies", e.title == "seen:", e.title)
    check("private window leaves no history", app.store.one("SELECT count(*) n FROM visits")["n"] == before)
    p.close()
    yield 700
    check("private profile is dropped", app._private is None)

    w.address.setFocus()
    w.address.setText("12*(3+4)")
    w.address.refresh()
    check("address bar calculates", w.address.rows.rows[0]["title"] == "= 84")
    w.address.setText("tw")
    w.address.refresh()
    check("address bar finds open tabs", any(r.get("tab") is b for r in w.address.rows.rows))
    w.focus_page()
    w.run("palette")
    tall = w.palette_box.card.height()
    w.palette_box.input.setText("tw")
    w.palette_box.input.refresh()
    w.palette_box.rows.set_rows(w.palette_box.rows.rows[:2])
    check("command palette shrinks with its results", w.palette_box.card.height() < tall and w.palette_box.card.height() < 180, w.palette_box.card.height())
    w.palette_box.close_()
    w.run("new_tab")
    w.open_page("bookmarks")
    check("address follows a page opened from a new tab", w.address.text().startswith("khoj://bookmarks"), w.address.text())
    w.close_tab(w.current)
    for layout in ("horizontal", "vertical"):
        app.settings.set("layout.tabs", layout)
        yield 250
        check(f"{layout} layout keeps the page visible", w.current.pane.isVisible() and w.current.pane.height() > 400)
    app.save_session()
    s = app.store.kv("session")
    check("session saved with workspaces and groups", len(s) == 1 and any(t["ws"] == "iso" for t in s[0]["tabs"]) and gid in s[0]["groups"])
    n = len(w.tabs)
    w2 = app.open_window(state=s[0])
    check("restored tabs stay unloaded until used", len(w2.tabs) == n and sum(t.view is not None for t in w2.tabs) == 1)
    yield 300
    w2.close()
    yield 200
    check("closing one window keeps the other", len(app.windows) == 1)
    app.delete_workspace(app.workspace("iso"))
    yield 200
    check("deleting a workspace closes its tabs", all(t.workspace == "main" for t in w.tabs) and len(app.workspaces) == 1)


    # more tabs than fit: the new tab button stays in view and the chosen tab is never under it
    many = [w.new_tab("khoj://notes", activate=False) for _ in range(40)]
    for layout in ("horizontal", "vertical"):
        app.settings.set("layout.tabs", layout)
        yield 300
        w.activate(many[-1])
        yield 900
        strip = w.strip
        end = QPointF(strip.width() - 12, strip.height() / 2) if layout == "horizontal" else QPointF(60, strip.height() - 12)
        hit = strip.hit(end)
        check(f"with many tabs, the new tab button stays in view ({layout})", hit and hit[0] == "new", hit)
        r = next(r for _, o, r in strip._items if o is many[-1])
        gap = strip._plus().left() - (r.right() - strip._scroll) if layout == "horizontal" else strip._plus().top() - (r.bottom() - strip._scroll)
        check(f"and the last tab can be seen whole ({layout})", gap >= 0, gap)

sys.exit(drive(steps))
