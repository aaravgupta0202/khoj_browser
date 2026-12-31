"""Quits and starts again on the same profile: session, cookies, extensions, passwords, crash recovery."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from driver import drive, serve

if len(sys.argv) == 1:
    root, web = tempfile.mkdtemp(prefix="khoj-restart-"), serve()
    codes = [subprocess.run([sys.executable, __file__, phase, root, web.base], timeout=40).returncode for phase in ("first", "second", "third")]
    sys.exit(any(codes))

phase, root, U = sys.argv[1:]
E = U.replace("localhost", "clips.localhost")
ext = Path(root) / "src-ext"
if phase == "first":
    ext.mkdir()
    (ext / "manifest.json").write_text(json.dumps({"manifest_version": 3, "name": "Marker", "version": "1", "content_scripts": [{"matches": ["http://localhost/*"], "js": ["c.js"]}]}))
    (ext / "c.js").write_text("document.documentElement.dataset.marked='yes'")


def first(app, check):
    w = app.windows[0]
    t = w.new_tab(U + "/cookie")
    yield lambda: t.title.startswith("seen:")
    w.new_tab(U + "/two", activate=False)
    app.store.set_site("clips.localhost", "engine", "khoj")
    s = w.new_tab(E + "/cookie", activate=False)
    yield lambda: s.title.startswith("seen:")
    s.close() if hasattr(s, "close") else w.close_tab(s)
    app.vault.save(U, "me", "pw")
    done = []
    app.extensions.install_path(ext).then(lambda r, e: done.append(e))
    yield lambda: done
    check("installed", done == [None], done)
    yield 800


def second(app, check):
    w = app.windows[0]
    yield lambda: w.current.title == "seen:who=me"      # the restored title says "seen:" until the page loads
    check("tabs come back", [t.url.split("/")[-1] for t in w.tabs][-2:] == ["cookie", "two"], [t.url for t in w.tabs])
    check("cookies survive", w.current.title == "seen:who=me", w.current.title)
    check("passwords survive", app.vault.logins(U)[0]["password"] == "pw")
    yield 500
    w.current.view.reload()
    yield 1000
    out = []
    w.current.page.runJavaScript("document.documentElement.dataset.marked||''", 0, out.append)
    yield lambda: out
    check("extension still runs", out[0] == "yes", out)
    app.settings.set("start.mode", "newtab")
    app.save_session()
    yield 300
    # leave without cleaning up, as a crash would
    sys.stdout.flush()
    import os
    os._exit(1 if FAILS else 0)


def third(app, check):
    w = app.windows[0]
    check("offers to restore after a crash", w.bars.count() == 1)
    jar = app.cookies(app.profile(False, "main"))
    check("cookies of an earlier run are known", any(c.domain() == "clips.localhost" for c in jar.items.values()), list(jar.items))
    if app.edge.wants("https://www.youtube.com/"):
        app.store.set_site("clips.localhost", "engine", "edge")
        t = w.new_tab(E + "/cookie")
        yield lambda: t.view and t.edge and t.title.startswith("seen:")
        check("and still log in to the Windows engine", t.title == "seen:who=me", t.title)
        app.store.set_site("clips.localhost", "engine", "khoj")
    jar.delete_host("clips.localhost")
    yield 500
    t = w.new_tab(E + "/cookie")
    yield lambda: t.title.startswith("seen:")
    check("and can be deleted", t.title == "seen:", t.title)


FAILS = []


def steps(app, check):
    def note(name, ok, detail=""):
        check(name, ok, detail)
        if not ok:
            FAILS.append(name)
    yield from {"first": first, "second": second, "third": third}[phase](app, note)


sys.exit(drive(steps, data=root, settings={"start.mode": "restore"} if phase != "third" else {"start.mode": "newtab"}, limit=30))
