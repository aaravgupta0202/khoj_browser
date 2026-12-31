"""A second engine, for sites that Qt's engine cannot play.

Qt's Chromium is built without the licensed sound and video formats (AAC, H.264), and YouTube cuts it off after a minute.
Windows comes with a complete engine of its own, Edge WebView2. `EdgeView` puts that in a tab and answers to the names
the rest of Khoj uses on a QWebEngineView and its page, so tabs, menus and commands need not know which one they have.

The web view is a real Windows window and always lies above what Qt draws. `Cutouts` therefore cuts holes in it wherever
one of Khoj's own surfaces has to show.
"""
import base64
import importlib.util
import json
import os
import secrets
import shutil
import sys
import time
from functools import lru_cache
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QIcon, QImage, QKeySequence, QPainterPath, QPixmap, QRegion
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEnginePermission
from PySide6.QtWidgets import QApplication, QWidget

from ..core.shields import site_of
from ..core.store import host_of
from . import theme

# Sites that need formats Qt's engine lacks, or refuse it
SITES = {"youtube.com", "youtube-nocookie.com", "spotify.com", "netflix.com", "primevideo.com", "hotstar.com", "jiohotstar.com", "disneyplus.com", "sonyliv.com",
         "zee5.com", "music.apple.com", "tv.apple.com", "tidal.com", "deezer.com", "soundcloud.com", "jiosaavn.com", "gaana.com", "twitch.tv", "kick.com",
         "x.com", "twitter.com", "reddit.com", "vimeo.com", "dailymotion.com", "tiktok.com", "max.com", "hulu.com", "crunchyroll.com", "mxplayer.in"}
RUNTIME = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
FILES = theme.ASSETS / "edge"
CONTEXTS = {"Document": "subdocument", "Stylesheet": "stylesheet", "Image": "image", "Media": "media", "Font": "font", "Script": "script",
            "XmlHttpRequest": "xmlhttprequest", "Fetch": "xmlhttprequest", "Websocket": "websocket", "Ping": "ping", "EventSource": "xmlhttprequest"}
KEYS = {0x08: Qt.Key.Key_Backspace, 0x09: Qt.Key.Key_Tab, 0x1B: Qt.Key.Key_Escape, 0x21: Qt.Key.Key_PageUp, 0x22: Qt.Key.Key_PageDown,
        0x23: Qt.Key.Key_End, 0x24: Qt.Key.Key_Home, 0x25: Qt.Key.Key_Left, 0x26: Qt.Key.Key_Up, 0x27: Qt.Key.Key_Right, 0x28: Qt.Key.Key_Down,
        0x2E: Qt.Key.Key_Delete, 0xBA: Qt.Key.Key_Semicolon, 0xBB: Qt.Key.Key_Equal, 0xBC: Qt.Key.Key_Comma, 0xBD: Qt.Key.Key_Minus,
        0xBE: Qt.Key.Key_Period, 0xBF: Qt.Key.Key_Slash, 0xDC: Qt.Key.Key_Backslash, 0x6B: Qt.Key.Key_Plus, 0x6D: Qt.Key.Key_Minus}
# content.js talks to Khoj through Qt's web channel. Here the same calls travel as messages.
SHIM = """(() => { if (window !== top || !/^https?:$/.test(location.protocol)) return;
const waiting = new Map(); let n = 0; const post = window.chrome.webview.postMessage.bind(window.chrome.webview);
const call = name => (...a) => { const done = typeof a.at(-1) === 'function' ? a.pop() : null, id = ++n; if (done) waiting.set(id, done); post(JSON.stringify(['KEY', id, name, a])); };
const bridge = Object.fromEntries(['hideSelectors', 'elementRules', 'mediaFailed', 'loginUsed', 'loginFormSeen', 'zapped', 'readerPrefs'].map(k => [k, call(k)]));
Object.defineProperty(window, 'KEYanswer', { value: (id, r) => { waiting.get(id)?.(r); waiting.delete(id); } });
const qt = { webChannelTransport: 0 }; class QWebChannel { constructor(_, ready) { ready({ objects: { khoj: bridge } }); } }
Object.defineProperty(window, 'KEY', { value: undefined, writable: true });
const run = () => { CONTENT };
document.readyState === 'loading' ? addEventListener('DOMContentLoaded', run) : run(); })()"""

