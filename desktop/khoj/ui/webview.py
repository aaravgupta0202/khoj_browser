"""A tab and the web page inside it."""
import json
import socket
import time
import weakref
from urllib.parse import urlsplit

from PySide6.QtCore import QByteArray, QDataStream, QEvent, QFile, QIODevice, QObject, QPoint, QSize, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (QWebEngineLoadingInfo, QWebEngineNewWindowRequest, QWebEnginePage,
                                     QWebEngineScript)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QVBoxLayout, QWidget)

from ..core.guard import OURS, UNSAFE_SCHEMES, ascii_host
from ..core.tasks import run
from ..core.shields import CATEGORIES, site_of
from ..core.store import host_of
from . import theme
from .edge import EdgeView

WORLD = QWebEngineScript.ScriptWorldId.ApplicationWorld.value
Action = QWebEnginePage.WebAction
State = QWebEnginePage.LifecycleState


def script(name, source, point=QWebEngineScript.InjectionPoint.DocumentReady, world=WORLD, frames=False):
    s = QWebEngineScript()
    s.setName(name)
    s.setSourceCode(source)
    s.setInjectionPoint(point)
    s.setWorldId(world)
    s.setRunsOnSubFrames(frames)
    return s


def content_script():
    f = QFile(":/qtwebchannel/qwebchannel.js")
    f.open(QIODevice.OpenModeFlag.ReadOnly)
    channel = bytes(f.readAll()).decode()
    return script("khoj-content", channel + (theme.ASSETS / "scripts/content.js").read_text("utf8"))


def origin_of(url: QUrl):
    port = f":{url.port()}" if url.port() != -1 else ""
    return f"{url.scheme()}://{ascii_host(url)}{port}"


class Bridge(QObject):
    """What the isolated content script may ask for. The page itself cannot reach this object."""
    def __init__(self, page):
        super().__init__(page)
        self.page = page

    @Slot(str, result=str)
    def hideSelectors(self, payload):
        classes, ids = json.loads(payload)
        found = self.page.app.shields.cosmetic_generic(self.page.url().toString(), classes[:5000], ids[:5000])
        return "".join(f"{s}{{display:none!important}}" for s in found)

    @Slot(result=str)
    def elementRules(self):
        return json.dumps(self.page.app.shields.elements_for(self.page.url().toString()))

    @Slot()
    def mediaFailed(self):
        self.page.media_failed.emit()

    @Slot(str, str)
    def loginUsed(self, user, password):
        if self.page.app.settings["passwords.offer"] and not self.page.private and len(password) < 500:
            self.page.login_used.emit(origin_of(self.page.url()), user[:300], password)

    @Slot()
    def loginFormSeen(self):
        self.page.fill_login()

    @Slot(str)
    def zapped(self, selector):
        self.page.zapped.emit(selector)

    @Slot(str)
    def readerPrefs(self, payload):
        self.page.app.store.set_kv("reader", json.loads(payload))


