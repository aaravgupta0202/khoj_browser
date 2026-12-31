"""Window commands borrowed from what other browsers do well: read aloud, full-page capture, gestures, sound control."""
import json
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QProcess, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QWidget

from ..core.guard import plain
from . import theme
from .webview import WORLD

# sites whose players need sound or video formats that Qt's engine is built without
NEEDS_CODECS = {"spotify.com": "Spotify", "netflix.com": "Netflix", "primevideo.com": "Prime Video", "hotstar.com": "Hotstar", "jiohotstar.com": "JioHotstar",
                "disneyplus.com": "Disney+", "sonyliv.com": "SonyLIV", "zee5.com": "ZEE5", "music.apple.com": "Apple Music", "tidal.com": "TIDAL"}


def other_browsers():
    """[(name, program)] for the browsers installed on this computer."""
    if sys.platform != "win32":
        return []
    import winreg
    found = {}
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Clients\StartMenuInternet") as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    sub = winreg.EnumKey(key, i)
                    try:
                        name = winreg.QueryValue(key, sub)
                        program = winreg.QueryValue(key, sub + r"\shell\open\command").strip().strip('"')
                    except OSError:
                        continue
                    if Path(program).is_file() and "khoj" not in program.lower() and "iexplore" not in program.lower():
                        found[name] = program
        except OSError:
            continue
    order = ("Google Chrome", "Microsoft Edge", "Brave", "Firefox")
    return sorted(found.items(), key=lambda x: order.index(x[0]) if x[0] in order else 9)


class Gestures(QObject):
    """Hold the right button and drag: left is back, right is forward, down opens a tab, down then right closes it, up reloads."""
    MOVES = {"L": "back", "R": "forward", "D": "new_tab", "DR": "close_tab", "U": "reload", "UD": "hard_reload", "RL": "reopen_tab"}

    def __init__(self, window):
        super().__init__(window)
        self.win, self.path, self.swallow = window, None, False
        self.trail = Trail(window)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, e):
        kind = e.type()
        if kind not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease):
            return False
        w = self.win
        if not w.app.settings["web.gestures"] or not isinstance(obj, QWidget) or obj.window() is not w:
            return False
        if kind == QEvent.Type.MouseButtonPress:
            self.swallow = False
            inside = e.button() == Qt.MouseButton.RightButton and w.current and w.current.pane and w.current.pane.isAncestorOf(obj)
            self.path = [e.globalPosition().toPoint()] if inside else None
        elif kind == QEvent.Type.MouseMove and self.path and e.buttons() & Qt.MouseButton.RightButton:
            at = e.globalPosition().toPoint()
            if (at - self.path[-1]).manhattanLength() > 6:
                self.path.append(at)
                self.trail.follow(self.path)
        elif kind == QEvent.Type.MouseButtonRelease and self.path:
            path, self.path = self.path, None
            self.trail.hide()
            moves = self.read(path)
            if moves:
                self.swallow = True
                QTimer.singleShot(400, lambda: setattr(self, "swallow", False))
                if moves in self.MOVES:
                    QTimer.singleShot(0, lambda: w.run(self.MOVES[moves]))
        return False

    @staticmethod
    def read(path, reach=45):
        out, start = "", path[0]
        for at in path[1:]:
            d = at - start
            if max(abs(d.x()), abs(d.y())) < reach:
                continue
            move = ("R" if d.x() > 0 else "L") if abs(d.x()) > abs(d.y()) else ("D" if d.y() > 0 else "U")
            if not out.endswith(move):
                out += move
            start = at
        return out


