"""
Khoj Browser v3 — Main Application Window
==========================================

Entry point and central orchestrator for the Khoj Browser desktop application.

This module:
- Creates the ``QApplication`` and applies the dark Fusion palette.
- Defines ``KhojBrowser`` (the main ``QMainWindow``), which manages:
  - Tabbed browsing via ``KhojTabWidget``
  - The address-bar ribbon (``ModernRibbon``)
  - The AI sidebar panel (``AISidebar``)
  - Per-profile settings, history, bookmarks, and downloads
  - The ``khoj://`` custom URL scheme
  - Keyboard shortcuts and window chrome styling

Architecture overview::

    KhojBrowser (QMainWindow)
    ├── ModernRibbon        — address bar, nav buttons, menu
    ├── Bookmarks Bar       — optional row of bookmarked links
    ├── QSplitter
    │   ├── KhojTabWidget   — each tab is either a LandingPage or KhojWebView
    │   └── AISidebar       — collapsible AI chat panel
    ├── FindBar             — Ctrl+F in-page search
    └── QStatusBar          — loading progress, messages
"""

import sys
import os
import json
import warnings
from pathlib import Path

# Suppress noisy Qt deprecation warnings that don't affect functionality
warnings.filterwarnings("ignore", category=DeprecationWarning)

# ---------------------------------------------------------------------------
# Path setup — ensure the ``src/`` directory is on the Python path so that
# imports like ``from core.settings_manager import ...`` work regardless of
# the current working directory.
# ---------------------------------------------------------------------------
DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(DIR))

# ---------------------------------------------------------------------------
# Register the ``khoj://`` URL scheme BEFORE QApplication is created.
# Qt requires custom schemes to be registered during static init.
# ---------------------------------------------------------------------------
from core.url_interceptor import register_khoj_scheme
register_khoj_scheme()

# ---------------------------------------------------------------------------
# Qt imports
# ---------------------------------------------------------------------------
from PyQt5.QtWidgets import *           # type: ignore
from PyQt5.QtWebEngineWidgets import *  # type: ignore
from PyQt5.QtCore import *              # type: ignore
from PyQt5.QtGui import *               # type: ignore
from PyQt5.QtPrintSupport import QPrinter, QPrintDialog  # type: ignore

# ---------------------------------------------------------------------------
# Khoj internal imports
# ---------------------------------------------------------------------------
from core.settings_manager import SettingsManager, MODERN_UA
from core.history_manager import HistoryManager
from core.bookmarks_manager import BookmarksManager
from core.profiles_manager import ProfilesManager
from core.system_theme import is_system_dark
from ui.modern_ribbon import ModernRibbon
from ui.landing_page import LandingPage
from ui.dialogs import (
    HistoryDialog, BookmarksDialog,
    SettingsDialog, ProfilesDialog, FindBar,
)
from core.download_manager import DownloadsPanel
from core.url_interceptor import KhojSchemeHandler
from core.news_fetcher import fetch_news
from core.adblocker import KhojAdBlocker
from ui.ai_panel import AISidebar

# ---------------------------------------------------------------------------
# Asset paths
# ---------------------------------------------------------------------------
ICON_DIR = DIR / "assets" / "icons"
LOGO_PATH = DIR / "assets" / "icons" / "browser" / "khoj_final.png"


def _qicon(name: str, size: int = 18) -> QIcon:
    """Load a PNG icon from the ``assets/icons/`` directory.

    Parameters
    ----------
    name : str
        Base filename without extension (e.g. ``"home"``).
    size : int
        Target pixel size (icons are scaled with smooth transformation).

    Returns
    -------
    QIcon
        The loaded icon, or an empty ``QIcon`` if the file doesn't exist.
    """
    p = ICON_DIR / f"{name}.png"
    if p.exists():
        px = QPixmap(str(p)).scaled(
            size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        return QIcon(px)
    return QIcon()


# ══════════════════════════════════════════════════════════════════════════════
# KhojWebPage — intercepts khoj:// navigation synchronously
# ══════════════════════════════════════════════════════════════════════════════

class KhojWebPage(QWebEnginePage):
    """Custom web page that intercepts ``khoj://`` navigations.

    When a page tries to navigate to ``khoj://…``, the navigation is
    blocked (so the page doesn't change) and a ``khoj_nav`` signal is
    emitted with the URL string.  The browser window then routes the
    URL to the appropriate action.

    This is the **primary** intercept mechanism — it fires synchronously
    before the request reaches the network layer.
    """

    khoj_nav = pyqtSignal(str)

    def __init__(self, p=None, parent=None):
        if isinstance(p, QWebEngineProfile):
            super().__init__(p, parent)
        else:
            super().__init__(p)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        """Block khoj:// navigations and emit a signal instead."""
        if url.scheme() == "khoj":
            self.khoj_nav.emit(url.toString())
            return False  # prevent the page from actually navigating
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, _t):
        """Handle window.open() calls by spawning a child web view."""
        v = self.view()
        return v._spawn_child() if v and hasattr(v, "_spawn_child") else None


class KhojWebView(QWebEngineView):
    """A web view that uses ``KhojWebPage`` to intercept internal URLs.

    Emits ``khoj_navigate(str)`` whenever the page tries to navigate
    to a ``khoj://`` URL.
    """

    khoj_navigate = pyqtSignal(str)
    analyze_requested = pyqtSignal(str)
    translate_requested = pyqtSignal(str)

    def __init__(self, profile=None, parent=None):
        super().__init__(parent)
        page = KhojWebPage(profile, self) if profile else KhojWebPage(self)
        page.khoj_nav.connect(self.khoj_navigate)
        self.setPage(page)

    def contextMenuEvent(self, event):
        menu = self.page().createStandardContextMenu()
        
        # Add AI features
        menu.addSeparator()
        ai_action1 = menu.addAction("✨ Analyze Page with AI")
        ai_action2 = menu.addAction("✨ Translate Page with AI")
        
        action = menu.exec_(event.globalPos())
        if action == ai_action1:
            self.page().toPlainText(self.analyze_requested.emit)
        elif action == ai_action2:
            self.page().toPlainText(self.translate_requested.emit)

    def _spawn_child(self):
        """Create a hidden child view for window.open() requests."""
        child = KhojWebView()
        child.khoj_navigate.connect(self.khoj_navigate)
        self._child = child  # prevent garbage collection
        return child.page()