# The engine counts windows a page opens while it loads as wanted by the user, so look for a real click or key ourselves.
POPUPS = """(() => { let last = -1e9; for (const k of ['pointerdown', 'pointerup', 'keydown']) addEventListener(k, e => { if (e.isTrusted) last = performance.now(); }, true);
window.open = new Proxy(window.open, { apply: (f, self, a) => performance.now() - last > 5000 ? null : Reflect.apply(f, self, a) }); })()"""

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    for fn, result, args in ((user32.SetFocus, wintypes.HWND, [wintypes.HWND]), (user32.GetFocus, wintypes.HWND, []), (user32.GetForegroundWindow, wintypes.HWND, []),
                             (user32.GetDC, wintypes.HDC, [wintypes.HWND]), (user32.ReleaseDC, ctypes.c_int, [wintypes.HWND, wintypes.HDC]),
                             (user32.PrintWindow, wintypes.BOOL, [wintypes.HWND, wintypes.HDC, wintypes.UINT]),
                             (gdi32.CreateCompatibleDC, wintypes.HDC, [wintypes.HDC]), (gdi32.DeleteDC, wintypes.BOOL, [wintypes.HDC]),
                             (gdi32.CreateCompatibleBitmap, wintypes.HBITMAP, [wintypes.HDC, ctypes.c_int, ctypes.c_int]),
                             (gdi32.SelectObject, wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ]), (gdi32.DeleteObject, wintypes.BOOL, [wintypes.HGDIOBJ]),
                             (gdi32.GetDIBits, ctypes.c_int, [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT])):
        fn.restype, fn.argtypes = result, args


@lru_cache(1)
def installed():
    """True if this computer has the runtime and Khoj has what it takes to use it."""
    if sys.platform != "win32" or not importlib.util.find_spec("clr") or not (FILES / "WebView2Loader.dll").is_file():
        return False
    import winreg
    for root, base in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE"), (winreg.HKEY_CURRENT_USER, "Software")):
        try:
            with winreg.OpenKey(root, rf"{base}\Microsoft\EdgeUpdate\Clients\{RUNTIME}") as key:
                if winreg.QueryValueEx(key, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            continue
    return False


def in_front(window):
    """isActiveWindow() is false while the keyboard is with the other engine, which Qt takes for another program."""
    return window.isActiveWindow() or sys.platform == "win32" and user32.GetForegroundWindow() == int(window.winId())


class Edge(QObject):
    """The engine itself, shared by every view. Nothing is loaded until the first site needs it."""
    loaded = False

    def __init__(self, app):
        super().__init__(app)
        self.app, self.env, self.broken = app, None, ""
        self.dir, self.views, self._waiting = app.store.dir / "edge", [], []

    # choosing -------------------------------------------------------------------------
    def ready(self):
        return installed() and not self.broken

    def wants(self, url):
        """Should this address open in the Edge engine?"""
        if not url.startswith(("http://", "https://")) or not self.app.settings["web.edge"] or not self.ready():
            return False
        host = host_of(url)
        choice = self.app.store.site(host, "engine")
        return choice == "edge" if choice else any(host == s or host.endswith("." + s) for s in SITES)

    # starting ---------------------------------------------------------------------------
    def when(self, task, done, failed=None):
        """Call back once a .NET task has finished. Its result arrives through the event loop we are in."""
        timer = QTimer(self, interval=8)

        def look():
            if not task.IsCompleted:
                return
            timer.stop()
            timer.deleteLater()
            if task.IsFaulted or task.IsCanceled:
                self.app.log(f"edge: {task.Exception.InnerException.Message if task.Exception else 'cancelled'}")
                if failed:
                    failed()
            elif done:
                done(getattr(task, "Result", None))
        timer.timeout.connect(look)
        timer.start()

    def start(self, then):
        """then(environment) once the engine is up; then(None) if it will not start."""
        if self.env or self.broken:
            then(self.env)
            return
        self._waiting.append(then)
        if len(self._waiting) > 1:
            return
        try:
            import clr
            sys.path.append(str(FILES))
            clr.AddReference(str(FILES / "Microsoft.Web.WebView2.Core.dll"))
            clr.AddReference("System.Drawing")
            from Microsoft.Web.WebView2.Core import CoreWebView2Environment, CoreWebView2EnvironmentOptions
            if not Edge.loaded:         # may be said only once per run, but the engine can start more than once
                CoreWebView2Environment.SetLoaderDllFolderPath(str(FILES))
                Edge.loaded = True
            options = CoreWebView2EnvironmentOptions()
            if self.app.settings["web.autoplay"]:
                options.AdditionalBrowserArguments = "--autoplay-policy=no-user-gesture-required"
            languages = self.app.settings["web.language"]
            if languages:
                options.Language = languages.split(",")[0].split(";")[0].strip()
            options.IsCustomCrashReportingEnabled = True        # crash reports stay on this computer
            self.dir.mkdir(exist_ok=True)
            self.when(CoreWebView2Environment.CreateAsync(None, str(self.dir), options), self._started, lambda: self._fail("it did not start"))
        except Exception as e:
            self._fail(repr(e))

    def _started(self, env):
        self.env = env
        env.BrowserProcessExited += lambda *_: setattr(self, "env", None)
        waiting, self._waiting = self._waiting, []
        for fn in waiting:
            fn(env)

    def _fail(self, why):
        self.app.log(f"edge: {why}")
        self.broken, waiting, self._waiting = why, self._waiting, []
        for fn in waiting:
            fn(None)

    # cookies and data ---------------------------------------------------------------------
    def bring_cookies(self, core, url, home, private, then):
        """The first time a site opens here, bring along its own cookies from the other engine, so a login still counts."""
        store, site = self.app.store, site_of(QUrl(url).host())
        forget, name = store.kv("edge.forget", []), core.Profile.ProfileName
        if forget:
            store.del_kv("edge.forget")
            for host in forget:
                self._delete(core, host)
        moved = store.kv("edge.moved", [])
        if private or f"{name}/{site}" in moved or not site:
            then()
            return

        def copy():
            from Microsoft.Web.WebView2.Core import CoreWebView2CookieSameSiteKind as Kind
            from System import DateTime, DateTimeKind
            P = None
            for c in list(self.app.cookies(home).items.values()):
                P = P or type(c).SameSite
                domain = c.domain()
                if site_of(domain.lstrip(".")) != site:
                    continue
                try:
                    k = core.CookieManager.CreateCookie(bytes(c.name()).decode(), bytes(c.value()).decode(), domain, c.path())
                    k.IsSecure, k.IsHttpOnly = c.isSecure(), c.isHttpOnly()
                    k.SameSite = {P.Lax: Kind.Lax, P.Strict: Kind.Strict}.get(c.sameSitePolicy(), getattr(Kind, "None") if c.isSecure() else Kind.Lax)
                    if not c.isSessionCookie():
                        k.Expires = DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc).AddSeconds(float(c.expirationDate().toSecsSinceEpoch()))
                    core.CookieManager.AddOrUpdateCookie(k)
                except Exception as e:          # one odd cookie must not cost the login
                    self.app.log(f"edge cookie: {type(e).__name__}")
            store.set_kv("edge.moved", list({*store.kv("edge.moved", []), f"{name}/{site}"}))      # read again: other sites may have finished meanwhile
            self.when(core.CookieManager.GetCookiesAsync(url), lambda _: then(), then)      # answered once the new ones are in
        copy()

    def _delete(self, core, host):
        host = host.removeprefix("www.")

        def got(cookies):
            for c in list(cookies):
                d = c.Domain.lstrip(".").removeprefix("www.")
                if d == host or host.endswith("." + d) or d.endswith("." + host):
                    core.CookieManager.DeleteCookie(c)
        self.when(core.CookieManager.GetCookiesAsync(None), got)

    def delete_host(self, host):
        cores = {v.core.Profile.ProfileName: v.core for v in self.views if v.core and not v.private}
        for core in cores.values():
            self._delete(core, host)
        if not cores and self.dir.exists():
            self.app.store.set_kv("edge.forget", self.app.store.kv("edge.forget", []) + [host])

    def clear(self, what):
        cores = {v.core.Profile.ProfileName: v.core for v in self.views if v.core and not v.private}
        if cores:
            from Microsoft.Web.WebView2.Core import CoreWebView2BrowsingDataKinds as K
            kinds = [k for name, k in (("history", K.BrowsingHistory), ("cookies", K.AllSite), ("cache", K.DiskCache)) if name in what]
            for core in cores.values():
                for k in kinds:
                    core.Profile.ClearBrowsingDataAsync(k)
        elif "cookies" in what:
            shutil.rmtree(self.dir, ignore_errors=True)
        elif "cache" in what:
            for folder in self.dir.glob("EBWebView/*/*Cache*"):
                shutil.rmtree(folder, ignore_errors=True)

    def close(self):
        for v in list(self.views):
            v.shut()


