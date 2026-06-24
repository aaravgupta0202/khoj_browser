"""Khoj Browser v3 — Definitive final build."""
import sys, os, json, warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
from pathlib import Path

DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(DIR))

from core.url_interceptor import register_khoj_scheme
register_khoj_scheme()

from PyQt5.QtWidgets import * # type: ignore
from PyQt5.QtWebEngineWidgets import * # type: ignore
from PyQt5.QtCore import * # type: ignore
from PyQt5.QtGui import * # type: ignore
from PyQt5.QtPrintSupport import QPrinter, QPrintDialog # type: ignore

from core.settings_manager import SettingsManager, MODERN_UA
from core.history_manager import HistoryManager
from core.bookmarks_manager import BookmarksManager
from core.profiles_manager import ProfilesManager
from ui.modern_ribbon import ModernRibbon
from ui.landing_page import LandingPage
from ui.dialogs import (HistoryDialog, BookmarksDialog,
                               SettingsDialog, ProfilesDialog, FindBar)
from core.download_manager import DownloadsPanel
from core.url_interceptor import KhojSchemeHandler
from core.news_fetcher import fetch_news
from core.adblocker import KhojAdBlocker
from ui.ai_panel import AISidebar

DIR      = Path(__file__).parent
ICON_DIR = DIR / "assets" / "icons"


def _qicon(name, size=18):
    p = ICON_DIR / f"{name}.png"
    if p.exists():
        px = QPixmap(str(p)).scaled(size, size,
             Qt.KeepAspectRatio, Qt.SmoothTransformation)
        return QIcon(px)
    return QIcon()


def _system_is_dark() -> bool:
    """Detect OS dark mode — Windows, macOS, Linux."""
    # Windows
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
        winreg.CloseKey(k)
        return v == 0
    except Exception:
        pass
    # macOS
    try:
        import subprocess
        r = subprocess.run(["defaults","read","-g","AppleInterfaceStyle"],
                           capture_output=True, text=True, timeout=2)
        return r.stdout.strip().lower() == "dark"
    except Exception:
        pass
    # Qt palette fallback (works on any OS)
    try:
        return QApplication.instance().palette().color(
            QPalette.Window).lightness() < 128
    except Exception:
        return True


# ── KhojWebPage — intercepts khoj:// synchronously before OS sees it ─────────────
class KhojWebPage(QWebEnginePage):
    khoj_nav = pyqtSignal(str)

    def __init__(self, p=None, parent=None):
        super().__init__(p, parent) if isinstance(p, QWebEngineProfile) \
            else super().__init__(p)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if url.scheme() == "khoj":
            self.khoj_nav.emit(url.toString())
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, _t):
        v = self.view()
        return v._spawn_child() if v and hasattr(v, "_spawn_child") else None


class KhojWebView(QWebEngineView):
    khoj_navigate = pyqtSignal(str)

    def __init__(self, profile=None, parent=None):
        super().__init__(parent)
        page = KhojWebPage(profile, self) if profile else KhojWebPage(self)
        page.khoj_nav.connect(self.khoj_navigate)
        self.setPage(page)

    def _spawn_child(self):
        child = KhojWebView()
        child.khoj_navigate.connect(self.khoj_navigate)
        self._child = child
        return child.page()


