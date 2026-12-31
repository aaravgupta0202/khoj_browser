"""Split view: up to four tabs side by side. A split belongs to its tabs, so it is still there after a look at another tab."""
import uuid

import shiboken6
from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSplitter, QWidget

from .edge import EdgeView, take_keyboard

LAYOUTS = ("columns", "grid", "rows")
MAX = 4


class Tiles(QSplitter):
    """A column of rows; each row holds panes. Hidden tabs' panes wait, hidden, wherever they were last shown."""
    def __init__(self):
        super().__init__(Qt.Orientation.Vertical)
        self.setHandleWidth(8)
        self.setChildrenCollapsible(False)
        self.rows = []
        for _ in range(MAX):
            row = QSplitter(Qt.Orientation.Horizontal)
            row.setHandleWidth(8)
            row.setChildrenCollapsible(False)
            row.hide()
            self.addWidget(row)
            self.rows.append(row)
        self.shown, self.arranging, self.warming = None, False, set()
        self.stage = QWidget()      # where tabs wait until they are first shown
        self.stage.hide()

    def arrange(self, panes, layout):
        """Pages must not see the sizes in between, so views are only resized once everything is in place."""
        self.arranging = True
        try:
            self._arrange(panes, layout)
            for s in (self, *self.rows):
                s.refresh()
        finally:
            self.arranging = False
        for pane in panes:
            pane.fit()

    def _arrange(self, panes, layout):
        n = len(panes)
        if layout == "rows":
            plan = [[p] for p in panes]
        elif layout == "grid" and n > 2:
            plan = [panes[:2], panes[2:]]
        else:
            plan = [panes]
        for i, row in enumerate(self.rows):
            wanted = plan[i] if i < len(plan) else []
            for k, pane in enumerate(wanted):
                if row.indexOf(pane) != k:
                    row.insertWidget(k, pane)
        for i, row in enumerate(self.rows):
            wanted = plan[i] if i < len(plan) else []
            for k in range(row.count()):
                row.widget(k).setVisible(row.widget(k) in wanted)
            row.setVisible(bool(wanted))
        key = (layout, [[id(p) for p in r] for r in plan])
        if key != self.shown:       # a new arrangement starts with equal shares; dragged sizes last until it changes
            self.shown = key
            self.setSizes([1000 if i < len(plan) else 0 for i in range(MAX)])
            for i, r in enumerate(plan):
                self.rows[i].setSizes([1000 if self.rows[i].widget(k) in r else 0 for k in range(self.rows[i].count())])


    def warm(self, pane, page):
        """Load a background tab at its real size. The engine gives a hidden page no size at all, so the pane counts
        as shown, underneath everything, until its page has arrived."""
        if pane.parentWidget() is not self.stage or not self.window().isVisible():
            return
        window = self.window()
        if self.stage.parentWidget() is not window:
            self.stage.setParent(window)
        self.stage.setGeometry(QRect(self.mapTo(window, QPoint(0, 0)), self.size()))
        self.stage.lower()
        self.stage.show()
        pane.show()
        self.warming.add(pane)

        def done(*_):
            if pane in self.warming:
                self.warming.discard(pane)
                if shiboken6.isValid(pane) and pane.parentWidget() is self.stage:
                    pane.hide()
                if not self.warming:
                    self.stage.hide()
        page.urlChanged.connect(lambda: QTimer.singleShot(150, done))
        page.loadFinished.connect(done)
        QTimer.singleShot(8000, done)