class Trail(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.points = []
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def follow(self, path):
        self.points = [self.window().mapFromGlobal(p) for p in path]
        self.setGeometry(self.window().rect())
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, e):
        q, line = QPainter(self), QPainterPath(self.points[0])
        for p in self.points[1:]:
            line.lineTo(p)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(QPen(QColor(self.window().palette_["accent"]), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        q.drawPath(line)


class ToolsMixin:
    speaker = None

    def cmd_read_aloud(self):
        if self.speaker and self.speaker.state() == self.speaker.State.Speaking:
            self.speaker.stop()
            self.toast("Stopped reading")
            return
        if not self._is_web():
            return
        source = (theme.ASSETS / "scripts/Readability.js").read_text("utf8")
        self.js(source + "\n;(()=>{const s=String(getSelection()).trim();if(s)return s;const a=new Readability(document.cloneNode(true)).parse();"
                "return a?a.title+'.\\n'+a.textContent.replace(/\\s+/g,' ').trim():''})()", self._speak)

    def _speak(self, text):
        if not text:
            self.toast("No article found on this page")
            return
        if not self.speaker:
            from PySide6.QtTextToSpeech import QTextToSpeech
            self.speaker = QTextToSpeech(self)
        if not self.speaker.availableVoices():
            self.toast("This computer has no speech voices installed")
            return
        self.speaker.say(text[:60000])
        self.toast("Reading aloud", "Stop", self.speaker.stop)

    def cmd_full_screenshot(self):
        """Grow the view to the length of the page, photograph it, and put it back."""
        tab = self.current
        if not self._is_web():
            return
        if tab.edge:
            tab.view.whole(lambda px: (QGuiApplication.clipboard().setPixmap(px), self.toast("Whole page copied", "Save…", self._save_shot)))
            return
        view, size, scroll = tab.view, tab.view.size(), tab.page.scrollPosition()
        height = int(min(max(tab.page.contentsSize().height(), size.height()), 16000 / self.devicePixelRatioF()))
        tab.capturing = True
        view.resize(size.width(), height)
        zoom, tries = view.zoomFactor(), []

        def shoot():
            tab.capturing = False
            if tab.view is not view:
                return
            shot = view.grab()
            view.resize(size)
            tab.page.runJavaScript(f"scrollTo({scroll.x()},{scroll.y()})")
            QGuiApplication.clipboard().setPixmap(shot)
            self.toast("Whole page copied", "Save…", self._save_shot)

        def ready(inner):
            tries.append(inner)         # the page has laid itself out at the new size; then give it time to paint
            if len(tries) < 20 and (not inner or abs(inner * zoom - height) > 4):
                QTimer.singleShot(100, ask)
            else:
                QTimer.singleShot(800, shoot)
        ask = lambda: tab.page.runJavaScript("innerHeight", WORLD, ready)
        ask()

    def cmd_copy_clean_link(self):
        url = self.current.url
        clean = self.app.shields.clean_link(url) if url.startswith("http") else url
        QGuiApplication.clipboard().setText(clean)
        self.toast("Clean address copied" if clean != url else "Address copied; it had no tracking tags")

    def cmd_close_duplicates(self):
        seen, extra = {}, []
        for t in sorted(self.visible_tabs(), key=lambda t: (t is not self.current, not t.pinned, -t.last_active)):
            if t.url in seen and not t.pinned and t.url:
                extra.append(t)
            seen.setdefault(t.url, t)
        for t in extra:
            self.close_tab(t)
        self.toast(f"{len(extra)} duplicate tab{'s' if len(extra) != 1 else ''} closed")

    def cmd_media(self):
        """Every tab that is making sound, with controls."""
        tabs = [(w, t) for w in self.app.windows for t in w.tabs if t.page and (t.audible or t.muted) and w.private == self.private]
        if not tabs:
            self.toast("Nothing is playing")
            return
        m = QMenu(self)
        for w, t in tabs:
            m.addSection(t.title[:50].replace("&", "&&"))
            m.addAction(theme.icon("pause", self.palette_["muted"], 16), "Pause or play", lambda t=t: t.page.runJavaScript(
                "(()=>{const m=[...document.querySelectorAll('video,audio')],on=m.filter(x=>!x.paused);if(on.length){on.forEach(x=>{x.pause();x.dataset.khojPaused=1})}"
                "else m.filter(x=>x.dataset.khojPaused).forEach(x=>{delete x.dataset.khojPaused;x.play()})})()"))
            m.addAction(theme.icon("volume-2" if t.muted else "volume-x", self.palette_["muted"], 16), "Unmute" if t.muted else "Mute", lambda w=w, t=t: w._mute(t))
            m.addAction(theme.icon("external-link", self.palette_["muted"], 16), "Go to tab", lambda w=w, t=t: (w.activate(t), w.raise_(), w.activateWindow()))
        b = self.media_button
        m.exec(b.mapToGlobal(QPoint(b.width(), 0)) if b.isVisible() else self.mapToGlobal(self.rect().center()))

    def _media_state(self):
        on = [t for t in self.tabs if t.audible]
        self.media_button.setVisible(bool(on))
        if on:
            self.media_button.setToolTip(plain("Playing: " + ", ".join(t.title for t in on[:3])))

    # sites this engine cannot fully play --------------------------------------------------
    def offer_other_browser(self, tab, known=None):
        host = tab.host
        if self.app.store.site(host, "no_offer") or host in self._offered or tab not in self.tabs or tab.edge:
            return
        if self.app.edge.ready() and self.app.settings["web.edge"]:
            self._offered.add(host)

            def play():
                self.app.store.set_site(host, "engine", "edge")
                tab.load(tab.url)
            bar = self.infobar("music", "This page has media that Khoj's own engine can't play. The engine built into Windows can.",
                               [("Play it here", play), ("Don't ask here", lambda: self.app.store.set_site(host, "no_offer", True))])
            bar.tab = tab
            bar.setVisible(tab is self.current)
            return
        others = other_browsers()
        if not others:
            return
        self._offered.add(host)
        name, program = others[0]
        url = tab.url
        text = (f"{known} needs sound and video formats that Khoj's engine doesn't include, so playback may fail." if known
                else "This page has media in a format that Khoj's engine can't play.")
        bar = self.infobar("music", text, [(f"Open in {name}", lambda: QProcess.startDetached(program, [tab.url or url])),
                                     ("Don't ask here", lambda: self.app.store.set_site(host, "no_offer", True))])
        bar.tab = tab
        bar.setVisible(tab is self.current)

    def check_player(self, tab):
        if self.app.edge.ready() and self.app.settings["web.edge"]:
            return
        for site, name in NEEDS_CODECS.items():
            if tab.host == site or tab.host.endswith("." + site):
                self.offer_other_browser(tab, name)

    # leaving a site without a trace ----------------------------------------------------------
    def forget_if_last(self, host, url, profile, private):
        """After the last tab on a site set to be forgotten closes, delete what it stored."""
        if private or not host or not self.app.store.site(host, "forget"):
            return
        if any(t.host == host for w in self.app.windows for t in w.tabs):
            return
        jar = self.app.cookies(profile)
        self.app.edge.delete_host(host)
        # the tab's own page is on its way out, or asleep; an empty page at the same address reaches the same storage without a request
        page = QWebEnginePage(profile, self.app)
        page.setObjectName("forgetting")
        page.loadFinished.connect(lambda _: page.runJavaScript(
            "(async()=>{try{localStorage.clear();const gone=x=>new Promise(r=>{const q=indexedDB.deleteDatabase(x.name);q.onsuccess=q.onerror=r});"
            "await Promise.all((await indexedDB.databases()).map(gone))}finally{document.title='forgotten'}})()"))
        # it stays until the data is gone, however slow the computer is; a minute is only for a page that never loads
        page.titleChanged.connect(lambda title: title == "forgotten" and page.deleteLater())
        page.setHtml("", QUrl(url))
        QTimer.singleShot(60000, page, page.deleteLater)
        QTimer.singleShot(400, lambda: jar.delete_host(host, exact=False))