class Page(QWebEnginePage):
    login_used = Signal(str, str, str)
    zapped = Signal(str)
    blocked = Signal(str, object)               # reason, url
    cert_problem = Signal(object)
    media_failed = Signal()
    outside = Signal(object)                    # an address for another program
    elsewhere = Signal(object)                  # an address for the Edge engine
    hosted = False                              # True in a tab, which can change engines

    def __init__(self, app, profile, private, parent):
        super().__init__(profile, parent)
        self.hops, self.site, self.bound, self._from = set(), "", "", ""      # see `arrived_from`
        self.urlChanged.connect(self._landed)
        self.loadFinished.connect(lambda _: setattr(self, "bound", ""))
        self.app_pages(profile).add(self)
        self.home = profile     # never call .profile(): PySide then ties the shared profile to this one page
        self.app, self.private = app, private
        self.upgraded, self.upgrading = {}, None
        self.style_js = ""
        self.dialogs, self.quiet = 0, False
        self.bridge = Bridge(self)
        channel = QWebChannel(self)
        channel.registerObject("khoj", self.bridge)
        self.setWebChannel(channel, WORLD)
        self.certificateError.connect(self._certificate)
        self.urlChanged.connect(self._ensure_style)
        self.loadFinished.connect(self._ensure_style)

    def fill_login(self, choice=0):
        url = self.url()
        if not self.app.settings["passwords.autofill"] or not self.app.vault.ready:
            return
        if url.scheme() != "https" and url.host() not in ("localhost", "127.0.0.1"):
            return
        logins = self.app.vault.logins(origin_of(url))
        if len(logins) > choice:
            self.fill(logins[choice])

    def fill(self, login):
        self.runJavaScript(f"window.__khoj?.fill({json.dumps(login['username'])},{json.dumps(login['password'])})", WORLD)
        self.app.store.run("UPDATE passwords SET used=? WHERE id=?", time.time(), login["id"])

    @staticmethod
    def app_pages(home):
        if not hasattr(home, "_pages"):
            home._pages = weakref.WeakSet()
        return home._pages

    def _landed(self, url):
        self.site, self.bound = site_of(url.host()), ""

    def _travel(self, url, redirect):
        site = site_of(url.host())
        if not redirect or not self._from:
            self._from = site
        elif site != self._from:
            self.hops.add((self._from, site))
        self.bound = site

    def arrived_from(self, start, site):
        """True if this tab shows `site`, or is on its way there, after a redirect from `start`.

        After a redirect to another domain the engine goes on naming the first one as the page, so the cookie filter
        would take the new site's own cookies for third-party ones. A tracker that only passes the visitor on gains
        nothing: once the tab has moved along, this is false again."""
        return (start, site) in self.hops and site in (self.site, self.bound)

    def acceptNavigationRequest(self, url, kind, main_frame):
        if url.scheme() in ("http", "https"):
            self.app.install_scriptlets(self.home, url.host())     # must be in place before the page's own code
        if url.scheme().lower() not in OURS:
            if url.scheme().lower() not in UNSAFE_SCHEMES:
                self.outside.emit(url)
            return False
        if not main_frame:
            return True
        self.dialogs, self.quiet = 0, False
        # khoj:// pages show remote pictures and use the theme colour; the web gets the usual white canvas
        internal = url.scheme() == "khoj"
        self.settings().setAttribute(self.settings().WebAttribute.LocalContentCanAccessRemoteUrls, internal)
        self.settings().setAttribute(self.settings().WebAttribute.LocalContentCanAccessFileUrls, internal)      # khoj: counts as local, saved pages do too
        self.setBackgroundColor(self.app.palette(self.private)["page"] if internal else Qt.GlobalColor.white)
        if url.scheme() not in ("http", "https"):
            return True
        shields, N = self.app.shields, QWebEnginePage.NavigationType
        reason = shields.refuses(url.host())
        if reason:
            if reason == "malware":
                shields.count("malware", host_of(url.toString()), "" if self.private else url.host())
            QTimer.singleShot(0, lambda: self.blocked.emit(reason, url))
            return False
        if self.hosted and kind != N.NavigationTypeFormSubmitted:
            target = shields.destination((shields.upgrade(url) or url).toString(QUrl.ComponentFormattingOption.FullyEncoded))
            if self.app.edge.wants(target):
                QTimer.singleShot(0, lambda: self.elsewhere.emit(QUrl(target)))
                return False
        if kind != N.NavigationTypeFormSubmitted:
            target = shields.upgrade(url)
            if target:
                now = time.time()
                tries = [t for t in self.upgraded.get(url.host(), []) if now - t < 10]
                self.upgraded[url.host()] = tries + [now]
                if len(tries) >= 3:         # the site keeps sending us back to http
                    shields.http_ok.add(url.host())
                else:
                    shields.count("https")
                    self.upgrading = url.host()
                    QTimer.singleShot(0, lambda: self.setUrl(target))
                    return False
            if kind != N.NavigationTypeRedirect:
                clean = shields.destination(url.toString(QUrl.ComponentFormattingOption.FullyEncoded))
                if clean != url.toString(QUrl.ComponentFormattingOption.FullyEncoded):
                    shields.count("params")
                    QTimer.singleShot(0, lambda: self.setUrl(QUrl(clean)))
                    return False
        self._travel(url, kind == N.NavigationTypeRedirect)
        self._prepare(url)
        return True

    def _prepare(self, url):
        """Per-site styling that has to be in place before the page paints."""
        text, host = url.toString(), host_of(url.toString())
        selectors, _, _ = self.app.shields.cosmetic(text)
        css = "\n".join(f"{s}{{display:none!important}}" for s in selectors)
        css += "\n".join(f"{s}{{display:none!important}}" for s in self.app.store.site(host, "zaps", []))
        css += "\n" + self.app.store.site(host, "css", "")
        scripts = self.scripts()
        for old in scripts.find("khoj-style"):
            scripts.remove(old)
        self.style_js = ""
        if css.strip():
            self.style_js = (f"(()=>{{if(location.hostname!=={json.dumps(url.host())}||document.getElementById('khoj-site'))return;"
                             "const s=document.createElement('style');s.id='khoj-site';"
                             f"s.textContent={json.dumps(css)};const add=()=>document.documentElement.append(s);"
                             # the root element may not exist yet this early
                             "if(document.documentElement)add();else new MutationObserver((_,o)=>{if(document.documentElement)"
                             "{o.disconnect();add()}}).observe(document,{childList:true})})()")
            scripts.insert(script("khoj-style", self.style_js, QWebEngineScript.InjectionPoint.DocumentCreation))
        dark = self.app.store.site(host, "dark")
        S = self.settings().WebAttribute
        self.settings().setAttribute(S.JavascriptEnabled, self.app.settings["web.javascript"] and not self.app.store.site(host, "no_js", False))
        self.settings().setAttribute(S.ForceDarkMode, self.app.settings["web.force_dark"] if dark is None else dark)

    # dialogs from pages. They name the site, and a page that keeps opening them can be silenced.
    def _dialog(self, origin, text, kind, default=""):
        if self.quiet:
            return False, ""
        self.dialogs += 1
        view = QWebEngineView.forPage(self)
        d = PageDialog(view.window() if view else None, ascii_host(origin) or "This page", text, kind, default, self.dialogs > 1)
        ok = d.exec() == d.DialogCode.Accepted
        self.quiet = d.quiet
        return ok, d.answer()

    def javaScriptAlert(self, origin, text):
        self._dialog(origin, text, "alert")

    def javaScriptConfirm(self, origin, text):
        return self._dialog(origin, text, "confirm")[0]

    def javaScriptPrompt(self, origin, text, default):
        return self._dialog(origin, text, "prompt", default)

    def _ensure_style(self):
        """A script added while a navigation is starting can miss that page, so apply it again once it commits."""
        if self.style_js:
            self.runJavaScript(self.style_js, WORLD)

    def _certificate(self, error):
        key = (error.url().host(), error.type())
        if error.isOverridable() and key in self.app.cert_ok:
            error.acceptCertificate()
            return
        error.rejectCertificate()
        if error.isMainFrame():
            info = {"url": error.url(), "text": error.description(), "key": key, "ok": error.isOverridable()}
            QTimer.singleShot(150, lambda: self.cert_problem.emit(info))

    def javaScriptConsoleMessage(self, level, message, line, source):
        if source.startswith("khoj://"):
            self.app.log(f"{source}:{line} {message}")


