"""Small floating surfaces: site panel, toasts, info bars, find bar, the peek overlay and the side dock."""
from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWebEngineCore import QWebEngineFindTextResult, QWebEnginePage, QWebEnginePermission
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QPlainTextEdit, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ..core.guard import ascii_host
from . import motion, theme
from .edge import EdgeView

P = QWebEnginePermission.PermissionType
PERMISSIONS = {
    P.MediaAudioCapture: "use your microphone", P.MediaVideoCapture: "use your camera",
    P.MediaAudioVideoCapture: "use your camera and microphone", P.DesktopVideoCapture: "see your screen",
    P.DesktopAudioVideoCapture: "see your screen and hear its audio", P.Notifications: "show notifications",
    P.Geolocation: "know your location", P.ClipboardReadWrite: "read your clipboard",
    P.LocalFontsAccess: "list your installed fonts", P.MouseLock: "hide your mouse pointer",
}
PERMISSION_NAMES = {
    P.MediaAudioCapture: "Microphone", P.MediaVideoCapture: "Camera", P.MediaAudioVideoCapture: "Camera and microphone",
    P.DesktopVideoCapture: "Screen", P.DesktopAudioVideoCapture: "Screen and audio", P.Notifications: "Notifications",
    P.Geolocation: "Location", P.ClipboardReadWrite: "Clipboard", P.LocalFontsAccess: "Fonts", P.MouseLock: "Pointer lock",
}


def tool(icon, tip, fn, palette, size=18, box=32):
    b = motion.IconButton()
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setFixedSize(box, box)
    b.setIconSize(QSize(size, size))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.icon_name = icon
    b.setIcon(theme.icon(icon, palette["text"], size))
    b.clicked.connect(lambda: fn())
    return b


WAKE = 500


class InfoBar(QFrame):
    def __init__(self, palette, icon, text, buttons, on_close=None):
        super().__init__(objectName="infobar")
        self.on_close, self.tab = on_close, None       # with a tab set, only shown along with that tab
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 7, 7, 7)
        art = QLabel()
        art.setPixmap(theme.pixmap(icon, palette["accent_text"].name(), 18))
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        row.addWidget(art)
        row.addWidget(label, 1)
        for i, (name, fn) in enumerate(buttons):
            b = QPushButton(name, objectName="primary" if i == 0 else "")
            b.clicked.connect(lambda _=False, f=fn: (self._done(), f()))
            row.addWidget(b)
        row.addWidget(tool("x", "Dismiss", self.dismiss, palette, 16, 28))
        # a page can time a prompt so that a click meant for it lands here, so the buttons wake up a moment later
        for b in self.findChildren(QPushButton):
            b.setEnabled(False)
        QTimer.singleShot(WAKE, self, lambda: [b.setEnabled(True) for b in self.findChildren(QPushButton)])

    def _done(self):
        self.on_close = None
        self.hide()
        self.deleteLater()

    def dismiss(self):
        fn = self.on_close
        self._done()
        if fn:
            fn()


