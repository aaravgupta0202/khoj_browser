"""
Khoj Browser — Modern Ribbon
===============================

The top toolbar (ribbon) containing the navigation buttons (Back, Forward, Reload),
the address bar, and action buttons (Downloads, AI Sidebar, Profiles, Menu).

Features:
- Custom animated SVG spinner for page loading.
- Chrome-style rounded address pill with secure/insecure lock icon.
- Download badge indicator.
- Custom styled dropdown menu for browser actions.
"""
import os
from pathlib import Path
from PyQt5.QtWidgets import *
from PyQt5.QtGui import *
from PyQt5.QtCore import *

ICON_DIR = Path(__file__).parent.parent / "assets" / "icons"

def _px(name, size=18, color="#ffffff"):
    p = ICON_DIR / f"{name}.png"
    if p.exists():
        px = QPixmap(str(p)).scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if not px.isNull():
            painter = QPainter(px)
            painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
            painter.fillRect(px.rect(), QColor(color))
            painter.end()
        return px
    return QPixmap()

def _ic(name, size=18, color="#ffffff"):
    px = _px(name, size, color)
    return QIcon(px) if not px.isNull() else QIcon()


# ── Animated spinner ──────────────────────────────────────────────────────────
class Spinner(QWidget):
    def __init__(self, size=18, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def start(self): self._timer.start(14); self.show()
    def stop(self):  self._timer.stop();   self.hide()

    def _tick(self):
        self._angle = (self._angle + 7) % 360
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.width() / 2; r = c - 1.5
        p.setPen(QPen(QColor(50, 50, 80), 2, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(c-r, c-r, r*2, r*2))
        p.setPen(QPen(QColor(124, 106, 247), 2, Qt.SolidLine, Qt.RoundCap))
        start = int((-self._angle + 90) * 16)
        p.drawArc(QRectF(c-r, c-r, r*2, r*2), start, -270*16)
        p.end()


# ── Icon button with hover/press paint ───────────────────────────────────────
class IconBtn(QPushButton):
    def __init__(self, icon_name='', size=32, tooltip='', parent=None, color="#ffffff"):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setToolTip(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self._icon_name = icon_name
        self._icon_color = color
        self._px = _px(icon_name, size - 14, color) if icon_name else QPixmap()
        self._badge = False
        self._badge_color = QColor("#ef4444")
        self.setAttribute(Qt.WA_Hover)

    def set_icon_name(self, name):
        self._icon_name = name
        self._px = _px(name, self.width() - 14, self._icon_color)
        self.update()

    def set_color(self, color):
        self._icon_color = color
        if self._icon_name:
            self._px = _px(self._icon_name, self.width() - 14, color)
            self.update()

    def set_badge(self, visible, color="#ef4444"):
        self._badge = visible
        self._badge_color = QColor(color)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        if self.underMouse() or self.isDown():
            alpha = 30 if self.isDown() else 18
            p.setBrush(QColor(255, 255, 255, alpha))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(1, 1, w-2, h-2), 8, 8)

        if self._px and not self._px.isNull():
            op = 0.38 if not self.isEnabled() else 1.0
            p.setOpacity(op)
            ix = (w - self._px.width()) // 2
            iy = (h - self._px.height()) // 2
            p.drawPixmap(ix, iy, self._px)
            p.setOpacity(1.0)

        if self._badge:
            p.setBrush(self._badge_color)
            p.setPen(Qt.NoPen)
            p.drawEllipse(QRectF(w-9, 3, 7, 7))

        p.end()


# ── Address bar ───────────────────────────────────────────────────────────────
class AddressBar(QLineEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("addrBar")
        self.setPlaceholderText("Search or enter URL…")
        self.setAttribute(Qt.WA_MacShowFocusRect, False)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        QTimer.singleShot(0, self.selectAll)

    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        if not self.hasSelectedText():
            QTimer.singleShot(0, self.selectAll)


# ── Modern Ribbon ─────────────────────────────────────────────────────────────
class ModernRibbon(QWidget):
    def __init__(self, browser=None):
        super().__init__(browser)
        self.browser = browser
        self._loading = False
        self._icon_color = "#ffffff"
        self.setFixedHeight(52)
        self._build()
        self.update_accent("#7c6af7")

    def _build(self):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)

        lay.addSpacing(4)

        # ── Nav group ──────────────────────────────────────────────────────────
        self.back_btn  = IconBtn("back",    32, "Back  Alt+←")
        self.fwd_btn   = IconBtn("forward", 32, "Forward  Alt+→")
        self.home_btn  = IconBtn("home",    32, "New Tab")

        # Reload / spinner stack
        self._rstack = QStackedWidget()
        self._rstack.setFixedSize(32, 32)
        self.reload_btn = IconBtn("reload", 32, "Reload  F5")
        self.reload_btn.clicked.connect(self._toggle_reload)
        self._rstack.addWidget(self.reload_btn)   # 0

        spin_page = QWidget(); spin_page.setFixedSize(32, 32)
        sp_lay = QGridLayout(spin_page); sp_lay.setContentsMargins(0,0,0,0)
        self._spinner = Spinner(20, spin_page)
        sp_lay.addWidget(self._spinner, 0, 0, Qt.AlignCenter)
        stop_btn = IconBtn("stop", 32, "Stop"); stop_btn.setParent(spin_page)
        stop_btn.setGeometry(0, 0, 32, 32)
        stop_btn.clicked.connect(self.browser.stop_loading)
        self._rstack.addWidget(spin_page)         # 1

        self.back_btn.clicked.connect(self.browser.go_back)
        self.fwd_btn.clicked.connect(self.browser.go_forward)
        self.home_btn.clicked.connect(self.browser.go_home)

        for b in (self.back_btn, self.fwd_btn, self._rstack, self.home_btn):
            if isinstance(b, QWidget):
                lay.addWidget(b)
        lay.addSpacing(4)

        # ── Address pill (Chrome-style) ────────────────────────────────────────
        self._pill = QFrame(); self._pill.setObjectName("pill")
        pl = QHBoxLayout(self._pill)
        pl.setContentsMargins(10, 0, 8, 0); pl.setSpacing(5)

        # Security icon — small, left of text
        self._lock = QLabel(); self._lock.setFixedSize(16, 16)
        self._lock.setAlignment(Qt.AlignCenter)
        self._lock.setToolTip("Secure connection")
        self._lock_state = "search"
        self._lock_px = {}
        self._update_lock_px()
        pl.addWidget(self._lock)

        self._perms_container = QWidget()
        self._perms_lay = QHBoxLayout(self._perms_container)
        self._perms_lay.setContentsMargins(0, 0, 0, 0)
        self._perms_lay.setSpacing(4)
        pl.addWidget(self._perms_container)

        self.address_bar = AddressBar()
        self.address_bar.returnPressed.connect(self.browser.load_url)
        self.address_bar.textChanged.connect(self._on_typed)
        pl.addWidget(self.address_bar, 1)

        # Bookmark star
        self._star = IconBtn("star", 26, "Bookmark this page  Ctrl+D")
        self._star.clicked.connect(self.browser.toggle_bookmark)
        pl.addWidget(self._star)

        lay.addWidget(self._pill, 1)
        lay.addSpacing(4)

        self.newtab_btn = IconBtn("new_tab",  32, "New Tab  Ctrl+T")
        self.dl_btn     = IconBtn("download", 32, "Downloads  Ctrl+J")
        self.prof_btn   = IconBtn("profile",  32, "Profiles")
        self.menu_btn   = IconBtn("menu",     32, "Menu")

        self.newtab_btn.clicked.connect(self.browser.add_landing_tab)
        self.dl_btn.clicked.connect(self.browser.show_downloads)
        self.prof_btn.clicked.connect(self.browser.show_profiles)
        self.menu_btn.clicked.connect(self._show_menu)

        for b in (self.newtab_btn, self.dl_btn, self.prof_btn, self.menu_btn):
            lay.addWidget(b)

        self._icon_btns = [
            self.back_btn, self.fwd_btn, self.home_btn, self.reload_btn,
            self._star, self.newtab_btn, self.dl_btn, self.prof_btn, self.menu_btn
        ]

    # ── Public API ────────────────────────────────────────────────────────────
    def set_loading(self, loading: bool):
        self._loading = loading
        if loading:
            self._rstack.setCurrentIndex(1); self._spinner.start()
        else:
            self._spinner.stop(); self._rstack.setCurrentIndex(0)

    def set_secure(self, secure: bool, url: str = ""):
        if not url or url.startswith("khoj://") or url.startswith("about:"):
            self._set_lock("search")
        elif secure:
            self._set_lock("lock")
        else:
            self._set_lock("unlock")

    def _update_lock_px(self):
        self._lock_px = {
            "lock":   _px("lock",   14, self._icon_color),
            "unlock": _px("unlock", 14, self._icon_color),
            "search": _px("search", 14, self._icon_color),
        }
        self._set_lock(self._lock_state)

    def _set_lock(self, key):
        self._lock_state = key
        px = self._lock_px.get(key, QPixmap())
        if not px.isNull():
            self._lock.setPixmap(px)
        tips = {"lock":"Secure connection","unlock":"Not secure","search":""}
        self._lock.setToolTip(tips.get(key,""))

    def set_permission(self, perm: str, active: bool):
        # UI placeholder for website permissions
        # E.g. perm = "mic", "camera", "location"
        pass

    def set_bookmarked(self, on: bool):
        self._star.set_icon_name("star_filled" if on else "star")
        self._star.setToolTip("Remove bookmark" if on else "Bookmark this page  Ctrl+D")

    def set_url(self, url: str):
        self.address_bar.setText(url)
        self.address_bar.setCursorPosition(0)
        self.set_secure(url.startswith("https://"), url)

    def show_download_badge(self, visible: bool):
        self.dl_btn.set_badge(visible, "#7c6af7")

    def _on_typed(self, text):
        self.set_secure(text.startswith("https://"), text)

    def _toggle_reload(self):
        if self._loading: self.browser.stop_loading()
        else:             self.browser.reload_page()

    # ── Menu ──────────────────────────────────────────────────────────────────
    def _show_menu(self):
        m = QMenu(self.browser); m.setObjectName("mnu")

        def a(lbl, fn, ico=None):
            act = m.addAction(lbl, fn)
            if ico: act.setIcon(_ic(ico, 15))

        a("New Window",           self.browser.new_window)
        a("New Incognito Window", self.browser.new_incognito_window, "incognito")
        m.addSeparator()

        # Zoom row
        zw = QWidgetAction(m)
        zc = QWidget(); zl = QHBoxLayout(zc)
        zl.setContentsMargins(12,5,12,5); zl.setSpacing(8)
        lbl = QLabel("Zoom"); lbl.setStyleSheet("color:#aaa;font-size:13px;min-width:44px;")
        zo = QPushButton("−"); zo.setFixedSize(30,28); zo.clicked.connect(self.browser.zoom_out)
        zi = QPushButton("+"); zi.setFixedSize(30,28); zi.clicked.connect(self.browser.zoom_in)
        zr = QPushButton("100%"); zr.setFixedHeight(28); zr.clicked.connect(self.browser.zoom_reset)
        for b in (zo,zi,zr): b.setStyleSheet(
            "background:#1e1e30;color:#ccc;border:none;border-radius:8px;font-size:13px;")
        for w in (lbl,zo,zr,zi): zl.addWidget(w)
        zw.setDefaultWidget(zc); m.addAction(zw)
        m.addSeparator()

        a("Open File…",          self.browser.open_file,        "home")
        a("Find in Page…",       self.browser.show_find_bar,    "find")
        a("Save Page As…",       self.browser.save_page,        "save")
        a("Print…",              self.browser.print_page,       "print")
        m.addSeparator()
        a("✦ Summarize Page",    self.browser.summarize_page)
        a("Toggle Reader Mode",  self.browser.toggle_reader_mode)
        a("Toggle Dark Mode",    self.browser.toggle_force_dark)
        m.addSeparator()
        a("History",             self.browser.show_history,     "history")
        a("Bookmarks",           self.browser.show_bookmarks,   "bookmark_icon")
        a("Downloads",           self.browser.show_downloads,   "download")
        m.addSeparator()
        a("Settings",            self.browser.show_settings,    "settings")
        a("About Khoj Browser",   self.browser.show_about)
        m.addSeparator()
        a("Exit",                self.browser.close)

        m.exec_(self.menu_btn.mapToGlobal(QPoint(0, self.menu_btn.height()+4)))

    def update_icons(self, is_light: bool):
        self._icon_color = "#333333" if is_light else "#ffffff"
        for btn in self._icon_btns:
            btn.set_color(self._icon_color)
        self._update_lock_px()
        
    # ── Styles ────────────────────────────────────────────────────────────────
    def update_accent(self, acc: str, is_light: bool = False):
        self.update_icons(is_light)
        r, g, b = int(acc[1:3], 16), int(acc[3:5], 16), int(acc[5:7], 16)
        self.setStyleSheet(f"""
            ModernRibbon {{
                background: {'#ffffff' if is_light else 'qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #191928, stop:1 #141422)'};
                border-bottom: 1px solid rgba({'0,0,0,.1' if is_light else '255,255,255,.05'});
            }}
            QFrame#pill {{
                background: rgba({'0,0,0,.04' if is_light else '255,255,255,.06'});
                border: 1px solid rgba({'0,0,0,.1' if is_light else '255,255,255,.1'});
                border-radius: 20px;
                min-height: 40px;
            }}
            QFrame#pill:focus-within {{
                background: rgba(124,106,247,.09) if not {is_light} else rgba(124,106,247,.15);
                border-color: rgba({r},{g},{b},.65);
            }}
            #addrBar {{
                background: transparent;
                border: none;
                color: {'#111111' if is_light else '#e4e4f8'};
                font-size: 13px;
                selection-background-color: rgba({r},{g},{b},.4);
            }}
            QMenu#mnu {{
                background: {'#ffffff' if is_light else '#161628'};
                border: 1px solid rgba({'0,0,0,.15' if is_light else '255,255,255,.08'});
                border-radius: 12px;
                padding: 6px;
                color: {'#111111' if is_light else '#ccc'};
                font-size: 13px;
            }}
            QMenu#mnu::item {{ padding:7px 18px; border-radius:7px; margin:1px 2px; }}
            QMenu#mnu::item:selected {{ background:{'rgba(0,0,0,0.06)' if is_light else '#232340'}; color:{'#000' if is_light else '#eee'}; }}
            QMenu#mnu::separator {{ background:rgba({'0,0,0,.1' if is_light else '255,255,255,.06'}); height:1px; margin:4px 8px; }}
        """)
