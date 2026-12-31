"""What a hostile page can try: fake addresses, outside programs, the home network, local files, dialogs, risky downloads. Also page sizes."""
import json
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from driver import drive, serve
from khoj.core import guard
from khoj.core.downloads import is_risky
from khoj.ui.omnibox import pretty

web = serve()
U = web.base


class Outside(QObject):
    got = []

    @Slot(QUrl)
    def go(self, url):
        self.got.append(url.toString())


def steps(app, check):
    w, outside = app.windows[0], Outside()
    QDesktopServices.setUrlHandler("khojtest", outside, "go")
    out = []

    def bars():
        every = [w.bars.itemAt(i).widget() for i in range(w.bars.count())]
        return [b for b in every if not b.isHidden()]

    def press(bar, name):
        next(b for b in bar.findChildren(QPushButton) if b.text() == name).click()

    def js(t, code):
        out.clear()
        t.page.runJavaScript(code, 0, out.append)
        return lambda: bool(out)

    # names
    fake = QUrl("https://xn--80ak6aa92e.com/")
    check("look-alike letters are shown as xn--", guard.ascii_host(fake) == "xn--80ak6aa92e.com")
    check("the address bar shows them that way too", pretty(fake.toString()) == "xn--80ak6aa92e.com", pretty(fake.toString()))
    check("a user name in an address is hidden", pretty("https://google.com@evil.example/") == "evil.example", pretty("https://google.com@evil.example/"))
    app.shields.malware.extra.add("xn--80ak6aa92e.com")
    check("malware list matches either spelling", app.shields.is_malware("xn--80ak6aa92e.com") and app.shields.is_malware(fake.host()))
    app.shields.malware.extra.discard("xn--80ak6aa92e.com")

    # home network
    home = guard.reaches_home
    inside = ("192.168.1.1", "127.0.0.1", "localhost", "[::1]", "10.0.0.5", "router", "nas.local", "[::ffff:192.168.0.1]", "0.0.0.0")
    check("public sites cannot reach home", all(home("example.com", h) for h in inside), [h for h in inside if not home("example.com", h)])
    fine = (("example.com", "example.org"), ("192.168.1.1", "192.168.1.2"), ("localhost", "127.0.0.1"), ("example.com", "8.8.8.8"), ("", "localhost"))
    check("everything else is untouched", not any(home(*x) for x in fine))

    # other programs
    t = w.new_tab(U + "/outside")
    yield lambda: t.title == "Out" and not t.loading
    yield 400

    def click():
        QTest.mouseClick(t.view.focusProxy() or t.view, Qt.MouseButton.LeftButton, pos=QPoint(80, 80))
    click()
    yield bars
    bar = bars()[0]
    check("another program is not opened without asking", not outside.got)
    press(bar, "Open")
    check("a prompt ignores a click that comes too fast", not outside.got and bars())
    yield 700
    press(bar, "Open")
    check("it opens after a yes", outside.got == ["khojtest:hello"], outside.got)
    yield js(t, "document.body.dataset.u='ms-officecmd:x';1")
    click()
    yield 600
    check("handlers known to be dangerous are refused", not bars() and len(outside.got) == 1)

    # questions belong to their tab
    t.load(U + "/ask-geo")
    yield bars
    n = len(bars())
    w.new_tab(U + "/two")
    check("a question hides with its tab", n == 1 and not bars())
    w.activate(t)
    check("and returns with it", len(bars()) == 1)
    t.load(U.replace("localhost", "other.localhost") + "/two")
    yield lambda: t.title == "Two"
    yield 200
    check("and goes when the tab leaves the site", not bars(), [(b.asks, b.tab is t, t.url) for b in bars()])

    # local files
    secret, page = app.test_root / "secret.txt", app.test_root / "page.html"
    secret.write_text("s3cret")
    page.write_text("<title>f</title><script>const x=new XMLHttpRequest();x.onload=()=>document.title='READ '+x.responseText;"
                    f"x.onerror=()=>document.title='denied';x.open('GET',{json.dumps(secret.as_uri())});x.send()</script>")
    t.load(page.as_uri())
    yield lambda: t.title == "denied" or t.title.startswith("READ")
    check("a saved page cannot read other files", t.title == "denied", t.title)
    A = QWebEngineSettings.WebAttribute
    s = t.page.settings()
    check("no mixed content, no silent clipboard", not any(s.testAttribute(a) for a in (
        A.AllowRunningInsecureContent, A.JavascriptCanAccessClipboard, A.JavascriptCanPaste, A.LocalContentCanAccessFileUrls)))

    # dialogs
    seen = []

    def answer():
        d = QApplication.activeModalWidget()
        if d:
            seen.append((d.windowTitle(), d.findChild(QLabel).textFormat() == Qt.TextFormat.PlainText, bool(d.box)))
            if d.box:
                d.box.setChecked(True)
            d.accept()
    timer = QTimer(w, interval=120)
    timer.timeout.connect(answer)
    timer.start()
    t.load(U + "/dialogs")
    yield lambda: t.title == "done"
    timer.stop()
    check("page dialogs name the site and show plain text", seen and seen[0][:2] == ("localhost says", True), seen)
    check("a page can be silenced from its second dialog", len(seen) == 2 and seen[1][2], seen)

    # titles are text
    t.load(U + "/evil-title")
    yield lambda: "Bold" in t.title
    check("titles never become markup", "<img" not in guard.plain(t.title) and w.toaster.label.textFormat() == Qt.TextFormat.PlainText)

    # downloads
    names = ("a.exe", "a.pdf.scr", "a.EXE. ", "a.lnk", "a.iso")
    check("programs count as risky, however they are named", all(map(is_risky, names)), [x for x in names if not is_risky(x)])
    check("a document does not", not is_risky("a.pdf"))
    dl = Path(app.settings["downloads.dir"])
    t.load(U + "/setup.exe")
    yield bars
    yield 700
    press(bars()[0], "Discard")
    yield 600
    check("a discarded program is gone", not list(dl.glob("setup*")), list(dl.glob("*")))
    t.load(U + "/setup.exe")
    yield bars
    yield 700
    press(bars()[0], "Keep")
    yield lambda: (dl / "setup.exe").exists()
    check("a kept one arrives", (dl / "setup.exe").read_bytes() == b"hello")

    # every page must see its final size from its first line, or sites that measure themselves come out broken
    w.resize(1300, 800)
    yield 400
    front = w.new_tab(U + "/vp?front")
    yield 60
    back = [w.new_tab(U + f"/vp?{i}", activate=False) for i in range(3)]
    yield lambda: all(x.title == "vp" and not x.loading for x in (front, *back))
    yield 500
    for name, x in (("a new tab", front), *((f"background tab {i + 1}", x) for i, x in enumerate(back))):
        w.activate(x)
        yield 350
        yield js(x, "JSON.stringify([first,innerWidth,sizes])")
        first, now, sizes = json.loads(out[0])
        check(f"{name} loads at its final size", first == now == x.view.width() and not sizes, out[0])
    w.activate(front)
    yield 300
    yield js(front, "'n'+sizes.length")
    check("switching tabs does not disturb a page", out[0] == "n0", out)


drive(steps)
