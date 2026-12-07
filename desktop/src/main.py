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
from core.theme_engine import ThemeEngine
from ui.modern_ribbon import ModernRibbon
from ui.landing_page import LandingPage
from ui.settings_page import SettingsPage
from ui.bookmarks_page import BookmarksPage
from ui.dialogs import (
    HistoryDialog, BookmarksDialog,
    SettingsDialog, ProfilesDialog, FindBar,
)
from core.url_interceptor import KhojSchemeHandler
from core.news_fetcher import fetch_news
from core.adblocker import KhojAdBlocker
from core.session_manager import SessionManager
from core.password_manager import PasswordManager
from ui.ai_panel import AISidebar
from ui.privacy_page import PrivacyPage
from ui.history_page import HistoryPage
from ui.downloads_page import DownloadsPage
from ui.widgets_page import WidgetsPage
from ui.flags_page import FlagsPage
from ui.performance_page import PerformancePage
from ui.extensions_page import ExtensionsPage
from ui.security_page import SecurityPage
from ui.workspaces_page import WorkspacesPage
from ui.profiles_page import ProfilesPage
from ui.productivity_panel import ProductivitySidebar
from core.sleeping_tabs import SleepingTabsManager

# ---------------------------------------------------------------------------
# Asset paths
# ---------------------------------------------------------------------------
ICON_DIR = DIR / "assets" / "icons"
LOGO_PATH = DIR / "assets" / "icons" / "browser" / "khoj_final.png"