# ══════════════════════════════════════════════════════════════════════════════
# About Dialog
# ══════════════════════════════════════════════════════════════════════════════

class AboutDialog(QDialog):
    """Simple "About Khoj Browser" dialog with logo, version, and credits."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About Khoj Browser")
        self.setFixedSize(360, 310)
        self.setStyleSheet("""
            QDialog{background:#0b0b18;color:#ddd;}
            QPushButton{background:rgba(255,255,255,.08);color:#aaa;border:none;
                        border-radius:10px;padding:9px 22px;font-size:13px;}
            QPushButton:hover{background:rgba(255,255,255,.14);color:#eee;}
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 32, 32, 28)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignCenter)

        # ── Logo badge (uses the actual Khoj logo) ────────────────────────
        badge = QLabel()
        badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(64, 64)
        if LOGO_PATH.exists():
            logo_px = QPixmap(str(LOGO_PATH)).scaled(
                64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            badge.setPixmap(logo_px)
            badge.setStyleSheet("background: transparent;")
        else:
            badge.setText("⬡")
            badge.setStyleSheet(
                "font-size:28px;"
                "background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
                "stop:0 #7c6af7,stop:1 #a78bfa);"
                "border-radius:20px;color:#fff;"
            )
        lay.addWidget(badge, alignment=Qt.AlignCenter)

        # ── Title and version ─────────────────────────────────────────────
        for text, style in [
            ("Khoj Browser",
             "font-size:22px;font-weight:700;color:#eee;letter-spacing:-.5px;"),
            ("Version 3.0  ·  PyQt5 + Qt WebEngine",
             "font-size:12px;color:#444;"),
        ]:
            lbl = QLabel(text)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(style)
            lay.addWidget(lbl)

        # ── Separator ─────────────────────────────────────────────────────
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("border:none;border-top:1px solid rgba(255,255,255,.07);")
        lay.addWidget(sep)

        # ── Credits ───────────────────────────────────────────────────────
        by = QLabel("Made by")
        by.setAlignment(Qt.AlignCenter)
        by.setStyleSheet("font-size:13px;color:#555;")
        lay.addWidget(by)

        aarav = QPushButton("Aarav")
        aarav.setFixedHeight(42)
        aarav.setCursor(Qt.PointingHandCursor)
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


# ══════════════════════════════════════════════════════════════════════════════
# Custom Tab Bar & Widget
# ══════════════════════════════════════════════════════════════════════════════

class KhojTabBar(QTabBar):
    """Tab bar with constrained tab widths (120–220 px) and elided titles."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setMovable(True)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.ElideRight)

    def tabSizeHint(self, i):
        s = super().tabSizeHint(i)
        return QSize(min(max(s.width(), 120), 220), 36)


class KhojTabWidget(QWidget):
    """Custom tab widget proxy that decouples the QTabBar from the QStackedWidget."""

    tabCloseRequested = pyqtSignal(int)
    currentChanged = pyqtSignal(int)

    def __init__(self, p=None):
        super().__init__(p)
        self.tab_bar = KhojTabBar(self)
        self.tab_bar.setTabsClosable(True)
        self.tab_bar.setMovable(True)
        self.tab_bar.setDocumentMode(True)
        
        self.stack = QStackedWidget(self)
        
        self.tab_bar.tabCloseRequested.connect(self.tabCloseRequested)
        self.tab_bar.currentChanged.connect(self._on_current_changed)

    def _on_current_changed(self, index):
        if index >= 0:
            self.stack.setCurrentIndex(index)
        self.currentChanged.emit(index)

    def addTab(self, widget, title):
        self.stack.addWidget(widget)
        return self.tab_bar.addTab(title)

    def insertTab(self, index, widget, title):
        self.stack.insertWidget(index, widget)
        return self.tab_bar.insertTab(index, title)

    def removeTab(self, index):
        widget = self.stack.widget(index)
        self.stack.removeWidget(widget)
        self.tab_bar.removeTab(index)

    def setCurrentIndex(self, index):
        self.tab_bar.setCurrentIndex(index)

    def currentIndex(self):
        return self.tab_bar.currentIndex()

    def count(self):
        return self.tab_bar.count()

    def widget(self, index):
        return self.stack.widget(index)

    def currentWidget(self):
        return self.stack.currentWidget()

    def indexOf(self, widget):
        return self.stack.indexOf(widget)

    def setTabIcon(self, index, icon):
        self.tab_bar.setTabIcon(index, icon)

    def setTabText(self, index, text):
        self.tab_bar.setTabText(index, text)

    def setCornerWidget(self, widget, corner):
        pass # Replaced by title bar layout


class ModernSidebar(QWidget):
    """Native Ulaa-style left sidebar that persists across all pages."""
    nav_requested = pyqtSignal(str)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(72)
        self.setObjectName("modernSidebar")
        
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("""
            #modernSidebar {
                background: rgba(15, 15, 20, 0.6);
                border-right: 1px solid rgba(255, 255, 255, 0.05);
            }
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 12px;
                color: #8a8a93;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.05);
                color: #fff;
            }
            QPushButton:checked {
                background: rgba(124, 106, 247, 0.15);
            }
        """)
        
        vb = QVBoxLayout(self)
        vb.setContentsMargins(0, 24, 0, 24)
        vb.setSpacing(16)
        
        def _make_btn(icon_name, url, tooltip, fallback):
            btn = QPushButton()
            btn.setFixedSize(44, 44)
            btn.setToolTip(tooltip)
            btn.setCursor(Qt.PointingHandCursor)
            
            icon = _qicon(icon_name, 20)
            if icon.isNull():
                btn.setText(fallback)
                btn.setStyleSheet("font-size: 20px;")
            else:
                btn.setIcon(icon)
                btn.setIconSize(QSize(20, 20))
                
            btn.clicked.connect(lambda _, u=url: self.nav_requested.emit(u))
            return btn
            
        vb.addWidget(_make_btn("home", "khoj://newtab", "Home", "🏠"), 0, Qt.AlignHCenter)
        vb.addWidget(_make_btn("bookmark", "khoj://bookmarks", "Bookmarks", "🔖"), 0, Qt.AlignHCenter)
        vb.addWidget(_make_btn("history", "khoj://history", "History", "🕒"), 0, Qt.AlignHCenter)
        vb.addWidget(_make_btn("download", "khoj://downloads", "Downloads", "⬇"), 0, Qt.AlignHCenter)
        
        vb.addStretch()
        vb.addWidget(_make_btn("palette", "khoj://customize", "Customize", "🎨"), 0, Qt.AlignHCenter)
        vb.addWidget(_make_btn("settings", "khoj://settings", "Settings", "⚙"), 0, Qt.AlignHCenter)

# ══════════════════════════════════════════════════════════════════════════════
# Main Browser Window
# ══════════════════════════════════════════════════════════════════════════════

class KhojBrowser(QMainWindow):
    """Main application window for the Khoj Browser.

    This class orchestrates the entire UI and backend:
    - Sets up the ``QSplitter`` holding the main web tabs and AI Sidebar.
    - Manages ``QWebEngineProfile`` for caching, user-agents, and cookies.
    - Initialises the ``khoj://`` custom URI scheme handler.
    - Connects UI elements like the ribbon (address bar) and tabs.
    - Handles downloads, bookmarks, history, profiles, and news.
    """

    def __init__(self):
        super().__init__()
        # ── Initialise managers ───────────────────────────────────────────
        self.pm = ProfilesManager()
        self._sys_dark = is_system_dark()
        self._init_data()
        self._downloads = []
        self._dl_panel = None
        self._news = []
        self._adblocker = KhojAdBlocker(self.sm, self)
        self._web_profile = self._make_profile()

        # ── Window setup ──────────────────────────────────────────────────
        self.setWindowTitle("Khoj Browser")
        self.setMinimumSize(960, 640)
        self.resize(1320, 840)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, False)

        # Use the Khoj logo as the window icon
        if LOGO_PATH.exists():
            self.setWindowIcon(QIcon(str(LOGO_PATH)))
        else:
            self.setWindowIcon(_qicon("home", 32))

        # ── Layout ────────────────────────────────────────────────────────
        root = QWidget()
        self.setCentralWidget(root)
        vb = QVBoxLayout(root)
        vb.setContentsMargins(0, 0, 0, 0)
        vb.setSpacing(0)

        # Title Bar
        self.title_bar = QWidget()
        self.title_bar.setObjectName("titleBar")
        self.title_bar.setFixedHeight(40)
        tb_lay = QHBoxLayout(self.title_bar)
        tb_lay.setContentsMargins(12, 0, 0, 0)
        tb_lay.setSpacing(0)

        if LOGO_PATH.exists():
            logo = QLabel()
            px = QPixmap(str(LOGO_PATH)).scaled(20, 20, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            logo.setPixmap(px)
            logo.setContentsMargins(0, 0, 12, 0)
            tb_lay.addWidget(logo)

        # Tabs + AI Sidebar in a splitter
        self.tabs = KhojTabWidget(self)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        tb_lay.addWidget(self.tabs.tab_bar, 1)

        # Window controls
        self.min_btn = QPushButton("—")
        self.max_btn = QPushButton("☐")
        self.close_btn = QPushButton("✕")
        for btn in (self.min_btn, self.max_btn, self.close_btn):
            btn.setFixedSize(44, 40)
            btn.setObjectName("winBtn")
            tb_lay.addWidget(btn)
        self.close_btn.setObjectName("winCloseBtn")

        self.min_btn.clicked.connect(self.showMinimized)
        def toggle_max():
            if self.isMaximized():
                self.showNormal()
                self.max_btn.setText("☐")
            else:
                self.showMaximized()
                self.max_btn.setText("❐")
        self.max_btn.clicked.connect(toggle_max)
        self.close_btn.clicked.connect(self.close)

        vb.addWidget(self.title_bar)

        # ── Body (Sidebar + Right Panel) ──────────────────────────────────
        body_widget = QWidget()
        body_lay = QHBoxLayout(body_widget)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(0)

        self.sidebar = ModernSidebar(self)
        self.sidebar.nav_requested.connect(lambda url: self.navigate_to_url(url))
        body_lay.addWidget(self.sidebar)

        right_panel = QWidget()
        right_vb = QVBoxLayout(right_panel)
        right_vb.setContentsMargins(0, 0, 0, 0)
        right_vb.setSpacing(0)
        body_lay.addWidget(right_panel, 1)
        
        vb.addWidget(body_widget, 1)
        vb = right_vb

        # Toolbar ribbon (address bar, nav buttons, actions)
        self.ribbon = ModernRibbon(self)
        vb.addWidget(self.ribbon)

        # Bookmarks bar (collapsible)
        self._bbar = QWidget()
        self._bbar.setObjectName("bbar")
        self._bbar.setFixedHeight(28)
        vb.addWidget(self._bbar)

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(self.tabs.stack)
        self.splitter.setHandleWidth(1)
        self.splitter.setStyleSheet(
            "QSplitter::handle { background: rgba(255,255,255,.05); }"
        )

        # AI Sidebar (hidden by default, toggled by the ✦ button)
        self.ai_sidebar = AISidebar(self.sm, self)
        self.ai_sidebar.close_requested.connect(self.toggle_ai_sidebar)
        self.ai_sidebar.hide()
        self.splitter.addWidget(self.ai_sidebar)
        self.splitter.setSizes([1000, 0])

        vb.addWidget(self.splitter)

        # Find-in-page bar (hidden until Ctrl+F)
        self.find_bar = FindBar(self)
        vb.addWidget(self.find_bar)

        # Status bar
        self.status = QStatusBar()
        self.status.setFixedHeight(22)
        self.setStatusBar(self.status)

        # ── Scheme handler ────────────────────────────────────────────────
        self._khoj_handler = KhojSchemeHandler(self)
        self._web_profile.installUrlSchemeHandler(b"khoj", self._khoj_handler)

        # ── Final setup ───────────────────────────────────────────────────
        self.add_landing_tab()
        self._setup_shortcuts()
        self._apply_styles()
        self._fetch_news()
        self._rebuild_bbar()

    def nativeEvent(self, eventType, message):
        import sys
        if sys.platform == "win32":
            from ctypes.wintypes import MSG
            msg = MSG.from_address(message.__int__())
            if msg.message == 0x0084: # WM_NCHITTEST
                from PyQt5.QtGui import QCursor
                pos = QCursor.pos()
                x = pos.x() - self.geometry().x()
                y = pos.y() - self.geometry().y()
                w = self.width()
                h = self.height()
                border = 6
                
                # Resizing borders
                if x < border and y < border: return True, 13
                if x > w - border and y < border: return True, 14
                if x < border and y > h - border: return True, 16
                if x > w - border and y > h - border: return True, 17
                if y < border: return True, 12
                if y > h - border: return True, 15
                if x < border: return True, 10
                if x > w - border: return True, 11
                
                # Dragging title bar
                if y < 40:
                    child = self.childAt(x, y)
                    # If clicking empty space in the QTabWidget (or its corners)
                    # Note: QTabWidget tabs are QTabBar. If child is the QTabWidget itself, it's empty space.
                    # QTabBar is a child, so we shouldn't drag if clicking a tab.
                    if child:
                        name = child.objectName()
                        # Allow drag if clicking the corner widgets or the tab widget background
                        if name not in ("winBtn", "winCloseBtn") and not isinstance(child, KhojTabBar):
                            return True, 2 # HTCAPTION
                    else:
                        return True, 2
        return super().nativeEvent(eventType, message)

    # ══════════════════════════════════════════════════════════════════════
    # Per-profile data initialisation
    # ══════════════════════════════════════════════════════════════════════

    def _init_data(self):
        """Create settings, history, and bookmarks managers for the current profile."""
        p = self.pm.current
        self.sm = SettingsManager(data_file=p.dir / "settings.json")
        self.hm = HistoryManager(data_file=p.dir / "history.json")
        self.bm = BookmarksManager(data_file=p.dir / "bookmarks.json")

    def _switch_profile(self, name: str):
        """Switch to a different profile, re-initialising all data managers."""
        self.pm.switch_to(name)
        self._init_data()
        self._web_profile = self._make_profile()
        self._rebuild_bbar()
        self._fetch_news()
        # Refresh any open landing pages with the new profile's data
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, LandingPage):
                w.bm = self.bm
                w.sm = self.sm
                w._news = self._news
                w.refresh()
        self.status.showMessage(f"Profile: {name}", 2000)

    # ══════════════════════════════════════════════════════════════════════
    # Web profile (per-profile cache, UA, colour scheme, ad-blocker)
    # ══════════════════════════════════════════════════════════════════════

    def _make_profile(self, incognito: bool = False) -> QWebEngineProfile:
        """Create a ``QWebEngineProfile`` configured for the current user profile.

        Parameters
        ----------
        incognito : bool
            If ``True``, create an off-the-record profile (no disk cache,
            no persistent cookies).
        """
        if incognito:
            p = QWebEngineProfile(self)
            p.setHttpCacheType(QWebEngineProfile.NoCache)
            p.setPersistentCookiesPolicy(QWebEngineProfile.NoPersistentCookies)
        else:
            p = QWebEngineProfile(f"khoj_{self.pm.current.dir.name}", self)
            cache = str(self.pm.cache_dir())
            p.setCachePath(cache)
            p.setPersistentStoragePath(cache)
            p.setHttpCacheType(
                QWebEngineProfile.DiskHttpCache
                if self.sm.get("browser", "enable_cache", True)
                else QWebEngineProfile.NoCache
            )
            p.setHttpCacheMaximumSize(256 * 1024 * 1024)  # 256 MB
            p.setPersistentCookiesPolicy(
                QWebEngineProfile.AllowPersistentCookies
            )

        # Set a modern UA so sites render correctly
        p.setHttpUserAgent(self.sm.get_user_agent())

        # Configure the ad-blocker
        self._adblocker.enabled = self.sm.get("privacy", "adblock_enabled", True)
        p.setUrlRequestInterceptor(self._adblocker)

        # Inject color-scheme meta tag so sites match the OS dark/light theme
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

    # ══════════════════════════════════════════════════════════════════════
    # News
    # ══════════════════════════════════════════════════════════════════════

    def _fetch_news(self):
        """Fetch news headlines in a background thread."""
        key = SettingsManager.news_api_key()
        if not key or not self.sm.get("news", "enabled", True):
            return
        fetch_news(
            key,
            self.sm.get("news", "category", "technology"),
            self.sm.get("news", "country", "in"),
            callback=self._news_ready,
        )

    def _news_ready(self, articles):
        """Callback invoked from the news-fetcher thread."""
        self._news = articles
        QMetaObject.invokeMethod(self, "_push_news", Qt.QueuedConnection)

    @pyqtSlot()
    def _push_news(self):
        """Push fetched news articles into all open landing pages."""
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, LandingPage):
                w._news = self._news
                w._load()

    # ══════════════════════════════════════════════════════════════════════
    # Downloads
    # ══════════════════════════════════════════════════════════════════════

    def _on_download(self, dl: QWebEngineDownloadItem):
        """Handle a download request — set the save path and accept it."""
        dl_dir = self.sm.get(
            "browser", "download_path", str(Path.home() / "Downloads")
        )
        os.makedirs(dl_dir, exist_ok=True)

        if self.sm.get("browser", "ask_download_location", False):
            path, _ = QFileDialog.getSaveFileName(
                self, "Save File",
                os.path.join(dl_dir, os.path.basename(dl.path()) or "download"),
            )
            if not path:
                dl.cancel()
                return
            dl.setPath(path)
        else:
            # Auto-name with collision avoidance
            base = os.path.basename(dl.path()) or "download"
            dest = os.path.join(dl_dir, base)
            stem, ext = os.path.splitext(dest)
            n = 1
            while os.path.exists(dest):
                dest = f"{stem} ({n}){ext}"
                n += 1
            dl.setPath(dest)

        dl.accept()
        self._downloads.append(dl)
        self.status.showMessage(f"Downloading: {os.path.basename(dl.path())}", 4000)

        # Update the downloads panel if it's open
        if self._dl_panel and self._dl_panel.isVisible():
            self._dl_panel.add_download(dl)
        dl.finished.connect(lambda: self._dl_done(dl))

    def _dl_done(self, dl):
        """Show a status message and badge when a download completes."""
        if dl.state() == QWebEngineDownloadItem.DownloadCompleted:
            self.status.showMessage(
                f"Done: {os.path.basename(dl.path())} ✓", 5000
            )
            self.ribbon.show_download_badge(True)

    # ══════════════════════════════════════════════════════════════════════
    # Bookmarks Bar
    # ══════════════════════════════════════════════════════════════════════

    def _rebuild_bbar(self):
        """Rebuild the bookmarks bar from the current profile's bookmarks."""
        if not hasattr(self, "_bbar_lay"):
            self._bbar_lay = QHBoxLayout(self._bbar)
            self._bbar_lay.setContentsMargins(8, 3, 8, 3)
            self._bbar_lay.setSpacing(3)

        # Clear existing buttons
        while self._bbar_lay.count():
            it = self._bbar_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        show = self.sm.get("appearance", "show_bookmarks_bar", True)
        self._bbar.setVisible(show)
        if not show:
            return

        # Add buttons for the first 20 bookmarks
        for bm in self.bm.get_bookmarks()[:20]:
            lbl = bm["title"][:24] + ("…" if len(bm["title"]) > 24 else "")
            btn = QPushButton(lbl)
            btn.setObjectName("bbarBtn")
            btn.setFixedHeight(22)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(bm["url"])
            btn.clicked.connect(
                lambda _, u=bm["url"]: self.navigate_to_url(u)
            )
            self._bbar_lay.addWidget(btn)
        self._bbar_lay.addStretch()

    # ══════════════════════════════════════════════════════════════════════
    # Tabs & Navigation
    # ══════════════════════════════════════════════════════════════════════

    def toggle_ai_sidebar(self):
        """Show or hide the AI sidebar panel."""
        v = not self.ai_sidebar.isVisible()
        self.ai_sidebar.setVisible(v)
        if v:
            self.splitter.setSizes([self.width() - 340, 340])
            self.ai_sidebar.inp.setFocus()

    def analyze_page(self, text: str):
        if not self.ai_sidebar.isVisible():
            self.toggle_ai_sidebar()
        self.ai_sidebar.prompt_ai(f"Please analyze this page and extract the main points, key entities, and overall sentiment:\n\n{text[:5000]}")

    def translate_page(self, text: str):
        if not self.ai_sidebar.isVisible():
            self.toggle_ai_sidebar()
        self.ai_sidebar.prompt_ai(f"Please translate the following text to English:\n\n{text[:5000]}")

    def add_landing_tab(self):
        """Create a new tab showing the Khoj landing/new-tab page."""
        pg = LandingPage(
            bookmarks_manager=self.bm,
            settings_manager=self.sm,
            khoj_page_class=KhojWebPage,
            news_articles=self._news,
        )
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
        """Open a URL in a new or replacement web tab.

        Parameters
        ----------
        url : str
            The URL to navigate to.
        replace_idx : int
            If >= 0, the new tab is inserted at this index and the old
            tab (a landing page) at that position is removed.
        """
        view = KhojWebView(self._web_profile, self)
        view.khoj_navigate.connect(self._dispatch)
        view.analyze_requested.connect(self.analyze_page)
        view.translate_requested.connect(self.translate_page)

        # Apply per-profile browser settings
        s = view.settings()
        s.setAttribute(
            QWebEngineSettings.JavascriptEnabled,
            self.sm.get("browser", "enable_javascript", True),
        )
        s.setAttribute(
            QWebEngineSettings.JavascriptCanOpenWindows,
            not self.sm.get("browser", "block_popups", True),
        )
        s.setAttribute(QWebEngineSettings.FullScreenSupportEnabled, True)
        s.setAttribute(QWebEngineSettings.ScrollAnimatorEnabled, True)
        s.setAttribute(QWebEngineSettings.WebGLEnabled, True)
        s.setAttribute(QWebEngineSettings.Accelerated2dCanvasEnabled, True)
        view.page().setBackgroundColor(QColor("#13131f"))

        # Insert tab at the correct position
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, view, "New Tab")
        self.tabs.setCurrentIndex(pos)
        view.setUrl(QUrl(url))

        # Remove old landing tab AFTER new tab is active to avoid race
        if replace_idx >= 0:
            old_idx = pos + 1
            if old_idx < self.tabs.count():
                old_w = self.tabs.widget(old_idx)
                self.tabs.removeTab(old_idx)
                if old_w:
                    QTimer.singleShot(500, old_w.deleteLater)

        # Connect web view signals
        view.urlChanged.connect(lambda q, v=view: self._url_changed(q, v))
        view.loadStarted.connect(lambda v=view: self._load_started(v))
        view.loadFinished.connect(lambda ok, v=view: self._load_done(ok, v))
        view.titleChanged.connect(lambda t, v=view: self._title(v, t))
        view.iconChanged.connect(lambda ic, v=view: self._icon(v, ic))
        view.loadProgress.connect(
            lambda p: self.status.showMessage(
                f"Loading {p}%…" if p < 100 else "", 200
            )
        )
        view.page().windowCloseRequested.connect(
            lambda v=view: self.close_tab(self.tabs.indexOf(v))
        )
        return view

    def close_tab(self, index: int):
        """Close a tab.  If it's the last tab, open a new landing page first."""
        w = self.tabs.widget(index)
        count = self.tabs.count()
        if count <= 1:
            # Always keep at least one tab open
            self.add_landing_tab()
            self.tabs.removeTab(0 if index == 1 else index)
        else:
            self.tabs.removeTab(index)
        if w:
            QTimer.singleShot(300, w.deleteLater)

    # ── Tab event handlers ────────────────────────────────────────────────

    def _on_tab_changed(self, i: int):
        """Update the ribbon when the user switches tabs."""
        if i < 0:
            return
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
        """Handle URL changes — update ribbon and record history."""
        url = qurl.toString()
        if self.tabs.currentWidget() is view:
            self.ribbon.set_url(url)
            self.ribbon.set_secure(url.startswith("https://"), url)
            self.ribbon.set_bookmarked(self.bm.is_bookmarked(url))
        if self.sm.get("privacy", "save_history", True):
            if url and url not in ("about:blank",) and not url.startswith("khoj://"):
                self.hm.add_entry(url, view.page().title())

    def _load_started(self, view):
        if self.tabs.currentWidget() is view:
            self.ribbon.set_loading(True)

    def _load_done(self, ok, view):
        """Handle page load completion — record history or show error page."""
        if self.tabs.currentWidget() is view:
            self.ribbon.set_loading(False)
            if isinstance(view, KhojWebView):
                self.ribbon.set_bookmarked(
                    self.bm.is_bookmarked(view.url().toString())
                )
        url = view.url().toString()
        if ok:
            if url and url != "about:blank":
                self.hm.add_entry(url, view.page().title())
        else:
            # Show the custom error page for failed loads
            if (url and not url.startswith("khoj://")
                    and "site_not_found.html" not in url
                    and url != "about:blank"):
                import urllib.parse
                err_path = QUrl.fromLocalFile(
                    str(DIR / "assets" / "html" / "site_not_found.html")
                ).toString()
                view.setUrl(QUrl(f"{err_path}?url={urllib.parse.quote(url)}"))

    def _title(self, view, title):
        """Update the tab label when the page title changes."""
        i = self.tabs.indexOf(view)
        if i >= 0:
            t = (title[:26] + "…") if len(title) > 26 else title
            self.tabs.setTabText(i, t or "New Tab")

    def _icon(self, view, ic):
        """Update the tab icon when the site favicon loads."""
        i = self.tabs.indexOf(view)
        if i >= 0 and not ic.isNull():
            self.tabs.setTabIcon(i, ic)

    # ══════════════════════════════════════════════════════════════════════
    # Navigation
    # ══════════════════════════════════════════════════════════════════════

    def _dispatch(self, s: str):
        """Route a ``khoj://`` URL to the appropriate browser action."""
        from urllib.parse import unquote_plus
        s = s.strip()
        if s.startswith("khoj://navigate/"):
            self.navigate_to_url(s[len("khoj://navigate/"):])
        elif s.startswith("khoj://search/"):
            self.handle_search(unquote_plus(s[len("khoj://search/"):]))
        elif "khoj://newtab" in s:
            self.add_landing_tab()
        elif "khoj://bookmarks" in s:
            self.show_bookmarks()
        elif "khoj://history" in s:
            self.show_history()
        elif "khoj://settings" in s:
            self.show_settings()
        elif "khoj://downloads" in s:
            self.show_downloads()
        elif "khoj://customize" in s:
            self.show_customize()

    def _handle_url(self, url: str):
        """Handle URLs from the landing page — route internal or navigate."""
        if url.startswith("khoj://"):
            self._dispatch(url)
        else:
            self.navigate_to_url(url)

    def navigate_to_url(self, url: str):
        """Navigate the current tab to a URL.

        If the current tab is a landing page, it's replaced with a web tab.
        If it's already a web view, the URL is loaded in-place.
        """
        if not url:
            return
        url = url.strip()
        if url.startswith("khoj://"):
            self._dispatch(url)
            return
        processed = self._process(url)
        cur = self.tabs.currentWidget()
        if isinstance(cur, LandingPage):
            self._open_web(processed, replace_idx=self.tabs.currentIndex())
        elif isinstance(cur, KhojWebView):
            cur.setUrl(QUrl(processed))
        else:
            self._open_web(processed)

    def _process(self, url: str) -> str:
        """Determine whether the input is a URL, file path, or search query.

        Returns the appropriate full URL to navigate to.
        """
        url = url.strip()
        # Already a file URL
        if url.startswith("file://"):
            return url
        # Check if it's a local file path
        p = Path(url)
        try:
            if p.exists() and p.is_file():
                return QUrl.fromLocalFile(str(p.resolve())).toString()
        except Exception:
            pass
        # Already has a protocol
        if url.startswith(("http://", "https://", "ftp://")):
            return url
        # Looks like a bare domain (e.g. "github.com" or "docs.python.org/3")
        if "." in url and " " not in url:
            head = url.split("/")[0].split(".")
            if len(head) >= 2 and len(head[-1]) >= 2:
                return "https://" + url
        # Treat as a search query
        return self.sm.get_search_url(url)

    def load_url(self):
        """Load the URL currently typed in the address bar."""
        url = self.ribbon.address_bar.text().strip()
        if url:
            self.navigate_to_url(url)

    def handle_search(self, query: str):
        """Execute a search from the home page search bar or address bar."""
        query = query.strip()
        if not query:
            return
        if query.startswith(("http://", "https://")):
            self.navigate_to_url(query)
        else:
            self.navigate_to_url(self.sm.get_search_url(query))

    # ══════════════════════════════════════════════════════════════════════
    # Browser controls
    # ══════════════════════════════════════════════════════════════════════

    def go_back(self):
        """Navigate back in history."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.back()

    def go_forward(self):
        """Navigate forward in history."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.forward()

    def reload_page(self):
        """Reload the current page."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.reload()
        elif isinstance(w, LandingPage):
            w.refresh()

    def stop_loading(self):
        """Stop loading the current page."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.stop()
        self.ribbon.set_loading(False)

    def go_home(self):
        """Open a new landing tab."""
        self.add_landing_tab()

    def zoom_in(self):
        """Increase zoom level by 10%."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.setZoomFactor(min(w.zoomFactor() + 0.1, 3.0))

    def zoom_out(self):
        """Decrease zoom level by 10%."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.setZoomFactor(max(w.zoomFactor() - 0.1, 0.25))

    def zoom_reset(self):
        """Reset zoom to the default level."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.setZoomFactor(self.sm.get("browser", "default_zoom", 1.0))

    # ══════════════════════════════════════════════════════════════════════
    # Feature dialogs
    # ══════════════════════════════════════════════════════════════════════

    def toggle_bookmark(self):
        """Toggle the bookmark state of the current page."""
        w = self.tabs.currentWidget()
        if not isinstance(w, KhojWebView):
            return
        url = w.url().toString()
        if not url or url == "about:blank" or url.startswith("khoj://"):
            return
        if self.bm.is_bookmarked(url):
            self.bm.remove_bookmark(url)
            self.ribbon.set_bookmarked(False)
            self.status.showMessage("Bookmark removed", 2000)
        else:
            self.bm.add_bookmark(w.page().title() or url, url)
            self.ribbon.set_bookmarked(True)
            self.status.showMessage("Bookmarked ✓", 2000)
        self._rebuild_bbar()
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            if isinstance(tab, LandingPage):
                tab.refresh()

    def show_customize(self):
        """Open the customization drawer on the landing page."""
        cur = self.tabs.currentWidget()
        if isinstance(cur, LandingPage):
            cur.page().runJavaScript("if (typeof openDrw !== 'undefined') openDrw();")
        else:
            self.add_landing_tab()
            # Wait for load before opening drawer
            QTimer.singleShot(500, lambda: self.tabs.currentWidget().page().runJavaScript("if (typeof openDrw !== 'undefined') openDrw();"))

    def show_bookmarks(self):
        """Open the bookmarks management dialog."""
        dlg = BookmarksDialog(self.bm, self)
        dlg.navigate.connect(self.navigate_to_url)
        dlg.exec_()
        self._rebuild_bbar()
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            if isinstance(tab, LandingPage):
                tab.refresh()

    def show_history(self):
        """Open the browsing history dialog."""
        dlg = HistoryDialog(self.hm, self)
        dlg.navigate.connect(self.navigate_to_url)
        dlg.exec_()

    def show_settings(self):
        """Open the settings dialog."""
        dlg = SettingsDialog(self.sm, self)
        dlg.settings_changed.connect(self._settings_changed)
        dlg.exec_()

    def _settings_changed(self):
        """Apply updated settings throughout the browser."""
        self._web_profile.setHttpUserAgent(self.sm.get_user_agent())
        self._adblocker.update_rules()
        self._rebuild_bbar()
        self._fetch_news()
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, LandingPage):
                w.refresh()

    def show_profiles(self):
        """Open the profile manager dialog."""
        dlg = ProfilesDialog(self.pm, self)
        dlg.switched.connect(self._switch_profile)
        dlg.exec_()

    def show_downloads(self):
        """Open the downloads panel."""
        self._dl_panel = DownloadsPanel(
            list(self._downloads),
            history_file=self.pm.downloads_file(),
            parent=self,
        )
        self.ribbon.show_download_badge(False)
        self._dl_panel.show()

    def show_find_bar(self):
        """Show the Ctrl+F find-in-page bar."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            self.find_bar.show_bar(w)

    def open_file(self):
        """Open a local file in the browser."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Open File", str(Path.home()),
            "All Files (*);;Web Pages (*.html *.htm);;PDF (*.pdf);;"
            "Images (*.png *.jpg *.jpeg *.gif *.svg *.webp);;Text (*.txt *.md)",
        )
        if path:
            self.navigate_to_url(
                QUrl.fromLocalFile(str(Path(path).resolve())).toString()
            )

    def toggle_reader_mode(self):
        """Inject a smart reader mode CSS."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            js = """
            (function(){
                document.body.style.maxWidth = "800px";
                document.body.style.margin = "0 auto";
                document.body.style.padding = "40px";
                document.body.style.fontSize = "18px";
                document.body.style.lineHeight = "1.6";
                document.body.style.fontFamily = "Georgia, serif";
                var bad = document.querySelectorAll('nav, header, footer, aside, iframe, .ad, .sidebar, .comments');
                for (var i = 0; i < bad.length; i++) bad[i].style.display = 'none';
            })();
            """
            w.page().runJavaScript(js)

    def toggle_force_dark(self):
        """Inject CSS to force dark mode."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            js = """
            (function(){
                if(document.documentElement.style.filter.indexOf("invert(1)") !== -1){
                    document.documentElement.style.filter = "";
                    document.body.style.background = "";
                } else {
                    document.documentElement.style.filter = "invert(1) hue-rotate(180deg)";
                    document.body.style.background = "#000";
                }
            })();
            """
            w.page().runJavaScript(js)

    def summarize_page(self):
        """Use Khoj AI to summarize the current page."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            def _on_html(html):
                import re
                text = re.sub(r'<[^>]+>', ' ', html)
                text = ' '.join(text.split())[:3000]
                self.ai_sidebar.show()
                if hasattr(self.ai_sidebar, "prompt_ai"):
                    self.ai_sidebar.prompt_ai(f"Please summarize this article:\n\n{text}")
            w.page().toHtml(_on_html)


    def print_page(self):
        """Open the system print dialog for the current page."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            pr = QPrinter()
            if QPrintDialog(pr, self).exec_() == QDialog.Accepted:
                w.page().print(pr, lambda ok: None)

    def save_page(self):
        """Save the current page as a local HTML file."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            path, _ = QFileDialog.getSaveFileName(
                self, "Save Page",
                str(Path.home() / ((w.page().title() or "page") + ".html")),
                "Web Page (*.html);;All Files (*)",
            )
            if path:
                w.page().save(path, QWebEngineDownloadItem.CompleteHtmlSaveFormat)

    def new_window(self):
        """Open a new browser window."""
        KhojBrowser().show()

    def new_incognito_window(self):
        """Open a new incognito (private) browser window."""
        win = KhojBrowser()
        win._web_profile = win._make_profile(incognito=True)
        win.setWindowTitle("Khoj Browser — Incognito")
        win.show()

    def show_about(self):
        """Show the About dialog."""
        AboutDialog(self).exec_()

    # ══════════════════════════════════════════════════════════════════════
    # Keyboard shortcuts
    # ══════════════════════════════════════════════════════════════════════

    def _setup_shortcuts(self):
        """Register all keyboard shortcuts."""
        def sc(key, fn):
            QShortcut(QKeySequence(key), self).activated.connect(fn)

        sc("Ctrl+T",           self.add_landing_tab)
        sc("Ctrl+W",           lambda: self.close_tab(self.tabs.currentIndex()))
        sc("Ctrl+L",           lambda: (self.ribbon.address_bar.setFocus(),
                                        self.ribbon.address_bar.selectAll()))
        sc("Ctrl+R",           self.reload_page)
        sc("F5",               self.reload_page)
        sc("Ctrl+F",           self.show_find_bar)
        sc("Escape",           self.find_bar.hide_bar)
        sc("Alt+Left",         self.go_back)
        sc("Alt+Right",        self.go_forward)
        sc("Ctrl+H",           self.show_history)
        sc("Ctrl+D",           self.toggle_bookmark)
        sc("Ctrl+J",           self.show_downloads)
        sc("Ctrl+O",           self.open_file)
        sc("Ctrl+Plus",        self.zoom_in)
        sc("Ctrl+Minus",       self.zoom_out)
        sc("Ctrl+0",           self.zoom_reset)
        sc("Ctrl+N",           self.new_window)
        sc("Ctrl+Shift+N",     self.new_incognito_window)
        sc("Ctrl+P",           self.print_page)
        sc("Ctrl+Shift+Delete", lambda: (
            self.hm.clear_history(),
            self.status.showMessage("History cleared", 2000),
        ))
        # Quick-switch to tabs 1–8
        for i in range(1, 9):
            sc(f"Ctrl+{i}", lambda x=i - 1: self.tabs.setCurrentIndex(
                min(x, self.tabs.count() - 1)
            ))

    # ══════════════════════════════════════════════════════════════════════
    # Styles
    # ══════════════════════════════════════════════════════════════════════

    def _apply_styles(self):
        """Apply the global dark theme stylesheet."""
        acc = self.sm.get("appearance", "accent", "#7c6af7")
        self.setStyleSheet(f"""
            * {{ outline: none; }}
            *:focus {{ outline: none; }}
            QWebEngineView:focus, QTabWidget:focus, QTabBar:focus {{ outline: none; border: none; }}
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
            #winBtn {{
                background: transparent; color: #888; border: none; font-size: 14px;
            }}
            #winBtn:hover {{
                background: rgba(255,255,255,.05); color: #fff;
            }}
            #winCloseBtn:hover {{
                background: #e81123; color: #fff;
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
        """Clean up when the browser window is closed."""
        if self.sm.get("browser", "clear_cache_on_exit", False):
            self._web_profile.clearHttpCache()
        event.accept()


# ══════════════════════════════════════════════════════════════════════════════
# Entry Point
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    # Required Chromium flag for some Linux setups
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")

    app = QApplication(sys.argv)
    app.setApplicationName("Khoj Browser")
    app.setStyle("Fusion")

    # ── Dark palette ──────────────────────────────────────────────────────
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

    # ── Launch ────────────────────────────────────────────────────────────
    win = KhojBrowser()
    win.show()
    sys.exit(app.exec_())