# ── About dialog ───────────────────────────────────────────────────────────────
class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About Khoj Browser")
        self.setFixedSize(360, 295)
        self.setStyleSheet("""
            QDialog{background:#0b0b18;color:#ddd;}
            QPushButton{background:rgba(255,255,255,.08);color:#aaa;border:none;
                        border-radius:10px;padding:9px 22px;font-size:13px;}
            QPushButton:hover{background:rgba(255,255,255,.14);color:#eee;}
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32,32,32,28)
        lay.setSpacing(10); lay.setAlignment(Qt.AlignCenter)

        badge = QLabel("⬡"); badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(60, 60)
        badge.setStyleSheet("""
            font-size:28px;
            background:qlineargradient(x1:0,y1:0,x2:1,y2:1,
                stop:0 #7c6af7,stop:1 #a78bfa);
            border-radius:20px;color:#fff;
        """)
        lay.addWidget(badge, alignment=Qt.AlignCenter)

        for text, style in [
            ("Khoj Browser",
             "font-size:22px;font-weight:700;color:#eee;letter-spacing:-.5px;"),
            ("Version 3.0  ·  PyQt5 + Qt WebEngine",
             "font-size:12px;color:#444;"),
        ]:
            lbl = QLabel(text); lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(style); lay.addWidget(lbl)

        sep = QFrame(); sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("border:none;border-top:1px solid rgba(255,255,255,.07);")
        lay.addWidget(sep)

        by = QLabel("Made by"); by.setAlignment(Qt.AlignCenter)
        by.setStyleSheet("font-size:13px;color:#555;"); lay.addWidget(by)

        aarav = QPushButton("Aarav")
        aarav.setFixedHeight(42); aarav.setCursor(Qt.PointingHandCursor)
        aarav.setStyleSheet("""
            QPushButton{
                background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #7c6af7,stop:1 #a78bfa);
                color:#fff;border:none;border-radius:14px;
                font-size:16px;font-weight:700;
            }
            QPushButton:hover{background:#8d7cf8;}
        """)
        aarav.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl("https://aarav-cc.netlify.app")))
        lay.addWidget(aarav)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        lay.addWidget(close_btn)


# ── Tab bar ────────────────────────────────────────────────────────────────────
class KhojTabBar(QTabBar):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDrawBase(False); self.setExpanding(False)
        self.setMovable(True); self.setUsesScrollButtons(True)
        self.setElideMode(Qt.ElideRight)

    def tabSizeHint(self, i):
        s = super().tabSizeHint(i)
        return QSize(min(max(s.width(), 120), 220), 36)


class KhojTabWidget(QTabWidget):
    def __init__(self, p=None):
        super().__init__(p)
        self.setTabBar(KhojTabBar(self))
        self.setTabsClosable(True); self.setMovable(True)
        self.setDocumentMode(True)


# ── Main window ────────────────────────────────────────────────────────────────
class KhojBrowser(QMainWindow):
    """
    Main application window for the Khoj Browser.
    
    This class orchestrates the entire UI and backend:
    - Sets up the `QSplitter` which holds the main web tabs and the AI Sidebar.
    - Manages `QWebEngineProfile` to handle caching, user-agents, and cookies.
    - Initializes the custom URI scheme handler (`khoj://`).
    - Connects UI elements like the ribbon (address bar) and tabs.
    """
    def __init__(self):
        super().__init__()
        self.pm         = ProfilesManager()
        self._sys_dark  = _system_is_dark()
        self._init_data()
        self._downloads = []
        self._dl_panel  = None
        self._news      = []
        self._adblocker = KhojAdBlocker(self)
        self._web_profile = self._make_profile()

        self.setWindowTitle("Khoj Browser")
        self.setMinimumSize(960, 640); self.resize(1320, 840)
        self.setWindowIcon(_qicon("home", 32))

        root = QWidget(); self.setCentralWidget(root)
        vb = QVBoxLayout(root)
        vb.setContentsMargins(0,0,0,0); vb.setSpacing(0)

        self.ribbon = ModernRibbon(self); vb.addWidget(self.ribbon)
        self._bbar = QWidget()
        self._bbar.setFixedHeight(28)
        vb.addWidget(self._bbar)

        self.tabs = KhojTabWidget(self)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(self.tabs)
        self.splitter.setHandleWidth(1)
        self.splitter.setStyleSheet("QSplitter::handle { background: rgba(255,255,255,.05); }")
        
        self.ai_sidebar = AISidebar(self.sm, self)
        self.ai_sidebar.close_requested.connect(self.toggle_ai_sidebar)
        self.ai_sidebar.hide()
        self.splitter.addWidget(self.ai_sidebar)
        self.splitter.setSizes([1000, 0])
        
        vb.addWidget(self.splitter)

        self.find_bar = FindBar(self); vb.addWidget(self.find_bar)

        self.status = QStatusBar(); self.status.setFixedHeight(22)
        self.setStatusBar(self.status)

        self._khoj_handler = KhojSchemeHandler(self)
        self._web_profile.installUrlSchemeHandler(b"arc", self._khoj_handler)

        self.add_landing_tab()
        self._setup_shortcuts()
        self._apply_styles()
        self._fetch_news()
        self._rebuild_bbar()

    # ── Per-profile data ───────────────────────────────────────────────────────
    def _init_data(self):
        p = self.pm.current
        self.sm = SettingsManager(data_file=p.dir / "settings.json")
        self.hm = HistoryManager(data_file=p.dir / "history.json")
        self.bm = BookmarksManager(data_file=p.dir / "bookmarks.json")

    def _switch_profile(self, name):
        self.pm.switch_to(name)
        self._init_data()
        self._web_profile = self._make_profile()
        self._rebuild_bbar(); self._fetch_news()
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, LandingPage):
                w.bm = self.bm; w.sm = self.sm
                w._news = self._news; w.refresh()
        self.status.showMessage(f"Profile: {name}", 2000)

    # ── Web profile (per-profile cache + UA + color-scheme) ───────────────────
    def _make_profile(self, incognito=False):
        if incognito:
            p = QWebEngineProfile(self)
            p.setHttpCacheType(QWebEngineProfile.NoCache)
            p.setPersistentCookiesPolicy(QWebEngineProfile.NoPersistentCookies)
        else:
            p = QWebEngineProfile(f"khoj_{self.pm.current.dir.name}", self)
            cache = str(self.pm.cache_dir())
            p.setCachePath(cache); p.setPersistentStoragePath(cache)
            p.setHttpCacheType(
                QWebEngineProfile.DiskHttpCache
                if self.sm.get("browser","enable_cache",True)
                else QWebEngineProfile.NoCache)
            p.setHttpCacheMaximumSize(256 * 1024 * 1024)
            p.setPersistentCookiesPolicy(QWebEngineProfile.AllowPersistentCookies)

        # Modern Chrome UA so sites render correctly
        p.setHttpUserAgent(self.sm.get_user_agent())

        # Set Adblocker
        self._adblocker.enabled = self.sm.get("privacy", "adblock_enabled", True)
        p.setUrlRequestInterceptor(self._adblocker)

        # Inject color-scheme at document creation so Google/all sites auto-match OS theme
        scheme = "dark" if self._sys_dark else "light"
        scr = QWebEngineScript()
        scr.setName("khoj_color_scheme")
        scr.setInjectionPoint(QWebEngineScript.DocumentCreation)
        scr.setWorldId(QWebEngineScript.MainWorld)
        scr.setSourceCode(f"""(function(){{
  try{{
    var m=document.createElement('meta');
    m.name='color-scheme';m.content='{scheme}';
    var h=document.head||document.documentElement;
    if(h)h.insertBefore(m,h.firstChild);
    var s=document.createElement('style');
    s.textContent=':root{{color-scheme:{scheme};}}';
    if(h)h.insertBefore(s,h.firstChild);
  }}catch(e){{}}
}})();""")
        p.scripts().insert(scr)
        p.downloadRequested.connect(self._on_download)
        return p

    # ── News ───────────────────────────────────────────────────────────────────
    def _fetch_news(self):
        key = SettingsManager.news_api_key()
        if not key or not self.sm.get("news","enabled",True): return
        fetch_news(key,
                   self.sm.get("news","category","technology"),
                   self.sm.get("news","country","in"),
                   callback=self._news_ready)

    def _news_ready(self, articles):
        self._news = articles
        QMetaObject.invokeMethod(self, "_push_news", Qt.QueuedConnection)

    @pyqtSlot()
    def _push_news(self):
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, LandingPage):
                w._news = self._news; w._load()

    # ── Downloads ──────────────────────────────────────────────────────────────
    def _on_download(self, dl: QWebEngineDownloadItem):
        dl_dir = self.sm.get("browser","download_path",str(Path.home()/"Downloads"))
        os.makedirs(dl_dir, exist_ok=True)
        if self.sm.get("browser","ask_download_location",False):
            path, _ = QFileDialog.getSaveFileName(
                self,"Save File",
                os.path.join(dl_dir, os.path.basename(dl.path()) or "download"))
            if not path: dl.cancel(); return
            dl.setPath(path)
        else:
            base = os.path.basename(dl.path()) or "download"
            dest = os.path.join(dl_dir, base)
            stem, ext = os.path.splitext(dest)
            n = 1
            while os.path.exists(dest):
                dest = f"{stem} ({n}){ext}"; n += 1
            dl.setPath(dest)
        dl.accept()
        self._downloads.append(dl)
        self.status.showMessage(f"Downloading: {os.path.basename(dl.path())}", 4000)
        if self._dl_panel and self._dl_panel.isVisible():
            self._dl_panel.add_download(dl)
        dl.finished.connect(lambda: self._dl_done(dl))

    def _dl_done(self, dl):
        if dl.state() == QWebEngineDownloadItem.DownloadCompleted:
            self.status.showMessage(f"Done: {os.path.basename(dl.path())} ✓", 5000)
            self.ribbon.show_download_badge(True)

    # ── Bookmarks bar ──────────────────────────────────────────────────────────
    def _rebuild_bbar(self):
        while self._bbar.layout() and self._bbar.layout().count():
            it = self._bbar.layout().takeAt(0)
            if it.widget(): it.widget().deleteLater()
        if not self._bbar.layout():
            self._bbar_lay = QHBoxLayout(self._bbar)
            self._bbar_lay.setContentsMargins(8,3,8,3); self._bbar_lay.setSpacing(3)
        show = self.sm.get("appearance","show_bookmarks_bar",True)
        self._bbar.setVisible(show)
        if not show: return
        for bm in self.bm.get_bookmarks()[:20]:
            lbl = bm["title"][:24]+("…" if len(bm["title"])>24 else "")
            btn = QPushButton(lbl); btn.setObjectName("bbarBtn")
            btn.setFixedHeight(22); btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(bm["url"])
            btn.clicked.connect(lambda _,u=bm["url"]: self.navigate_to_url(u))
            self._bbar_lay.addWidget(btn)
        self._bbar_lay.addStretch()

    # ── Tabs & Navigation ──────────────────────────────────────────────────────

    def toggle_ai_sidebar(self):
        v = not self.ai_sidebar.isVisible()
        self.ai_sidebar.setVisible(v)
        if v:
            self.splitter.setSizes([self.width() - 340, 340])
            self.ai_sidebar.inp.setFocus()

    def add_landing_tab(self):
        pg = LandingPage(bookmarks_manager=self.bm, settings_manager=self.sm,
                         khoj_page_class=KhojWebPage, news_articles=self._news)
        pg.url_requested.connect(self._handle_url)
        pg.search_requested.connect(self.handle_search)
        pg.page().setBackgroundColor(QColor("#0b0b16"))
        idx = self.tabs.addTab(pg, "New Tab")
        self.tabs.setTabIcon(idx, _qicon("home", 16))
        self.tabs.setCurrentIndex(idx)
        self.ribbon.set_url("khoj://newtab")
        self.ribbon.set_secure(False, "khoj://newtab")
        self.ribbon.set_bookmarked(False)
        self.ribbon.set_loading(False)
        return pg

    def _open_web(self, url: str, replace_idx: int = -1):
        """Open a web tab. If replace_idx >= 0, insert there and remove old landing tab."""
        view = KhojWebView(self._web_profile, self)
        view.khoj_navigate.connect(self._dispatch)

        s = view.settings()
        s.setAttribute(QWebEngineSettings.JavascriptEnabled,
                       self.sm.get("browser","enable_javascript",True))
        s.setAttribute(QWebEngineSettings.JavascriptCanOpenWindows,
                       not self.sm.get("browser","block_popups",True))
        s.setAttribute(QWebEngineSettings.FullScreenSupportEnabled, True)
        s.setAttribute(QWebEngineSettings.ScrollAnimatorEnabled, True)
        s.setAttribute(QWebEngineSettings.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.Accelerated2dCanvasEnabled, True)
        view.page().setBackgroundColor(QColor("#13131f"))

        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, view, "New Tab")
        self.tabs.setCurrentIndex(pos)
        view.setUrl(QUrl(url))

        # Remove old landing tab AFTER new tab is active (no race)
        if replace_idx >= 0:
            old_idx = pos + 1
            if old_idx < self.tabs.count():
                old_w = self.tabs.widget(old_idx)
                self.tabs.removeTab(old_idx)
                if old_w:
                    QTimer.singleShot(500, old_w.deleteLater)

        view.urlChanged.connect(lambda q, v=view: self._url_changed(q, v))
        view.loadStarted.connect(lambda v=view: self._load_started(v))
        view.loadFinished.connect(lambda ok, v=view: self._load_done(ok, v))
        view.titleChanged.connect(lambda t, v=view: self._title(v, t))
        view.iconChanged.connect(lambda ic, v=view: self._icon(v, ic))
        view.loadProgress.connect(
            lambda p: self.status.showMessage(
                f"Loading {p}%…" if p < 100 else "", 200))
        view.page().windowCloseRequested.connect(
            lambda v=view: self.close_tab(self.tabs.indexOf(v)))
        return view

    def close_tab(self, index):
        w = self.tabs.widget(index)
        count = self.tabs.count()
        if count <= 1:
            self.add_landing_tab()
            self.tabs.removeTab(0 if index == 1 else index)
        else:
            self.tabs.removeTab(index)
        if w: QTimer.singleShot(300, w.deleteLater)

    # ── Tab events ─────────────────────────────────────────────────────────────
    def _on_tab_changed(self, i):
        if i < 0: return
        w = self.tabs.widget(i)
        if isinstance(w, LandingPage):
            self.ribbon.set_url("khoj://newtab")
            self.ribbon.set_secure(False, "khoj://newtab")
            self.ribbon.set_bookmarked(False)
            self.ribbon.set_loading(False)
            self.find_bar._view = None
        elif isinstance(w, KhojWebView):
            url = w.url().toString()
            self.ribbon.set_url(url)
            self.ribbon.set_secure(url.startswith("https://"), url)
            self.ribbon.set_bookmarked(self.bm.is_bookmarked(url))
            self.find_bar._view = w

    def _url_changed(self, qurl, view):
        url = qurl.toString()
        if self.tabs.currentWidget() is view:
            self.ribbon.set_url(url)
            self.ribbon.set_secure(url.startswith("https://"), url)
            self.ribbon.set_bookmarked(self.bm.is_bookmarked(url))
        if self.sm.get("privacy","save_history",True):
            if url and url not in ("about:blank",) and not url.startswith("khoj://"):
                self.hm.add_entry(url, view.page().title())

    def _load_started(self, view):
        if self.tabs.currentWidget() is view:
            self.ribbon.set_loading(True)

    def _load_done(self, ok, view):
        if self.tabs.currentWidget() is view:
            self.ribbon.set_loading(False)
            if isinstance(view, KhojWebView):
                self.ribbon.set_bookmarked(
                    self.bm.is_bookmarked(view.url().toString()))
        url = view.url().toString()
        if ok:
            if url and url != "about:blank":
                self.hm.add_entry(url, view.page().title())
        else:
            if url and not url.startswith("khoj://") and "site_not_found.html" not in url and url != "about:blank":
                import urllib.parse
                err_path = QUrl.fromLocalFile(str(DIR / "assets" / "html" / "site_not_found.html")).toString()
                view.setUrl(QUrl(f"{err_path}?url={urllib.parse.quote(url)}"))

    def _title(self, view, title):
        i = self.tabs.indexOf(view)
        if i >= 0:
            t = (title[:26]+"…") if len(title)>26 else title
            self.tabs.setTabText(i, t or "New Tab")

    def _icon(self, view, ic):
        i = self.tabs.indexOf(view)
        if i >= 0 and not ic.isNull():
            self.tabs.setTabIcon(i, ic)

    # ── Navigation ─────────────────────────────────────────────────────────────
    def _dispatch(self, s: str):
        from urllib.parse import unquote_plus
        s = s.strip()
        if   s.startswith("khoj://navigate/"): self.navigate_to_url(s[15:])
        elif s.startswith("khoj://search/"):
            self.handle_search(unquote_plus(s[13:]))
        elif "khoj://newtab"    in s: self.add_landing_tab()
        elif "khoj://bookmarks" in s: self.show_bookmarks()
        elif "khoj://history"   in s: self.show_history()
        elif "khoj://settings"  in s: self.show_settings()
        elif "khoj://downloads" in s: self.show_downloads()

    def _handle_url(self, url: str):
        if url.startswith("khoj://"): self._dispatch(url)
        else: self.navigate_to_url(url)

    def navigate_to_url(self, url: str):
        if not url: return
        url = url.strip()
        if url.startswith("khoj://"): self._dispatch(url); return
        processed = self._process(url)
        cur = self.tabs.currentWidget()
        if isinstance(cur, LandingPage):
            self._open_web(processed, replace_idx=self.tabs.currentIndex())
        elif isinstance(cur, KhojWebView):
            cur.setUrl(QUrl(processed))
        else:
            self._open_web(processed)

    def _process(self, url: str) -> str:
        url = url.strip()
        if url.startswith("file://"): return url
        p = Path(url)
        try:
            if p.exists() and p.is_file():
                return QUrl.fromLocalFile(str(p.resolve())).toString()
        except Exception:
            pass
        if url.startswith(("http://","https://","ftp://")): return url
        # Bare domain
        if "." in url and " " not in url:
            head = url.split("/")[0].split(".")
            if len(head) >= 2 and len(head[-1]) >= 2:
                return "https://" + url
        return self.sm.get_search_url(url)

    def load_url(self):
        url = self.ribbon.address_bar.text().strip()
        if url: self.navigate_to_url(url)

    def handle_search(self, query: str):
        """Search bar on home page or address bar — routes to search engine."""
        query = query.strip()
        if not query: return
        if query.startswith(("http://","https://")):
            self.navigate_to_url(query)
        else:
            self.navigate_to_url(self.sm.get_search_url(query))

    # ── Browser controls ───────────────────────────────────────────────────────
    def go_back(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView): w.back()

    def go_forward(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView): w.forward()
    def reload_page(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView): w.reload()
        elif isinstance(w, LandingPage): w.refresh()
    def stop_loading(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView): w.stop()
        self.ribbon.set_loading(False)
    def go_home(self): self.add_landing_tab()
    def zoom_in(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView): w.setZoomFactor(min(w.zoomFactor()+0.1,3.0))
    def zoom_out(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView): w.setZoomFactor(max(w.zoomFactor()-0.1,0.25))
    def zoom_reset(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.setZoomFactor(self.sm.get("browser","default_zoom",1.0))

    # ── Features ───────────────────────────────────────────────────────────────
    def toggle_bookmark(self):
        w = self.tabs.currentWidget()
        if not isinstance(w, KhojWebView): return
        url = w.url().toString()
        if not url or url == "about:blank" or url.startswith("khoj://"): return
        if self.bm.is_bookmarked(url):
            self.bm.remove_bookmark(url)
            self.ribbon.set_bookmarked(False)
            self.status.showMessage("Bookmark removed", 2000)
        else:
            self.bm.add_bookmark(w.page().title() or url, url)
            self.ribbon.set_bookmarked(True)
            self.status.showMessage("Bookmarked ✓", 2000)
        self._rebuild_bbar()

    def show_bookmarks(self):
        dlg = BookmarksDialog(self.bm, self)
        dlg.navigate.connect(self.navigate_to_url)
        dlg.exec_(); self._rebuild_bbar()

    def show_history(self):
        dlg = HistoryDialog(self.hm, self)
        dlg.navigate.connect(self.navigate_to_url)
        dlg.exec_()

    def show_settings(self):
        dlg = SettingsDialog(self.sm, self)
        dlg.settings_changed.connect(self._settings_changed)
        dlg.exec_()

    def _settings_changed(self):
        self._web_profile.setHttpUserAgent(self.sm.get_user_agent())
        self._rebuild_bbar(); self._fetch_news()
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, LandingPage): w.refresh()

    def show_profiles(self):
        dlg = ProfilesDialog(self.pm, self)
        dlg.switched.connect(self._switch_profile)
        dlg.exec_()

    def show_downloads(self):
        self._dl_panel = DownloadsPanel(
            list(self._downloads),
            history_file=self.pm.downloads_file(),
            parent=self)
        self.ribbon.show_download_badge(False)
        self._dl_panel.show()

    def show_find_bar(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView): self.find_bar.show_bar(w)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open File", str(Path.home()),
            "All Files (*);;Web Pages (*.html *.htm);;PDF (*.pdf);;"
            "Images (*.png *.jpg *.jpeg *.gif *.svg *.webp);;Text (*.txt *.md)")
        if path:
            self.navigate_to_url(
                QUrl.fromLocalFile(str(Path(path).resolve())).toString())

    def print_page(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            pr = QPrinter()
            if QPrintDialog(pr, self).exec_() == QDialog.Accepted:
                w.page().print(pr, lambda ok: None)

    def save_page(self):
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            path, _ = QFileDialog.getSaveFileName(
                self, "Save Page",
                str(Path.home()/((w.page().title() or "page")+".html")),
                "Web Page (*.html);;All Files (*)")
            if path:
                w.page().save(path, QWebEngineDownloadItem.CompleteHtmlSaveFormat)

    def new_window(self): KhojBrowser().show()
    def new_incognito_window(self):
        win = KhojBrowser()
        win._web_profile = win._make_profile(incognito=True)
        win.setWindowTitle("Khoj Browser — Incognito"); win.show()
    def show_about(self): AboutDialog(self).exec_()

    # ── Shortcuts ──────────────────────────────────────────────────────────────
    def _setup_shortcuts(self):
        def sc(k, fn): QShortcut(QKeySequence(k), self).activated.connect(fn)
        sc("Ctrl+T",          self.add_landing_tab)
        sc("Ctrl+W",          lambda: self.close_tab(self.tabs.currentIndex()))
        sc("Ctrl+L",          lambda: (self.ribbon.address_bar.setFocus(),
                                        self.ribbon.address_bar.selectAll()))
        sc("Ctrl+R",          self.reload_page)
        sc("F5",              self.reload_page)
        sc("Ctrl+F",          self.show_find_bar)
        sc("Escape",          self.find_bar.hide_bar)
        sc("Alt+Left",        self.go_back)
        sc("Alt+Right",       self.go_forward)
        sc("Ctrl+H",          self.show_history)
        sc("Ctrl+D",          self.toggle_bookmark)
        sc("Ctrl+J",          self.show_downloads)
        sc("Ctrl+O",          self.open_file)
        sc("Ctrl+Plus",       self.zoom_in)
        sc("Ctrl+Minus",      self.zoom_out)
        sc("Ctrl+0",          self.zoom_reset)
        sc("Ctrl+N",          self.new_window)
        sc("Ctrl+Shift+N",    self.new_incognito_window)
        sc("Ctrl+P",          self.print_page)
        sc("Ctrl+Shift+Delete", lambda: (
            self.hm.clear_history(),
            self.status.showMessage("History cleared", 2000)))
        for i in range(1, 9):
            sc(f"Ctrl+{i}", lambda x=i-1: self.tabs.setCurrentIndex(
                min(x, self.tabs.count()-1)))

    # ── Styles ─────────────────────────────────────────────────────────────────
    def _apply_styles(self):
        acc = self.sm.get("appearance","accent","#7c6af7")
        self.setStyleSheet(f"""
            * {{ outline: none; }}
            QMainWindow {{ background: #0b0b16; }}
            QTabWidget::pane {{ border: none; background: #0b0b16; }}
            QMainWindow,QWidget{{
                background:#0f0f1a;color:#ddd;
                font-family:'Segoe UI','SF Pro Text','Helvetica Neue',sans-serif;
            }}
            QTabBar{{
                background:#14142a;
                border-bottom:1px solid rgba(255,255,255,.05);
            }}
            QTabBar::tab{{
                background:transparent;color:#565672;height:36px;
                padding:0 16px;font-size:12px;
                min-width:100px;max-width:220px;
                border-right:1px solid rgba(255,255,255,.04);
            }}
            QTabBar::tab:selected{{
                color:#eee;background:#0f0f1a;border-bottom:2px solid {acc};
            }}
            QTabBar::tab:hover:!selected{{
                background:rgba(255,255,255,.03);color:#aaa;
            }}
            #bbar{{background:#14142a;border-bottom:1px solid rgba(255,255,255,.04);}}
            #bbarBtn{{
                background:transparent;border:none;border-radius:7px;
                color:#666;font-size:11px;padding:2px 10px;
            }}
            #bbarBtn:hover{{background:rgba(255,255,255,.07);color:#ccc;}}
            QStatusBar{{
                background:#0f0f1a;color:#383852;font-size:11px;
                border-top:1px solid rgba(255,255,255,.04);
            }}
            QScrollBar:vertical{{background:#0a0a14;width:6px;border-radius:3px;}}
            QScrollBar::handle:vertical{{
                background:#22224a;border-radius:3px;min-height:24px;
            }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical{{height:0;}}
            QScrollBar:horizontal{{background:#0a0a14;height:6px;border-radius:3px;}}
            QScrollBar::handle:horizontal{{
                background:#22224a;border-radius:3px;min-width:24px;
            }}
            QScrollBar::add-line:horizontal,
            QScrollBar::sub-line:horizontal{{width:0;}}
            QToolTip{{
                background:#161628;color:#ddd;
                border:1px solid rgba(124,106,247,.3);
                border-radius:9px;padding:5px 10px;font-size:12px;
            }}
            QMessageBox{{background:#161626;color:#ddd;}}
            QMessageBox QPushButton{{
                background:rgba(255,255,255,.08);color:#ccc;border:none;
                border-radius:10px;padding:8px 20px;min-width:60px;
            }}
            QMessageBox QPushButton:hover{{background:rgba(255,255,255,.14);}}
        """)

    def closeEvent(self, event):
        if self.sm.get("browser","clear_cache_on_exit",False):
            self._web_profile.clearHttpCache()
        event.accept()


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
    app = QApplication(sys.argv)
    app.setApplicationName("Khoj Browser")
    app.setStyle("Fusion")

    pal = QPalette()
    for role, c in {
        QPalette.Window:          "#0f0f1a",
        QPalette.WindowText:      "#ddddee",
        QPalette.Base:            "#0a0a14",
        QPalette.AlternateBase:   "#161626",
        QPalette.Text:            "#e0e0f0",
        QPalette.BrightText:      "#ffffff",
        QPalette.Button:          "#1a1a2e",
        QPalette.ButtonText:      "#cccccc",
        QPalette.Highlight:       "#7c6af7",
        QPalette.HighlightedText: "#ffffff",
        QPalette.ToolTipBase:     "#161626",
        QPalette.ToolTipText:     "#ddddee",
        QPalette.Link:            "#7c6af7",
        QPalette.PlaceholderText: "#3a3a55",
    }.items():
        pal.setColor(role, QColor(c))
    app.setPalette(pal)

    win = KhojBrowser()
    win.show()
    sys.exit(app.exec_())