class History:
    """As much of QWebEngineHistory as Khoj asks for. This engine does not list its entries."""
    def __init__(self, view):
        self.view = view

    canGoBack = lambda self: bool(self.view.core and self.view.core.CanGoBack)
    canGoForward = lambda self: bool(self.view.core and self.view.core.CanGoForward)
    backItems = forwardItems = lambda self, n: []


class Found:
    def __init__(self, at, total):
        self.activeMatch, self.numberOfMatches = lambda: at, lambda: total


class Permission:
    """A question from a page, in the shape window.ask_permission expects."""
    KINDS = {"Microphone": "MediaAudioCapture", "Camera": "MediaVideoCapture", "Geolocation": "Geolocation", "Notifications": "Notifications",
             "ClipboardRead": "ClipboardReadWrite"}

    def __init__(self, args):
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState as State
        self.args, self.state, self.later = args, State, args.GetDeferral()
        kind = self.KINDS.get(str(args.PermissionKind))
        self.kind = getattr(QWebEnginePermission.PermissionType, kind or "Unsupported")
        self.site = QUrl(args.Uri)

    permissionType = lambda self: self.kind
    origin = lambda self: self.site
    reset = lambda self: None

    def _say(self, state):
        if self.later:
            self.args.State = state
            self.later.Complete()
            self.later = None

    grant = lambda self: self._say(self.state.Allow)
    deny = lambda self: self._say(self.state.Deny)


