"""Blocking beyond plain filter rules: scriptlets, stand-ins, element rules, pop-ups, blocked sites, redirects, fingerprints."""
from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QTest

from driver import drive, serve

web = serve()
PORT = web.server_port
A, B = f"http://one.localhost:{PORT}", f"http://two.localhost:{PORT}"
RULES = """one.localhost##+js(set, adsOn, false)
one.localhost##.card:has-text(Sponsored)
one.localhost###wide:style(width: 123px !important)
||one.localhost^*/ads/tracker.js$script,redirect=noopjs
||popads.localhost^$popup"""


def steps(app, check):
    w, sh = app.windows[0], app.shields
    out = []

    def js(t, code, world=0):
        out.clear()
        t.page.runJavaScript(code, world, lambda r: out.append(r))
        return lambda: bool(out)

    yield lambda: sh.status not in ("starting", "updating")
    check("filter lists loaded", sh.status == "ready" and sh.rule_count > 100_000, (sh.status, sh.rule_count))
    check("scriptlets for YouTube", len(sh.script_for("www.youtube.com")) > 10_000 and sh.script_for("example.com") != sh.script_for("www.youtube.com"))

    check("no list switches hiding off everywhere", not sh.cosmetic("https://news.example.com/")[1])
    t = w.new_tab(A + "/scriptlet")
    yield lambda: t.title == "S" and not t.loading
    yield 900
    yield js(t, "[first,String(adsOn),getComputedStyle(document.querySelector('.card')).display,getComputedStyle(real).display,getComputedStyle(wide).width].join('|')")
    first, ads, hidden, shown, wide = out[0].split("|")
    check("scriptlet runs before the page's first line", first == "boolean:false", first)
    check("scriptlet value cannot be overwritten", ads == "false", ads)
    check("text rule hides only the match", (hidden, shown) == ("none", "block"), (hidden, shown))
    check("style rule applies", wide == "123px", wide)

    t.load(A + "/standin")
    yield lambda: t.title in ("loaded", "error")
    check("blocked script gets a harmless stand-in", t.title == "loaded" and not any("tracker.js" in p for p, _ in web.seen), t.title)

    sh.set_site("one.localhost", False)
    t.load(A + "/scriptlet")
    yield lambda: t.title == "S" and not t.loading
    yield 500
    yield js(t, "[first,getComputedStyle(document.querySelector('.card')).display].join('|')")
    check("all of it stops when shields are off for the site", out[0] == "undefined:undefined|block", out)
    sh.set_site("one.localhost", True)

    # fingerprints
    prints = {}
    for key, base in (("a", A), ("b", B), ("a2", A)):
        t.load(base + "/print-id")
        yield lambda: t.title.startswith("fp") and t.url.startswith(base) and not t.loading
        prints[key] = t.title
        t.load("about:blank")
        yield 300
    check("fingerprint is stable on one site", prints["a"] == prints["a2"], prints)
    check("fingerprint differs between sites", prints["a"] != prints["b"], prints)
    sh.set_site("one.localhost", False), sh.set_site("two.localhost", False)
    plain = []
    for base in (A, B):
        t.load(base + "/print-id")
        yield lambda: t.title.startswith("fp") and t.url.startswith(base) and not t.loading
        plain.append(t.title)
        t.load("about:blank")
        yield 300
    check("fingerprint is untouched with shields off", plain[0] == plain[1] and plain[0] not in prints.values(), (plain, prints))
    sh.set_site("one.localhost", True), sh.set_site("two.localhost", True)

    # pop-ups
    t.load(A + "/openad")
    yield lambda: t.title == "OA" and not t.loading
    yield 400
    before = len(w.tabs)
    QTest.mouseClick(t.view.focusProxy() or t.view, Qt.MouseButton.LeftButton, pos=QPoint(60, 35))
    yield 900
    check("pop-up ad blocked", len(w.tabs) == before and not any("popads" in str(h.get("Host")) for _, h in web.seen), len(w.tabs) - before)

    # whole sites
    app.settings.set("privacy.blocked_sites", ["two.localhost"])
    t.load(B + "/two")
    yield lambda: t.notice and t.notice.isVisible()
    check("site on my list is blocked", not any(p == "/two" and "two.localhost" in h["Host"] for p, h in web.seen))
    app.settings.set("privacy.blocked_sites", [])
    sh.categories = {"gambling": {"two.localhost"}}
    t.load(B + "/two?again")
    yield 500
    check("site in a blocked category is blocked", t.notice.isVisible() and not any("again" in p for p, _ in web.seen))
    sh.categories = {}

    # links
    via = sh.destination("https://click.linksynergy.com/deeplink?id=x&murl=https%3A%2F%2Fexample.com%2Fa")
    check("redirect tracker skipped", via == "https://example.com/a", via)
    via = sh.destination("https://www.youtube.com/redirect?event=x&q=https%3A%2F%2Fexample.com%2Fa%3Fb%3D1")
    check("YouTube link counter skipped", via == "https://example.com/a?b=1", via)
    clean = sh.clean_link("https://www.youtube.com/watch?v=abc&si=track&utm_source=x")
    check("clean link keeps what matters", clean == "https://www.youtube.com/watch?v=abc", clean)
    plain_link = "https://example.com/?q=a%20b&page=2"
    check("ordinary links are left alone", sh.destination(plain_link) == plain_link, sh.destination(plain_link))

    # disguised trackers: pretend DNS answered
    sh.aliases["metrics.shop.test"] = "www.google-analytics.com"
    check("disguised tracker found", sh.cloaked("https://metrics.shop.test/analytics.js", "metrics.shop.test", "https://shop.test/", "script"))
    sh.aliases["img.shop.test"] = ""
    check("honest subdomain left alone", not sh.cloaked("https://img.shop.test/a.js", "img.shop.test", "https://shop.test/", "script"))

    # per site
    app.store.set_site("one.localhost", "no_js", True)
    t.load(A + "/noscript")
    yield lambda: t.title in ("static", "ran") and not t.loading
    yield 200
    check("scripts blocked for one site", t.title == "static", t.title)
    t.load(B + "/noscript")
    yield lambda: t.url.startswith(B) and not t.loading and t.title in ("static", "ran")
    yield 200
    check("other sites still run scripts", t.title == "ran", t.title)
    app.store.set_site("one.localhost", "no_js", None)
    app.store.set_site("one.localhost", "forget", True)
    t.load(A + "/store")
    yield lambda: t.title.startswith("had")
    yield 300
    w.close_tab(t)
    yield 500       # cookies go after 400 ms
    yield lambda: not app.findChildren(QObject, "forgetting")
    t = w.new_tab(A + "/store")
    yield lambda: t.title.startswith("had")
    check("site forgotten after closing", t.title == "had:-", t.title)
    t.page.runJavaScript("new Promise(r=>{const q=indexedDB.open('left',1);q.onsuccess=()=>{q.result.close();document.title='db'}})")
    yield lambda: t.title == "db"
    w.new_tab()
    yield 300
    t.sleep()
    check("the tab sleeps", t.page.lifecycleState() == t.page.LifecycleState.Discarded, t.page.lifecycleState())
    w.close_tab(t)
    yield 500       # cookies go after 400 ms
    yield lambda: not app.findChildren(QObject, "forgetting")
    t = w.new_tab(A + "/store")
    yield lambda: t.title.startswith("had")
    check("a sleeping site is forgotten too", t.title == "had:-", t.title)
    t.page.runJavaScript("indexedDB.databases().then(d=>document.title='dbs'+d.length)")
    yield lambda: t.title.startswith("dbs")
    check("and so are its databases", t.title == "dbs0", t.title)
    app.store.set_site("one.localhost", "forget", None)
    yield 300
    w.close_tab(t)
    yield 700
    t = w.new_tab(A + "/store")
    yield lambda: t.title.startswith("had")
    check("other sites are remembered", t.title == "had:vz=1", t.title)


drive(steps, settings={"privacy.rules": RULES})