class EdgeFullScreen:
    """The Edge engine only reports full screen; there is nothing to accept."""
    def __init__(self, on):
        self.toggleOn, self.accept = lambda: on, lambda: None


class PageDialog(QDialog):
    def __init__(self, parent, host, text, kind, default, again):
        super().__init__(parent)
        self.setWindowTitle(f"{host} says")
        self.setMinimumWidth(380)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 18)
        box.setSpacing(12)
        label = QLabel(text[:2000])
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        box.addWidget(label)
        self.edit = QLineEdit(default) if kind == "prompt" else None
        if self.edit:
            box.addWidget(self.edit)
        self.box = QCheckBox("Stop this page from showing more of these") if again else None
        if self.box:
            box.addWidget(self.box)
        S = QDialogButtonBox.StandardButton
        buttons = QDialogButtonBox(S.Ok if kind == "alert" else S.Ok | S.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    quiet = property(lambda self: bool(self.box and self.box.isChecked()))

    def answer(self):
        return self.edit.text() if self.edit else ""


class Notice(QWidget):
    """Full-tab message for errors and warnings, drawn by the browser so no page can fake its buttons."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setAutoFillBackground(True)
        outer = QHBoxLayout(self)
        outer.addStretch()
        box = QVBoxLayout()
        outer.addLayout(box, 0)
        outer.addStretch()
        box.addStretch(2)
        self.art, self.title, self.body, self.detail = QLabel(), QLabel(objectName="title"), QLabel(), QLabel(objectName="muted")
        for w in (self.title, self.body, self.detail):
            w.setWordWrap(True)
            w.setMinimumWidth(440)
            w.setMaximumWidth(520)
            w.setTextFormat(Qt.TextFormat.PlainText)
        self.buttons = QHBoxLayout()
        for w in (self.art, self.title, self.body, self.detail):
            box.addWidget(w)
            box.addSpacing(8)
        box.addSpacing(8)
        box.addLayout(self.buttons)
        box.addStretch(3)
        self.hide()

    def present(self, palette, icon, title, body, detail, buttons, tone="muted"):
        self.setStyleSheet(f"Notice {{ background: {palette['page'].name()}; }}")
        pal = self.palette()
        pal.setColor(self.backgroundRole(), palette["page"])
        self.setPalette(pal)
        self.art.setPixmap(theme.pixmap(icon, palette[tone].name(), 40))
        self.title.setText(title)
        self.body.setText(body)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        while self.buttons.count():
            w = self.buttons.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, (label, fn) in enumerate(buttons):
            b = QPushButton(label, objectName="primary" if i == 0 else "")
            b.clicked.connect(fn)
            self.buttons.addWidget(b)
        self.buttons.addStretch()
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()


class View(QWebEngineView):
    def __init__(self, tab, page):
        super().__init__(tab.pane)
        self.tab = tab
        page.setParent(self)
        self.setPage(page)

    def contextMenuEvent(self, e):
        if not self.tab.window.gestures.swallow:
            self.tab.window.page_menu(self.tab, self.lastContextMenuRequest(), e.globalPos())


class Pane(QWidget):
    """Holds the view plus anything drawn over it."""
    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.setMinimumSize(200, 120)
        self.tiled = self.lead = False
        self.status = QLabel(self, objectName="status")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.hide()

    def resizeEvent(self, e):
        # a splitter shrinks the panes it hides; their pages should not notice
        if self.isVisible() and not self.tab.window.split.arranging:
            self.fit()

    def fit(self):
        inner = self.inner()
        if self.tab.view and not self.tab.capturing:
            self.tab.view.setGeometry(inner)
        if self.tab.notice:
            self.tab.notice.setGeometry(inner)
        self.place_status()

    def inner(self):
        return self.rect().adjusted(2, 2, -2, -2) if self.tiled else self.rect()

    def set_tile(self, tiled, lead):
        """In a split every pane gets a thin frame, in the accent colour for the one in use."""
        if (tiled, lead) != (self.tiled, self.lead):
            self.tiled, self.lead = tiled, lead
            self.fit()
            self.update()

    def paintEvent(self, e):
        if self.tiled:
            p = self.tab.window.palette_
            QPainter(self).fillRect(self.rect(), p["accent"] if self.lead else QColor(128, 128, 128, 60))
        if self.tab.edge and self.tab.view.shot is not None:
            QPainter(self).drawPixmap(self.inner().topLeft(), self.tab.view.shot)

    def place_status(self):
        self.status.adjustSize()
        self.status.move(10, self.height() - self.status.height() - 10)
        self.status.raise_()


def names_answer(hosts, patience=25):
    """True once every host that exists can be looked up; False if that takes too long. Runs in a thread."""
    ends = time.time() + patience
    for host in hosts:
        while True:
            try:
                socket.getaddrinfo(host, 443)
                break
            except socket.gaierror as e:
                if e.errno not in (socket.EAI_AGAIN, 11002):       # there is no such name, so waiting will not help
                    break
            if time.time() > ends:
                return False
            time.sleep(1)
    return True


class Tab(QObject):
    changed = Signal(object)
    url_changed = Signal(object)

    def __init__(self, app, window, url="", title="", pinned=False, group=None, workspace="main"):
        super().__init__()
        self.app, self.window = app, window
        self.url, self.pinned, self.group, self.workspace = url, pinned, group, workspace
        self.view = self.notice = self.pane = self.thumb = None
        self._title, self.icon = title, app.icon_cache.get(host_of(url), QIcon())
        self.loading = self.audible = self.muted = False
        self.progress, self.last_active = 0, time.time()
        self.typed = self.capturing = False
        self.split, self._recorded = None, None
        self.sound_rect = None
        self.left, self._shown_host = ("", 0), ""
        self._scroll, self._mended = 0, {}
        self._past = None           # back and forward list of a tab whose view was let go
        self.behind = None          # Qt's view, kept while the Edge engine shows a page that was opened from it
        self._return = None         # (Edge page, history position) to go back to after leaving that engine
        self.name = ""              # given by the user, wins over the page title
        if url.startswith("khoj://"):
            self._internal_icon()

    # description ---------------------------------------------------------------------
    @property
    def title(self):
        return self.name or self._title or ("New tab" if self.url.startswith("khoj://newtab") else host_of(self.url) or self.url or "New tab")

    @property
    def host(self):
        return host_of(self.url)

    @property
    def page(self):
        return self.view.page() if self.view else None

    @property
    def edge(self):
        return isinstance(self.view, EdgeView)

    @property
    def can_back(self):
        if not self.view:
            return False
        h = self.page.history()
        return h.canGoBack() or bool(self.behind if self.edge else self._returns(h))

    @property
    def can_forward(self):
        return bool(self.view and self.page.history().canGoForward())

    def _returns(self, history):
        """True on the first page after the Edge engine was left."""
        return self._return and history.currentItemIndex() <= self._return[1] + 1

    def back(self):
        self.clear_notice()
        h = self.page.history()
        if self.edge and not h.canGoBack():
            if self.behind:
                self._leave_edge()
        elif not self.edge and self._returns(h):
            url, at = self._return
            if at >= 0:
                h.goToItem(h.itemAt(at))        # so that another Back finds the page before the video
            self._to_edge(QUrl(url), keep=at >= 0)
        else:
            self.view.back()

    @property
    def asleep(self):
        if not self.view:
            return self.url != ""
        return self.page.lifecycleState() == State.Discarded

    def to_dict(self):
        return {"url": self.url, "title": self._title, "pinned": self.pinned, "group": self.group, "ws": self.workspace, "split": self.split, "name": self.name}

    # life ------------------------------------------------------------------------------
    def ensure(self):
        """Create the web view the first time the tab is shown."""
        if self.pane is None:
            self.pane = Pane(self)
            # A page lays itself out as it loads, so it needs its real size before that, even in a background tab
            self.pane.setParent(self.window.split.stage)
            self.pane.resize(self.window.page_size())
        if self.view is None and self.app.edge.wants(self.url):
            self._attach_edge(self.url)
        elif self.view is None:
            self._attach(Page(self.app, self.window.profile_for(self.workspace), self.window.private, None))
            if self.url:
                self._apply_zoom(self.host)
                if self._past:
                    QDataStream(self._past, QIODevice.OpenModeFlag.ReadOnly) >> self.page.history()     # also loads the page
                    if self._scroll > 0:
                        page, y = self.page, int(self._scroll)
                        page.loadFinished.connect(lambda _: page.runJavaScript(f"scrollY || scrollTo(0, {y})", WORLD), Qt.ConnectionType.SingleShotConnection)
                if not self._past or not self.page.history().count():
                    self.view.setUrl(QUrl(self.url))
            self._past = None
        return self.pane

    def _attach(self, page):
        self.view = View(self, page)
        self.view.setGeometry(self.pane.inner())
        self.view.show()
        if not self.pane.isVisible():
            self.window.split.warm(self.pane, page)
        page.hosted = True
        page.elsewhere.connect(self._to_edge)
        page.setAudioMuted(self.muted)
        page.titleChanged.connect(self._on_title)
        page.urlChanged.connect(self._on_url)
        page.iconChanged.connect(self._on_icon)
        page.loadingChanged.connect(self._on_loading)
        page.loadProgress.connect(self._on_progress)
        page.linkHovered.connect(self._on_hover)
        page.recentlyAudibleChanged.connect(lambda on: self._set("audible", on))
        page.audioMutedChanged.connect(lambda on: self._set("muted", on))
        page.lifecycleStateChanged.connect(lambda _: self.changed.emit(self))
        page.newWindowRequested.connect(self._on_new_window)
        page.windowCloseRequested.connect(lambda: self.window.close_tab(self))
        page.fullScreenRequested.connect(lambda r: self.window.page_fullscreen(self, r))
        page.renderProcessTerminated.connect(self._on_crash)
        page.permissionRequested.connect(lambda p: self.window.ask_permission(self, p))
        page.authenticationRequired.connect(lambda url, auth: self.window.authenticate(f"{ascii_host(url)} asks for a username and password", auth))
        page.proxyAuthenticationRequired.connect(lambda url, auth, host: self.window.authenticate(f"The proxy {host} asks for a username and password", auth))
        page.desktopMediaRequested.connect(lambda r: self.window.share_screen(self, r))
        page.fileSystemAccessRequested.connect(lambda r: self.window.ask_file_access(self, r))
        page.outside.connect(lambda url: self.window.ask_outside(self, url))
        page.blocked.connect(self._on_blocked)
        page.cert_problem.connect(self._on_certificate)
        page.login_used.connect(lambda *a: self.window.offer_password(self, *a))
        page.zapped.connect(self._on_zap)
        page.media_failed.connect(lambda: self.window.offer_other_browser(self))
        page.printRequested.connect(lambda: self.window.run("print"))

    # the other engine -----------------------------------------------------------------------
    def _attach_edge(self, url, popup=None):
        ws = self.app.workspace(self.workspace) or {}
        name = f"ws-{self.workspace}" if ws.get("isolated") else "web"
        v = self.view = EdgeView(self.window, url, self.window.profile_for(self.workspace), name, self.pane, popup)
        v.setGeometry(self.pane.inner())
        v.setAudioMuted(self.muted)
        v.titleChanged.connect(self._on_title)
        v.urlChanged.connect(self._on_url)
        v.iconChanged.connect(self._on_icon)
        v.loading.connect(self._edge_loading)
        v.audible.connect(lambda on: self._set("audible", on))
        v.muted.connect(lambda on: self._set("muted", on))
        v.fullscreen.connect(lambda on: self.window.page_fullscreen(self, EdgeFullScreen(on)))
        v.opened.connect(lambda to, behind: self.window.new_tab(to, after=self, activate=not behind))
        v.popup.connect(lambda pair: self.window.new_tab("", after=self, blank=True)._to_edge(QUrl(), pair))
        v.asked.connect(lambda p: self.window.ask_permission(self, p))
        v.blocked.connect(self._on_blocked)
        v.closing.connect(lambda: self.window.close_tab(self))
        v.crashed.connect(self._edge_crashed)
        v.unavailable.connect(self._leave_edge)
        v.focused.connect(lambda: self in self.window.shown_tabs and self.window.activate(self))
        v.login_used.connect(lambda *a: self.window.offer_password(self, *a))
        v.zapped.connect(self._on_zap)
        self._apply_zoom(host_of(url))
        v.show()

    def _to_edge(self, url, popup=None, keep=None):
        """Go on in the Edge engine. Qt's view waits behind it, so that Back works."""
        old, self._return = self.view, None
        if self.edge:
            self.view.setUrl(url)
            return
        focused = old.hasFocus() or old.isAncestorOf(self.window.focusWidget() or self.window)
        page = old.page()
        old.hide()
        page.blockSignals(True)
        self.loading = False
        if page.url().isEmpty() or keep is False:       # nothing there to come back to
            old.deleteLater()
        else:
            self.behind = old
            if not keep:
                page.setLifecycleState(State.Frozen)
        self.view = None
        self.url, self._title, self._recorded = url.toString(), "", None
        self.icon = self.app.icon_cache.get(self.host, QIcon())
        self._attach_edge(self.url, popup)
        if focused and self is self.window.current:
            self.view.setFocus()
        self.url_changed.emit(self)
        self.changed.emit(self)

    def _leave_edge(self, url=None):
        """Back to Qt's engine: to a new address, or to the page this one was opened from."""
        self._drop_edge()
        self.loading = self.audible = False
        if self.behind:
            self.view, self.behind = self.behind, None
            self.page.blockSignals(False)
            self.page.setLifecycleState(State.Active)
            self.view.setGeometry(self.pane.inner())
            self.view.show()
        else:
            self._attach(Page(self.app, self.window.profile_for(self.workspace), self.window.private, None))
        if url:
            if self.app.edge.wants(self.url):
                self._return = (self.url, self.page.history().currentItemIndex())
            self.url = url
            self.view.setUrl(QUrl(url))
        else:
            self._recorded = None
            self._title = self.page.title()
            self._on_url(self.page.url())
        if self is self.window.current:
            self.window.focus_page()
        self.changed.emit(self)

    def _drop_edge(self):
        self.view.shut()
        self.view.hide()
        self.view.deleteLater()
        self.view = None

    def _edge_loading(self, on):
        self.loading = on
        self.progress = 30 if on else 100
        if on:
            self.clear_notice()
            self.app.shields.page_counts.pop(self.host, None)
        else:
            self._record()
        self.changed.emit(self)

    def _edge_crashed(self):
        def again():
            self.clear_notice()
            self._drop_edge()
            self._attach_edge(self.url)
        self.show_notice("ghost", "This page crashed", "Other tabs are not affected.", "", [("Reload", again)])

    def adopt(self, request):
        """Become the target of a window.open() or target=_blank request."""
        self.ensure()
        request.openIn(self.page)

    def load(self, url, typed=False):
        self.typed = typed
        self.clear_notice()
        self.url = url
        self._title, self._past = "", None
        if self.view:
            want = self.app.edge.wants(url)
            if self.edge and not want:
                self.url = self.view.url().toString()
                self._leave_edge(url)
            elif want and not self.edge:
                self._to_edge(QUrl(url))
            else:
                if not self.edge:
                    self.page.upgrading = None
                self.view.setUrl(QUrl(url))
        self.changed.emit(self)

    def doze(self):
        """Sleep, unless something typed here would be lost or the page is in a call."""
        if not self.view or self.pane.isVisible() or not self.edge and self.page.recommendedState() == State.Active or self.url.startswith("khoj://"):
            return
        seen = self.last_active
        if self.edge:
            self.page.runJavaScript("!!window.__khoj?.typed", lambda typed: self.last_active == seen and not typed and self.sleep())
            return

        def answer(found):
            state, y = (int(x) for x in (found or "0 0").split())       # 0: unsent text, 1: keeps data that lives only as long as its view, 2: neither
            if not self.view or self.last_active != seen or not state:
                return
            past = QByteArray()
            QDataStream(past, QIODevice.OpenModeFlag.WriteOnly) << self.page.history()
            if self.sleep() and state == 2:     # a sleeping page's view still holds about 27 MB; `ensure` brings it all back
                self._past, self._scroll = past, y
                self._drop_view()
                self.changed.emit(self)
        self.page.runJavaScript("(() => { let kept = 1; try { kept = sessionStorage.length } catch {} return `${window.__khoj?.typed ? 0 : kept ? 1 : 2} ${Math.round(scrollY)}` })()", WORLD, answer)

    def sleep(self):
        if self.edge:
            if self.pane.isVisible() or self.audible:
                return False
            self._drop_view()           # a site in this engine takes a few hundred MB; it opens again at its address
            self.changed.emit(self)
            return True
        # some pages never finish loading; after a minute in the background that no longer counts as busy
        if (self.view and not self.pane.isVisible() and not self.audible and not (self.loading and time.time() - self.last_active < 60)
                and self.page.lifecycleState() != State.Discarded and not self.page.inspectedPage()
                and not self.page.devToolsPage() and not self.url.startswith("khoj://")):
            self.page.setLifecycleState(State.Discarded)
            return True
        return False

    def capture(self):
        if self.view and self.pane.isVisible() and self.view.width() > 50 and not self.window.private:
            shot = self.view.grab()
            if not shot.isNull():
                self.thumb = shot.scaled(QSize(240, 150), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                         Qt.TransformationMode.SmoothTransformation).copy(0, 0, 240, 150)
                return shot
        return None

    def dispose(self):
        self._drop_view()
        self.deleteLater()

    def _drop_view(self):
        if self.edge:
            self.view.shut()
        elif self.view:
            self.view.stop()
        if self.pane:
            self.pane.hide()
            self.pane.setParent(None)
            self.pane.deleteLater()
        self.view = self.pane = self.notice = self.behind = None

    # page events --------------------------------------------------------------------------
    def _set(self, name, value):
        setattr(self, name, value)
        self.changed.emit(self)

    def _on_title(self, title):
        if title and not title.startswith(("http://", "https://", "khoj://")):
            self._title = title
        if self._recorded and self._recorded.rstrip("/") == self.url.rstrip("/"):
            self.app.store.set_title(self._recorded, self._title or self._recorded)
        self.changed.emit(self)

    def _on_url(self, url):
        text = url.toString()
        if not text or text == "about:blank" and self.url:
            return
        if host_of(text) != self.host:
            self.icon = self.app.icon_cache.get(host_of(text), QIcon())
            self._apply_zoom(host_of(text))
        self.url = text
        if self._shown_host != self.host:
            self.left = (self._shown_host, time.time())     # a question from there may still be on its way
            self._shown_host = self.host
        if text.startswith("khoj://"):
            self._internal_icon()
        if not self.loading:
            self._record()          # in-page navigation
        self.url_changed.emit(self)
        self.changed.emit(self)

    def _internal_icon(self):
        name = {"newtab": "house", "settings": "settings", "history": "history", "bookmarks": "bookmark",
                "downloads": "download", "privacy": "shield", "security": "shield-check", "tasks": "activity",
                "extensions": "puzzle", "assistant": "sparkles", "notes": "notebook-pen", "profiles": "users",
                "flags": "flask-conical", "passwords": "key-round", "reading": "book-open-text", "tabs": "list-tree", "about": "info"}.get(urlsplit(self.url).hostname, "info")
        self.icon = theme.icon(name, self.window.palette_["accent_text"], 16)

    def _apply_zoom(self, host):
        if self.view:       # a page can report the end of its loading just after the tab went to sleep
            self.view.setZoomFactor(self.app.store.site(host, "zoom", self.app.settings["web.zoom"]) / 100)

    def _on_icon(self, icon):
        if not icon.isNull() and not self.url.startswith("khoj://"):
            self.icon = icon
            if not self.window.private:
                self.app.remember_icon(self.host, icon)
            self.changed.emit(self)

    def _on_progress(self, n):
        self.progress = n
        self.changed.emit(self)

    def _on_loading(self, info):
        S = QWebEngineLoadingInfo.LoadStatus
        status = info.status()
        self.loading = status == S.LoadStartedStatus
        if self.loading:
            self.clear_notice()
            self.app.shields.page_counts.pop(host_of(info.url().toString()), None)
        elif status == S.LoadSucceededStatus:
            self._apply_zoom(self.host)
            self._record()
            self.window.check_player(self)
            self._check_lost()
        elif status == S.LoadFailedStatus and not info.isDownload():
            self._on_error(info)
        self.changed.emit(self)

    def _check_lost(self):
        """Some networks stop answering name lookups for a few seconds when a page asks for many at once. Styles and
        scripts are then missing until a reload, so reload once as soon as the names can be found again."""
        view, url = self.view, self.url
        if not url.startswith("http") or time.time() - self._mended.get(url, 0) < 120:
            return

        def got(text):
            shields, encoded = self.app.shields, bool(self.app.settings["privacy.dns"])
            on = shields.enabled_for(self.host)
            lost = [x for x in json.loads(text or "[]") if not (on and shields.check(x[1], url, "stylesheet" if x[0] == "link" else "script")[0])]
            # a missing file is refused at once; only a lookup or connection that timed out takes seconds
            hosts = {QUrl(src).host() for _, src, took in lost if took > 2500}
            if hosts and self.view is view:
                run(lambda: encoded or names_answer(hosts), lambda ok, _: ok and self.view is view and self.url == url and self._reload_lost())
        self.page.runJavaScript("JSON.stringify((window.__khojLost || []).slice(0, 200))", WORLD, got)

    def _reload_lost(self):
        url, view = self.url, self.view
        self._mended = {url: time.time()}

        def used(yes):
            if self.view is not view or self.url != url:
                return
            if yes:
                self.window.infobar("wifi-off", "Parts of this page are missing because the connection dropped out for a moment.", [("Reload", view.reload)])
            else:
                view.reload()
        self.page.runJavaScript("!!navigator.userActivation?.hasBeenActive || !!window.__khoj?.typed", WORLD, used)

    def _record(self):
        url = QUrl(self.url)
        if not url.path():
            url.setPath("/")        # example.com and example.com/ are one page
        url = url.toString()
        if self.window.private or not self.app.settings["privacy.history"] or self._recorded == url or not url.startswith(("http://", "https://")):
            return
        self._recorded = url
        self.app.store.visit(url, self._title, self.typed)
        self.typed = False

    def _on_hover(self, url):
        self.pane.status.setVisible(bool(url))
        if url:
            fm = self.pane.status.fontMetrics()
            self.pane.status.setText(fm.elidedText(url, Qt.TextElideMode.ElideMiddle, max(200, self.pane.width() // 2)))
            self.pane.place_status()

    def _on_new_window(self, request):
        D = QWebEngineNewWindowRequest.DestinationType
        dest = request.destination()
        shift = QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier
        if dest == D.InNewWindow and request.isUserInitiated() and shift:
            self.window.peek(request.requestedUrl().toString(), self)
            return
        target = request.requestedUrl()
        shields = self.app.shields
        if (target.scheme() in ("http", "https") and shields.enabled_for(self.host) and site_of(target.host()) != site_of(QUrl(self.url).host())
                and (shields.is_popup_ad(target.host()) or shields.should_block(target.toString(), self.url, "document"))):
            shields.count("blocked", self.host, "" if self.window.private else target.host())
            self.window.toast(f"Pop-up from {ascii_host(target)} blocked", "Open it", lambda: self.window.new_tab(target.toString(), after=self))
            return
        tab = self.window.new_tab("", after=self, activate=dest != D.InNewBackgroundTab, blank=True)
        tab.adopt(request)

    def _on_zap(self, selector):
        host = self.host
        self.app.store.set_site(host, "zaps", self.app.store.site(host, "zaps", []) + [selector])
        self.page.runJavaScript(f"window.__khoj.style('khoj-zap-'+Date.now(), {json.dumps(selector + '{display:none!important}')})", WORLD)
        self.window.toast("Hidden on this site from now on", "Undo", lambda: self._unzap(host, selector))

    def _unzap(self, host, selector):
        left = [z for z in self.app.store.site(host, "zaps", []) if z != selector]
        self.app.store.set_site(host, "zaps", left or None)
        self.view.reload()

    # problems ---------------------------------------------------------------------------------
    def clear_notice(self):
        if self.notice:
            self.notice.hide()
        if self.edge and self.view.isHidden():
            self.view.show()

    def show_notice(self, *args, **kw):
        if self.notice is None:
            self.notice = Notice(self.pane)
        if self.edge:
            self.view.hide()            # it would cover the message
        self.notice.present(self.window.palette_, *args, **kw)

    def _retry(self, url):
        self.clear_notice()
        self.view.setUrl(QUrl(url))

    def _on_error(self, info):
        name, url = info.errorString(), info.url()
        if info.errorDomain() == QWebEngineLoadingInfo.ErrorDomain.HttpStatusCodeDomain or "ERR_ABORTED" in name:
            return
        if "ERR_CERT" in name or "ERR_BLOCKED_BY_CLIENT" in name:
            return
        host, address = url.host(), url.toString()
        if host == self.page.upgrading and url.scheme() == "https":
            plain = QUrl(url)
            plain.setScheme("http")

            def go():
                self.app.shields.http_ok.add(host)
                self._retry(plain.toString())
            self.show_notice("lock-open", f"{host} has no secure version", "Khoj tried HTTPS because HTTPS-only mode is on, and the "
                             "site did not answer. Over plain HTTP, anyone on the network can read or change this page.", name,
                             [("Go back", lambda: self.window.run("back")), ("Continue with HTTP", go)], tone="warn")
            return
        kinds = [
            ("INTERNET_DISCONNECTED", "wifi-off", "You're offline", "Reconnect to the internet and try again."),
            ("NAME_NOT_RESOLVED", "globe", f"Can't find {host}", "Check the address for typos. If it looks right, your DNS server may be down."),
            ("CONNECTION_REFUSED", "globe", f"{host} refused to connect", "The computer is there, but nothing is accepting connections on that port."),
            ("TIMED_OUT", "clock", f"{host} took too long to answer", "The site may be busy or down."),
        ]
        art, title, body = next(((a, t, b) for k, a, t, b in kinds if k in name),
                                ("triangle-alert", f"Can't open {host or 'this page'}", "The connection failed before the page arrived."))
        self.show_notice(art, title, body, name, [("Try again", lambda: self._retry(address))])

    def _on_certificate(self, info):
        host = info["url"].host()
        buttons = [("Go back", lambda: self.window.run("back"))]
        if info["ok"]:
            def proceed():
                self.app.cert_ok.add(info["key"])
                self._retry(info["url"].toString())
            buttons.append(("Continue anyway", proceed))
        self.show_notice("shield-alert", f"{host} can't prove who it is", "Someone could be intercepting your connection. "
                         "Don't enter passwords or card details here.", info["text"], buttons, tone="danger")

    def _on_blocked(self, reason, url):
        host = url.host()

        def proceed():
            self.app.shields.allowed_malware.add(host)
            self._retry(url.toString())
        if reason != "malware":
            why = "It is on your own list of blocked sites." if reason == "mine" else f"You turned on blocking for {CATEGORIES[reason][0].lower()}."
            self.show_notice("ban", f"{host} is blocked", why, "Change this in Settings, Privacy and security.",
                             [("Go back", self._leave), ("Open it this once", proceed)])
            return
        self.show_notice("shield-alert", f"Khoj blocked {host}", "This address is on a threat-intelligence list of sites that "
                         "spread malware, steal logins or run scams.", "Source: HaGeZi Threat Intelligence Feeds",
                         [("Go back", self._leave), ("Open it anyway", proceed)], tone="danger")

    def _leave(self):
        self.clear_notice()
        if not self.page.url().toString() or self.edge and not self.can_back:
            self.load("khoj://newtab")

    def _on_crash(self, status, code):
        if status == QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
            return
        self.show_notice("ghost", "This page crashed", "Other tabs are not affected.", f"Exit code {code}",
                         [("Reload", lambda: self._retry(self.url))])