class Download(QObject):
    """A download from this engine, in the shape core.downloads expects."""
    receivedBytesChanged, isPausedChanged, stateChanged = Signal(), Signal(), Signal(object)

    def __init__(self, args, parent):
        super().__init__(parent)
        self.args, self.op, self.later = args, args.DownloadOperation, args.GetDeferral()
        args.Handled = True
        self.path = Path(args.ResultFilePath)
        self.op.BytesReceivedChanged += lambda *_: self.receivedBytesChanged.emit()
        self.op.StateChanged += lambda *_: self._state()

    def _state(self):
        S, state = QWebEngineDownloadRequest.DownloadState, str(self.op.State)
        if state == "Completed":
            self.stateChanged.emit(S.DownloadCompleted)
        elif state == "Interrupted" and not self.op.CanResume:
            self.stateChanged.emit(S.DownloadCancelled if "UserCanceled" in str(self.op.InterruptReason) else S.DownloadInterrupted)
        else:
            self.isPausedChanged.emit()

    isSavePageDownload = lambda self: False
    suggestedFileName = lambda self: self.path.name
    url = lambda self: QUrl(self.op.Uri)
    mimeType = lambda self: self.op.MimeType or ""
    totalBytes = lambda self: int(self.op.TotalBytesToReceive or -1)
    receivedBytes = lambda self: int(self.op.BytesReceived)
    isPaused = lambda self: str(self.op.State) == "Interrupted"
    interruptReasonString = lambda self: str(self.op.InterruptReason)
    pause = lambda self: self.op.Pause()
    resume = lambda self: self.op.Resume()

    def setDownloadDirectory(self, folder):
        self.path = Path(folder) / self.path.name

    def setDownloadFileName(self, name):
        self.path = self.path.parent / name

    def accept(self):
        self.args.ResultFilePath = str(self.path)
        self._done()

    def cancel(self):
        if self.later:
            self.args.Cancel = True
            self._done()
        else:
            self.op.Cancel()

    def _done(self):
        if self.later:
            self.later.Complete()
            self.later = None