class Toast(QFrame):
    def __init__(self, window):
        super().__init__(window, objectName="popup")
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 9, 10, 9)
        self.label, self.button = QLabel(), QPushButton()
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.label)
        row.addWidget(self.button)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(lambda: motion.vanish(self))
        self._fn = None
        self.button.clicked.connect(self._click)
        self.hide()

    def _click(self):
        self.hide()
        if self._fn:
            self._fn()

    def say(self, text, action="", fn=None):
        self.label.setText(text)
        self.button.setVisible(bool(action))
        self.button.setText(action)
        self._fn = fn
        fresh = not self.isVisible()
        motion._stop(self)
        self.setGraphicsEffect(None)
        self.adjustSize()
        w = self.parentWidget()
        self.move((w.width() - self.width()) // 2, w.height() - self.height() - 28)
        self.show()
        self.raise_()
        if fresh:
            motion.appear(self, 14)
        self.timer.start(6000 if action else 3000)


class FindBar(QFrame):
    def __init__(self, window):
        super().__init__(window, objectName="popup")
        self.win = window
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 6, 6)
        self.input, self.count = QLineEdit(), QLabel(objectName="muted")
        self.input.setPlaceholderText("Find in page")
        self.input.setFixedWidth(230)
        self.count.setMinimumWidth(56)
        p = window.palette_
        row.addWidget(self.input)
        row.addWidget(self.count)
        row.addWidget(tool("chevron-up", "Previous match", lambda: self.search(True), p, 16, 28))
        row.addWidget(tool("chevron-down", "Next match", self.search, p, 16, 28))
        row.addWidget(tool("x", "Close", self.close_, p, 16, 28))
        self.input.textChanged.connect(lambda _: self.search())
        self.input.installEventFilter(self)
        self.hide()

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.KeyPress:
            if e.key() == Qt.Key.Key_Escape:
                self.close_()
                return True
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.search(bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                return True
        return False

    def open_(self):
        self.adjustSize()
        area = self.win.split
        at = area.mapTo(self.win, QPoint(area.width() - self.width() - 16, 12))
        fresh = not self.isVisible()
        self.move(at)
        self.show()
        self.raise_()
        if fresh:
            motion.appear(self, -10)
        self.input.setFocus()
        self.input.selectAll()
        self.search()

    def search(self, back=False):
        page = self.win.current.page if self.win.current else None
        if not page:
            return
        flags = QWebEnginePage.FindFlag.FindBackward if back else QWebEnginePage.FindFlag(0)
        text = self.input.text()

        def got(r: QWebEngineFindTextResult):
            self.count.setText(f"{r.activeMatch()} of {r.numberOfMatches()}" if text and r.numberOfMatches() else
                               "No match" if text else "")
        page.findText(text, flags, got)

    def close_(self):
        motion.vanish(self)
        if self.win.current and self.win.current.page:
            self.win.current.page.findText("")
        self.win.focus_page()


class SitePanel(QFrame):
    """Everything about the current site: connection, shields, permissions, zoom, styles, data."""
    def __init__(self, window, tab):
        super().__init__(window, Qt.WindowType.Popup)
        self.setObjectName("popup")
        self.win, self.tab, app, p = window, tab, window.app, window.palette_
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFixedWidth(330)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(8)
        host, web = tab.host, tab.url.startswith(("http://", "https://"))
        head = QLabel(ascii_host(tab.url) if web else "Khoj page", objectName="title")
        head.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(head)
        if not web:
            box.addWidget(QLabel("This page is part of the browser.", objectName="muted"))
            return
        secure = tab.url.startswith("https://")
        exception = any(k[0] == QUrl(tab.url).host() for k in app.cert_ok)
        self._line(box, "lock-open" if not secure or exception else "lock",
                   "Certificate problem ignored by you" if exception else
                   "Connection is encrypted" if secure else "Connection is not encrypted",
                   p["warn"] if not secure or exception else p["good"])
        n = app.shields.page_counts[host]
        shield = QCheckBox("Block ads and trackers here")
        shield.setChecked(app.shields.enabled_for(host))
        shield.setEnabled(app.settings["privacy.shields"])
        shield.toggled.connect(lambda on: (app.shields.set_site(host, on), tab.view.reload(), self.close()))
        box.addWidget(shield)
        state = app.shields.status
        box.addWidget(QLabel(f"{n} request{'s' if n != 1 else ''} blocked on this page" if state == "ready"
                             else f"Filter lists: {state}", objectName="muted", wordWrap=True))
        dark = QCheckBox("Force dark colours here")
        saved = app.store.site(host, "dark")
        dark.setChecked(app.settings["web.force_dark"] if saved is None else saved)
        dark.toggled.connect(lambda on: (app.store.set_site(host, "dark", on), tab.view.reload()))
        dark.setVisible(not tab.edge)
        box.addWidget(dark)
        if app.edge.ready() and app.settings["web.edge"]:
            other = QCheckBox("Use the Windows engine here")
            other.setToolTip("For video and music that Khoj's own engine cannot play. Ads are blocked there too, but fingerprints are not blurred.")
            other.setChecked(tab.edge)
            other.toggled.connect(lambda on: (app.store.set_site(host, "engine", "edge" if on else "khoj"), self.close(), tab.load(tab.url)))
            box.addWidget(other)

        no_js = QCheckBox("Block scripts here")
        no_js.setChecked(bool(app.store.site(host, "no_js")))
        no_js.toggled.connect(lambda on: (app.store.set_site(host, "no_js", on or None), tab.view.reload()))
        no_js.setVisible(not tab.edge)
        box.addWidget(no_js)
        home = QCheckBox("Let it reach my home network")
        home.setToolTip("Needed by a few sites that talk to a program or device of yours")
        home.setChecked(bool(app.store.site(host, "home_network")))
        home.setVisible(app.settings["privacy.home_network"])
        home.toggled.connect(lambda on: (app.store.set_site(host, "home_network", on or None), tab.view.reload()))
        box.addWidget(home)
        awake = QCheckBox("Never put this site to sleep")
        awake.setToolTip("For sites that must keep working in the background, such as chat")
        awake.setChecked(bool(app.store.site(host, "awake")))
        awake.toggled.connect(lambda on: app.store.set_site(host, "awake", on or None))
        box.addWidget(awake)
        forget = QCheckBox("Forget this site when I close it")
        forget.setToolTip("Deletes its cookies and saved data when its last tab closes")
        forget.setChecked(bool(app.store.site(host, "forget")))
        forget.toggled.connect(lambda on: app.store.set_site(host, "forget", on or None))
        box.addWidget(forget)

        zoom = QHBoxLayout()
        label = QLabel()
        show = lambda: label.setText(f"Zoom {round(tab.view.zoomFactor() * 100)}%")
        show()
        zoom.addWidget(label, 1)
        for icon, tip, cmd in (("minus", "Zoom out", "zoom_out"), ("plus", "Zoom in", "zoom_in"), ("undo-2", "Reset", "zoom_reset")):
            zoom.addWidget(tool(icon, tip, lambda c=cmd: (window.run(c), show()), p, 16, 28))
        box.addLayout(zoom)

        perms = [x for x in tab.page.home.listPermissionsForOrigin(QUrl(tab.url))
                 if x.state() in (QWebEnginePermission.State.Granted, QWebEnginePermission.State.Denied)]
        if perms:
            box.addWidget(QLabel("Permissions", objectName="muted"))
        for x in perms:
            row = QHBoxLayout()
            granted = x.state() == QWebEnginePermission.State.Granted
            row.addWidget(QLabel(f"{PERMISSION_NAMES.get(x.permissionType(), 'Other')}: {'allowed' if granted else 'blocked'}"), 1)
            b = QPushButton("Reset")
            b.clicked.connect(lambda _=False, perm=x, btn=b: (perm.reset(), btn.setEnabled(False)))
            row.addWidget(b)
            box.addLayout(row)

        zaps = app.store.site(host, "zaps", [])
        actions = [("Edit this site's styles", lambda: window.run("site_css")), ("Hide an element", lambda: window.run("zap"))]
        if zaps:
            actions.append((f"Show {len(zaps)} hidden element{'s' if len(zaps) != 1 else ''}",
                            lambda: (app.store.set_site(host, "zaps", None), tab.view.reload())))
        actions.append(("Delete this site's cookies", self._clear))
        for name, fn in actions:
            b = QPushButton(name)
            b.clicked.connect(lambda _=False, f=fn: (self.close(), f()))
            box.addWidget(b)

    def _line(self, box, icon, text, color):
        row = QHBoxLayout()
        art = QLabel()
        art.setPixmap(theme.pixmap(icon, QColor(color).name(), 16))
        row.addWidget(art)
        row.addWidget(QLabel(text), 1)
        box.addLayout(row)

    def _clear(self):
        n = self.win.app.cookies(self.tab.page.home).delete_host(self.tab.host)
        self.win.app.edge.delete_host(self.tab.host)
        self.win.toast("Cookies deleted" if self.tab.edge else f"{n} cookie{'s' if n != 1 else ''} deleted")
        self.tab.view.reload()


class StyleEditor(QDialog):
    def __init__(self, window, tab):
        super().__init__(window)
        self.setWindowTitle(f"Styles for {tab.host}")
        self.resize(520, 380)
        store, host = window.app.store, tab.host
        box = QVBoxLayout(self)
        box.addWidget(QLabel(f"CSS added to every page on {host}", objectName="muted"))
        edit = QPlainTextEdit(store.site(host, "css", ""))
        edit.setPlaceholderText("body { font-family: Georgia, serif !important; }")
        box.addWidget(edit)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

        def save():
            store.set_site(host, "css", edit.toPlainText().strip() or None)
            tab.view.reload()
        self.accepted.connect(save)


class LoginDialog(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle("Sign in")
        box = QVBoxLayout(self)
        label = QLabel(title, wordWrap=True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        self.user, self.password = QLineEdit(placeholderText="Username"), QLineEdit(placeholderText="Password")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        for w in (label, self.user, self.password, buttons):
            box.addWidget(w)
        self.setMinimumWidth(360)


class SharePicker(QDialog):
    """Choose what a page may capture. Nothing is shared until a row is picked."""
    def __init__(self, parent, title, request):
        super().__init__(parent)
        self.setWindowTitle("Share your screen")
        box = QVBoxLayout(self)
        label = QLabel(title, wordWrap=True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        self.list, self.sources = QListWidget(), []
        for kind, model in (("screen", request.screensModel()), ("window", request.windowsModel())):
            for i in range(model.rowCount()):
                self.list.addItem(str(model.index(i, 0).data() or kind.title()))
                self.sources.append((kind, model.index(i, 0)))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        share = buttons.addButton("Share", QDialogButtonBox.ButtonRole.AcceptRole)
        share.setEnabled(False)
        self.list.itemSelectionChanged.connect(lambda: share.setEnabled(self.choice() is not None))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        for w in (label, self.list, buttons):
            box.addWidget(w)
        self.setMinimumSize(420, 360)

    def choice(self):
        return self.sources[self.list.currentRow()] if self.list.selectedItems() else None


class Peek(QWidget):
    """Shift+click a link to look at it without leaving the page."""
    def __init__(self, window):
        super().__init__(window)
        self.win, self.view = window, None
        self.card = QFrame(self, objectName="popup")
        box = QVBoxLayout(self.card)
        box.setContentsMargins(6, 6, 6, 6)
        head = QHBoxLayout()
        self.label = QLabel(objectName="muted")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        p = window.palette_
        head.addSpacing(6)
        head.addWidget(self.label, 1)
        head.addWidget(tool("maximize-2", "Open as tab", self._keep, p, 16, 28))
        head.addWidget(tool("x", "Close", self.close_, p, 16, 28))
        box.addLayout(head)
        self.slot = QVBoxLayout()
        box.addLayout(self.slot, 1)
        self.hide()

    def open_(self, url, page):
        self._drop()
        self.view = QWebEngineView()
        page.setParent(self.view)
        self.view.setPage(page)
        page.newWindowRequested.connect(lambda r: self.win.new_tab(r.requestedUrl().toString()))
        page.urlChanged.connect(lambda u: self.label.setText(ascii_host(u)))
        self.slot.addWidget(self.view)
        self.view.setUrl(QUrl(url))
        self.win.veil.cover(self.win.rect())
        self.fit()
        self.show()
        self.raise_()
        self.win.veil.raise_()
        self.view.setFocus()

    def fit(self):
        self.setGeometry(self.parentWidget().rect())
        self.card.setGeometry(self.rect().adjusted(self.width() // 8, 40, -self.width() // 8, -30))

    def _drop(self):
        if self.view:
            self.view.setParent(None)
            self.view.deleteLater()
            self.view = None

    def _keep(self):
        url = self.view.url().toString()
        self.close_()
        self.win.new_tab(url, after=self.win.current)

    def close_(self):
        if self.isVisible():
            self.win.veil.cover(self.win.rect())
        self._drop()
        self.hide()

    def mousePressEvent(self, e):
        self.close_()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close_()

    def paintEvent(self, e):
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, 120))


class Dock(QFrame):
    """Side panel for web apps, the assistant and notes. Each keeps running while hidden."""
    closed = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.win, self.views, self.key = window, {}, None
        self.setMinimumWidth(280)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        head = QHBoxLayout()
        head.setContentsMargins(10, 0, 0, 0)
        self.title = QLabel()
        p = window.palette_
        head.addWidget(self.title, 1)
        self.buttons = [tool("rotate-cw", "Reload panel", lambda: self.views[self.key].reload(), p, 15, 28),
                        tool("external-link", "Open as tab", self._pop, p, 15, 28), tool("x", "Close panel", self.close_, p, 15, 28)]
        for b in self.buttons:
            head.addWidget(b)
        box.addLayout(head)
        self.body = QWidget()
        self.body.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.stack = QVBoxLayout(self.body)
        self.stack.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.body, 1)
        self.hide()

    def toggle(self, key, title, url):
        if self.isVisible() and self.key == key:
            self.close_()
            return
        for v in self.views.values():
            v.hide()
        if key not in self.views:
            if self.win.app.edge.wants(url):
                self._dock_edge(key, url)
        if key not in self.views:
            view = QWebEngineView(self.body)
            page = self.win.make_page(view)
            page.newWindowRequested.connect(lambda r: self.win.new_tab(r.requestedUrl().toString()))
            page.permissionRequested.connect(lambda perm: self.win.ask_permission(None, perm))
            view.setPage(page)
            view.setUrl(QUrl(url))
            self.stack.addWidget(view)
            self.views[key] = view
        self.key = key
        self.title.setText(title)
        self.views[key].show()
        self.show()
        self.views[key].setFocus()

    def _dock_edge(self, key, url):
        ws = self.win.app.workspace(self.win.workspace) or {}
        v = EdgeView(self.win, url, self.win.profile_for(self.win.workspace), f"ws-{ws['id']}" if ws.get("isolated") else "web", self.body)
        v.opened.connect(lambda to, behind: self.win.new_tab(to, activate=not behind))
        v.popup.connect(lambda pair: self.win.new_tab("", blank=True)._to_edge(QUrl(), pair))
        v.asked.connect(lambda perm: self.win.ask_permission(None, perm))

        def fall_back(_):
            self.stack.removeWidget(v)
            v.shut()
            v.deleteLater()
            del self.views[key]
            if self.key == key:
                self.hide()
                self.toggle(key, self.title.text(), url)
        v.unavailable.connect(fall_back)
        v.crashed.connect(lambda: fall_back(url))
        self.stack.addWidget(v)
        self.views[key] = v

    def close_(self):
        self.win.veil.cover(self.win.body_rect())
        self.hide()
        self.closed.emit()
        self.win.focus_page()

    def _pop(self):
        url = self.views[self.key].url().toString()
        self.close_()
        self.win.new_tab(url)
