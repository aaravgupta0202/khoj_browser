"""Tab groups, picking several tabs, sessions, bookmark folders, and that animations always settle."""
import json
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from driver import drive, serve
from khoj.core import services
from khoj.ui import motion
from khoj.ui.collect import site_name

web = serve()
U = web.base


def steps(app, check):
    w, store, api = app.windows[0], app.store, app.api
    api.private = False
    app.shields._off.add("localhost")
    tabs = [w.new_tab(U + f"/two?{i}", activate=False) for i in range(6)]
    yield lambda: all(t.title == "Two" and not t.loading for t in tabs)
    a, b, c, d, e, f = tabs

    # groups
    check("site names", [site_name(h) for h in ("docs.google.com", "bbc.co.uk", "localhost", "news.ycombinator.com")] == ["Google", "Bbc", "Localhost", "Ycombinator"])
    w.run("group_by_site")
    g = next(iter(w.groups.values()))
    check("tabs of one site are grouped", len(w.members(g)) == 6 and g["name"] == "Localhost", g)
    w.run("collapse_groups")
    check("all groups collapse", g["collapsed"] and a not in w.strip_order())
    w.run("collapse_groups")
    before = len(w.tabs)
    w.save_group(g, close=True)
    yield 300
    saved = store.kv("saved_groups")
    check("save and close keeps the tabs for later", len(w.tabs) == before - 6 and len(saved) == 1 and len(saved[0]["tabs"]) == 6, (len(w.tabs), saved))
    w.open_saved_group(saved[0]["id"])
    yield 500
    again = next(x for x in w.groups.values() if x["name"] == "Localhost")
    members = w.members(again)
    check("a saved group opens as a group", len(members) == 6 and again["color"] == g["color"])
    check("only its first tab loads", sum(t.view is not None for t in members) == 1, [t.view is not None for t in members])
    w.save_group(again)
    check("saving it again replaces the old copy", len(store.kv("saved_groups")) == 1)
    a, b, c, d, e, f = members

    # picking several
    w.activate(a)
    yield 400
    spot = lambda t: next(r for k, o, r in w.strip._items if o is t).center().toPoint() - QPoint(0, int(w.strip._scroll))
    left, no = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mouseClick(w.strip, left, Qt.KeyboardModifier.ControlModifier, spot(c))
    check("Ctrl+click picks a tab without opening it", w.strip.marked == [a, c] and w.current is a)
    QTest.mouseClick(w.strip, left, Qt.KeyboardModifier.ShiftModifier, spot(d))
    check("Shift+click picks a run", w.picked(b) == [a, b, c, d], [t.url for t in w.strip.marked])
    check("an action outside the picked tabs stays single", w.picked(f) == [f])
    w.close_tab(c)
    yield 250
    check("closing a picked tab drops it", w.strip.marked == [a, b, d])
    QTest.mouseClick(w.strip, left, no, spot(f))
    check("a plain click clears the choice", not w.strip.marked and w.current is f)
    a.name = "My name"
    w.activate(a)
    yield lambda: not a.loading
    check("a renamed tab keeps its name", a.title == "My name" and a.to_dict()["name"] == "My name")
    row = store.one("SELECT title FROM history WHERE url=?", a.url)
    check("and history keeps the real title", row["title"] == "Two", row)

    # sessions
    w.save_session_as("Work")
    w.save_session_as("Work")
    s = store.kv("sessions")
    check("a session is saved once per name", len(s) == 1 and len(s[0]["windows"][0]["tabs"]) == len([t for t in w.tabs if t.url]))
    api.do_session_open(s[0]["id"])
    yield 700
    check("a session opens in its own window with its groups", len(app.windows) == 2 and len(app.windows[1].tabs) == len(w.tabs) and app.windows[1].groups)
    app.windows[1].close()
    yield 400

    # bookmarks and folders
    names = [f"https://{x}.example/" for x in "abcdef"]
    for i, u in enumerate(names):
        store.add_bookmark(u, f"Page {i}", ["", "Work", "Work/Docs", "Work/Docs", "Home", ""][i], "t1" if i == 1 else "")
    paths = lambda: store.folder_paths()
    folder = lambda i: store.bookmark(names[i])["folder"]
    check("folders include their parents", paths() == ["Home", "Work", "Work/Docs"], paths())
    api.do_folder_save("Empty / Inner ")
    check("an empty folder can exist, tidied", "Empty/Inner" in paths(), paths())
    api.do_folder_save("Job", old="Work", color="#3f8ee0")
    check("renaming takes everything along", folder(1) == "Job" and folder(2) == "Job/Docs" and store.folder_color("Job") == "#3f8ee0" and "Work" not in paths(), paths())
    try:
        api.do_folder_save("Job/Docs/Job", old="Job")
        check("a folder cannot go inside itself", False)
    except ValueError:
        check("a folder cannot go inside itself", folder(1) == "Job")
    api.do_folder_save("Home", old="Job/Docs")
    check("moving onto another folder merges them", folder(2) == folder(3) == folder(4) == "Home" and "Job/Docs" not in paths())
    r = api.do_folder_delete("Home", keep=False)
    check("a folder can go with its contents", not store.bookmark(names[2]) and len(r["rows"]) == 3)
    api.do_bookmark_restore(**r)
    check("and undo brings back all of it", folder(2) == "Home" and "Home" in paths() and len(store.bookmarks()) == 6)
    r = api.do_folder_delete("Home", keep=True)
    check("or its bookmarks can stay", folder(2) == "" and "Home" not in paths())
    api.do_bookmark_restore(**r)
    check("undo works there too", folder(2) == "Home")
    store.add_bookmark(names[1], "Page 1", "Job")
    check("saving again does not wipe tags", store.bookmark(names[1])["tags"] == "t1")
    store.add_bookmark("https://www.a.example/?utm_source=x#top", "Twin")
    check("duplicates are found in spite of tracking tags", len(api.do_bookmarks_check()["twins"]) == 1)
    odd = "A&B <b>%_'\" / ../ ünï 😀"
    api.do_folder_save(odd)
    api.do_bookmarks_move([store.bookmark(names[5])["id"]], odd)
    check("strange folder names survive", folder(5) == store.clean_path(odd) and folder(5) in paths(), folder(5))
    app.settings.set("layout.bookmarks_bar", True)
    for i in range(40):
        store.add_bookmark(f"https://many{i}.example/", f"Many bookmarks {i}")
    app.bookmarks_changed()
    yield 300
    texts = [w.marks_row.itemAt(i).widget().text() for i in range(w.marks_row.count()) if w.marks_row.itemAt(i).widget()]
    check("a full bar ends in a More menu and never widens the window", texts[-1] == "More" and w.marks.sizeHint().width() <= w.width(), (texts[-2:], w.marks.sizeHint().width(), w.width()))
    app.settings.set("layout.bookmarks_bar", False)

    w.activate(a)
    w.run("bookmark")
    yield 300
    card = w.mark_card
    check("bookmarking shows a card", card.isVisible() and store.bookmark(a.url))
    card.folder.setCurrentText("Brand new/One")
    card.close()
    yield 200
    check("a folder typed there is created", store.bookmark(a.url)["folder"] == "Brand new/One")
    n = len(w.tabs)
    api.do_bookmarks_open([store.bookmark(u)["id"] for u in names[2:5]], "Home")
    yield 200
    check("a folder opens as a tab group", len(w.tabs) == n + 3 and any(x["name"] == "Home" for x in w.groups.values()))

    # the pages themselves
    out = []
    for name in ("bookmarks", "tabs"):
        w.open_page(name)
        t = w.current
        yield lambda: not t.loading and t.title.lower() == name
        want = ("Brand new", "Job", "New folder") if name == "bookmarks" else ("Saved groups", "Sessions", "Work", "Recently closed")
        for _ in range(20):         # until the page has drawn itself
            yield 200
            out.clear()
            t.page.runJavaScript("document.getElementById('app').innerText", 0, out.append)
            yield lambda: out
            if all(x in out[0] for x in want):
                break
        yield 400
        check(f"khoj://{name} lists everything", all(x in out[0] for x in want), out[0][:200])
        w.grab().save(str(Path(tempfile.gettempdir()) / f"khoj-{name}.png"))

    store.add_bookmark("http://192.168.1.1/reboot", "Router")
    asked = []
    real, services.dead_links = services.dead_links, lambda links: asked.extend(u for _, u in links) or []
    api.do_bookmarks_check(web=True)
    yield lambda: asked
    services.dead_links = real
    check("the dead link check leaves the home network alone", not any("192.168" in u or "localhost" in u for u in asked) and names[0] in asked)

    # private windows
    p = app.open_window(private=True, url=U + "/two?private")
    yield 700
    api.private = True
    seen = json.dumps(api.do_tabs())
    check("a private window sees only itself", "private" in seen and "sessions\": []" in seen and "?0" not in seen)
    api.private = False
    seen = json.dumps(api.do_tabs())
    check("and is never listed elsewhere", "?private" not in seen)
    p.save_session_as("x")
    check("nor saved in a session", "?private" not in json.dumps(store.kv("sessions")))
    p.close()
    yield 400

    # animations must settle, whatever happens meanwhile
    check("animations are on", motion.allowed or not motion.system_allows())
    many = [w.lazy_tab(U + f"/two?m{i}", f"Tab {i}") for i in range(150)]
    began = time.perf_counter()
    w.refresh_tabs()
    took = time.perf_counter() - began
    check("150 tabs lay out quickly", took < 0.1, took)
    for i in range(12):
        w.activate(tabs_ := w.tabs[i % 5])
        w.toast(f"note {i}")
        w.palette_box.open_()
        w.palette_box.close_()
        yield 15
    for t in many:
        w.close_tab(t)
    yield 1500
    check("nothing is left half way", not w.veil.isVisible() and not w.strip._ghosts and w.toaster.graphicsEffect() is None and w.palette_box.card.graphicsEffect() is None
          and not w.strip._anim.isActive(), (w.veil.isVisible(), len(w.strip._ghosts), w.strip._anim.isActive()))
    app.settings.set("look.motion", False)
    yield 300
    t = w.new_tab(U + "/two")
    w.toast("still")
    check("with animations off everything is instant", not w.veil.isVisible() and w.toaster.graphicsEffect() is None
          and w.strip._pos[("tab", id(t))].height() > 20)
    w.close_tab(t)
    check("and nothing lingers", not w.strip._ghosts)


sys.exit(drive(steps, limit=55))
