"""Opens every khoj:// page, checks for script errors, and exercises the page API."""
import sys
from pathlib import Path

from driver import drive, serve

web = serve()
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
LOOK = dict(a.split("=", 1) for a in sys.argv[2:])


def seed(store):
    import time
    now = time.time()
    for i, (u, t) in enumerate([("https://en.wikipedia.org/wiki/Kite", "Kite - Wikipedia"), ("https://github.com/qt/qtwebengine", "qtwebengine"),
                                ("https://www.bbc.com/news", "BBC News"), ("https://developer.mozilla.org/en-US/", "MDN Web Docs")]):
        for k in range(1, 6 - i):
            store.visit(u, t, ts=now - k * 90000 * (i + 1))
        store.add_bookmark(u, t, ["", "Work/Qt", "News", "Work"][i], ["", "code", "", "code, docs"][i])
    store.run("INSERT INTO reading VALUES(?,?,?,0)", "https://example.com/a", "A long read", now)
    store.run("INSERT INTO notes(body,updated) VALUES('Buy kite string',?)", now)
    store.run("INSERT INTO downloads(url,path,mime,size,state,error,started) VALUES('https://e.com/s.exe','C:/nope/s.exe','',10,'interrupted','Network failed',?)", now)


def steps(app, check):
    w = app.windows[0]
    app.vault.save("https://example.com", "me", "password")
    app.vault.save("https://example.org", "me", "password")
    app.settings.set("home.city", {"name": "Ahmedabad", "lat": 23.03, "lon": 72.58})
    yield lambda: app.shields.status != "updating"
    yield 1500
    if SHOTS:
        SHOTS.mkdir(exist_ok=True, parents=True)
        yield 1500
        w.grab().save(str(SHOTS / "newtab.png"))
    names = "settings tabs history bookmarks downloads privacy security passwords extensions tasks reading profiles flags welcome".split()
    for name in names:
        w.open_page(name)
        t = w.current
        yield lambda: not t.loading and t.title not in ("Khoj", "")
        yield 550
        out = []
        t.page.runJavaScript("document.getElementById('app').innerText.length", out.append)
        yield lambda: out
        check(f"khoj://{name} renders", (out[0] or 0) > 40, out)
        if SHOTS:
            w.grab().save(str(SHOTS / f"{name}.png"))
    w.activate(w.tabs[0])
    s = next(t for t in w.tabs if "settings" in t.url)
    w.activate(s)
    for section in ("layout", "home", "search", "privacy", "web", "downloads", "ai", "perf", "keys", "about"):
        s.page.runJavaScript(f"location.hash='{section}'")
        yield 220
        if SHOTS and section in ("layout", "privacy", "ai", "keys"):
            w.grab().save(str(SHOTS / f"settings-{section}.png"))
    for panel in ("notes", "assistant"):
        w.run(panel)
        yield 900
        if SHOTS:
            w.grab().save(str(SHOTS / f"dock-{panel}.png"))
    w.run("assistant")

    call = lambda m, **a: app.api.call(m, a, False)
    call("set", key="look.accent", value="#e8892b")
    yield 200
    check("accent applies at once", w.palette_["accent"].name() == "#e8892b")
    for bad in (("look.radius", "x"), ("nope", 1)):
        try:
            call("set", key=bad[0], value=bad[1])
            check(f"rejects bad setting {bad[0]}", False)
        except (TypeError, KeyError):
            check(f"rejects bad setting {bad[0]}", True)
    try:
        call("set", key="keys", value={"find": "Ctrl+T"})
        check("shortcut clash refused", False)
    except ValueError:
        check("shortcut clash refused", True)
    marks = call("bookmarks")
    call("bookmark_move", id=marks[-1]["id"], before=marks[0]["id"])
    check("bookmark order changes", call("bookmarks")[0]["id"] == marks[-1]["id"])
    pw = call("passwords")["items"]
    check("weak and reused passwords found", all(p["weak"] and p["reused"] == 1 for p in pw), pw)
    box = []
    call("password_breaches").then(lambda r, e: box.append((r, e)))
    yield lambda: box
    check("breach check finds 'password'", box[0][0] == 2, box)
    ids = [r["id"] for r in call("history")]
    call("history_delete", ids=ids[:1])
    check("history entry deleted", len(call("history")) == len(ids) - 1)
    tasks = call("tasks")
    check("task manager has real memory figures", tasks["mem"] > 5e7 and any(t["mem"] > 1e6 for t in tasks["tabs"]))
    sec = {c["id"]: c["ok"] for c in call("security")["checks"]}
    check("security check reacts to weak passwords", not sec["weak"] and not sec["reused"] and sec["https"], sec)
    call("set", key="privacy.https", value=False)
    check("security check reacts to settings", not {c["id"]: c["ok"] for c in call("security")["checks"]}["https"])
    call("clear", hours=0, what=["history"])
    check("clear history", not call("history"))
    check("no errors in any page", not app.test_logs, app.test_logs)


sys.exit(drive(steps, prepare=seed, limit=57, settings={k: int(v) if v.isdigit() else v for k, v in LOOK.items()}))