def _qicon(name: str, size: int = 18, color: str = "#ffffff", colorize: bool = True) -> QIcon:
    """Load a PNG or SVG icon from the ``assets/icons/`` directory.

    Parameters
    ----------
    name : str
        Base filename without extension (e.g. ``"home"``).
    size : int
        Target pixel size (icons are scaled with smooth transformation).
    color : str
        Color to fill the icon with.
    colorize : bool
        Whether to colorize the icon (set to False for full-color favicons).

    Returns
    -------
    QIcon
        The loaded icon, or an empty ``QIcon`` if the file doesn't exist.
    """
    def _apply_color(px):
        if px.isNull() or not colorize: return px
        from PyQt5.QtGui import QPainter, QColor
        painter = QPainter(px)
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(px.rect(), QColor(color))
        painter.end()
        return px

    p_svg = ICON_DIR / f"{name}.svg"
    p_png = ICON_DIR / f"{name}.png"
    if p_svg.exists():
        px = QIcon(str(p_svg)).pixmap(size, size)
        return QIcon(_apply_color(px))
    if p_png.exists():
        px = QPixmap(str(p_png)).scaled(
            size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        return QIcon(_apply_color(px))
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
    khoj_save_password = pyqtSignal(str, str, str) # host, user, pwd

    def __init__(self, p=None, parent=None):
        if isinstance(p, QWebEngineProfile):
            super().__init__(p, parent)
        else:
            super().__init__(p)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        """Block certain khoj:// navigations and emit a signal instead."""
        scheme = url.scheme()
        url_str = url.toString()
        if scheme == "khoj":
            if url_str.startswith("khoj://save_password"):
                from urllib.parse import parse_qs, urlparse
                parsed = parse_qs(urlparse(url_str).query)
                host = parsed.get("host", [""])[0]
                user = parsed.get("username", [""])[0]
                pwd = parsed.get("password", [""])[0]
                self.khoj_save_password.emit(host, user, pwd)
                return False
            # Let settings and other internal pages load natively
            allowed_internal = (
                "settings", "bookmarks", "privacy", "security",
                "downloads", "extensions", "performance", "flags",
                "about", "workspaces", "profiles", "history"
            )
            if any(url_str.startswith(f"khoj://{x}") for x in allowed_internal):
                return True
            self.khoj_nav.emit(url_str)
            return False  # prevent the page from actually navigating
            
        if is_main_frame and scheme == "http":
            # HTTPS Only mode upgrade
            new_url_str = url_str.replace("http://", "https://", 1)
            from PyQt5.QtCore import QUrl
            if self.view():
                self.view().load(QUrl(new_url_str))
                return False

        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def certificateError(self, error):
        """Handle SSL Certificate errors with a custom privacy warning."""
        url = error.url().toString()
        desc = error.errorDescription()
        html = f"""
        <html><head><title>Privacy Error</title>
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&display=swap" rel="stylesheet">
        <style>
            body {{ background-color: #0b0b16; color: #ffffff; font-family: 'Inter', sans-serif; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }}
            .card {{ background: #1a1a27; padding: 40px; border-radius: 12px; border: 1px solid rgba(255, 255, 255, 0.05); max-width: 600px; text-align: center; }}
            h1 {{ color: #ff5555; font-size: 24px; margin-top: 0; }}
            p {{ color: #a0a0b0; line-height: 1.5; }}
            .url {{ color: #7c6af7; word-break: break-all; }}
            .error {{ background: rgba(255, 85, 85, 0.1); padding: 12px; border-radius: 8px; font-family: monospace; font-size: 13px; color: #ff7777; margin-top: 24px; }}
        </style>
        </head><body>
        <div class="card">
            <h1>Your connection is not private</h1>
            <p>Attackers might be trying to steal your information from <span class="url">{url}</span> (for example, passwords, messages, or credit cards).</p>
            <div class="error">{desc}</div>
        </div>
        </body></html>
        """
        if self.view():
            self.view().setHtml(html, error.url())
        return False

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
    permission_requested = pyqtSignal(object, object)
    save_password_requested = pyqtSignal(str, str, str)

    def __init__(self, profile=None, parent=None):
        super().__init__(parent)
        page = KhojWebPage(profile, self) if profile else KhojWebPage(self)
        page.khoj_nav.connect(self.khoj_navigate)
        page.khoj_save_password.connect(self.save_password_requested.emit)
        page.featurePermissionRequested.connect(self.permission_requested.emit)
        self.setPage(page)
        self.loadFinished.connect(self._on_load_finished)

    def _on_load_finished(self, ok):
        if ok and hasattr(self, 'pwd_manager'):
            host = self.url().host()
            user, pwd = self.pwd_manager.get_password(host)
            import json
            js = f"""
            (function() {{
                const user = {json.dumps(user)};
                const pwd = {json.dumps(pwd)};
                const host = {json.dumps(host)};
                
                if (user && pwd) {{
                    setTimeout(() => {{
                        const pw_inputs = document.querySelectorAll('input[type="password"]');
                        if (pw_inputs.length > 0) {{
                            pw_inputs.forEach(inp => {{
                                inp.value = pwd;
                                const form = inp.closest('form');
                                if (form) {{
                                    const text_inputs = form.querySelectorAll('input[type="text"], input[type="email"], input:not([type])');
                                    if (text_inputs.length > 0) text_inputs[0].value = user;
                                }}
                            }});
                        }}
                    }}, 500);
                }}
                
                document.addEventListener('submit', (e) => {{
                    const form = e.target;
                    const pw_input = form.querySelector('input[type="password"]');
                    if (pw_input && pw_input.value) {{
                        const text_inputs = form.querySelectorAll('input[type="text"], input[type="email"], input:not([type])');
                        const u = text_inputs.length > 0 ? text_inputs[0].value : "";
                        const p = pw_input.value;
                        const dummy = document.createElement('a');
                        dummy.href = 'khoj://save_password?host=' + encodeURIComponent(host) + '&user=' + encodeURIComponent(u) + '&pass=' + encodeURIComponent(p);
                        dummy.click();
                    }}
                }}, true);
            }})();
            """
            self.page().runJavaScript(js)

    def contextMenuEvent(self, event):
        from PyQt5.QtWebEngineWidgets import QWebEngineContextMenuData
        menu = self.page().createStandardContextMenu()
        data = self.page().contextMenuData()
        
        # Add Developer Tools
        menu.addSeparator()
        inspect_action = menu.addAction("Inspect Element")
        inspect_action.triggered.connect(lambda: self.window().toggle_dev_tools() if hasattr(self.window(), 'toggle_dev_tools') else None)
        
        # Context Aware Actions
        menu.addSeparator()
        
        ai_action1 = None
        ai_action2 = None
        ai_action_trans = None
        ai_action_search = None
        
        if data.selectedText():
            ai_action1 = menu.addAction("✨ Summarize Selected Text")
            ai_action2 = menu.addAction("✨ Explain Selected Text")
            ai_action_trans = menu.addAction("✨ Translate Selected Text")
            ai_action_search = menu.addAction(f"🔍 Search Khoj for '{data.selectedText()[:15]}...'")
        elif data.mediaType() == QWebEngineContextMenuData.MediaTypeImage:
            ai_action1 = menu.addAction("✨ Analyze Image with AI")
        else:
            ai_action1 = menu.addAction("✨ Analyze Page with AI")
            ai_action2 = menu.addAction("✨ Translate Page with AI")
        
        action = menu.exec_(event.globalPos())
        
        if action:
            if action == ai_action1:
                if data.selectedText():
                    self.analyze_requested.emit(f"Summarize this text: {data.selectedText()}")
                elif data.mediaType() == QWebEngineContextMenuData.MediaTypeImage:
                    self.analyze_requested.emit(f"Analyze this image: {data.mediaUrl().toString()}")
                else:
                    self.page().toPlainText(self.analyze_requested.emit)
            elif action == ai_action2:
                if data.selectedText():
                    self.analyze_requested.emit(f"Explain this text: {data.selectedText()}")
                else:
                    self.page().toPlainText(self.translate_requested.emit)
            elif action == ai_action_trans:
                self.analyze_requested.emit(f"Translate this text to English: {data.selectedText()}")
            elif action == ai_action_search:
                self.window().handle_search(data.selectedText())
            elif action == inspect_action:
                self.show_dev_tools()

    def show_dev_tools(self):
        """Open Developer Tools in a new window."""
        if not hasattr(self, '_dev_tools') or self._dev_tools is None:
            self._dev_tools = QWebEngineView()
            self._dev_tools.setWindowTitle("Developer Tools - Khoj Browser")
            self._dev_tools.resize(800, 600)
            self._dev_tools.setAttribute(Qt.WA_DeleteOnClose)
            self.page().setDevToolsPage(self._dev_tools.page())
            
            # Nullify reference when closed
            def _on_close():
                self._dev_tools = None
            self._dev_tools.destroyed.connect(_on_close)
            
        self._dev_tools.show()
        self._dev_tools.raise_()
        self._dev_tools.activateWindow()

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
    pinRequested = pyqtSignal(int)
    duplicateRequested = pyqtSignal(int)
    closeOtherRequested = pyqtSignal(int)
    closeRightRequested = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setMovable(True)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.ElideRight)

    def _get_widget(self, idx):
        if hasattr(self.parent(), 'widget'):
            return self.parent().widget(idx)
        return None

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MiddleButton:
            idx = self.tabAt(e.pos())
            if idx >= 0:
                self.parent().tabCloseRequested.emit(idx)
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        idx = self.tabAt(e.pos())
        if idx >= 0:
            m = QMenu(self)
            w = self._get_widget(idx)
            is_pinned = getattr(w, '_is_pinned', False)
            pin_act = m.addAction("Unpin Tab" if is_pinned else "Pin Tab")
            
            # Group menu
            group_m = m.addMenu("Group Tab")
            colors = {"None": None, "Red": "#ff5555", "Blue": "#5555ff", "Green": "#55ff55", "Yellow": "#ffff55"}
            color_acts = {}
            for name, hx in colors.items():
                act = group_m.addAction(name)
                color_acts[act] = hx

            m.addSeparator()
            
            # Audio
            mute_act = None
            if w and w.__class__.__name__ == "KhojWebView":
                is_muted = w.page().isAudioMuted()
                mute_act = m.addAction("Unmute Audio" if is_muted else "Mute Audio")
                m.addSeparator()

            dup_act = m.addAction("Duplicate Tab")
            m.addSeparator()
            close_other = m.addAction("Close Other Tabs")
            close_right = m.addAction("Close Tabs to the Right")

            action = m.exec_(self.mapToGlobal(e.pos()))
            if action == pin_act:
                setattr(w, '_is_pinned', not is_pinned)
                self.parent()._move_pinned_tabs()
                self.updateGeometry()
                self.update()
            elif action in color_acts:
                setattr(w, '_group_color', color_acts[action])
                self.update()
            elif mute_act and action == mute_act:
                w.page().setAudioMuted(not is_muted)
                w.update_icon()  # Custom update for audio icon if needed
            elif action == dup_act:
                self.duplicateRequested.emit(idx)
            elif action == close_other:
                self.closeOtherRequested.emit(idx)
            elif action == close_right:
                self.closeRightRequested.emit(idx)

    def paintEvent(self, e):
        super().paintEvent(e)
        painter = QPainter(self)
        for i in range(self.count()):
            w = self._get_widget(i)
            color = getattr(w, '_group_color', None)
            if color:
                rect = self.tabRect(i)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(color))
                painter.drawRect(rect.x(), rect.y(), rect.width(), 3)

    def tabSizeHint(self, i):
        s = super().tabSizeHint(i)
        w = self._get_widget(i)
        if w and getattr(w, '_is_pinned', False):
            return QSize(44, 36)
        return QSize(min(max(s.width(), 120), 220), 36)


