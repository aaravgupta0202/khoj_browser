"""The browser window: tabs, workspaces, toolbar, sidebar and every command."""
import secrets
import time
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QCursor, QDesktopServices, QGuiApplication, QIcon, QKeySequence, QPainter, QShortcut
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWebEngineCore import QWebEngineContextMenuRequest, QWebEnginePage, QWebEnginePermission
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMenu,
                               QMessageBox, QPushButton, QScrollArea, QSplitter, QToolButton, QVBoxLayout, QWidget)

from ..core import services
from ..core.guard import ascii_host, plain, short
from ..core.store import host_of
from . import motion, theme
from .collect import CollectMixin, dot
from .commands import ALIASES, BY_ID, COMMANDS, PAGES, shortcut
from .edge import Cutouts, in_front
from .frame import Corners, DragArea, adopt, handle
from .merge import MergeMixin
from .omnibox import AddressBar, Palette
from .popovers import (PERMISSIONS, Dock, FindBar, InfoBar, LoginDialog, Peek, SharePicker, SitePanel, StyleEditor, Toast, tool)
from .tabstrip import GROUP_COLORS, TabStrip
from .tiles import DropHint, SplitMixin, Tiles
from .tools import Gestures, ToolsMixin
from .webview import WORLD, Page, Tab

Action = QWebEnginePage.WebAction
WORKSPACE_ICONS = ["house", "briefcase", "graduation-cap", "code", "gamepad-2", "music", "heart", "flask-conical", "rocket", "coffee", "leaf", "globe"]
TOOLBAR = {"home": "home", "reader": "reader", "star": "bookmark", "downloads": "downloads", "assistant": "assistant",
           "screenshot": "screenshot", "split": "split", "palette": "palette", "translate": "translate", "extensions": "extensions",
           "notes": "notes", "history": "history"}


class Progress(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.win, self.value, self.goal, self.alpha = window, 0.0, 0.0, 1.0
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._tick)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def show_for(self, tab):
        if tab and tab.loading:
            if self.goal >= 100 or not self.isVisible() or tab.progress < self.goal:
                self.value, self.alpha = 0.0, 1.0
            self.goal = max(12, tab.progress)
            self.show()
        elif self.isVisible():
            self.goal = 100
        self._timer.start()

    def _tick(self):
        """Glide towards the real value; at the end, fill up and fade."""
        self.value += (self.goal - self.value) * (0.16 if motion.allowed else 1)
        if self.goal >= 100 and self.value > 98:
            self.alpha -= 0.12 if motion.allowed else 1
        if self.alpha <= 0 or not self.isVisible():
            self.hide()
            self._timer.stop()
        self.update()

    def paintEvent(self, e):
        q = QPainter(self)
        q.setOpacity(max(0.0, self.alpha))
        q.fillRect(0, 0, int(self.width() * self.value / 100), 2, self.win.palette_["accent_text"])