class DropHint(QWidget):
    """Shows which side of the page a dragged tab will take."""
    def __init__(self, window):
        super().__init__(window)
        self.win, self.side = window, None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def mark(self, rect):
        """Point out where something dragged in from another window will land."""
        self.side = None
        self.setGeometry(rect)
        self.show()
        self.raise_()

    def track(self, global_pos):
        area = self.win.split
        at = area.mapFromGlobal(global_pos)
        if not area.rect().contains(at):
            self.side = None
            self.hide()
            return
        w, h = area.width(), area.height()
        near = {"left": at.x() / w, "right": 1 - at.x() / w, "top": at.y() / h, "bottom": 1 - at.y() / h}
        self.side = min(near, key=near.get)
        r = QRect(area.mapTo(self.win, QPoint(0, 0)), area.size())
        if self.side in ("left", "right"):
            r.setWidth(w // 2)
            if self.side == "right":
                r.translate(w - w // 2, 0)
        else:
            r.setHeight(h // 2)
            if self.side == "bottom":
                r.translate(0, h - h // 2)
        self.setGeometry(r)
        self.show()
        self.raise_()

    def paintEvent(self, e):
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QColor(self.win.palette_["accent"])
        q.setPen(QPen(c, 2))
        c.setAlpha(70)
        q.setBrush(c)
        q.drawRoundedRect(self.rect().adjusted(6, 6, -6, -6), 12, 12)


class SplitMixin:
    """The split-view half of BrowserWindow. `self.splits` maps a split's id to its layout."""
    def mates_of(self, tab):
        """Every tab in the same split as `tab`, in tab order; just the tab itself when it is not in one."""
        if not tab:
            return []
        found = [t for t in self.tabs if t.split and t.split == tab.split and t.workspace == tab.workspace]
        return found if len(found) > 1 else [tab]

    @property
    def shown_tabs(self):
        return self.mates_of(self.current)

    def _tidy_splits(self):
        count = {}
        for t in self.tabs:
            count[t.split] = count.get(t.split, 0) + 1
        for t in self.tabs:
            if t.split and (count[t.split] < 2 or t.split not in self.splits):
                t.split = None
        self.splits = {k: v for k, v in self.splits.items() if count.get(k, 0) > 1}

    def _show_panes(self):
        self._tidy_splits()
        shown = self.shown_tabs
        panes = [t.ensure() for t in shown]
        self.split.arrange(panes, self.splits.get(self.current.split, "columns") if self.current else "columns")
        for t in shown:
            t.pane.set_tile(len(shown) > 1, t is self.current)
        self.corners.sync()

    def open_split(self, tab, side=None):
        """Add `tab` to the current split: at the end, or on one side of the current tab."""
        cur = self.current
        if tab is cur:
            return
        mates = self.shown_tabs
        if tab in mates:
            self.activate(tab)
            return
        if len(mates) >= MAX:
            self.toast(f"A split holds up to {MAX} tabs")
            return
        if tab.workspace != cur.workspace:
            return
        if not cur.split:
            cur.split = uuid.uuid4().hex[:8]
            self.splits[cur.split] = "rows" if side in ("top", "bottom") else "columns"
        elif len(mates) == 3 and self.splits.get(cur.split) == "columns":
            self.splits[cur.split] = "grid"         # four columns are too narrow to read
        self.veil.cover(self.body_rect())
        tab.split, tab.pinned, tab.group = cur.split, cur.pinned, cur.group
        self.tabs.remove(tab)
        self.tabs.insert(self.tabs.index(cur if side else mates[-1]) + (side not in ("left", "top")), tab)
        self._show_panes()
        self.refresh_tabs()
        self.app.save_later()

    def leave_split(self, tab):
        self.veil.cover(self.body_rect())
        tab.split = None
        self._show_panes()
        self.refresh_tabs()
        self.app.save_later()

    def set_split_layout(self, layout):
        if self.current.split in self.splits:
            self.veil.cover(self.body_rect())
            self.splits[self.current.split] = layout
            self._show_panes()
            self.app.save_later()

    def cmd_split(self):
        """Split with the last tab used, or undo the split."""
        if len(self.shown_tabs) > 1:
            self.veil.cover(self.body_rect())
            for t in self.shown_tabs:
                t.split = None
            self._show_panes()
            self.refresh_tabs()
            self.app.save_later()
        else:
            self.cmd_split_add()

    def cmd_split_add(self):
        others = [t for t in self.visible_tabs() if t not in self.shown_tabs and not t.split and not t.pinned]
        self.open_split(max(others, key=lambda t: t.last_active) if others else self.new_tab(activate=False))

    def cmd_split_layout(self):
        if len(self.shown_tabs) < 2:
            self.toast("Open a split first")
            return
        now = self.splits.get(self.current.split, "columns")
        options = LAYOUTS if len(self.shown_tabs) > 2 else ("columns", "rows")
        self.set_split_layout(options[(options.index(now) + 1) % len(options)] if now in options else options[0])

    def cmd_split_focus(self):
        mates = self.shown_tabs
        if len(mates) > 1:
            self.activate(mates[(mates.index(self.current) + 1) % len(mates)])

    def _focus_moved(self, _, now):
        """Clicking into a pane makes it the current tab."""
        if now and now.window() is self and not isinstance(now, EdgeView):
            take_keyboard(self)
        if self._closing or not now or not self.isAncestorOf(now) or len(self.shown_tabs) < 2:
            return
        for t in self.shown_tabs:
            if t is not self.current and t.pane and t.pane.isAncestorOf(now):
                self.activate(t)
                return

    # dragging a tab onto the page ---------------------------------------------------------
    def _drag_split(self, tab, at):
        if tab in self.shown_tabs and len(self.tabs) < 2:
            return
        self.drop_hint.track(at)

    def _drop_split(self, tab, at):
        side = self.drop_hint.side
        self.drop_hint.hide()
        self.drop_hint.side = None
        if not side:
            return
        if tab is self.current:         # pressing a tab selects it, so split with whatever was showing before
            before = max((t for t in self.visible_tabs() if t is not tab and t not in self.shown_tabs), key=lambda t: t.last_active, default=None)
            if not before:
                return
            self.activate(before)
        self.open_split(tab, side)
        self.activate(tab)