class EdgeView(QWidget):
    titleChanged, urlChanged, iconChanged = Signal(str), Signal(object), Signal(object)
    loading = Signal(bool)
    audible, muted, fullscreen = Signal(bool), Signal(bool), Signal(bool)
    opened = Signal(str, bool)                  # address, in the background
    popup = Signal(object)                      # NewWindowRequested arguments with their deferral: a real window.open()
    asked, blocked = Signal(object), Signal(str, object)
    closing, crashed, unavailable, focused, media_failed = Signal(), Signal(), Signal(str), Signal(), Signal()
    login_used, zapped = Signal(str, str, str), Signal(str)
    pdfPrintingFinished = Signal(str, bool)

    def __init__(self, window, url, home, workspace, parent, popup=None):
        super().__init__(parent)
        A = Qt.WidgetAttribute
        self.setAttribute(A.WA_DontCreateNativeAncestors)
        self.setAttribute(A.WA_NativeWindow)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.window_, self.app, self.home, self.private = window, window.app, home, window.private
        self.edge, self.core, self.controller = window.app.edge, None, None
        self.key = "k" + secrets.token_hex(8)       # what content.js answers to in this view; pages cannot guess it
        self._url, self._muted, self._zoom, self._then = QUrl(url), False, 1.0, []
        self._scripts, self._style, self._nav, self._popup, self._found = set(), None, url, popup, None
        self.shot = None                            # what the page looked like when something covered it
        self.workspace = workspace
        self.edge.views.append(self)
        self.edge.start(self._create)

    page = lambda self: self

    # life ---------------------------------------------------------------------------------
    def _alive(self):
        return shiboken6.isValid(self) and self in self.edge.views

    def _create(self, env):
        if not self._alive():
            return
        if not env:
            QTimer.singleShot(0, self, lambda: self.unavailable.emit(self._url.toString()))
            return
        from System import IntPtr
        options = env.CreateCoreWebView2ControllerOptions()
        options.IsInPrivateModeEnabled = self.private
        options.ProfileName = "Private" if self.private else self.workspace
        self.env = env
        self.edge.when(env.CreateCoreWebView2ControllerAsync(IntPtr(int(self.winId())), options), self._ready,
                       lambda: self._alive() and self.unavailable.emit(self._url.toString()))

    def _ready(self, controller):
        if not self._alive():
            controller.Close()
            return
        self.controller, self.core = controller, controller.CoreWebView2
        c, s = self.core, self.core.Settings
        s.IsReputationCheckingRequired = False      # Khoj checks addresses on this computer; SmartScreen would send them to Microsoft
        s.IsPasswordAutosaveEnabled = s.IsGeneralAutofillEnabled = False
        from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext as Context
        from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceRequestSourceKinds as Source
        c.AddWebResourceRequestedFilter("*", Context.All, Source.All)
        c.WebResourceRequested += self._safe(self._request)
        c.NavigationStarting += self._safe(self._starting)
        c.FrameNavigationStarting += self._safe(lambda a: self._install(QUrl(a.Uri).host()))
        c.NavigationCompleted += self._safe(lambda a: self.loading.emit(False))
        c.SourceChanged += self._safe(lambda a: self._moved())
        c.ContentLoading += self._safe(lambda a: self._style and self.runJavaScript(self._style[0]))
        c.DocumentTitleChanged += self._safe(lambda a: self.titleChanged.emit(c.DocumentTitle))
        c.FaviconChanged += self._safe(lambda a: self._favicon())
        c.IsDocumentPlayingAudioChanged += self._safe(lambda a: self.audible.emit(c.IsDocumentPlayingAudio))
        c.IsMutedChanged += self._safe(lambda a: self.muted.emit(c.IsMuted))
        c.HistoryChanged += self._safe(lambda a: self.urlChanged.emit(self._url))
        c.ContainsFullScreenElementChanged += self._safe(lambda a: self.fullscreen.emit(c.ContainsFullScreenElement))
        c.NewWindowRequested += self._safe(self._new_window)
        c.WindowCloseRequested += self._safe(lambda a: self.closing.emit())
        c.PermissionRequested += self._safe(self._permission)
        c.DownloadStarting += self._safe(self._download)
        c.WebMessageReceived += self._safe(self._message)
        c.ProcessFailed += self._safe(lambda a: "Exited" in str(a.ProcessFailedKind) and str(a.ProcessFailedKind)[:3] in ("Bro", "Ren") and self.crashed.emit())
        controller.AcceleratorKeyPressed += self._safe(self._key_pressed)
        controller.GotFocus += self._safe(lambda a: self._got_focus())
        c.IsMuted = self._muted
        controller.ZoomFactor = self._zoom
        self._place()
        self._show(self.isVisible())
        content = (theme.ASSETS / "scripts/content.js").read_text("utf8")
        c.AddScriptToExecuteOnDocumentCreatedAsync((theme.ASSETS / "scripts/passkey.js").read_text("utf8"))
        c.AddScriptToExecuteOnDocumentCreatedAsync(SHIM.replace("CONTENT", content).replace("window.__khoj", "window.KEY").replace("KEY", self.key))
        if not self.app.settings["web.popups"]:
            c.AddScriptToExecuteOnDocumentCreatedAsync(POPUPS)
        if self._popup:                 # the page that called window.open() decides what to load
            args, later = self._popup
            args.NewWindow = c
            later.Complete()
        elif not self._url.isEmpty():
            url = self._url.toString()
            self._install(self._url.host(), lambda: self.edge.bring_cookies(c, url, self.home, self.private, lambda: self.core and self._go(url)))
        for fn in self._then:
            fn()
        self._then = []
        if self.hasFocus():
            self.focusInEvent(None)

    def _safe(self, fn):
        """An error must not escape into the engine's own code, and a closed view must stay quiet."""
        def handler(_, args):
            if not self._alive():
                return
            try:
                fn(args)
            except Exception as e:
                self.app.log(f"edge: {e!r}")
        return handler

    def _soon(self, fn):
        """Run once the view exists; at once if it does already."""
        fn() if self.core else self._then.append(fn)

    def shut(self):
        if self in self.edge.views:
            self.edge.views.remove(self)
        controller, self.controller, self.core = self.controller, None, None
        if controller:
            try:
                controller.Close()
            except Exception as e:
                self.app.log(f"edge: {e!r}")

    # place and focus -------------------------------------------------------------------------
    def _place(self):
        if self.controller:
            from System.Drawing import Rectangle
            r = self.devicePixelRatioF()
            self.controller.Bounds = Rectangle(0, 0, round(self.width() * r), round(self.height() * r))

    def _show(self, on):
        if self.controller and self.controller.IsVisible != on:
            self.controller.IsVisible = on

    def event(self, e):
        kind = e.type()
        if kind == QEvent.Type.WinIdChange and self.controller:        # the tab went to another window
            from System import IntPtr
            self.controller.ParentWindow = IntPtr(int(self.internalWinId()))
        elif kind == QEvent.Type.DevicePixelRatioChange:
            self._place()
        return super().event(e)

    def resizeEvent(self, e):
        self._place()
        self.window_.cutouts.soon()

    def moveEvent(self, e):
        self.window_.cutouts.soon()

    def showEvent(self, e):
        self._show(True)
        self.window_.cutouts.soon()

    def hideEvent(self, e):
        self._show(False)

    def moved(self):
        if self.controller:
            self.controller.NotifyParentWindowPositionChanged()

    def focusInEvent(self, e):
        if self.controller and self.isVisible():
            from Microsoft.Web.WebView2.Core import CoreWebView2MoveFocusReason as Reason
            try:
                self.controller.MoveFocus(Reason.Programmatic)
            except Exception:       # not possible while the window is in the background
                pass

    def _got_focus(self):
        while QApplication.activePopupWidget():         # Qt cannot see a click that lands in another program's window
            QApplication.activePopupWidget().close()
        if not self.hasFocus():
            self.setFocus()
        self.app.active = self.window_
        self.focused.emit()

    def _key_pressed(self, args):
        if str(args.KeyEventKind) not in ("KeyDown", "SystemKeyDown"):
            return
        code = int(args.VirtualKey)
        key = Qt.Key(code) if 0x30 <= code <= 0x39 or 0x41 <= code <= 0x5A else Qt.Key(Qt.Key.Key_F1 + code - 0x70) if 0x70 <= code <= 0x87 else KEYS.get(code)
        if key is None:
            return
        down = lambda vk: user32.GetKeyState(vk) & 0x8000
        M, mods = Qt.KeyboardModifier, Qt.KeyboardModifier.NoModifier
        for vk, m in ((0x11, M.ControlModifier), (0x10, M.ShiftModifier), (0x12, M.AltModifier)):
            if down(vk):
                mods |= m
        want = QKeySequence((mods | key).toCombined())
        hit = next((s for s in self.window_._shortcuts if s.isEnabled() and s.key() == want), None)
        if hit:
            args.Handled = True
            QTimer.singleShot(0, hit.activated.emit)

    # requests ------------------------------------------------------------------------------------
    def _request(self, args):
        request, kind = args.Request, CONTEXTS.get(str(args.ResourceContext), "other")
        address = request.Uri
        if not address.startswith("http"):
            return
        if self.app.settings["privacy.gpc"]:
            request.Headers.SetHeader("Sec-GPC", "1")
            request.Headers.SetHeader("DNT", "1")
        if kind == "subdocument" and address.split("#")[0] == self._nav.split("#")[0]:
            return          # the page itself; `_starting` has judged it
        verdict = self.app.shields.judge(QUrl(address), self._url, kind, self.private)
        if not verdict:
            return
        cors = "Access-Control-Allow-Origin: *"
        if verdict is not True:
            mime, body = self.app.shields.extras.library["stubs"][verdict]
            from System import Array, Byte
            from System.IO import MemoryStream
            args.Response = self.env.CreateWebResourceResponse(MemoryStream(Array[Byte](base64.b64decode(body))), 200, "OK", f"Content-Type: {mime}\r\n{cors}")
        else:
            args.Response = self.env.CreateWebResourceResponse(None, 403, "Blocked by Khoj", cors)

    def _starting(self, args):
        url = QUrl(args.Uri)
        if url.scheme() in ("http", "https"):
            reason = self.app.shields.refuses(url.host())
            if reason:
                args.Cancel = True
                if reason == "malware":
                    self.app.shields.count("malware", host_of(args.Uri), "" if self.private else url.host())
                QTimer.singleShot(0, self, lambda: self.blocked.emit(reason, url))
                return
        self._nav = args.Uri
        self._install(url.host())
        self._dress(args.Uri)
        self.loading.emit(True)

    def _install(self, host, then=None):
        """Scriptlets for a site, in place before its pages run."""
        code = "" if host in self._scripts else self.app.shields.script_for(host)
        if code:
            self._scripts.add(host)
            self.edge.when(self.core.AddScriptToExecuteOnDocumentCreatedAsync(code), lambda _: then and then())
        elif then:
            then()

    def _dress(self, url):
        """Hide ad boxes and apply the user's own styles, before the page paints."""
        store, host = self.app.store, host_of(url)
        hidden = [*self.app.shields.cosmetic(url)[0], *store.site(host, "zaps", [])]
        css = "\n".join(f"{s}{{display:none!important}}" for s in hidden) + "\n" + store.site(host, "css", "")
        if self._style and self._style[1]:
            self.core.RemoveScriptToExecuteOnDocumentCreated(self._style[1])
        self._style = None
        if css.strip():
            js = (f"(()=>{{if(window!==top||location.hostname!=={json.dumps(QUrl(url).host())}||document.getElementById('khoj-site'))return;const add=()=>{{const s=document.createElement('style');"
                  f"s.id='khoj-site';s.textContent={json.dumps(css)};document.documentElement.append(s)}};if(document.documentElement)add();else new MutationObserver((_,o)=>"
                  "{if(document.documentElement){o.disconnect();add()}}).observe(document,{childList:true})})()")
            style = self._style = [js, ""]

            def added(name):
                style[1] = name
                if self.core and self._style is not style:
                    self.core.RemoveScriptToExecuteOnDocumentCreated(name)
            self.edge.when(self.core.AddScriptToExecuteOnDocumentCreatedAsync(js), added)

    def _moved(self):
        self._url = QUrl(self.core.Source)
        self.urlChanged.emit(self._url)

    def _favicon(self):
        if not self.core.FaviconUri:
            return
        from Microsoft.Web.WebView2.Core import CoreWebView2FaviconImageFormat as Format
        from System.IO import MemoryStream

        def got(stream):
            if not stream or not self._alive():
                return
            memory = MemoryStream()
            stream.CopyTo(memory)
            px = QPixmap()
            if px.loadFromData(bytes(memory.ToArray())):
                self.iconChanged.emit(QIcon(px))
        self.edge.when(self.core.GetFaviconAsync(Format.Png), got)

    def _new_window(self, args):
        args.Handled = True
        shields, target = self.app.shields, QUrl(args.Uri)
        if not args.IsUserInitiated and not self.app.settings["web.popups"]:
            return
        here = self._url.host()
        if (target.scheme() in ("http", "https") and shields.enabled_for(host_of(self._url.toString())) and site_of(target.host()) != site_of(here)
                and (shields.is_popup_ad(target.host()) or shields.should_block(args.Uri, self._url.toString(), "document"))):
            shields.count("blocked", host_of(self._url.toString()), "" if self.private else target.host())
            return
        if args.WindowFeatures.HasSize:         # a sign-in window has to be able to talk back to the page that opened it
            pair = (args, args.GetDeferral())
            QTimer.singleShot(0, self, lambda: self.popup.emit(pair))
        else:
            address, behind = args.Uri, bool((user32.GetKeyState(0x11) | user32.GetKeyState(0x04)) & 0x8000)
            QTimer.singleShot(0, self, lambda: self.opened.emit(address, behind))

    def _permission(self, args):
        if str(args.PermissionKind) in Permission.KINDS:
            args.SavesInProfile = not self.private
            question = Permission(args)
            QTimer.singleShot(0, self, lambda: self.asked.emit(question))

    def _download(self, args):
        item = Download(args, self.app)
        QTimer.singleShot(0, lambda: self.app.downloads.accept(item, self.private))

    def _message(self, args):
        """From content.js. The page could write here too, so nothing it says is trusted beyond its own site."""
        key, n, name, given = json.loads(args.TryGetWebMessageAsString())
        if key != self.key:
            return
        from .webview import origin_of
        url, out = self._url, None
        if name == "hideSelectors":
            classes, ids = json.loads(given[0])
            out = "".join(f"{s}{{display:none!important}}" for s in self.app.shields.cosmetic_generic(url.toString(), classes[:5000], ids[:5000]))
        elif name == "elementRules":
            out = json.dumps(self.app.shields.elements_for(url.toString()))
        elif name == "loginUsed" and self.app.settings["passwords.offer"] and not self.private and len(given[1]) < 500:
            self.login_used.emit(origin_of(url), given[0][:300], given[1])
        elif name == "loginFormSeen" and self.app.settings["passwords.autofill"] and self.app.vault.ready and url.scheme() == "https":
            login = next(iter(self.app.vault.logins(origin_of(url))), None)
            if login:
                self.fill(login)
        elif name == "zapped":
            self.zapped.emit(given[0])
        elif name == "readerPrefs":
            self.app.store.set_kv("reader", json.loads(given[0]))
        if out is not None:
            self.core.ExecuteScriptAsync(f"window.{self.key}answer({int(n)}, {json.dumps(out)})")

    def fill(self, login):
        self.runJavaScript(f"window.__khoj?.fill({json.dumps(login['username'])},{json.dumps(login['password'])})")
        self.app.store.run("UPDATE passwords SET used=? WHERE id=?", time.time(), login["id"])

    # what the rest of Khoj calls on a view or a page ---------------------------------------------------
    def _go(self, url):
        try:
            self.core.Navigate(url)
        except Exception as e:
            self.app.log(f"edge: {e!r}")

    def setUrl(self, url):
        self._url = QUrl(url)
        if self.core:
            self._go(self._url.toString())

    def url(self):
        return self._url

    def runJavaScript(self, code, *rest):
        back = rest[-1] if rest and callable(rest[-1]) else None
        self._soon(lambda: self.edge.when(self.core.ExecuteScriptAsync(code.replace("window.__khoj", f"window.{self.key}")),
                                          back and (lambda r: back(json.loads(r) if r else None))))

    def setAudioMuted(self, on):
        self._muted = on
        if self.core:
            self.core.IsMuted = on

    def zoomFactor(self):
        return self.controller.ZoomFactor if self.controller else self._zoom

    def setZoomFactor(self, factor):
        self._zoom = factor
        if self.controller:
            self.controller.ZoomFactor = factor

    history = lambda self: History(self)
    reload = lambda self: self.core and self.core.Reload()
    stop = lambda self: self.core and self.core.Stop()
    back = lambda self: self.core and self.core.GoBack()
    forward = lambda self: self.core and self.core.GoForward()
    print = lambda self, *_: self.core and self.core.ShowPrintUI()
    lifecycleState = recommendedState = lambda self: QWebEnginePage.LifecycleState.Active
    renderProcessPid = lambda self: int(self.core.BrowserProcessId) if self.core else 0
    toPlainText = lambda self, back: self.runJavaScript("document.body.innerText", back)
    devTools = lambda self: self.core and self.core.OpenDevToolsWindow()

    def triggerAction(self, action):
        A = QWebEnginePage.WebAction
        if not self.core:
            return
        if action == A.ReloadAndBypassCache:
            self.core.CallDevToolsProtocolMethodAsync("Page.reload", '{"ignoreCache":true}')
        elif action == A.SavePage:
            self.core.ShowSaveAsUIAsync()

    def printToPdf(self, name):
        self._soon(lambda: self.edge.when(self.core.PrintToPdfAsync(name), lambda ok: self.pdfPrintingFinished.emit(name, bool(ok)), lambda: self.pdfPrintingFinished.emit(name, False)))

    def findText(self, text, flags=None, back=None):
        if not self.core:
            return
        find = self.core.Find
        if not text:
            find.Stop()
            self._found = None
            return
        tell = lambda *_: back and QTimer.singleShot(120, self, lambda: self.core and back(Found(max(0, find.ActiveMatchIndex + (find.ActiveMatchIndex < find.MatchCount)), find.MatchCount)))
        if text == self._found:
            find.FindPrevious() if flags == QWebEnginePage.FindFlag.FindBackward else find.FindNext()
            tell()
            return
        self._found = text
        options = self.env.CreateFindOptions()
        options.FindTerm, options.SuppressDefaultFindDialog, options.ShouldHighlightAllMatches = text, True, True
        self.edge.when(find.StartAsync(options), tell)

    def whole(self, back):
        """back(picture of the complete page)"""
        def got(answer):
            px = QPixmap()
            px.loadFromData(base64.b64decode(json.loads(answer)["data"]))
            back(px)
        self._soon(lambda: self.edge.when(self.core.CallDevToolsProtocolMethodAsync("Page.captureScreenshot", '{"captureBeyondViewport":true}'), got, lambda: back(QPixmap())))

    def grab(self, *_):
        """A picture of the page, taken from its own window, so whatever lies in front of it is not in it."""
        ratio = self.devicePixelRatioF()
        w, h = round(self.width() * ratio), round(self.height() * ratio)
        if not self.controller or not self.isVisible() or w < 2 or h < 2:
            return QPixmap()
        hwnd = int(self.winId())
        screen = user32.GetDC(None)
        memory, bitmap = gdi32.CreateCompatibleDC(screen), gdi32.CreateCompatibleBitmap(screen, w, h)
        old = gdi32.SelectObject(memory, bitmap)
        ok = user32.PrintWindow(hwnd, memory, 2)
        gdi32.SelectObject(memory, old)
        head = (ctypes.c_uint32 * 10)(40, w, ctypes.c_uint32(-h).value, 1 | 32 << 16)
        data = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(memory, bitmap, 0, h, data, head, 0)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)
        if not ok:
            return QPixmap()
        px = QPixmap.fromImage(QImage(data, w, h, w * 4, QImage.Format.Format_RGB32).copy())
        px.setDevicePixelRatio(ratio)
        return px