class BrowserWindow(MergeMixin, SplitMixin, ToolsMixin, CollectMixin, QWidget):
    def __init__(self, app, private=False, state=None):
        super().__init__()
        self.app, self.private = app, private
        self.palette_ = theme.build(app.settings, private)
        self.tabs, self.groups, self.closed = [], {}, []
        self.current, self.splits, self._offered = None, {}, set()
        self.last_in = {}                   # workspace -> tab last used there
        self.workspace = (state or {}).get("ws", "main")
        if private or not app.workspace(self.workspace):
            self.workspace = "main"
        self._chrome_hidden = self._closing = False
        self.setWindowTitle("Khoj")
        self.setWindowIcon(theme.brand("khoj"))
        self.setMinimumSize(560, 400)
        self.narrow = self.tiny = self.slim = self._ready = False
        self.side_width = 0
        self.setAcceptDrops(True)
        if not app.settings["look.system_titlebar"]:
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self._edge = QTimer(self, interval=90)
        self._edge.timeout.connect(self._watch_edge)
        self._marks_timer = QTimer(self, singleShot=True, interval=120)      # another width, another number of bookmarks that fit
        self._marks_timer.timeout.connect(self.refresh_bookmarks)
        self._build()
        room = self.screen().availableGeometry()
        self.resize(min(1320, room.width()), min(860, room.height()))
        if not app.settings["look.system_titlebar"]:
            adopt(self)
        self.apply_theme()
        self.layout_chrome()
        self._ready = True          # Windows may resize the window before this point, on a small screen for example
        if self._fit():
            self.layout_chrome()
        self.bind_keys()
        if state:
            self._restore(state)
        app.downloads.changed.connect(self._downloads_changed)
        app.shields.status_changed.connect(self._refresh_toolbar)

    # construction --------------------------------------------------------------------------
    def _build(self):
        p = self.palette_
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(0)

        self.titlebar = DragArea()
        self.title_row = QHBoxLayout(self.titlebar)
        self.title_row.setContentsMargins(8, 4, 0, 0)
        self.root.addWidget(self.titlebar)

        body = QWidget()
        self.body = QHBoxLayout(body)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.root.addWidget(body, 1)

        self.side = DragArea()
        side = QHBoxLayout(self.side)
        side.setContentsMargins(6, 6, 0, 8)
        side.setSpacing(6)
        self.rail = DragArea()
        self.rail.setFixedWidth(40)
        self.rail_box = QVBoxLayout(self.rail)
        self.rail_box.setContentsMargins(0, 2, 0, 0)
        self.rail_box.setSpacing(4)
        self.tab_pane = DragArea()
        pane = QVBoxLayout(self.tab_pane)
        pane.setContentsMargins(0, 0, 0, 0)
        self.ws_button = QPushButton(objectName="workspace")
        self.ws_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ws_button.clicked.connect(self._workspace_menu)
        pane.addWidget(self.ws_button)
        self.pane_box = pane
        side.addWidget(self.rail)
        side.addWidget(self.tab_pane, 1)

        self.strip = TabStrip()
        s = self.strip
        s.activated.connect(self.activate)
        s.close_requested.connect(self.close_tab)
        s.new_tab.connect(lambda: self.run("new_tab"))
        s.menu_requested.connect(self.tab_menu)
        s.group_menu_requested.connect(self.group_menu)
        s.group_toggled.connect(self._toggle_group)
        s.reordered.connect(self._reorder)
        s.mute_requested.connect(lambda t: self._mute(t))
        s.dragged_out.connect(self._drag_out)
        s.dropped_out.connect(self._drop_out)

        self.main = QWidget()
        main = QVBoxLayout(self.main)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        self.toolbar = DragArea()
        self.tool_row = QHBoxLayout(self.toolbar)
        self.tool_row.setSpacing(2)
        self.address = AddressBar(self)
        self.site_action = QAction("Site information", self)
        self.site_action.triggered.connect(self._site_panel)
        self.address.addAction(self.site_action, AddressBar.ActionPosition.LeadingPosition)
        self.b_back = tool("arrow-left", "Back", lambda: self.run("back"), p)
        self.b_forward = tool("arrow-right", "Forward", lambda: self.run("forward"), p)
        self.b_reload = tool("rotate-cw", "Reload", self._reload_or_stop, p)
        self.b_menu = tool("ellipsis-vertical", "Menu", self._main_menu, p)
        self.b_side = tool("panel-left", "Hide or show sidebar", lambda: self.run("toggle_sidebar"), p)
        for b, forward in ((self.b_back, False), (self.b_forward, True)):
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _, f=forward, w=b: self._history_menu(w, f))
        self.controls = QWidget()
        row = QHBoxLayout(self.controls)
        row.setContentsMargins(8, 0, 6, 0)
        row.setSpacing(2)
        self.b_max = tool("square", "Maximize", self._toggle_max, p, 14)
        close = tool("x", "Close window", self.close, p, 17)
        close.setObjectName("winclose")
        self.control_buttons = [tool("minus", "Minimize", self.showMinimized, p, 16), self.b_max, close]
        for b in self.control_buttons:
            row.addWidget(b)
        self.optional = {}
        main.addWidget(self.toolbar)

        self.marks = QWidget()
        self.marks_row = QHBoxLayout(self.marks)
        self.marks_row.setContentsMargins(10, 0, 10, 6)
        self.marks_row.setSpacing(2)
        main.addWidget(self.marks)
        self.bars = QVBoxLayout()
        self.bars.setContentsMargins(4, 0, 10, 0)
        self.bars.setSpacing(6)
        main.addLayout(self.bars)

        self.outer = QSplitter(Qt.Orientation.Horizontal)
        self.outer.setHandleWidth(8)
        self.outer.setChildrenCollapsible(False)
        self.split = Tiles()
        self.dock = Dock(self)
        self.dock.closed.connect(self._rail_state)
        self.outer.addWidget(self.split)
        self.outer.addWidget(self.dock)
        self.outer.setStretchFactor(0, 1)
        self.content_wrap = QHBoxLayout()
        self.content_wrap.addWidget(self.outer)
        main.addLayout(self.content_wrap, 1)

        self.progress = Progress(self)
        self.corners = Corners(self, self.split)
        self.dock_corners = Corners(self, self.dock.body)
        self.palette_box = Palette(self)
        self.finder = FindBar(self)
        self.peeker = Peek(self)
        self.toaster = Toast(self)
        self.drop_hint = DropHint(self)
        self.veil = motion.Veil(self)
        self.gestures = Gestures(self)
        self.cutouts = Cutouts(self, [self.titlebar, body, self.corners, self.dock_corners, self.veil, self.gestures.trail, self.progress, self.split.stage])
        QApplication.instance().focusChanged.connect(self._focus_moved)

    def layout_chrome(self):
        """Arrange sidebar, tabs and buttons for the current settings."""
        if not shiboken6.isValid(self.strip):       # closed meanwhile
            return
        s = self.app.settings
        vertical = s["layout.tabs"] == "vertical"
        native = s["look.system_titlebar"]
        self.strip.setParent(None)
        self.controls.setParent(None)
        self.side.setParent(None)
        self.titlebar.setVisible(not vertical)
        if vertical:
            self.pane_box.addWidget(self.strip, 1)
        else:
            self.title_row.addWidget(self.strip, 1)
            self.title_row.addWidget(self.controls)
        self.strip.set_vertical(vertical)
        self.tab_pane.setVisible(vertical)
        rail = s["layout.rail"]
        self.rail.setVisible(rail)
        width = (46 if rail else 0) + (s["layout.tab_width"] + 6 if vertical else 0)
        self.side_width = width
        self.side.setFixedWidth(max(width, 1))
        right = s["layout.side"] == "right"
        self.body.removeWidget(self.main)
        compact = (s["layout.compact"] or self.narrow) and width > 1
        order = [self.main] if compact else [self.main, self.side] if right else [self.side, self.main]
        for w in order:
            self.body.addWidget(w, int(w is self.main))
        self.side.layout().setContentsMargins(0 if right else 6, 6, 6 if right else 0, 8)
        if compact:
            self.side.setParent(self)
            self.side.hide()
            self._edge.start()
        else:
            self.side.setVisible(width > 1)
            self._edge.stop()
        self.side.setAutoFillBackground(False)

        while self.tool_row.count():
            w = self.tool_row.takeAt(0).widget()
            if w and w in self.optional.values():
                w.deleteLater()
        self.optional = {}
        self.tool_row.setContentsMargins(8 if compact or right or width <= 1 else 6, 6, 0 if vertical else 8, 6)
        for b in (self.b_side, self.b_back, self.b_forward, self.b_reload):
            self.tool_row.addWidget(b)
        chosen = s["layout.toolbar"]
        if "home" in chosen and not self.tiny:
            self._add_tool("home")
        self.tool_row.addSpacing(4)
        self.tool_row.addWidget(self.address, 1)
        self.tool_row.addSpacing(4)
        if "shield" in chosen:
            b = self.optional["shield"] = tool("shield", "Blocked on this page", self._site_panel, self.palette_)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            b.setFixedWidth(56)
            self.tool_row.addWidget(b)
        for name in chosen:
            if name in TOOLBAR and name != "home" and (not self.slim or name == "star"):
                self._add_tool(name)
        if self.private:
            tag = self.optional["private"] = QLabel("Private")
            tag.setObjectName("privatetag")
            self.tool_row.addWidget(tag)
        self.tool_row.addWidget(self.b_menu)
        if vertical:
            self.tool_row.addWidget(self.controls)
        self.controls.setVisible(not native)
        gap = 8
        self.content_wrap.setContentsMargins(gap if right or compact or width <= 1 else 4, 0, 4 if right and not compact else gap, gap)
        self._fill_rail()
        self.refresh_bookmarks()
        self.refresh_tabs()
        self._refresh_toolbar()
        QTimer.singleShot(0, self._place_floating)

    def _add_tool(self, name):
        cid = TOOLBAR[name]
        c = BY_ID[cid]
        key = shortcut(self.app.settings, cid)
        b = self.optional[name] = tool(c[3], f"{c[1]}  {key}".strip(), lambda: self.run(cid), self.palette_)
        self.tool_row.addWidget(b)

    def _fill_rail(self):
        while self.rail_box.count():
            w = self.rail_box.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.rail_buttons = {}
        p = self.palette_
        if not self.private:
            for ws in self.app.workspaces:
                b = tool(ws["icon"], ws["name"], lambda w=ws: self.set_workspace(w["id"]), p, 18, 36)
                b.setCheckable(True)
                b.setChecked(ws["id"] == self.workspace)
                b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                b.customContextMenuRequested.connect(lambda _, w=ws: self._workspace_options(w))
                self.rail_box.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
            self.rail_box.addWidget(tool("plus", "New workspace", lambda: self.run("new_workspace"), p, 15, 28), 0, Qt.AlignmentFlag.AlignHCenter)
        self.rail_box.addStretch(1)
        self.media_button = tool("volume-2", "Playing", lambda: self.run("media"), p, 18, 36)
        self.rail_box.addWidget(self.media_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self._media_state()
        for i, panel in enumerate(self.app.settings["panels"]):
            b = tool("globe", panel["title"], lambda n=panel: self.dock_toggle("web:" + n["url"], n["title"], n["url"]), p, 18, 36)
            ico = theme.brand(panel.get("icon") or "") if panel.get("icon") else theme.legible(self.app.icon_cache.get(host_of(panel["url"]), QIcon()), p["dark"])
            if not ico.isNull():
                b.setIcon(ico)
            b.setCheckable(True)
            self.rail_buttons["web:" + panel["url"]] = b
            self.rail_box.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
        for key, cid in (("assistant", "assistant"), ("notes", "notes")):
            b = tool(BY_ID[cid][3], BY_ID[cid][1], lambda c=cid: self.run(c), p, 18, 36)
            b.setCheckable(True)
            self.rail_buttons[key] = b
            self.rail_box.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
        for cid in ("bookmarks", "history", "settings"):
            self.rail_box.addWidget(tool(BY_ID[cid][3], BY_ID[cid][1], lambda c=cid: self.run(c), p, 18, 36), 0, Qt.AlignmentFlag.AlignHCenter)
        self._rail_state()

    def _rail_state(self):
        for key, b in self.rail_buttons.items():
            b.setChecked(self.dock.isVisible() and self.dock.key == key)
        self.dock_corners.setVisible(self.dock.isVisible())

    def apply_theme(self):
        self.palette_ = p = theme.build(self.app.settings, self.private)
        self.setStyleSheet(theme.qss(p) + f"""
            QLabel#status {{ background: {p['raised'].name()}; border: 1px solid {p['line']}; border-radius: 6px; padding: 3px 9px; }}
            QLabel#privatetag {{ background: {p['press']}; border-radius: 6px; padding: 4px 9px; margin: 0 4px; }}
            QPushButton#workspace {{ background: transparent; border: none; text-align: left; padding: 6px 8px; font-weight: 600; }}
            QPushButton#workspace:hover {{ background: {p['hover']}; }}
            QPushButton#mark {{ background: transparent; border: none; padding: 3px 8px; }}
            QPushButton#mark:hover {{ background: {p['hover']}; }}""")
        self.strip.set_theme(p)
        self.address.rows.p = self.palette_box.rows.p = p
        self.address.rows.row_height = self.palette_box.rows.row_height = p["row"] + 2
        self.corners.radius = self.dock_corners.radius = p["radius"]
        for b in self.findChildren(QToolButton):
            if hasattr(b, "icon_name") and not (b in getattr(self, "rail_buttons", {}).values()):
                b.setIcon(theme.icon(b.icon_name, p["text"], b.iconSize().width()))
        for t in self.tabs:
            if t.page and t.url.startswith("khoj://"):
                t.page.setBackgroundColor(p["page"])
            if t.url.startswith("khoj://"):
                t._internal_icon()
        self.corners.sync()
        self.dock_corners.sync()
        self.update()

    def paintEvent(self, e):
        q = QPainter(self)
        q.fillRect(self.rect(), theme.paint_backdrop(q, self.palette_, self.size()))

    # window behaviour ------------------------------------------------------------------------
    def nativeEvent(self, kind, message):
        if kind == b"windows_generic_MSG" and self.windowFlags() & Qt.WindowType.FramelessWindowHint:
            result = handle(self, message)
            if result is not None:
                return True, result
        return super().nativeEvent(kind, message)

    def changeEvent(self, e):
        if e.type() == QEvent.Type.WindowStateChange:
            self.b_max.icon_name = "copy" if self.isMaximized() else "square"
            self.b_max.setIcon(theme.icon(self.b_max.icon_name, self.palette_["text"], 14))
        elif e.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.app.active = self
        super().changeEvent(e)

    def resizeEvent(self, e):
        if not self._ready:
            return
        self._place_floating()
        if self._fit():
            QTimer.singleShot(0, self.layout_chrome)
        elif e.oldSize().width() != self.width():
            self._marks_timer.start()

    def _fit(self):
        """A small window gives its space to the page: the sidebar tucks away and spare buttons go to the menu. True if that changes anything."""
        narrow, tiny = self.width() < (840 if self.narrow else 780), self.width() < (680 if self.tiny else 640)
        # what is left beside the sidebar; the address needs room more than the spare buttons do
        slim = self.width() - (0 if narrow or self.app.settings["layout.compact"] else self.side_width) < (860 if self.private else 780) + 40 * self.slim
        before, now = (self.narrow, self.tiny, self.slim), (narrow, tiny, slim)
        self.narrow, self.tiny, self.slim = now
        return now != before

    def _place_floating(self):
        if not shiboken6.isValid(self.address):      # closed meanwhile
            return
        at = self.address.mapTo(self, QPoint(8, self.address.height() - 1))
        self.progress.setGeometry(at.x(), at.y(), self.address.width() - 16, 2)
        self.progress.raise_()
        self.corners.sync()
        self.dock_corners.sync()
        for w in (self.palette_box, self.peeker):
            if w.isVisible():
                w.setGeometry(self.rect())
                w.raise_()
        if self.palette_box.isVisible():
            self.palette_box._fit()
        if self.peeker.isVisible():
            self.peeker.fit()
        self.finder.hide()

    def _watch_edge(self):
        """Compact mode: slide the sidebar in when the pointer touches the window edge."""
        pos, right = self.mapFromGlobal(QCursor.pos()), self.app.settings["layout.side"] == "right"
        shown = self.side.isVisible()
        reach = self.side_width + 24 if shown else 5
        x = self.width() - pos.x() if right else pos.x()
        near = in_front(self) and -4 <= x <= reach and 0 <= pos.y() <= self.height()
        if near and not shown and not self._chrome_hidden:
            top = self.toolbar.height() + (self.titlebar.height() if self.titlebar.isVisible() else 0)
            self.side.setGeometry(self.width() - self.side_width if right else 0, top, self.side_width, self.height() - top)
            pal = self.side.palette()
            pal.setBrush(self.side.backgroundRole(), self.palette_["a"])
            self.side.setPalette(pal)
            self.side.setAutoFillBackground(True)
            self.side.show()
            self.side.raise_()
            self._slide(True, right)
        elif not near and shown and not QApplication.activePopupWidget():
            self._slide(False, right)

    def _slide(self, opening, right):
        if getattr(self, "_sliding", None) == opening:
            return
        self._sliding = opening
        away = self.width() if right else -self.side_width
        home = self.width() - self.side_width if right else 0
        y, start = self.side.y(), away if opening else self.side.x()
        goal = home if opening else away
        gen = self._slide_gen = getattr(self, "_slide_gen", 0) + 1

        def step(v):
            if gen == self._slide_gen and self.side.parentWidget() is self:
                self.side.move(round(start + (goal - start) * v), y)

        def done():
            if gen == self._slide_gen:
                self._sliding = None
                if not opening and self.side.parentWidget() is self:
                    self.side.hide()
        if opening:
            self.side.move(away, y)
        motion.run(self, step, done)

    def body_rect(self):
        """The page area together with the side panel."""
        return QRect(self.outer.mapTo(self, QPoint(0, 0)), self.outer.size())

    def _toggle_max(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.scheme() in ("http", "https", "file"):
                self.new_tab(u.toString())

    def closeEvent(self, e):
        if not self._closing:
            busy = self.app.downloads.live
            if busy and len(self.app.windows) == 1 and QMessageBox.question(
                    self, "Downloads in progress", f"{len(busy)} download(s) will be cancelled. Close Khoj anyway?") != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
        self._closing = True
        self.app.window_closing(self)
        for t in list(self.tabs):
            t.dispose()
        self.tabs = []
        e.accept()

    # tabs -----------------------------------------------------------------------------------
    def page_size(self):
        """The space a page gets when shown alone."""
        size = self.split.size()
        return size if self.isVisible() and size.width() > 200 else self.size()

    def profile_for(self, workspace):
        return self.app.profile(self.private, workspace)

    def make_page(self, parent, private=None):
        return Page(self.app, self.profile_for(self.workspace), self.private, parent)

    def visible_tabs(self):
        return [t for t in self.tabs if t.workspace == self.workspace]

    def new_tab(self, url="khoj://newtab", after=None, activate=True, blank=False, workspace=None):
        t = Tab(self.app, self, "" if blank else url, workspace=workspace or (after.workspace if after else self.workspace))
        t.changed.connect(self._tab_changed)
        t.url_changed.connect(lambda _: self.app.save_later())
        if after in self.tabs and not after.pinned:
            t.group = None if t.url.startswith("khoj://") else after.group     # links stay with their group
            # a tab that is not joining the group goes below it, not into the middle of it
            block = [x for x in self.tabs if after.group and x.group == after.group] if not t.group else []
            self.tabs.insert(self.tabs.index(block[-1] if block else after) + 1, t)
        else:
            self.tabs.append(t)
        if activate:
            self.activate(t)
        else:
            t.ensure()
            self.refresh_tabs()
        if activate and url.startswith("khoj://newtab") and not blank:
            self.address.setFocus()
        self.app.save_later()
        return t

    def activate(self, tab):
        if tab is self.current:
            return
        if self.current:
            shot = self.current.capture()
            self.current.last_active = time.time()
            if shot and self.current.pane and len(self.shown_tabs) == 1:
                view = self.current.view
                self.veil.lay(shot, QRect(view.mapTo(self, QPoint(0, 0)), view.size()), motion.FAST)
            elif not tab.split or tab.split != self.current.split:
                self.veil.cover(self.body_rect(), motion.FAST)
        if tab.workspace != self.workspace:
            self.workspace = tab.workspace
            self._fill_rail()
        self.current = tab
        self.last_in[self.workspace] = tab
        tab.last_active = time.time()
        self._show_panes()
        self.refresh_tabs()
        self._refresh_toolbar()
        self.finder.hide()
        for bar in (self.bars.itemAt(i).widget() for i in range(self.bars.count())):
            if bar.tab:
                bar.setVisible(bar.tab in self.shown_tabs)
        self.focus_page()
        self.address.set_url(tab.url)
        self.app.save_later()

    def close_tab(self, tab):
        if tab not in self.tabs:
            return
        if tab.url and tab.url != "khoj://newtab":
            self.closed.append((tab.to_dict(), self.tabs.index(tab)))
            self.closed = self.closed[-50:]
        mates = self.visible_tabs()
        url, host = tab.url, tab.host
        if tab is self.current:
            near = [t for t in mates if t is not tab]
            tiles = [t for t in self.shown_tabs if t is not tab]
            if tiles:
                target = max(tiles, key=lambda t: t.last_active)
            elif near:
                i = mates.index(tab)
                target = mates[i + 1] if i + 1 < len(mates) else mates[i - 1]
            else:
                target = None
            self.tabs.remove(tab)
            self.current = None
            if target:
                self.activate(target)
            elif self.private and not self.tabs:
                self.close()
                return
            else:
                self.new_tab()
        else:
            self.tabs.remove(tab)
        self.last_in = {k: v for k, v in self.last_in.items() if v is not tab}
        self.forget_if_last(host, url, self.profile_for(tab.workspace), self.private)
        tab.dispose()
        self._show_panes()
        self.refresh_tabs()
        self.app.save_later()

    def refresh_tabs(self):
        self.strip.set_state(self.visible_tabs(), self.groups, self.current, self.shown_tabs)
        ws = self.app.workspace(self.workspace) or {"name": "Main", "icon": "house"}
        self.ws_button.setText("  Private browsing" if self.private else "  " + ws["name"])
        self.ws_button.setIcon(theme.icon("ghost" if self.private else ws["icon"], self.palette_["accent_text"], 16))

    def _tab_changed(self, tab):
        if tab.loading and not self.strip._spinner.isActive():
            self.strip._spinner.start()
        self.strip.update()
        self._media_state()
        if tab is self.current:
            self.setWindowTitle(f"{tab.title} - Khoj")
            self.address.set_url(tab.url)
            self.progress.show_for(tab)
            self._refresh_toolbar()

    def _reorder(self, tab, index):
        mates = self.visible_tabs()
        other = mates[index]
        if other.pinned != tab.pinned:
            return
        down = mates.index(tab) < index
        self.tabs.remove(tab)
        self.tabs.insert(self.tabs.index(other) + int(down), tab)
        tab.group = other.group         # dropping among a group's tabs joins it
        self.refresh_tabs()
        self.app.save_later()

    def _mute(self, tab):
        tab.muted = not tab.muted
        if tab.page:
            tab.page.setAudioMuted(tab.muted)
        self.strip.update()

    def lazy_tab(self, url, title=""):
        """A tab that loads when it is first looked at."""
        t = Tab(self.app, self, url, title, workspace=self.workspace)
        t.changed.connect(self._tab_changed)
        t.url_changed.connect(lambda _: self.app.save_later())
        self.tabs.append(t)
        return t

    def _rename_tab(self, tab):
        name, ok = QInputDialog.getText(self, "Rename tab", "Name. Leave it empty to use the page's own title", text=tab.title)
        if ok:
            tab.name = name.strip()[:80]
            tab.changed.emit(tab)
            self.app.save_later()

    def tab_menu(self, tab, at):
        picked = self.picked(tab)
        if len(picked) > 1:
            self.many_menu(picked, at)
            return
        m = QMenu(self)
        add = lambda name, fn, icon="": m.addAction(theme.icon(icon, self.palette_["muted"], 16) if icon else QIcon(), name, fn)
        add("Unpin" if tab.pinned else "Pin", lambda: self._pin(tab), "pin-off" if tab.pinned else "pin")
        add("Duplicate", lambda: self.new_tab(tab.url, after=tab), "copy")
        add("Rename…", lambda: self._rename_tab(tab), "pencil")
        add("Unmute" if tab.muted else "Mute", lambda: self._mute(tab), "volume-2" if tab.muted else "volume-x")
        if tab in self.shown_tabs and len(self.shown_tabs) > 1:
            add("Remove from split", lambda: self.leave_split(tab), "columns-2")
        elif tab is not self.current:
            add("Open in split view", lambda: self.open_split(tab), "columns-2")
        if tab not in self.shown_tabs:
            if not tab.asleep:
                add("Put to sleep", lambda: tab.sleep() or self.toast("This tab is busy, so it stays awake"), "moon")
        g = m.addMenu(theme.icon("folder", self.palette_["muted"], 16), "Group")
        g.addAction("New group…", lambda: self._new_group(tab))
        for group in self.groups.values():
            if group["ws"] == self.workspace:
                g.addAction(dot(group["color"]), group["name"].replace("&", "&&"), lambda x=group: self._join(tab, x["id"]))
        if tab.group:
            g.addSeparator()
            g.addAction("Remove from group", lambda: self._join(tab, None))
        others = [w for w in self.app.workspaces if w["id"] != tab.workspace]
        if others and not self.private:
            w = m.addMenu(theme.icon("layers", self.palette_["muted"], 16), "Move to workspace")
            for ws in others:
                w.addAction(ws["name"], lambda x=ws: self._move_to(tab, x["id"]))
        if len(self.tabs) > 1:
            add("Move to new window", lambda: self.tear_off([tab]), "external-link")
        others = [w for w in self.app.windows if w is not self and w.private == self.private]
        if others:
            o = m.addMenu(theme.icon("app-window", self.palette_["muted"], 16), "Move to window")
            for w in others:
                o.addAction(w.window_name().replace("&", "&&"), lambda x=w: x.take_tabs(self, [tab]))
        m.addSeparator()
        mates = [t for t in self.visible_tabs() if not t.pinned]
        after = [t for t in mates if t in mates and tab in mates and mates.index(t) > mates.index(tab)]
        if [t for t in mates if t is not tab]:
            add("Close other tabs", lambda: [self.close_tab(t) for t in mates if t is not tab])
        if after:
            add("Close tabs after this", lambda: [self.close_tab(t) for t in after])
        add("Close", lambda: self.close_tab(tab), "x")
        m.exec(at)

    def _pin(self, tab):
        tab.pinned, tab.group = not tab.pinned, None
        self.refresh_tabs()
        self.app.save_later()

    def _join(self, tab, gid):
        tab.pinned, tab.group = False, gid
        if gid:
            mates = [t for t in self.tabs if t.group == gid and t is not tab]
            if mates:
                self.tabs.remove(tab)
                self.tabs.insert(self.tabs.index(mates[-1]) + 1, tab)
        self.groups = {k: g for k, g in self.groups.items() if any(t.group == k for t in self.tabs)}
        self.refresh_tabs()
        self.app.save_later()

    def _new_group(self, tab, tabs=None):
        name, ok = QInputDialog.getText(self, "New group", "Group name")
        if ok and name.strip():
            self.add_group(name.strip(), tabs or [tab])

    def add_group(self, name, tabs):
        gid = secrets.token_hex(4)
        self.groups[gid] = {"id": gid, "name": name[:40], "color": GROUP_COLORS[len(self.groups) % len(GROUP_COLORS)],
                            "collapsed": False, "ws": self.workspace}
        for t in tabs:
            self._join(t, gid)
        return gid

    def _toggle_group(self, group):
        group["collapsed"] = not group["collapsed"]
        self.refresh_tabs()

    def _move_to(self, tab, ws):
        if self.app.profile(False, ws) is not self.app.profile(False, tab.workspace):
            copy = self.new_tab(tab.url, activate=False, workspace=ws)      # separate cookies: open afresh there
            copy._title = tab.title
            self.close_tab(tab)
            return
        was = tab is self.current
        tab.workspace, tab.group = ws, None
        if was:
            self.current = None
            left = self.visible_tabs()
            self.activate(left[0]) if left else self.new_tab()
        self.refresh_tabs()
        self.app.save_later()

    def peek(self, url, tab):
        self.peeker.open_(url, Page(self.app, self.profile_for(tab.workspace), self.private, None))

    def focus_page(self):
        if self.current and self.current.view:
            self.current.view.setFocus()

    # workspaces --------------------------------------------------------------------------------
    def set_workspace(self, wid):
        if wid == self.workspace:
            self._rail_check()
            return
        if self.current:
            self.current.capture()
        self.workspace, self.current = wid, None
        mates = self.visible_tabs()
        target = self.last_in.get(wid) or (mates[0] if mates else None)
        self._fill_rail()
        self.activate(target) if target in mates else self.new_tab()

    def _rail_check(self):
        self._fill_rail()

    def _workspace_menu(self):
        if self.private:
            return
        m = QMenu(self)
        for ws in self.app.workspaces:
            a = m.addAction(theme.icon(ws["icon"], self.palette_["muted"], 16), ws["name"], lambda w=ws: self.set_workspace(w["id"]))
            f = a.font()
            f.setBold(ws["id"] == self.workspace)
            a.setFont(f)
        m.addSeparator()
        m.addAction("Edit this workspace…", lambda: self._workspace_options(self.app.workspace(self.workspace)))
        m.addAction("New workspace…", lambda: self.run("new_workspace"))
        m.exec(self.ws_button.mapToGlobal(QPoint(0, self.ws_button.height())))

    def _workspace_options(self, ws, fresh=False):
        d = QDialog(self)
        d.setWindowTitle("New workspace" if fresh else "Edit workspace")
        box = QVBoxLayout(d)
        from PySide6.QtWidgets import QDialogButtonBox, QGridLayout, QLineEdit
        name = QLineEdit(ws["name"], placeholderText="Name")
        box.addWidget(name)
        grid, picked, buttons = QGridLayout(), {"icon": ws["icon"]}, []
        for i, icon in enumerate(WORKSPACE_ICONS):
            b = tool(icon, icon.replace("-", " "), lambda n=icon: (picked.update(icon=n), [x.setChecked(x.icon_name == n) for x in buttons]), self.palette_, 18, 38)
            b.setCheckable(True)
            b.setChecked(icon == ws["icon"])
            buttons.append(b)
            grid.addWidget(b, i // 6, i % 6)
        box.addLayout(grid)
        isolated = QCheckBox("Keep separate cookies and logins")
        isolated.setChecked(ws.get("isolated", False))
        isolated.setEnabled(fresh)
        box.addWidget(isolated)
        box.addWidget(QLabel("Lets you stay signed in to a second account here." if fresh else "This can only be chosen when a workspace is created.", objectName="muted"))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        if not fresh and ws["id"] != "main":
            rm = bb.addButton("Delete workspace", QDialogButtonBox.ButtonRole.DestructiveRole)
            rm.setObjectName("danger")
            rm.clicked.connect(lambda: (d.reject(), self._delete_workspace(ws)))
        box.addWidget(bb)
        if d.exec() == QDialog.DialogCode.Accepted and name.text().strip():
            ws.update(name=name.text().strip()[:40], icon=picked["icon"], isolated=isolated.isChecked())
            if fresh:
                self.app.workspaces.append(ws)
            self.app.workspaces_changed()
            if fresh:
                self.set_workspace(ws["id"])

    def _delete_workspace(self, ws):
        n = sum(t.workspace == ws["id"] for w in self.app.windows for t in w.tabs)
        extra = " Its separate cookies and logins will be deleted too." if ws.get("isolated") else ""
        if QMessageBox.question(self, "Delete workspace", f"Delete “{ws['name']}” and close its {n} tab(s)?{extra}") == QMessageBox.StandardButton.Yes:
            self.app.delete_workspace(ws)

    # toolbar state -------------------------------------------------------------------------------
    def _refresh_toolbar(self):
        t, p = self.current, self.palette_
        if not t:
            return
        self.b_back.setEnabled(t.can_back)
        self.b_forward.setEnabled(t.can_forward)
        for b in (self.b_back, self.b_forward):
            b.setIcon(theme.icon(b.icon_name, p["text"] if b.isEnabled() else theme.mix(p["muted"], p["a"], 0.55), 18))
        want = "x" if t.loading else "rotate-cw"
        if self.b_reload.icon_name != want:
            self.b_reload.icon_name = want
            self.b_reload.setIcon(theme.icon(want, p["text"], 18))
            self.b_reload.setToolTip("Stop" if t.loading else "Reload")
        web, secure = t.url.startswith("http"), t.url.startswith("https://")
        self.site_action.setIcon(theme.icon("search" if t.url.startswith("khoj://newtab") else "lock" if secure else "lock-open" if web else "info",
                                            p["warn"] if web and not secure else p["muted"], 16))
        if "shield" in self.optional:
            b, on = self.optional["shield"], web and self.app.shields.enabled_for(t.host)
            n = self.app.shields.page_counts[t.host] if web else 0
            b.setText(f" {n}" if on else "")
            b.setIcon(theme.icon("shield" if on or not web else "shield-off", p["accent_text"] if on else p["muted"], 18))
        if "star" in self.optional:
            marked = bool(web and self.app.store.bookmark(t.url))
            self.optional["star"].setIcon(theme.icon("star-filled" if marked else "star", p["accent_text"] if marked else p["text"], 18))
            self.optional["star"].setToolTip("Edit this bookmark" if marked else f"Bookmark this page  {shortcut(self.app.settings, 'bookmark')}")

    def _downloads_changed(self):
        b = self.optional.get("downloads")
        if b:
            f = self.app.downloads.progress()
            b.setIcon(theme.icon("download", self.palette_["text"] if f is None else self.palette_["accent_text"], 18))
            b.setToolTip("Downloads" if f is None else f"Downloading, {f:.0%}")

    def refresh_bookmarks(self):
        show = self.app.settings["layout.bookmarks_bar"] and not self._chrome_hidden and bool(self.app.store.one("SELECT 1 FROM bookmarks LIMIT 1"))
        self.marks.setVisible(show)
        while self.marks_row.count():
            w = self.marks_row.takeAt(0).widget()
            if w:
                w.deleteLater()
        if not show:
            return
        store = self.app.store
        space, used = max(120, self.width() - (0 if self.narrow or self.app.settings["layout.compact"] else self.side_width) - 100), 0
        entries = [(b, None) for b in store.bookmarks() if not b["folder"]] + [(None, f) for f in store.folder_paths() if "/" not in f]
        rest = []
        for mark, folder in entries:
            btn = QPushButton(" " + short(mark["title"] if mark else folder, 22).replace("&", "&&"), objectName="mark")        # the space keeps the icon at a distance
            if mark:
                btn.setIcon(theme.legible(self.app.icon_cache.get(host_of(mark["url"])), self.palette_["dark"]) or theme.icon("globe", self.palette_["muted"], 16))
                if not self.private:
                    self.app.fetch_icon(mark["url"])
                btn.setToolTip(plain(mark["url"]))
                btn.clicked.connect(lambda _=False, u=mark["url"]: self.open_url(u))
                btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                btn.customContextMenuRequested.connect(lambda at, b=btn, m=mark: self.mark_menu(m, b.mapToGlobal(at)))
            else:
                btn.setIcon(theme.icon("folder", store.folder_color(folder) or self.palette_["muted"], 16))
                self.folder_menu(btn, folder)
            btn.setParent(self.marks)
            btn.ensurePolished()        # before that its size is a guess
            used += btn.sizeHint().width() + 2
            if used > space:
                btn.deleteLater()
                rest.append((mark, folder))
            else:
                self.marks_row.addWidget(btn)
        if rest:
            more = QPushButton("More", objectName="mark")
            menu = QMenu(more)
            for mark, folder in rest[:80]:
                if mark:
                    menu.addAction(mark["title"][:60].replace("&", "&&"), lambda u=mark["url"]: self.open_url(u))
                else:
                    menu.addAction(theme.icon("folder", self.palette_["muted"], 16), folder.replace("&", "&&"), lambda: self.run("bookmarks"))
            more.setMenu(menu)
            self.marks_row.addWidget(more)
        self.marks_row.addStretch()

    def _site_panel(self):
        if self.current:
            panel = SitePanel(self, self.current)
            panel.adjustSize()
            panel.move(self.address.mapToGlobal(QPoint(0, self.address.height() + 6)))
            panel.show()

    def _reload_or_stop(self):
        self.current.view.stop() if self.current.loading else self.run("reload")

    def _history_menu(self, button, forward):
        h, m = self.current.page.history(), QMenu(self)
        items = h.forwardItems(12) if forward else list(reversed(h.backItems(12)))
        for item in items:
            m.addAction(item.title() or item.url().toString(), lambda i=item: h.goToItem(i))
        if items:
            m.exec(button.mapToGlobal(QPoint(0, button.height())))

    def _main_menu(self):
        m = QMenu(self)
        s = self.app.settings

        def add(menu, *ids):
            for cid in ids:
                if cid is None:
                    menu.addSeparator()
                    continue
                _, title, _, icon = BY_ID[cid]
                a = menu.addAction(theme.icon(icon, self.palette_["muted"], 16), title, lambda c=cid: self.run(c))
                key = shortcut(s, cid)
                if key:
                    a.setText(f"{title}\t{key}")
        add(m, "new_tab", "new_window", "private_window", *(["merge_windows"] if len(self.app.windows) > 1 else []), "reopen_tab", None, "palette", "find", "print", None)
        add(m.addMenu("Page"), "reader", "translate", "pip", "screenshot", "zap", "site_css", None, "save_page", "save_pdf", "copy_link", "read_later",
            None, "zoom_in", "zoom_out", "zoom_reset", "fullscreen")
        add(m.addMenu("Tabs and groups"), "tabs", "group_by_site", "collapse_groups", "close_duplicates", "sleep_others", None, "save_session", "bookmark_all")
        add(m.addMenu("Layout"), "toggle_layout", "toggle_sidebar", "bookmarks_bar", "split", "split_add", "split_layout")
        add(m.addMenu("Tools"), "tasks", "devtools", "view_source", "extensions", "flags", "profiles")
        add(m, None, "bookmarks", "history", "downloads", "reading", "passwords", None, "privacy", "security", "clear_data", None, "settings", "about", "quit")
        m.exec(self.b_menu.mapToGlobal(QPoint(self.b_menu.width() - m.sizeHint().width(), self.b_menu.height() + 4)))

    # messages -------------------------------------------------------------------------------------
    def toast(self, text, action="", fn=None):
        self.toaster.say(text, action, fn)

    def infobar(self, icon, text, buttons, on_close=None):
        bar = InfoBar(self.palette_, icon, text, buttons, on_close)
        while self.bars.count() >= 3:
            self.bars.itemAt(0).widget().dismiss()
            self.bars.takeAt(0)
        self.bars.addWidget(bar)
        motion.appear(bar, 0)
        return bar

    def ask_permission(self, tab, permission):
        kind = permission.permissionType()
        if kind == QWebEnginePermission.PermissionType.MouseLock:
            permission.grant()
            return
        if kind not in PERMISSIONS:
            permission.deny()
            return
        if tab and tab.left[0] == host_of(permission.origin().toString()) and time.time() - tab.left[1] < 3:
            permission.deny()
            permission.reset()
            return
        key = (permission.origin().toString(), kind)
        if any(getattr(self.bars.itemAt(i).widget(), "asks", None) == key for i in range(self.bars.count())):
            return
        bar = self.infobar("bell" if kind == QWebEnginePermission.PermissionType.Notifications else "shield-alert",
                           f"{ascii_host(permission.origin())} wants to {PERMISSIONS[kind]}",
                           [("Allow", permission.grant), ("Block", permission.deny)])
        bar.asks = key
        self._tie(bar, tab)

    def _tie(self, bar, tab):
        """Show a question only with the tab that asked, and drop it when that tab leaves the site."""
        bar.tab = tab
        if tab:
            bar.setVisible(tab in self.shown_tabs)
            host = tab.host

            def moved(_):
                if shiboken6.isValid(bar) and tab.host != host:
                    bar.dismiss()
            tab.url_changed.connect(moved)

    def ask_outside(self, tab, url):
        """A link meant for another program, such as mailto: or zoommtg:."""
        what = url.scheme()
        if any(getattr(self.bars.itemAt(i).widget(), "asks", None) == what for i in range(self.bars.count())):
            return
        open_ = lambda: QDesktopServices.openUrl(url)
        if tab.host and self.app.store.site(tab.host, "opens_" + what):
            open_()
            return
        buttons = [("Open", open_)]
        if tab.host and not self.private:
            buttons.append(("Always from this site", lambda: (self.app.store.set_site(tab.host, "opens_" + what, True), open_())))
        bar = self.infobar("external-link", f"{ascii_host(tab.url) or 'This page'} wants to open another program for a “{what}” link", buttons)
        bar.asks = what
        self._tie(bar, tab)

    def offer_password(self, tab, origin, user, password):
        vault = self.app.vault
        if not vault.ready or self.app.store.site(host_of(origin), "never_save"):
            return
        old = next((x for x in vault.logins(origin) if x["username"] == user), None)
        if old and old["password"] == password:
            return
        who = f" for {user}" if user else ""
        self.infobar("key-round", f"{'Update' if old else 'Save'} the password{who} on {host_of(origin)}?",
                     [("Update" if old else "Save", lambda: (vault.save(origin, user, password), self.toast("Password saved"))),
                      ("Never here", lambda: self.app.store.set_site(host_of(origin), "never_save", True))])

    def authenticate(self, title, auth):
        d = LoginDialog(self, title)
        if d.exec() == QDialog.DialogCode.Accepted:
            auth.setUser(d.user.text())
            auth.setPassword(d.password.text())

    def share_screen(self, tab, request):
        d = SharePicker(self, f"{tab.host} wants to see your screen", request)
        if d.exec() == QDialog.DialogCode.Accepted and d.choice():
            kind, index = d.choice()
            request.selectScreen(index) if kind == "screen" else request.selectWindow(index)
        else:
            request.cancel()

    def ask_file_access(self, tab, request):
        write = bool(request.accessFlags() & request.AccessFlag.Write)
        name = request.filePath().toLocalFile() or request.filePath().toString()
        self.infobar("folder", f"{ascii_host(request.origin())} wants to {'change' if write else 'read'} {name}",
                     [("Allow", request.accept), ("Block", request.reject)], on_close=request.reject)

    def page_fullscreen(self, tab, request):
        request.accept()
        self.set_chrome_hidden(request.toggleOn())
        if request.toggleOn():
            self._was_max = self.isMaximized()
            self.showFullScreen()
            self.toast(f"{ascii_host(tab.url)} is now full screen. Press Esc to leave.")
        else:
            self.showMaximized() if getattr(self, "_was_max", False) else self.showNormal()

    def set_chrome_hidden(self, hidden):
        self._chrome_hidden = hidden
        vertical = self.app.settings["layout.tabs"] == "vertical"
        self.toolbar.setVisible(not hidden)
        self.titlebar.setVisible(not hidden and not vertical)
        self.side.setVisible(not hidden and not self.app.settings["layout.compact"] and not self.narrow and self.side_width > 1)
        self.refresh_bookmarks()
        if hidden:
            self.content_wrap.setContentsMargins(0, 0, 0, 0)
        else:
            self.layout_chrome()

    # context menu on pages ----------------------------------------------------------------------------
    def page_menu(self, tab, data, at):
        m, view = QMenu(self), tab.view
        M = QWebEngineContextMenuRequest.MediaType
        act = lambda name, a: m.addAction(name, lambda: view.page().triggerAction(a))
        link, sel = data.linkUrl().toString(), data.selectedText().strip()
        for word in data.spellCheckerSuggestions()[:5]:
            m.addAction(word, lambda w=word: view.page().replaceMisspelledWord(w))
        if data.spellCheckerSuggestions():
            m.addSeparator()
        if link:
            m.addAction("Open link in new tab", lambda: self.new_tab(link, after=tab, activate=False))
            m.addAction("Open link in split view", lambda: self.open_split(self.new_tab(link, after=tab, activate=False)))
            m.addAction("Peek at link", lambda: self.peek(link, tab))
            if not self.private:
                m.addAction("Open link in private window", lambda: self.app.open_window(private=True, url=link))
            act("Copy link", Action.CopyLinkToClipboard)
            m.addAction("Copy clean link", lambda: QGuiApplication.clipboard().setText(self.app.shields.clean_link(link)))
            act("Save link as…", Action.DownloadLinkToDisk)
            m.addAction("Add link to reading list", lambda: self._read_later(link, data.linkText()))
            m.addSeparator()
        if data.mediaType() == M.MediaTypeImage:
            m.addAction("Open image in new tab", lambda: self.new_tab(data.mediaUrl().toString(), after=tab))
            act("Save image as…", Action.DownloadImageToDisk)
            act("Copy image", Action.CopyImageToClipboard)
            m.addSeparator()
        elif data.mediaType() in (M.MediaTypeVideo, M.MediaTypeAudio):
            act("Play or pause", Action.ToggleMediaPlayPause)
            act("Loop", Action.ToggleMediaLoop)
            m.addAction("Picture in picture", lambda: self.run("pip"))
            act("Save media as…", Action.DownloadMediaToDisk)
            m.addSeparator()
        if data.isContentEditable():
            for name, a in (("Undo", Action.Undo), ("Cut", Action.Cut), ("Copy", Action.Copy), ("Paste", Action.Paste),
                            ("Paste as plain text", Action.PasteAndMatchStyle), ("Select all", Action.SelectAll)):
                act(name, a)
            m.addSeparator()
        elif sel:
            act("Copy", Action.Copy)
        if sel:
            short = sel[:28] + ("…" if len(sel) > 28 else "")
            engine = self.app.settings.engine()
            m.addAction(f"Search {engine['name'] if engine else 'the web'} for “{short.replace('&', '&&')}”",
                        lambda: self.new_tab(self.app.settings.search_url(sel), after=tab))
            m.addAction("Ask the assistant about this", lambda: self.ask(f"Explain this:\n\n{sel}"))
            m.addAction("Save selection to notes", lambda: self._note(sel, tab.url))
            m.addSeparator()
        if not link and not sel and not data.isContentEditable():
            for cid in ("back", "forward", "reload"):
                m.addAction(BY_ID[cid][1], lambda c=cid: self.run(c))
            m.addSeparator()
            for cid in ("reader", "read_aloud", "translate", "read_later", "save_page", "full_screenshot", "print", "zap"):
                m.addAction(BY_ID[cid][1], lambda c=cid: self.run(c))
            m.addSeparator()
        m.addAction("View page source", lambda: self.run("view_source"))
        m.addAction("Inspect", lambda: (self.run("devtools"), view.page().triggerAction(Action.InspectElement)))
        m.exec(at)

    def _note(self, text, url):
        self.app.store.run("INSERT INTO notes(body,url,updated) VALUES(?,?,?)", text, url, time.time())
        self.app.push("notes")
        self.toast("Saved to notes")

    def _read_later(self, url, title):
        self.app.store.run("INSERT OR REPLACE INTO reading(url,title,added,done) VALUES(?,?,?,0)", url, title or url, time.time())
        self.app.push("reading")
        self.toast("Added to reading list", "Open list", lambda: self.run("reading"))

    def ask(self, text):
        self.app.pending_question = text
        if not (self.dock.isVisible() and self.dock.key == "assistant"):
            self.run("assistant")
        self.app.push("assistant")

    # commands --------------------------------------------------------------------------------------------
    def bind_keys(self):
        for s in getattr(self, "_shortcuts", []):
            s.setEnabled(False)
            s.deleteLater()
        self._shortcuts = []

        def bind(key, fn):
            if key:
                s = QShortcut(QKeySequence(key), self)
                s.activated.connect(fn)
                self._shortcuts.append(s)
        taken = set()
        for c in COMMANDS:
            key = shortcut(self.app.settings, c[0])
            taken.add(QKeySequence(key).toString())
            bind(key, lambda cid=c[0]: self.run(cid))
        for cid, keys in ALIASES.items():
            for k in keys:
                if QKeySequence(k).toString() not in taken:
                    bind(k, lambda c=cid: self.run(c))
        for i in range(1, 10):
            bind(f"Ctrl+{i}", lambda n=i: self._nth(n))

    def _nth(self, n):
        mates = self.strip_order()
        if mates:
            self.activate(mates[-1] if n == 9 else mates[min(n, len(mates)) - 1])

    def strip_order(self):
        mates = self.visible_tabs()
        return [t for t in mates if t.pinned] + [t for k, t in self.strip._ordered() if k == "tab"]

    def run(self, cid):
        if cid in PAGES:
            self.open_page(cid)
        else:
            getattr(self, f"cmd_{cid}")()

    def open_url(self, url, typed=False, new=False):
        blank = self.current and self.current.url.startswith("khoj://newtab")
        if new and not blank or not self.current:
            self.new_tab(url, after=self.current)
        else:
            self.current.load(url, typed)
            self.focus_page()
            self.address.set_url(url)

    def open_row(self, row, modifiers=Qt.KeyboardModifier.NoModifier):
        if row.get("tab") in self.tabs and row.get("tab"):
            self.activate(row["tab"])
        elif row.get("command"):
            self.run(row["command"])
        elif row.get("copy"):
            QGuiApplication.clipboard().setText(row["copy"])
            self.toast("Copied")
        elif row.get("url"):
            self.open_url(row["url"], row.get("typed", False), bool(modifiers & Qt.KeyboardModifier.AltModifier))

    def open_page(self, name, fragment=""):
        url = f"khoj://{name}"
        found = next((t for t in self.visible_tabs() if t.url.split("#")[0].rstrip("/") == url), None)
        if found:
            self.activate(found)
            if fragment:
                found.load(f"{url}/#{fragment}")
        else:
            self.open_url(url + (f"/#{fragment}" if fragment else ""), new=True)

    def dock_toggle(self, key, title, url):
        if self.dock.isHidden() or self.dock.key != key:
            self.veil.cover(self.body_rect())
        self.dock.toggle(key, title, url)
        if self.dock.isVisible() and self.outer.sizes()[1] < 300:
            self.outer.setSizes([self.outer.width() - 400, 400])
        self._rail_state()
        QTimer.singleShot(0, self._place_floating)

    @property
    def view(self):
        return self.current.view if self.current else None

    def _cycle(self, step):
        mates = self.strip_order()
        if len(mates) > 1:
            self.activate(mates[(mates.index(self.current) + step) % len(mates)])

    def _cycle_workspace(self, step):
        ids = [w["id"] for w in self.app.workspaces]
        if not self.private and len(ids) > 1:
            self.set_workspace(ids[(ids.index(self.workspace) + step) % len(ids)])

    def _zoom(self, step):
        steps = [25, 33, 50, 67, 75, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400, 500]
        now = round(self.view.zoomFactor() * 100)
        base = self.app.settings["web.zoom"]
        value = base if not step else next((z for z in (steps if step > 0 else reversed(steps)) if (z - now) * step > 0), now)
        if self.current.host and not self.private:
            self.app.store.set_site(self.current.host, "zoom", None if value == base else value)
        self.view.setZoomFactor(value / 100)
        self.toast(f"Zoom {value}%")

    def js(self, code, callback=None):
        self.current.page.runJavaScript(code, WORLD, callback or (lambda _: None))

    def _is_web(self):
        if self.current and self.current.url.startswith("http"):
            return True
        self.toast("That only works on web pages")
        return False

    cmd_palette = lambda self: self.palette_box.open_()
    cmd_new_window = lambda self: self.app.open_window()
    cmd_private_window = lambda self: self.app.open_window(private=True)
    cmd_close_tab = lambda self: self.close_tab(self.current)
    cmd_next_tab = lambda self: self._cycle(1)
    cmd_prev_tab = lambda self: self._cycle(-1)
    cmd_duplicate_tab = lambda self: self.new_tab(self.current.url, after=self.current)
    cmd_pin_tab = lambda self: self._pin(self.current)
    cmd_mute_tab = lambda self: self._mute(self.current)
    cmd_back = lambda self: self.current.back()
    cmd_forward = lambda self: self.view.forward()
    cmd_hard_reload = lambda self: self.current.page.triggerAction(Action.ReloadAndBypassCache)
    cmd_home = lambda self: self.current.load("khoj://newtab")
    cmd_address = lambda self: (self.address.setFocus(), self.address.selectAll())
    cmd_find = lambda self: self.finder.open_()
    cmd_zoom_in = lambda self: self._zoom(1)
    cmd_zoom_out = lambda self: self._zoom(-1)
    cmd_zoom_reset = lambda self: self._zoom(0)
    cmd_next_workspace = lambda self: self._cycle_workspace(1)
    cmd_prev_workspace = lambda self: self._cycle_workspace(-1)
    cmd_assistant = lambda self: self.dock_toggle("assistant", "Assistant", "khoj://assistant")
    cmd_notes = lambda self: self.dock_toggle("notes", "Notes", "khoj://notes")
    cmd_clear_data = lambda self: self.open_page("privacy", "clear")
    cmd_quit = lambda self: self.app.quit()

    def cmd_reload(self):
        if self.current.notice and self.current.notice.isVisible():
            self.current._retry(self.current.url)
        else:
            self.view.reload()

    def cmd_new_tab(self):
        if self.app.settings["layout.new_tab"] == "palette":
            self.palette_box.open_(fresh=True)
        else:
            self.new_tab()

    def cmd_reopen_tab(self):
        if not self.closed:
            self.toast("No recently closed tabs")
            return
        d, index = self.closed.pop()
        t = self.new_tab(d["url"], workspace=d["ws"] if self.app.workspace(d["ws"]) else self.workspace)
        t.pinned, t.group = d["pinned"], d["group"] if d["group"] in self.groups else None
        self.tabs.remove(t)
        self.tabs.insert(min(index, len(self.tabs)), t)
        self.refresh_tabs()

    def cmd_sleep_others(self):
        n = sum(t.sleep() for t in self.tabs if t not in self.shown_tabs)
        self.toast(f"{n} tab{'s' if n != 1 else ''} put to sleep")

    def cmd_fullscreen(self):
        if self.isFullScreen():
            self.showMaximized() if getattr(self, "_was_max", False) else self.showNormal()
            self.set_chrome_hidden(False)
        else:
            self._was_max = self.isMaximized()
            self.set_chrome_hidden(True)
            self.showFullScreen()

    def cmd_reader(self):
        if not self._is_web():
            return
        import json
        opts = json.dumps({"dark": self.palette_["dark"], "saved": self.app.store.kv("reader", {})})
        src = "".join((theme.ASSETS / "scripts" / f).read_text("utf8") + "\n" for f in ("Readability.js", "reader.js"))
        self.js(src.rstrip().removesuffix(";") + f"({opts})", lambda r: self.toast("No article found on this page") if r == "none" else None)

    def cmd_translate(self):
        if self._is_web():
            self.new_tab(services.translate_url(self.current.url), after=self.current)

    def cmd_pip(self):
        self.js("(()=>{const v=[...document.querySelectorAll('video')].sort((a,b)=>b.offsetWidth*b.offsetHeight-a.offsetWidth*a.offsetHeight)[0];"
                "if(!v)return 'none';document.pictureInPictureElement?document.exitPictureInPicture():v.requestPictureInPicture();return 'ok'})()",
                lambda r: self.toast("No video on this page") if r == "none" else None)

    def cmd_screenshot(self):
        QGuiApplication.clipboard().setPixmap(self.view.grab())
        self.toast("Screenshot copied", "Save…", self._save_shot)

    def _save_shot(self):
        px = QGuiApplication.clipboard().pixmap()
        name, _ = QFileDialog.getSaveFileName(self, "Save screenshot", str(Path(self.app.settings["downloads.dir"]) / "screenshot.png"), "PNG (*.png)")
        if name:
            px.save(name)

    def cmd_copy_link(self):
        QGuiApplication.clipboard().setText(self.current.url)
        self.toast("Address copied")

    def cmd_zap(self):
        if self._is_web():
            self.js("window.__khoj?.zap()")
            self.toast("Click anything to hide it. Esc cancels.")

    def cmd_site_css(self):
        if self._is_web():
            StyleEditor(self, self.current).open()

    def cmd_read_later(self):
        if self._is_web():
            self._read_later(self.current.url, self.current.title)

    def cmd_save_page(self):
        self.current.page.triggerAction(Action.SavePage)

    def cmd_save_pdf(self):
        safe = "".join(c for c in self.current.title if c not in '\\/:*?"<>|')[:80] or "page"
        name, _ = QFileDialog.getSaveFileName(self, "Save as PDF", str(Path(self.app.settings["downloads.dir"]) / f"{safe}.pdf"), "PDF (*.pdf)")
        if name:
            page = self.current.page
            page.pdfPrintingFinished.connect(lambda path, ok: self.toast("PDF saved" if ok else "Could not save the PDF"), Qt.ConnectionType.SingleShotConnection)
            page.printToPdf(name)

    def cmd_print(self):
        if self.current.edge:
            self.view.print()
            return
        self._printer = QPrinter()
        if QPrintDialog(self._printer, self).exec() == QDialog.DialogCode.Accepted:
            self.view.print(self._printer)

    def cmd_view_source(self):
        if self._is_web():
            self.new_tab("view-source:" + self.current.url, after=self.current)

    def cmd_devtools(self):
        page = self.current.page
        if self.current.edge:
            page.devTools()
            return
        old = page.devToolsPage()
        if old:
            old.parent().close()
            return
        v = QWebEngineView()
        v.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        v.setWindowTitle(f"Developer tools - {self.current.title}")
        v.setWindowIcon(self.windowIcon())
        v.resize(1000, 640)
        v.setPage(QWebEnginePage(self.app.profile(self.private, self.current.workspace), v))
        v.page().setInspectedPage(page)
        v.page().windowCloseRequested.connect(v.close)
        self._tools = v
        v.show()

    def cmd_toggle_sidebar(self):
        s = self.app.settings
        s.set("layout.compact", not s["layout.compact"])
        if s["layout.compact"]:
            self.toast("Sidebar hidden. Move the pointer to the window edge to see it.")

    def cmd_toggle_layout(self):
        s = self.app.settings
        s.set("layout.tabs", "horizontal" if s["layout.tabs"] == "vertical" else "vertical")

    def cmd_bookmarks_bar(self):
        s = self.app.settings
        s.set("layout.bookmarks_bar", not s["layout.bookmarks_bar"])
        if s["layout.bookmarks_bar"] and self.marks.isHidden():
            self.toast("The bar shows up as soon as you save a bookmark")

    def cmd_new_workspace(self):
        if not self.private:
            self._workspace_options({"id": secrets.token_hex(4), "name": "", "icon": "briefcase", "isolated": False}, fresh=True)

    # session ------------------------------------------------------------------------------------------------
    def state(self):
        return {"tabs": [t.to_dict() for t in self.tabs if t.url], "ws": self.workspace, "groups": self.groups, "splits": self.splits,
                "at": self.tabs.index(self.current) if self.current in self.tabs else 0,
                "max": self.isMaximized(), "size": [self.normalGeometry().width(), self.normalGeometry().height()]}

    def _restore(self, state):
        self.groups, self.splits = state.get("groups", {}), dict(state.get("splits", {}))
        for d in state["tabs"]:
            t = Tab(self.app, self, d["url"], d.get("title", ""), d.get("pinned", False), d.get("group"), d.get("ws", "main"))
            if not self.app.workspace(t.workspace):
                t.workspace = "main"
            t.split, t.name = d.get("split"), d.get("name", "")
            t.changed.connect(self._tab_changed)
            t.url_changed.connect(lambda _: self.app.save_later())
            self.tabs.append(t)
        size = state.get("size")
        if size and size[0] > 400:
            self.resize(*size)
        if self.tabs:
            target = self.tabs[min(state.get("at", 0), len(self.tabs) - 1)]
            self.workspace = target.workspace
            self.activate(target)