class KhojTabWidget(QWidget):
    """Custom tab widget proxy that decouples the QTabBar from the QStackedWidget."""

    tabCloseRequested = pyqtSignal(int)
    currentChanged = pyqtSignal(int)
    duplicateRequested = pyqtSignal(int)
    closeOtherRequested = pyqtSignal(int)
    closeRightRequested = pyqtSignal(int)

    def __init__(self, p=None):
        super().__init__(p)
        self.tab_bar = KhojTabBar(self)
        self.tab_bar.setTabsClosable(True)
        self.tab_bar.setMovable(True)
        # self.tab_bar.setDocumentMode(True)
        
        self.stack = QStackedWidget(self)
        
        self.tab_bar.tabCloseRequested.connect(self.tabCloseRequested)
        self.tab_bar.currentChanged.connect(self._on_current_changed)
        self.tab_bar.duplicateRequested.connect(self.duplicateRequested)
        self.tab_bar.closeOtherRequested.connect(self.closeOtherRequested)
        self.tab_bar.closeRightRequested.connect(self.closeRightRequested)
        
        self.update_accent("#7c6af7")

    def _move_pinned_tabs(self):
        """Move all pinned tabs to the left-most positions."""
        pinned = []
        unpinned = []
        for i in range(self.count()):
            w = self.widget(i)
            if getattr(w, '_is_pinned', False):
                pinned.append((w, self.tab_bar.tabText(i), self.tab_bar.tabIcon(i)))
            else:
                unpinned.append((w, self.tab_bar.tabText(i), self.tab_bar.tabIcon(i)))
        
        # Don't do this if it causes recursion; simple reorder logic
        pass # Actually moving widgets in QStackedWidget without losing state is complex, so we will just let sizeHint shrink them in-place, which serves the primary purpose of pinning (saving space).

    def update_accent(self, acc: str):
        from pathlib import Path
        close_icon_url = (Path(__file__).parent / "assets" / "icons" / "tab_close.svg").as_posix()
        self.setStyleSheet(f"""
            QTabWidget::pane {{ border: none; background: #0b0b16; }}
            QTabBar::tab {{
                background: #141422;
                color: #888;
                border: none;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                border-bottom-left-radius: 0px;
                border-bottom-right-radius: 0px;
                padding: 10px 18px;
                min-width: 140px;
                max-width: 260px;
                font-size: 13px;
                font-family: 'Inter', sans-serif;
            }}
            QTabBar::tab:selected {{
                background: #1e1e2d;
                color: #fff;
                border-top: 2px solid {acc};
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                border-bottom-left-radius: 0px;
                border-bottom-right-radius: 0px;
            }}
            QTabBar::tab:hover:!selected {{
                background: rgba(255,255,255,.05);
                color: #ccc;
            }}
            QTabBar::close-button {{
                image: url("{close_icon_url}");
                subcontrol-position: right;
                margin-right: 8px;
                background: transparent;
            }}
            QTabBar::close-button:hover {{
                background: rgba(255, 255, 255, 0.2);
                border-radius: 4px;
            }}
        """)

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
    """Native left sidebar that persists across all pages, supporting Workspaces and Web Panels."""
    nav_requested = pyqtSignal(str)
    panel_requested = pyqtSignal(str, str) # title, url
    workspace_switched = pyqtSignal(int)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(64)
        self.setObjectName("modernSidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        
        self.vb = QVBoxLayout(self)
        self.vb.setContentsMargins(0, 16, 0, 16)
        self.vb.setSpacing(12)
        self._btns = []
        
    def build_layout(self, sm=None):
        # Clear existing
        while self.vb.count():
            item = self.vb.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._btns.clear()

        def _make_btn(icon_name, action, tooltip, is_panel=False, url=None):
            btn = QPushButton()
            btn.setFixedSize(40, 40)
            btn.setToolTip(tooltip)
            btn.setCursor(Qt.PointingHandCursor)
            btn._icon_name = icon_name
            
            from PyQt5.QtGui import QIcon
            from PyQt5.QtCore import QSize
            # _qicon is in global scope of main.py
            icon = _qicon(icon_name, 20, colorize=not is_panel)
            if icon.isNull() and icon_name:
                btn.setText(icon_name[:1].upper())
                btn.setStyleSheet("font-size: 16px; font-weight: bold;")
            else:
                btn.setIcon(icon)
                btn.setIconSize(QSize(20, 20))
                
            if is_panel:
                btn.clicked.connect(lambda _, t=tooltip, u=url: self.panel_requested.emit(t, u))
            else:
                btn.clicked.connect(action)
            self._btns.append(btn)
            return btn

        # Workspaces Switcher
        self.ws_btn = _make_btn("layers", lambda: self.nav_requested.emit("khoj://workspaces"), "Workspaces")
        self.vb.addWidget(self.ws_btn, 0, Qt.AlignHCenter)
        
        sep1 = QFrame()
        sep1.setFrameShape(QFrame.HLine)
        sep1.setStyleSheet("background: rgba(255,255,255,0.1);")
        self.vb.addWidget(sep1)
            
        # Native Apps
        self.vb.addWidget(_make_btn("cpu", lambda: self.nav_requested.emit("khoj://ai"), "Khoj AI Assistant"), 0, Qt.AlignHCenter)
        self.vb.addWidget(_make_btn("check-circle", lambda: self.nav_requested.emit("khoj://productivity"), "Productivity Suite"), 0, Qt.AlignHCenter)
        self.vb.addWidget(_make_btn("home", lambda: self.nav_requested.emit("khoj://newtab"), "Home"), 0, Qt.AlignHCenter)
        self.vb.addWidget(_make_btn("bookmark_icon", lambda: self.nav_requested.emit("khoj://bookmarks"), "Bookmarks"), 0, Qt.AlignHCenter)
        self.vb.addWidget(_make_btn("clock", lambda: self.nav_requested.emit("khoj://history"), "History"), 0, Qt.AlignHCenter)
        self.vb.addWidget(_make_btn("download", lambda: self.nav_requested.emit("khoj://downloads"), "Downloads"), 0, Qt.AlignHCenter)
        self.vb.addWidget(_make_btn("puzzle", lambda: self.nav_requested.emit("khoj://extensions"), "Extensions"), 0, Qt.AlignHCenter)
        self.vb.addWidget(_make_btn("shield", lambda: self.nav_requested.emit("khoj://security"), "Security Dashboard"), 0, Qt.AlignHCenter)
        
        sep2 = QFrame()
        sep2.setFrameShape(QFrame.HLine)
        sep2.setStyleSheet("background: rgba(255,255,255,0.1);")
        self.vb.addWidget(sep2)
        
        # Web Panels dynamically loaded
        default_apps = ["chatgpt", "gemini", "github", "whatsapp", "discord", "spotify", "notes"]
        enabled_sidebar_apps = sm.get("dashboard", "enabled_sidebar_apps", default_apps) if sm else default_apps
        
        if "chatgpt" in enabled_sidebar_apps:
            self.vb.addWidget(_make_btn("chatgpt", None, "ChatGPT", is_panel=True, url="https://chatgpt.com/"), 0, Qt.AlignHCenter)
        if "gemini" in enabled_sidebar_apps:
            self.vb.addWidget(_make_btn("gemini", None, "Gemini", is_panel=True, url="https://gemini.google.com/"), 0, Qt.AlignHCenter)
        if "github" in enabled_sidebar_apps:
            self.vb.addWidget(_make_btn("github", None, "GitHub", is_panel=True, url="https://github.com/"), 0, Qt.AlignHCenter)
        if "whatsapp" in enabled_sidebar_apps:
            self.vb.addWidget(_make_btn("whatsapp", None, "WhatsApp", is_panel=True, url="https://web.whatsapp.com/"), 0, Qt.AlignHCenter)
        if "discord" in enabled_sidebar_apps:
            self.vb.addWidget(_make_btn("discord", None, "Discord", is_panel=True, url="https://discord.com/app"), 0, Qt.AlignHCenter)
        if "spotify" in enabled_sidebar_apps:
            self.vb.addWidget(_make_btn("spotify", None, "Spotify", is_panel=True, url="https://open.spotify.com/"), 0, Qt.AlignHCenter)
        if "notes" in enabled_sidebar_apps:
            self.vb.addWidget(_make_btn("notepad", None, "Google Keep", is_panel=True, url="https://keep.google.com/"), 0, Qt.AlignHCenter)
        if "calendar" in enabled_sidebar_apps:
            self.vb.addWidget(_make_btn("calendar", None, "Calendar", is_panel=True, url="https://calendar.google.com/"), 0, Qt.AlignHCenter)
        
        self.vb.addStretch()
        self.vb.addWidget(_make_btn("settings", lambda: self.nav_requested.emit("khoj://settings"), "Settings"), 0, Qt.AlignHCenter)
        
    def update_accent(self, acc: str, is_light: bool = False):
        c = "#444444" if is_light else "#ffffff"
        for btn in self._btns:
            if hasattr(btn, '_icon_name') and btn._icon_name:
                icon = _qicon(btn._icon_name, 20, color=c)
                if not icon.isNull():
                    btn.setIcon(icon)

        self.setStyleSheet(f"""
            #modernSidebar {{
                background: {'rgba(255, 255, 255, 0.8)' if is_light else 'rgba(15, 15, 20, 0.6)'};
                border-right: 1px solid rgba({'0, 0, 0, 0.1' if is_light else '255, 255, 255, 0.05'});
            }}
            QPushButton {{
                background: transparent;
                border: none;
                border-radius: 10px;
                color: {'#444455' if is_light else '#8a8a93'};
            }}
            QPushButton:hover {{
                background: rgba({'0, 0, 0, 0.05' if is_light else '255, 255, 255, 0.05'});
                color: {'#000' if is_light else '#fff'};
            }}
            QPushButton:checked {{
                background: {acc}25;
            }}
        """)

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



        # Tabs + AI Sidebar in a splitter
        self.tabs = KhojTabWidget(self)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.duplicateRequested.connect(self.duplicate_tab)
        self.tabs.closeOtherRequested.connect(self.close_other_tabs)
        self.tabs.closeRightRequested.connect(self.close_right_tabs)

        from core.workspace_manager import WorkspaceManager
        self.wm = WorkspaceManager(self)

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
        self.sidebar.panel_requested.connect(self.toggle_web_panel)
        
        def _cycle_workspace(_):
            wids = list(self.wm.workspaces.keys())
            idx = wids.index(self.wm.active_workspace_id)
            next_id = wids[(idx + 1) % len(wids)]
            self.wm.switch_workspace(next_id)
            self.status.showMessage(f"Switched to workspace: {next_id.title()}", 3000)
            
        self.sidebar.workspace_switched.connect(_cycle_workspace)
        body_lay.addWidget(self.sidebar)

        self.body_splitter = QSplitter(Qt.Horizontal)
        self.body_splitter.setStyleSheet("QSplitter::handle { background: rgba(255,255,255,0.05); }")
        self.body_splitter.setHandleWidth(1)
        body_lay.addWidget(self.body_splitter, 1)

        # Web panel container
        self.web_panel_container = QWidget()
        self.web_panel_container.hide()
        wp_lay = QVBoxLayout(self.web_panel_container)
        wp_lay.setContentsMargins(0,0,0,0)
        wp_lay.setSpacing(0)
        
        self.web_panel_title = QLabel("Web Panel")
        self.web_panel_title.setStyleSheet("font-weight: bold; padding: 12px; background: rgba(0,0,0,0.1); border-bottom: 1px solid rgba(255,255,255,0.05);")
        wp_lay.addWidget(self.web_panel_title)
        
        self.web_panel_view = QWebEngineView()
        
        wp_page = QWebEnginePage(self._web_profile, self.web_panel_view)
        wp_page.setBackgroundColor(QColor("#0b0b16"))
        self.web_panel_view.setPage(wp_page)
        wp_lay.addWidget(self.web_panel_view)

        self.body_splitter.addWidget(self.web_panel_container)

        right_panel = QWidget()
        right_vb = QVBoxLayout(right_panel)
        right_vb.setContentsMargins(0, 0, 0, 0)
        right_vb.setSpacing(0)
        self.body_splitter.addWidget(right_panel)
        self.body_splitter.setSizes([0, 1000])
        
        vb.addWidget(body_widget, 1)
        vb = right_vb

        # Toolbar ribbon (address bar, nav buttons, actions)
        self.ribbon = ModernRibbon(self)
        vb.addWidget(self.ribbon)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(2)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet("QProgressBar { border: none; background: transparent; } QProgressBar::chunk { background-color: #7c6af7; }")
        self.progress_bar.hide()
        vb.addWidget(self.progress_bar)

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
        
        # Productivity Sidebar
        self.prod_sidebar = ProductivitySidebar(self.sm, self)
        self.prod_sidebar.close_requested.connect(self.toggle_prod_sidebar)
        self.prod_sidebar.navigate_requested.connect(self.navigate_to_url)
        self.prod_sidebar.focus_mode_toggled.connect(self._toggle_focus_mode)
        self.prod_sidebar.hide()
        self.splitter.addWidget(self.prod_sidebar)

        self.splitter.setSizes([1000, 0, 0])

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
        self._setup_shortcuts()
        self.update_theme()
        self._fetch_news()
        self._rebuild_bbar()
        self.sidebar.build_layout(self.sm)
        
        # ── Sleeping Tabs ────────────────────────────────────────────────
        self.sleeping_tabs = SleepingTabsManager(self)
        
        # ── Setup Crash Recovery ───────────────────────────────────────
        self._session_timer = QTimer(self)
        self._session_timer.timeout.connect(self._save_session)
        self._session_timer.start(5000) # Save session every 5s

        # Check if we should restore the previous session
        prev_session = self.session_manager.load_session()
        if prev_session and self.sm.get("browser", "restore_session", True):
            reply = QMessageBox.question(
                self,
                "Restore Session",
                "It looks like Khoj Browser closed unexpectedly. Would you like to restore your previous session?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes
            )
            if reply == QMessageBox.Yes:
                for url in prev_session:
                    if url:
                        if url.startswith("khoj://"):
                            if "khoj://newtab" in url:
                                self.add_landing_tab()
                            elif "khoj://bookmarks" in url:
                                self.add_bookmarks_tab()
                            elif "khoj://settings" in url:
                                self.add_settings_tab()
                            elif "khoj://privacy" in url:
                                self.add_privacy_tab()
                        else:
                            self._open_web(self._process(url))
                if self.tabs.count() > 0:
                    self.tabs.setCurrentIndex(0)
            else:
                self.session_manager.clear_session()
                self.add_landing_tab()
        else:
            self.session_manager.clear_session()
            self.add_landing_tab()

        current_view = self.tabs.currentWidget() if self.tabs.count() > 0 else None
        current_url = current_view.url() if hasattr(current_view, 'url') else QUrl()
        self._url_changed(current_url, current_view)
        
    def _save_session(self):
        if hasattr(self, 'session_manager'):
            self.session_manager.save_session(self.tabs)

    def closeEvent(self, event):
        """Clean up resources before closing."""
        if hasattr(self, 'session_manager'):
            self.session_manager.clear_session()
        event.accept()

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
        self.session_manager = SessionManager(profile_dir=p.dir)
        self.pwm = PasswordManager(profile_dir=p.dir)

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
        if v and self.prod_sidebar.isVisible():
            self.prod_sidebar.setVisible(False)
        self.ai_sidebar.setVisible(v)
        if v:
            self.splitter.setSizes([self.width() - 340, 340, 0])
            self.ai_sidebar.inp.setFocus()
        else:
            self.splitter.setSizes([1000, 0, 0])

    def toggle_prod_sidebar(self):
        """Show or hide the Productivity sidebar panel."""
        v = not self.prod_sidebar.isVisible()
        if v and self.ai_sidebar.isVisible():
            self.ai_sidebar.setVisible(False)
        self.prod_sidebar.setVisible(v)
        if v:
            self.splitter.setSizes([self.width() - 340, 0, 340])
        else:
            self.splitter.setSizes([1000, 0, 0])

    def _toggle_focus_mode(self, enabled: bool):
        """Toggle Focus Mode (hides sidebar, bookmarks bar, etc.)"""
        self.sidebar.setVisible(not enabled)
        if enabled:
            if hasattr(self, 'bbar'):
                self.bbar.setVisible(False)
        else:
            show_bbar = self.sm.get("appearance", "show_bookmarks_bar", False)
            if hasattr(self, 'bbar'):
                self.bbar.setVisible(show_bbar)

    def toggle_dev_tools(self):
        """Show or hide Developer Tools for the current tab."""
        w = self.tabs.currentWidget()
        if not w or not hasattr(w, "page"):
            return
            
        if not hasattr(self, "inspector_window") or self.inspector_window is None:
            # Create a separate window for DevTools
            self.inspector_window = QMainWindow(self)
            self.inspector_window.setWindowTitle("Developer Tools - Khoj Browser")
            self.inspector_window.resize(800, 600)
            
            self.inspector_view = QWebEngineView()
            self.inspector_window.setCentralWidget(self.inspector_view)
            
            # Setup close event to clean up
            def on_close(event):
                self.inspector_window.hide()
                event.ignore()
            self.inspector_window.closeEvent = on_close
            
        if self.inspector_window.isVisible():
            self.inspector_window.hide()
        else:
            w.page().setDevToolsPage(self.inspector_view.page())
            self.inspector_window.show()
            self.inspector_window.raise_()

    def toggle_web_panel(self, title: str, url: str):
        """Toggle a web panel from the sidebar."""
        is_visible = self.web_panel_container.isVisible()
        current_url = self.web_panel_view.url().toString()
        
        # If already visible and clicking the same app, hide it
        if is_visible and current_url == url:
            self.web_panel_container.hide()
            self.body_splitter.setSizes([0, 1000])
        else:
            self.web_panel_title.setText(title)
            if current_url != url:
                self.web_panel_view.setUrl(QUrl(url))
            self.web_panel_container.show()
            self.body_splitter.setSizes([340, self.width() - 340])

    def analyze_page(self, text: str):
        if not self.ai_sidebar.isVisible():
            self.toggle_ai_sidebar()
        self.ai_sidebar.prompt_ai(f"Please analyze this page and extract the main points, key entities, and overall sentiment:\n\n{text[:5000]}")

    def translate_page(self, text: str):
        if not self.ai_sidebar.isVisible():
            self.toggle_ai_sidebar()
        self.ai_sidebar.prompt_ai(f"Please translate the following text to English:\n\n{text[:5000]}")

    def add_landing_tab(self, replace_idx: int = -1):
        """Create a new tab showing the Khoj landing/new-tab page."""
        pg = LandingPage(
            bookmarks_manager=self.bm,
            settings_manager=self.sm,
            khoj_page_class=KhojWebPage,
            news_articles=self._news,
        )
        pg.url_requested.connect(self._handle_url)
        pg.search_requested.connect(self.handle_search)
        pg.settings_changed.connect(self._settings_changed)
        pg.page().setBackgroundColor(QColor("#0b0b16"))
        
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "New Tab")
        self.tabs.setTabIcon(pos, _qicon("home", 16))
        self.tabs.setCurrentIndex(pos)
        
        if replace_idx >= 0:
            old_idx = pos + 1
            if old_idx < self.tabs.count():
                old_w = self.tabs.widget(old_idx)
                self.tabs.removeTab(old_idx)
                if old_w:
                    QTimer.singleShot(500, old_w.deleteLater)

        self.ribbon.set_url("khoj://newtab")
        self.ribbon.set_secure(False, "khoj://newtab")
        self.ribbon.set_bookmarked(False)
        self.ribbon.set_loading(False)
        return pg

    def add_settings_tab(self, replace_idx: int = -1):
        """Create a new tab showing the Khoj settings page."""
        pg = SettingsPage(settings_manager=self.sm, password_manager=self.pwm, parent=self)
        pg.settings_changed.connect(self._settings_changed)
        
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Settings")
        self.tabs.setTabIcon(pos, _qicon("settings", 16))
        self.tabs.setCurrentIndex(pos)
        
        if replace_idx >= 0:
            old_idx = pos + 1
            if old_idx < self.tabs.count():
                old_w = self.tabs.widget(old_idx)
                self.tabs.removeTab(old_idx)
                if old_w:
                    from PyQt5.QtCore import QTimer
                    QTimer.singleShot(500, old_w.deleteLater)

        self.ribbon.set_url("khoj://settings")
        self.ribbon.set_secure(True, "khoj://settings")
        self.ribbon.set_bookmarked(False)
        self.ribbon.set_loading(False)
        self.ribbon.set_loading(False)
        return pg

    def add_flags_tab(self, replace_idx: int = -1):
        pg = FlagsPage(settings_manager=self.sm, parent=self)
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Flags")
        self.tabs.setTabIcon(pos, _qicon("tool", 16))
        self.tabs.setCurrentIndex(pos)
        if replace_idx >= 0 and pos + 1 < self.tabs.count():
            old_w = self.tabs.widget(pos + 1)
            self.tabs.removeTab(pos + 1)
            if old_w: QTimer.singleShot(500, old_w.deleteLater)
        self.ribbon.set_url("khoj://flags")
        self.ribbon.set_secure(True, "khoj://flags")
        self.ribbon.set_loading(False)
        return pg

    def add_performance_tab(self, replace_idx: int = -1):
        pg = PerformancePage(parent=self)
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Performance Monitor")
        self.tabs.setTabIcon(pos, _qicon("activity", 16))
        self.tabs.setCurrentIndex(pos)
        if replace_idx >= 0 and pos + 1 < self.tabs.count():
            old_w = self.tabs.widget(pos + 1)
            self.tabs.removeTab(pos + 1)
            if old_w: QTimer.singleShot(500, old_w.deleteLater)
        self.ribbon.set_url("khoj://performance")
        self.ribbon.set_secure(True, "khoj://performance")
        self.ribbon.set_loading(False)
        return pg

    def add_extensions_tab(self, replace_idx: int = -1):
        pg = ExtensionsPage(parent=self)
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Extensions")
        self.tabs.setTabIcon(pos, _qicon("puzzle", 16))
        self.tabs.setCurrentIndex(pos)
        if replace_idx >= 0 and pos + 1 < self.tabs.count():
            old_w = self.tabs.widget(pos + 1)
            self.tabs.removeTab(pos + 1)
            if old_w: QTimer.singleShot(500, old_w.deleteLater)
        self.ribbon.set_url("khoj://extensions")
        self.ribbon.set_secure(True, "khoj://extensions")
        self.ribbon.set_loading(False)
        return pg

    def add_security_tab(self, replace_idx: int = -1):
        pg = SecurityPage(browser=self, parent=self)
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Security Dashboard")
        self.tabs.setTabIcon(pos, _qicon("shield", 16))
        self.tabs.setCurrentIndex(pos)
        if replace_idx >= 0 and pos + 1 < self.tabs.count():
            old_w = self.tabs.widget(pos + 1)
            self.tabs.removeTab(pos + 1)
            if old_w: QTimer.singleShot(500, old_w.deleteLater)
        self.ribbon.set_url("khoj://security")
        self.ribbon.set_secure(True, "khoj://security")
        self.ribbon.set_loading(False)
        return pg

    def add_workspaces_tab(self, replace_idx: int = -1):
        pg = WorkspacesPage(profiles_manager=self.pm, browser=self, parent=self)
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Workspaces")
        self.tabs.setTabIcon(pos, _qicon("layers", 16))
        self.tabs.setCurrentIndex(pos)
        if replace_idx >= 0 and pos + 1 < self.tabs.count():
            old_w = self.tabs.widget(pos + 1)
            self.tabs.removeTab(pos + 1)
            if old_w: QTimer.singleShot(500, old_w.deleteLater)
        self.ribbon.set_url("khoj://workspaces")
        self.ribbon.set_secure(True, "khoj://workspaces")
        self.ribbon.set_loading(False)
        return pg

    def add_profiles_tab(self, replace_idx: int = -1):
        pg = ProfilesPage(profiles_manager=self.pm, browser=self, parent=self)
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Profiles")
        self.tabs.setTabIcon(pos, _qicon("user", 16))
        self.tabs.setCurrentIndex(pos)
        if replace_idx >= 0 and pos + 1 < self.tabs.count():
            old_w = self.tabs.widget(pos + 1)
            self.tabs.removeTab(pos + 1)
            if old_w: QTimer.singleShot(500, old_w.deleteLater)
        self.ribbon.set_url("khoj://profiles")
        self.ribbon.set_secure(True, "khoj://profiles")
        self.ribbon.set_loading(False)
        return pg

    def add_widgets_tab(self, replace_idx: int = -1):
        """Create a new tab showing the Khoj widget store."""
        pg = WidgetsPage(settings_manager=self.sm, parent=self)
        pg.settings_changed.connect(self._settings_changed)
        
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Widget Store")
        self.tabs.setTabIcon(pos, _qicon("layout", 16))
        self.tabs.setCurrentIndex(pos)
        
        if replace_idx >= 0:
            old_idx = pos + 1
            if old_idx < self.tabs.count():
                old_w = self.tabs.widget(old_idx)
                self.tabs.removeTab(old_idx)
                if old_w:
                    from PyQt5.QtCore import QTimer
                    QTimer.singleShot(500, old_w.deleteLater)

        self.ribbon.set_url("khoj://widgets")
        self.ribbon.set_secure(True, "khoj://widgets")
        self.ribbon.set_bookmarked(False)
        self.ribbon.set_loading(False)
        return pg

    def add_bookmarks_tab(self, replace_idx: int = -1):
        """Create a new tab showing the Khoj bookmarks page."""
        pg = BookmarksPage(bookmarks_manager=self.bm, parent=self)
        pg.navigate.connect(lambda url: self._open_web(url, replace_idx=self.tabs.currentIndex()))
        
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Bookmarks")
        self.tabs.setTabIcon(pos, _qicon("bookmark", 16))
        self.tabs.setCurrentIndex(pos)
        
        if replace_idx >= 0:
            old_idx = pos + 1
            if old_idx < self.tabs.count():
                old_w = self.tabs.widget(old_idx)
                self.tabs.removeTab(old_idx)
                if old_w:
                    from PyQt5.QtCore import QTimer
                    QTimer.singleShot(500, old_w.deleteLater)

        self.ribbon.set_url("khoj://bookmarks")
        self.ribbon.set_secure(True, "khoj://bookmarks")
        self.ribbon.set_bookmarked(False)
        self.ribbon.set_loading(False)
        return pg

    def add_privacy_tab(self, replace_idx: int = -1):
        """Create a new tab showing the Khoj Privacy Center page."""
        pg = PrivacyPage(settings_manager=self.sm, adblocker=self._adblocker, parent=self)
        
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Privacy Center")
        self.tabs.setTabIcon(pos, _qicon("shield", 16))
        self.tabs.setCurrentIndex(pos)
        
        if replace_idx >= 0:
            old_idx = pos + 1
            if old_idx < self.tabs.count():
                old_w = self.tabs.widget(old_idx)
                self.tabs.removeTab(old_idx)
                if old_w:
                    from PyQt5.QtCore import QTimer
                    QTimer.singleShot(500, old_w.deleteLater)

        self.ribbon.set_url("khoj://privacy")
        self.ribbon.set_secure(True, "khoj://privacy")
        self.ribbon.set_bookmarked(False)
        self.ribbon.set_loading(False)
        return pg

    def add_history_tab(self, replace_idx: int = -1):
        """Create a new tab showing the Khoj History page."""
        pg = HistoryPage(history_manager=self.hm, parent=self)
        
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "History")
        self.tabs.setTabIcon(pos, _qicon("notepad", 16))
        self.tabs.setCurrentIndex(pos)
        
        if replace_idx >= 0:
            old_idx = pos + 1
            if old_idx < self.tabs.count():
                old_w = self.tabs.widget(old_idx)
                self.tabs.removeTab(old_idx)
                if old_w:
                    from PyQt5.QtCore import QTimer
                    QTimer.singleShot(500, old_w.deleteLater)

        self.ribbon.set_url("khoj://history")
        self.ribbon.set_secure(True, "khoj://history")
        self.ribbon.set_bookmarked(False)
        self.ribbon.set_loading(False)
        return pg
        
    def add_downloads_tab(self, replace_idx: int = -1):
        """Create a new tab showing the Khoj Downloads page."""
        p = self.pm.current
        pg = DownloadsPage(downloads=self._downloads, history_file=p.dir / "downloads.json", parent=self)
        
        pos = replace_idx if replace_idx >= 0 else self.tabs.count()
        self.tabs.insertTab(pos, pg, "Downloads")
        self.tabs.setTabIcon(pos, _qicon("download", 16))
        self.tabs.setCurrentIndex(pos)
        
        if replace_idx >= 0:
            old_idx = pos + 1
            if old_idx < self.tabs.count():
                old_w = self.tabs.widget(old_idx)
                self.tabs.removeTab(old_idx)
                if old_w:
                    from PyQt5.QtCore import QTimer
                    QTimer.singleShot(500, old_w.deleteLater)

        self.ribbon.set_url("khoj://downloads")
        self.ribbon.set_secure(True, "khoj://downloads")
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
        view.pwd_manager = self.pwm
        view.khoj_navigate.connect(self._dispatch)
        view.analyze_requested.connect(self.analyze_page)
        view.translate_requested.connect(self.translate_page)
        view.permission_requested.connect(self._handle_permission)
        view.save_password_requested.connect(self._prompt_save_password)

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
        
        # Apply accessibility text scale (zoom factor)
        scale = float(self.sm.get("appearance", "text_scale", 1.0))
        view.setZoomFactor(scale)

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
        view.loadProgress.connect(self._update_progress)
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

    def duplicate_tab(self, index: int):
        w = self.tabs.widget(index)
        url = ""
        if isinstance(w, KhojWebView):
            url = w.url().toString()
        elif isinstance(w, LandingPage):
            url = "khoj://newtab"
            
        if url:
            self._open_web(url, replace_idx=-1)
            
    def close_other_tabs(self, index: int):
        for i in range(self.tabs.count() - 1, -1, -1):
            if i != index:
                self.close_tab(i)
                
    def close_right_tabs(self, index: int):
        for i in range(self.tabs.count() - 1, index, -1):
            self.close_tab(i)

    def _update_progress(self, p: int):
        """Update the loading progress bar."""
        if p < 100:
            self.progress_bar.show()
            self.progress_bar.setValue(p)
        else:
            self.progress_bar.hide()

    # ── Tab event handlers ────────────────────────────────────────────────

    def _on_tab_changed(self, i: int):
        """Update the ribbon when the user switches tabs."""
        if i < 0:
            return
        w = self.tabs.widget(i)
        
        if hasattr(self, 'sleeping_tabs'):
            self.sleeping_tabs.touch(w)
            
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
                title = view.page().title() if hasattr(view, 'page') else ""
                self.hm.add_entry(url, title)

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

    def _icon(self, view, icon):
        idx = self.tabs.indexOf(view)
        if idx >= 0:
            if icon.isNull():
                icon = _qicon("globe", 16)
            self.tabs.setTabIcon(idx, icon)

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
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                pass
            elif isinstance(cur, KhojWebView):
                self.add_landing_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_landing_tab()
        elif "khoj://bookmarks" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_bookmarks_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_bookmarks_tab()
        elif "khoj://history" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_history_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_history_tab()
        elif "khoj://settings" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_settings_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_settings_tab()
        elif "khoj://privacy" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_privacy_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_privacy_tab()
        elif "khoj://flags" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_flags_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_flags_tab()
        elif "khoj://performance" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_performance_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_performance_tab()
        elif "khoj://extensions" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_extensions_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_extensions_tab()
        elif "khoj://downloads" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_downloads_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_downloads_tab()
        elif "khoj://widgets" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_widgets_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_widgets_tab()
        elif "khoj://security" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_security_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_security_tab()
        elif "khoj://workspaces" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_workspaces_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_workspaces_tab()
        elif "khoj://profiles" in s:
            cur = self.tabs.currentWidget()
            if isinstance(cur, LandingPage):
                self.add_profiles_tab(replace_idx=self.tabs.currentIndex())
            else:
                self.add_profiles_tab()
        elif "khoj://customize" in s:
            self.show_customize()
        elif "khoj://ai" in s:
            self.toggle_ai_sidebar()
        elif "khoj://productivity" in s:
            self.toggle_prod_sidebar()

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
        self.navigate_to_url("khoj://newtab")

    def zoom_in(self):
        """Increase zoom level by 10%."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.setZoomFactor(min(w.zoomFactor() + 0.1, 3.0))

    def zoom_out(self):
        """Decrease zoom level by 10%."""
        w = self.tabs.currentWidget()
        if isinstance(w, KhojWebView):
            w.setZoomFactor(max(w.zoomFactor() - 0.1, 0.2))

    def _handle_permission(self, url, feature):
        host = url.host()
        if not hasattr(self, 'perms_manager'):
            from core.permissions_manager import PermissionsManager
            self.perms_manager = PermissionsManager(self.pm.current.dir)
            
        saved = self.perms_manager.get_permission(host, feature)
        view = self.tabs.currentWidget()
        if not isinstance(view, KhojWebView):
            return

        if saved is not None:
            view.page().setFeaturePermission(url, feature, 
                QWebEnginePage.PermissionGrantedByUser if saved else QWebEnginePage.PermissionDeniedByUser)
            return

        # Map features to names
        feat_name = "a feature"
        if feature == QWebEnginePage.Geolocation: feat_name = "Location"
        elif feature == QWebEnginePage.MediaAudioCapture: feat_name = "Microphone"
        elif feature == QWebEnginePage.MediaVideoCapture: feat_name = "Camera"
        elif feature == QWebEnginePage.MediaAudioVideoCapture: feat_name = "Camera and Microphone"
        elif feature == QWebEnginePage.Notifications: feat_name = "Notifications"
        elif feature == QWebEnginePage.DesktopAudioVideoCapture: feat_name = "Desktop Audio/Video Capture"
        
        reply = QMessageBox.question(
            self, "Permission Requested",
            f"The site {host} wants to use {feat_name}.\nDo you want to allow this?",
            QMessageBox.Yes | QMessageBox.No
        )
        granted = (reply == QMessageBox.Yes)
        self.perms_manager.set_permission(host, feature, granted)
        view.page().setFeaturePermission(url, feature, 
            QWebEnginePage.PermissionGrantedByUser if granted else QWebEnginePage.PermissionDeniedByUser)

    def _prompt_save_password(self, host, user, pwd):
        if not host or not pwd: return
        reply = QMessageBox.question(
            self, "Save Password",
            f"Do you want to save the password for {user or 'this account'} on {host}?",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.pwm.save_password(host, user, pwd)
            self.status.showMessage("Password saved securely.", 3000)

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
        url = ""
        title = ""
        if isinstance(w, KhojWebView):
            url = w.url().toString()
            title = w.page().title() or url
        elif isinstance(w, LandingPage):
            url = "khoj://newtab"
            title = "New Tab"
        else:
            return
            
        if not url or url == "about:blank":
            return
            
        if self.bm.is_bookmarked(url):
            self.bm.remove_bookmark(url)
            self.ribbon.set_bookmarked(False)
            self.status.showMessage("Bookmark removed", 2000)
        else:
            self.bm.add_bookmark(title, url)
            self.ribbon.set_bookmarked(True)
            self.status.showMessage("Bookmarked ✓", 2000)
        self._rebuild_bbar()
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            if isinstance(tab, LandingPage):
                tab.refresh()

    def show_customize(self):
        """Open the settings page on the Appearance tab."""
        self.navigate_to_url("khoj://settings")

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
        """Open the browsing history tab."""
        self.add_history_tab()

    def show_settings(self):
        """Open the settings tab."""
        self.add_settings_tab()

    def _settings_changed(self):
        """Apply updated settings throughout the browser."""
        self._web_profile.setHttpUserAgent(self.sm.get_user_agent())
        self._adblocker.update_rules()
        self._rebuild_bbar()
        self.sidebar.build_layout(self.sm)
        self._fetch_news()
        self.update_theme()
        
        # Apply accessibility text scale (zoom factor)
        scale = float(self.sm.get("appearance", "text_scale", 1.0))
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if hasattr(w, 'setZoomFactor'):
                w.setZoomFactor(scale)
            if isinstance(w, LandingPage):
                w.refresh()

    def update_theme(self):
        ThemeEngine.apply_theme(self, self.sm)

    def show_profiles(self):
        """Open the profiles page."""
        self.navigate_to_url("khoj://profiles")

    def show_downloads(self):
        """Open the downloads page."""
        self.ribbon.show_download_badge(False)
        self.navigate_to_url("khoj://downloads")

    def show_command_palette(self):
        from ui.command_palette import CommandPalette
        cp = CommandPalette(self, self)
        cp.exec_()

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
        sc("F12",              self.toggle_dev_tools)
        sc("Ctrl+F",           self.show_find_bar)
        sc("Escape",           self.find_bar.hide_bar)
        sc("Alt+Left",         self.go_back)
        sc("Alt+Right",        self.go_forward)
        sc("Ctrl+H",           self.add_history_tab)
        sc("Ctrl+D",           self.toggle_bookmark)
        sc("Ctrl+J",           self.add_downloads_tab)
        sc("Ctrl+O",           self.open_file)
        sc("Ctrl+Plus",        self.zoom_in)
        sc("Ctrl+Minus",       self.zoom_out)
        sc("Ctrl+0",           self.zoom_reset)
        sc("Ctrl+N",           self.new_window)
        sc("Ctrl+Shift+N",     self.new_incognito_window)
        sc("Ctrl+P",           self.print_page)
        sc("Ctrl+Shift+P",     self.show_command_palette)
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
        fs = self.sm.get("appearance", "font_size", 13)
        from pathlib import Path
        close_icon_url = (Path(__file__).parent / "assets" / "icons" / "tab_close.svg").as_posix()
        self.setStyleSheet(f"""
            * {{ outline: none; }}
            *:focus {{ outline: none; }}
            QWebEngineView:focus, QTabWidget:focus, QTabBar:focus {{ outline: none; border: none; }}
            QMainWindow {{ background: #0b0b16; }}
            QTabWidget::pane {{ border: none; background: #0b0b16; }}
            QMainWindow,QWidget{{
                background:#0f0f1a;color:#ddd;
                font-family:'Inter','Segoe UI','SF Pro Text',sans-serif;
                font-size:{fs}px;
            }}
            QScrollBar:vertical {{
                border: none;
                background: rgba(15, 15, 20, 0.4);
                width: 14px;
                margin: 0px 0px 0px 0px;
                border-radius: 7px;
            }}
            QScrollBar::handle:vertical {{
                background: rgba(255, 255, 255, 0.15);
                min-height: 30px;
                border-radius: 7px;
                margin: 2px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {acc};
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: none;
            }}
            QScrollBar:horizontal {{
                border: none;
                background: rgba(15, 15, 20, 0.4);
                height: 14px;
                margin: 0px 0px 0px 0px;
                border-radius: 7px;
            }}
            QScrollBar::handle:horizontal {{
                background: rgba(255, 255, 255, 0.15);
                min-width: 30px;
                border-radius: 7px;
                margin: 2px;
            }}
            QScrollBar::handle:horizontal:hover {{
                background: {acc};
            }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
                width: 0px;
            }}
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
                background: none;
            }}
            QTabBar{{
                background: transparent;
                padding: 6px 4px;
            }}
            QTabBar::tab{{
                background: transparent;
                color: #8a8a93;
                height: 32px;
                padding: 0 16px;
                font-size: 13px;
                min-width: 120px;
                max-width: 240px;
                margin: 0 4px;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
                border-bottom-left-radius: 0px;
                border-bottom-right-radius: 0px;
            }}
            QTabBar::tab:selected{{
                color: #ffffff;
                background: {acc}30;
                border: 1px solid {acc};
            }}
            QTabBar::tab:hover:!selected{{
                background: rgba(255, 255, 255, 0.08);
                color: #dddddd;
            }}
            QTabBar::close-button {{
                image: url("{close_icon_url}");
                subcontrol-position: right;
                margin-right: 8px;
                background: transparent;
            }}
            QTabBar::close-button:hover {{
                background: rgba(255, 255, 255, 0.2);
                border-radius: 4px;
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

    def restart_browser(self):
        """Restart the browser to apply profile switches or major settings changes."""
        import os, sys
        from PyQt5.QtWidgets import QApplication
        os.execl(sys.executable, sys.executable, *sys.argv)
        
    def closeEvent(self, event):
        """Clean up when the browser window is closed."""
        if self.sm.get("browser", "clear_cache_on_exit", False):
            self._web_profile.clearHttpCache()
        if hasattr(self, 'session_manager'):
            self.session_manager.clear_session()
        event.accept()


# ══════════════════════════════════════════════════════════════════════════════
# Entry Point
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    try:
        import sys
        if sys.platform == "win32":
            import ctypes
            myappid = 'khoj.browser.v3'
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
            except Exception:
                pass

        # Required Chromium flag for some Linux setups
        flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{flags}".strip()

        # Hardware acceleration checking (requires settings.json parse without SettingsManager loaded)
        hw_accel = False
        try:
            from pathlib import Path
            import json
            settings_path = Path.home() / ".khoj_browser" / "profiles" / "default" / "settings.json"
            if settings_path.exists():
                with open(settings_path, 'r') as f:
                    s = json.load(f)
                    if s.get("flags", {}).get("hw_acceleration", "Default") == "Force Enabled":
                        hw_accel = True
        except:
            pass

        app = QApplication(sys.argv)
        
        if hw_accel:
            QWebEngineSettings.globalSettings().setAttribute(QWebEngineSettings.WebGLEnabled, True)
            QWebEngineSettings.globalSettings().setAttribute(QWebEngineSettings.Accelerated2dCanvasEnabled, True)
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
    except Exception as e:
        import traceback
        with open("C:/Users/aarav/Desktop/Work/khoj/out_fault.txt", "w") as f:
            traceback.print_exc(file=f)
        raise