class Cutouts(QObject):
    """Keeps every Edge view in a window clear of the panels, messages and rounded corners that Khoj draws there."""
    def __init__(self, window, ignore):
        super().__init__(window)
        self.win, self.ignore = window, ignore
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self.cut)
        window.installEventFilter(self)
        for child in window.children():
            self._watch(child)

    def _watch(self, child):
        if isinstance(child, QWidget) and child not in self.ignore and not child.isWindow():
            child.installEventFilter(self)

    def soon(self):
        self._timer.start()

    def views(self):
        return [v for v in self.win.app.edge.views if v.window_ is self.win and v.isVisible()]

    def eventFilter(self, obj, e):
        kind = e.type()
        if kind == QEvent.Type.ChildPolished and obj is self.win:
            self._watch(e.child())
        elif kind == QEvent.Type.Move and obj is self.win:
            for v in self.views():
                v.moved()
        elif obj is not self.win and kind in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Move, QEvent.Type.Resize):
            if self.win.app.edge.views:
                self.cut() if kind == QEvent.Type.Show else self.soon()
        return False

    def cut(self):
        win = self.win
        views = self.views()
        if not views:
            return
        over = [c for c in win.children() if isinstance(c, QWidget) and c.isVisible() and not c.isWindow() and c not in self.ignore]
        for v in views:
            at = v.mapTo(win, QPoint(0, 0))
            box = QRect(at, v.size())
            holes = [c.geometry().intersected(box).translated(-at) for c in over if c.geometry().intersects(box)]
            large = any(h.width() * h.height() > box.width() * box.height() * 0.3 for h in holes)
            if large and v.shot is None:            # it will be seen through or beside the panel, so leave a picture in its place
                v.shot = v.grab()
                v.parentWidget().update()
            elif not large and v.shot is not None:
                v.shot = None
            r = 0 if win.isFullScreen() or getattr(v.parentWidget(), "tiled", False) else win.palette_["radius"]
            path = QPainterPath()
            path.addRoundedRect(QRectF(v.rect()), r, r)
            region = QRegion(path.toFillPolygon().toPolygon()) if r else QRegion(v.rect())
            for h in holes:
                region -= QRegion(h)
            if region.isEmpty():
                region = QRegion(-10, -10, 1, 1)    # an empty mask would mean no mask
            v.setMask(region) if r or holes else v.clearMask()


def take_keyboard(window):
    """Give the keyboard back to Qt after the page had it."""
    if sys.platform == "win32" and any(v.window_ is window for v in window.app.edge.views) and user32.GetForegroundWindow() == int(window.winId()):
        user32.SetFocus(int(window.winId()))
