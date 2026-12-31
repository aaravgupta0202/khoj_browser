"""Tabs that travel between windows: by dragging a tab, by dragging a whole window onto another one, or from the menu."""

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QCursor

from .frame import window_below

GRIP = 46       # how far below the top of a window still counts as its tab area when tabs run down the side


class MergeMixin:
    def tab_area(self):
        """Where a tab or window can be dropped to join this window, on screen: its tabs and its toolbar."""
        if self.side.isVisible() and self.side_width > 60:
            r = self.side.rect()
            side = QRect(self.side.mapToGlobal(QPoint(0, 0)), r.size())
        else:
            side = QRect()
        top = QRect(self.mapToGlobal(QPoint(0, 0)), self.size())
        top.setHeight(max(GRIP, self.titlebar.height() if self.titlebar.isVisible() else 0))
        return side, top

    def mates(self):
        return [w for w in self.app.windows if w is not self and w.private == self.private and w.isVisible() and not w.isMinimized()]

    def target_at(self, at, whole=False):
        """The other Khoj window a tab dropped here would join. `whole` accepts its page area as well."""
        w = window_below(self, at, self.mates())
        if w and (any(r.contains(at) for r in w.tab_area()) or whole):
            return w
        return None

    def show_target(self, target):
        old, self._target = getattr(self, "_target", None), target
        if old and old is not target and old in self.app.windows:
            old.drop_hint.hide()
        if target:
            side, top = target.tab_area()
            r = side if not side.isEmpty() else top
            target.drop_hint.mark(QRect(target.mapFromGlobal(r.topLeft()), r.size()))

    def drop_index(self, at):
        """Position among this window's tabs for something dropped at this point."""
        hit = self.strip.hit(self.strip.mapFromGlobal(at).toPointF()) if self.strip.isVisible() else None
        return self.tabs.index(hit[1]) if hit and hit[0] == "tab" else len(self.tabs)

    def take_tabs(self, source, tabs, index=None):
        """Move live tabs here from another window. Their pages keep running: nothing reloads, sound goes on."""
        tabs = [t for t in tabs if t in source.tabs]
        if not tabs or source is self or source.private != self.private:
            return
        everything = len(tabs) == len(source.tabs)
        index = len(self.tabs) if index is None else index
        active = source.current if source.current in tabs else tabs[0]
        for t in tabs:
            source.let_go(t, everything)
        blank = self.current if len(self.tabs) == 1 and self.current and self.current.url.startswith("khoj://newtab") else None
        for n, t in enumerate(tabs):
            t.window = self
            if t.pane:
                t.pane.setParent(self.split.stage)
            for v in (t.view, t.behind):
                if v is not None and hasattr(v, "window_"):
                    v.window_ = self
            if t.group:
                members = [x for x in tabs if x.group == t.group]
                if everything or len(members) > 1:
                    self.groups.setdefault(t.group, source.groups.get(t.group) or self.groups.get(t.group))
                else:
                    t.group = None
            if t.split in source.splits and everything:
                self.splits[t.split] = source.splits[t.split]
            elif t.split and not everything:
                t.split = None
            t.changed.connect(self._tab_changed)
            t.url_changed.connect(lambda _: self.app.save_later())
            self.tabs.insert(index + n, t)
        self.activate(active)
        if blank and blank is not active:
            self.close_tab(blank)
            self.closed = [c for c in self.closed if c[0]["url"] != "khoj://newtab"]
        self.refresh_tabs()
        if everything:
            source.finish_empty()
        else:
            source.refresh_tabs()
        self.raise_()
        self.activateWindow()
        self.app.save_later()

    def let_go(self, tab, everything=False):
        """Forget a tab that goes on living in another window."""
        for bar in [self.bars.itemAt(i).widget() for i in range(self.bars.count())]:
            if bar and bar.tab is tab:
                bar.dismiss()
        tab.changed.disconnect()
        tab.url_changed.disconnect()
        was, near = tab is self.current, [t for t in self.visible_tabs() if t is not tab]
        at = self.visible_tabs().index(tab) if tab in self.visible_tabs() else 0
        self.tabs.remove(tab)
        self.last_in = {k: v for k, v in self.last_in.items() if v is not tab}
        if was:
            self.current = None
            if not everything:
                self.activate(near[min(at, len(near) - 1)]) if near else self.new_tab()

    def finish_empty(self):
        self._closing = True
        self.close()

    def tear_off(self, tabs, at=None):
        """Give these tabs a window of their own."""
        w = self.app.open_window(private=self.private, tabs=(self, tabs), size=self.normalGeometry().size())
        if at:
            w.move(at - QPoint(120, 24))
        return w

    # a tab dragged out of the strip ----------------------------------------------------------------
    def _drag_out(self, tab, at):
        target = self.target_at(at, whole=not self.frameGeometry().contains(at))
        self.show_target(target)
        if target:
            self.drop_hint.hide()
            self.drop_hint.side = None
        else:
            self._drag_split(tab, at)

    def _drop_out(self, tab, at):
        target = getattr(self, "_target", None)
        self.show_target(None)
        if target:
            target.take_tabs(self, [tab], target.drop_index(at))
        elif self.drop_hint.side:
            self._drop_split(tab, at)
        else:
            self.drop_hint.hide()
            if not self.frameGeometry().contains(at):
                if len(self.tabs) > 1:
                    self.tear_off([tab], at)
                else:
                    self.move(at - QPoint(120, 24))

    # a whole window dragged onto another ---------------------------------------------------------------
    def window_moving(self):
        self.show_target(self.target_at(QCursor.pos()))

    def window_dropped(self):
        target = getattr(self, "_target", None)
        self.show_target(None)
        if target:
            target.take_tabs(self, list(self.tabs), target.drop_index(QCursor.pos()))

    # menu -----------------------------------------------------------------------------------------------
    def cmd_merge_windows(self):
        others = [w for w in self.app.windows if w is not self and w.private == self.private]
        for w in others:
            self.take_tabs(w, list(w.tabs))
        self.toast(f"{len(others) + 1} windows are now one" if others else "There is only one window")

    def window_name(self):
        n = len(self.tabs) - 1
        title = (self.current.title if self.current else "Khoj")[:34]
        return f"{title} and {n} more" if n > 0 else title
