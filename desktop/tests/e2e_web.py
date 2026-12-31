"""Passwords, downloads, blocking, errors, permissions, reader, per-site settings."""
import sys
import time

from pathlib import Path

from driver import drive, khoj_app, serve

web = serve()
U = web.base


def steps(app, check):
    w = app.windows[0]
    out = []
    js = lambda t, code, world=0: t.page.runJavaScript(code, world, out.append)
    t = w.new_tab(U)
    yield lambda: t.title == "One" and not t.loading
    yield 300
    seen = [r["url"] for r in app.store.rows("SELECT url, title FROM history")]
    check("one visit makes one history entry", seen == [U + "/"], seen)
    w.close_tab(t)
    t = w.new_tab(U + "/login")
    yield lambda: t.title == "Login" and not t.loading
    yield 500
    js(t, "document.querySelector('[name=u]').value='me';document.querySelector('[name=p]').value='s3cret-pass';document.querySelector('button').click()")
    yield lambda: w.bars.count() == 1
    bar = w.bars.itemAt(0).widget()
    from PySide6.QtWidgets import QPushButton
    yield 700        # prompts sleep at first so that a stray click cannot answer them
    bar.findChildren(QPushButton)[0].click()
    yield 300
    row = app.vault.all()[0]
    check("password saved for the right origin", row["origin"] == U and row["username"] == "me")
    check("password is encrypted on disk", b"s3cret" not in row["secret"] and app.vault.reveal(row) == "s3cret-pass")
    t.load(U + "/login")
    yield lambda: t.title == "Login" and not t.loading
    yield 900
    out.clear()
    js(t, "document.querySelector('[name=u]').value+'|'+document.querySelector('[name=p]').value")
    yield lambda: out
    check("saved login is filled in", out[0] == "me|s3cret-pass", out)
    out.clear()
    js(t, "typeof window.__khoj+'|'+typeof window.qt")
    yield lambda: out
    check("page cannot see the browser bridge", out[0] == "undefined|undefined", out)

    out.clear()
    js(t, "fetch('khoj://settings/api/settings').then(()=>'LEAK').catch(()=>'blocked').then(r=>document.title=r);1")
    yield lambda: t.title in ("LEAK", "blocked")
    check("web page cannot call the browser API", t.title == "blocked")
    js(t, "location.href='khoj://settings/'")
    yield 500
    check("web page cannot open khoj:// pages", t.url.startswith("http"), t.url)

    t.load(U + "/file.bin")
    yield lambda: app.downloads.live
    did = next(iter(app.downloads.live))
    app.downloads.action(did, "pause")
    yield 400
    check("download pauses", app.downloads.list()[0]["paused"])
    app.downloads.action(did, "resume")
    yield lambda: not app.downloads.live
    d = app.downloads.list()[0]
    check("download completes", d["state"] == "done" and d["exists"] and d["size"] == 3_000_000, d)

    yield lambda: app.shields.status != "updating"
    check("filter lists loaded", app.shields.status == "ready", app.shields.status)
    ads = U.replace("localhost", "news.localhost")      # EasyList exempts plain localhost
    t.load(ads + "/ads")
    yield lambda: t.title == "Ads" and not t.loading
    yield 1200
    out.clear()
    js(t, "[document.getElementById('ad_top').offsetHeight,document.getElementById('keep').offsetHeight].join()")
    yield lambda: out
    check("ad container hidden, content kept", out[0] == "0,50", out)
    check("tracker blocked and counted", app.shields.page_counts["news.localhost"] >= 1, dict(app.shields.page_counts))
    app.shields.set_site("news.localhost", False)
    t.view.reload()
    yield 1500
    check("shields off for this site", app.shields.page_counts["news.localhost"] == 0)
    app.shields.set_site("news.localhost", True)
    check("language preference sent", "Accept-Language" in web.seen[0][1])
    check("privacy signal sent", any(h.get("Sec-GPC") == "1" for _, h in web.seen))

    t.load(U + "/two?utm_source=x&id=7&fbclid=abc")
    yield lambda: t.title == "Two" and not t.loading
    check("tracking tags stripped", t.url.endswith("/two?id=7"), t.url)

    t.load(U + "/article")
    yield lambda: t.title == "Story" and not t.loading
    w.run("reader")
    yield 700
    out.clear()
    js(t, "!!document.getElementById('khoj-reader')")
    yield lambda: out
    check("reader opens", out[0] is True)
    w.run("zoom_in")
    check("zoom is remembered per site", app.store.site("localhost", "zoom") == 110)
    app.store.set_site("localhost", "css", "p{color:rgb(1,2,3)}")
    t.load(U + "/")
    yield lambda: t.title == "One" and not t.loading
    out.clear()
    js(t, "getComputedStyle(document.querySelector('p')).color")
    yield lambda: out
    check("site styles applied", out[0] == "rgb(1, 2, 3)", out)
    w.run("find")
    w.finder.input.setText("hello")
    yield lambda: "of 2" in w.finder.count.text()
    check("find in page counts matches", w.finder.count.text() == "1 of 2", w.finder.count.text())
    w.finder.close_()

    n = len(w.tabs)
    t.load(U + "/popup")
    yield lambda: t.title == "Pop" and not t.loading
    yield 400
    check("unrequested pop-up blocked", len(w.tabs) == n, len(w.tabs))

    t.load("http://nothing-here.invalid/")
    yield lambda: t.notice and t.notice.isVisible()
    check("failed https upgrade offers plain http", "secure version" in t.notice.title.text(), t.notice.title.text())
    t.load("https://nothing-here.invalid/")
    yield 300
    yield lambda: t.notice.isVisible()
    check("unknown host explained", "Can't find" in t.notice.title.text(), t.notice.title.text())
    host = next(h for h in (x[2:].split("^")[0] for x in (app.shields.dir / "malware.txt").read_text("utf8").splitlines() if x.startswith("||")) if h.count(".") == 1)
    t.load(f"https://{host}/")
    yield lambda: "blocked" in t.notice.title.text() and t.notice.isVisible()
    check("dangerous site blocked before loading", True)
    t.load("https://self-signed.badssl.com/")
    yield lambda: "prove" in t.notice.title.text() and t.notice.isVisible()
    check("bad certificate stopped", True)
    t.load(U + "/notify")
    yield lambda: t.title == "Ask" and not t.loading
    check("notice clears on the next page", not t.notice.isVisible())
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt, QPoint
    yield 400           # a page takes no clicks before its first paint
    target = t.view.focusProxy() or t.view
    QTest.mouseClick(target, Qt.MouseButton.LeftButton, pos=QPoint(25, 20))
    yield lambda: w.bars.count() >= 1
    yield 700
    w.bars.itemAt(w.bars.count() - 1).widget().findChildren(QPushButton)[0].click()
    yield lambda: t.title == "granted"
    check("permission prompt grants", True)
    at = lambda host, path: f"http://{host}.localhost:{web.server_port}{path}"
    r = w.new_tab(at("old", "/to?" + at("new", "/own")))
    yield lambda: r.title.startswith("has:")
    check("a site reached by a redirect keeps its own cookies", r.title == "has:mine=1", r.title)
    r.page.runJavaScript("location.reload()")
    yield 700
    check("also after a reload", r.title == "has:mine=1", r.title)
    r.load(at("track", "/to?" + at("shop", "/embeds")))
    yield lambda: r.title == "sent"
    first = list(web.pixels)
    r.load(at("shop", "/to?" + at("track", "/to?" + at("shop", "/embeds"))))
    web.pixels.clear()
    yield lambda: r.title == "sent" and len(web.pixels) >= 3
    check("a tracker that bounces the visitor gets no cookies", not any(first) and not any(web.pixels), (first, web.pixels))
    d = w.new_tab(U + "/dropout")
    yield lambda: d.title == "Whole"
    check("a page that lost files to a dropout repairs itself", d.title == "Whole", web.hits)
    k, said = w.new_tab(U + "/two"), []
    yield lambda: k.title == "Two" and not k.loading
    k.page.runJavaScript("CredentialsContainer.prototype.get.khoj === true", 0, said.append)
    yield lambda: said
    check("passkey requests go through Khoj first", said[0] is True)
    # A stand-in for the engine's function, so that no real Windows prompt can ever appear
    source = (Path(khoj_app.__file__).parent / "assets/scripts/passkey.js").read_text("utf8")
    k.page.runJavaScript("""window.asked=0; CredentialsContainer.prototype.get=function(){asked++;return Promise.resolve('real')};""" + source + """
        ;(async()=>{const c=navigator.credentials,r=[];try{await c.get({publicKey:{}})}catch(e){r.push(e.name)}
        const a=new AbortController();const p=c.get({publicKey:{},mediation:'conditional',signal:a.signal}).catch(e=>r.push(e.name));a.abort();await p;
        r.push(await c.get({password:true}),asked);document.title=r.join()})()""", 0)
    yield 500
    check("a page cannot open the passkey window by itself", k._title == "NotAllowedError,AbortError,real,1", k._title)
    f = w.new_tab(U + "/flaky")
    color = []
    yield 4200
    f.page.runJavaScript("getComputedStyle(document.body).color", 0, color.append)
    yield lambda: color
    check("a lost stylesheet is fetched again", color[0] == "rgb(1, 2, 3)", (color, web.hits))
    check("but not for ever", web.hits["/never.css"] <= 5, web.hits)
    w.grab().save(str(app.test_root / "end.png"))


sys.exit(drive(steps, limit=57))
