"""Keeping things together: tab groups that can be saved, picking several tabs at once, saved sessions, bookmark folders."""
import secrets
import time

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QPushButton, QVBoxLayout

from ..core.guard import plain
from ..core.store import host_of
from . import theme
from .tabstrip import GROUP_COLORS

COLOR_NAMES = ("Violet", "Blue", "Green", "Amber", "Red", "Pink", "Grey")


def dot(color, size=14):
    px = QPixmap(size * 2, size * 2)
    px.fill(Qt.GlobalColor.transparent)
    q = QPainter(px)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.setPen(Qt.PenStyle.NoPen)
    q.setBrush(QColor(color))
    q.drawEllipse(px.rect().adjusted(4, 4, -4, -4))
    q.end()
    px.setDevicePixelRatio(2)
    return QIcon(px)


def site_name(host):
    """'docs.google.com' -> 'Google'"""
    parts = [p for p in host.split(".") if p]
    if len(parts) > 2 and len(parts[-1]) == 2 and len(parts[-2]) <= 3:
        parts = parts[:-1]
    name = parts[-2] if len(parts) > 1 else host
    return name[:1].upper() + name[1:]


class BookmarkCard(QFrame):
    """Shown when a page is bookmarked: name it, file it, tag it, or take it back."""
    def __init__(self, window, mark, fresh):
        super().__init__(window, Qt.WindowType.Popup)
        self.setObjectName("popup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.win, self.mark, self.gone = window, mark, False
        self.setFixedWidth(320)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(9)
        box.addWidget(QLabel("Bookmark added" if fresh else "Edit bookmark", objectName="title"))
        self.name, self.tags, self.folder = QLineEdit(mark["title"]), QLineEdit(mark["tags"]), QComboBox()
        self.name.setAccessibleName("Name")
        self.name.setCursorPosition(0)
        self.tags.setPlaceholderText("Tags, separated by commas")
        self.folder.setEditable(True)
        self.folder.setAccessibleName("Folder")
        self.folder.lineEdit().setPlaceholderText("Folder. Type a new name to create one")
        self.folder.addItems(["", *window.app.store.folder_paths()])
        self.folder.setCurrentText(mark["folder"])
        for w in (self.name, self.folder, self.tags):
            box.addWidget(w)
        row = QHBoxLayout()
        remove, done = QPushButton("Remove"), QPushButton("Done", objectName="primary")
        remove.clicked.connect(self._remove)
        done.clicked.connect(self.close)
        row.addWidget(remove)
        row.addStretch()
        row.addWidget(done)
        box.addLayout(row)
        self.name.returnPressed.connect(self.close)
        self.tags.returnPressed.connect(self.close)

    def _remove(self):
        self.gone = True
        self.win.app.store.run("DELETE FROM bookmarks WHERE id=?", self.mark["id"])
        self.close()

    def closeEvent(self, e):
        if not self.gone:
            self.win.app.store.edit_bookmark(self.mark["id"], self.mark["url"], self.name.text(), self.folder.currentText(), self.tags.text())
        self.win.app.push("bookmarks")
        self.win.app.bookmarks_changed()
        super().closeEvent(e)


class CollectMixin:
    # tab groups --------------------------------------------------------------------------------
    def members(self, group):
        return [t for t in self.tabs if t.group == group["id"]]

    def group_menu(self, group, at):
        members, m = self.members(group), QMenu(self)
        add = lambda name, fn, icon: m.addAction(theme.icon(icon, self.palette_["muted"], 16), name, fn)
        add("New tab in this group", lambda: self._tab_in(group), "plus")
        add("Rename…", lambda: self._rename_group(group), "pencil")
        colors = m.addMenu(dot(group["color"]), "Colour")
        for name, value in zip(COLOR_NAMES, GROUP_COLORS):
            colors.addAction(dot(value), name, lambda v=value: self._set_group(group, color=v))
        add("Expand" if group.get("collapsed") else "Collapse", lambda: self._toggle_group(group), "chevron-down")
        m.addSeparator()
        if not self.private:
            add("Save and close", lambda: self.save_group(group, close=True), "save")
            add("Bookmark all in a folder", lambda: self.bookmark_tabs(members, group["name"]), "bookmark")
            add("Move to new window", lambda: self._group_out(group), "external-link")
        add("Ungroup", lambda: [self._join(t, None) for t in members], "ungroup")
        add("Close group", lambda: [self.close_tab(t) for t in members], "x")
        m.exec(at)

    def _set_group(self, group, **values):
        group.update(values)
        self.refresh_tabs()
        self.app.save_later()

    def _rename_group(self, group):
        name, ok = QInputDialog.getText(self, "Rename group", "Group name", text=group["name"])
        if ok and name.strip():
            self._set_group(group, name=name.strip()[:40])

    def _tab_in(self, group):
        t = self.new_tab()
        self._join(t, group["id"])

    def _group_out(self, group):
        members = self.members(group)
        state = {"tabs": [t.to_dict() for t in members], "groups": {group["id"]: dict(group, collapsed=False)}, "ws": group["ws"], "at": 0}
        self.app.open_window(state=state)
        for t in members:
            self.close_tab(t)

    def save_group(self, group, close=False):
        """Keep a group for later. Saving a group again under the same name replaces the earlier copy."""
        tabs = [{"url": t.url, "title": t.title} for t in self.members(group) if t.url and not t.url.startswith("khoj://newtab")]
        if not tabs:
            self.toast("There is nothing to save in this group")
            return
        store = self.app.store
        saved = [g for g in store.kv("saved_groups", []) if g["name"] != group["name"]]
        saved.insert(0, {"id": secrets.token_hex(4), "name": group["name"], "color": group["color"], "tabs": tabs, "saved": time.time()})
        store.set_kv("saved_groups", saved[:200])
        if close:
            for t in self.members(group):
                self.close_tab(t)
        self.app.push("tabs")
        self.toast(f"Saved “{group['name']}”", "Show", lambda: self.run("tabs"))

    def open_saved_group(self, gid):
        g = next((x for x in self.app.store.kv("saved_groups", []) if x["id"] == gid), None)
        if g:
            self.open_together(g["tabs"], g["name"], g["color"])

    def open_together(self, items, name, color=None):
        """Open pages as one tab group. Only the first loads now; the others wait until they are looked at."""
        blank = self.current if self.current and self.current.url.startswith(("khoj://newtab", "khoj://tabs", "khoj://bookmarks")) else None
        tabs = [self.new_tab(items[0]["url"])] + [self.lazy_tab(x["url"], x.get("title", "")) for x in items[1:100]]
        gid = self.add_group(name, tabs)
        if color:
            self._set_group(self.groups[gid], color=color)
        if blank and blank.url.startswith("khoj://newtab"):
            self.close_tab(blank)

    def cmd_group_by_site(self):
        """Put loose tabs from the same site together."""
        sites = {}
        for t in self.visible_tabs():
            if not t.group and not t.pinned and t.url.startswith("http"):
                sites.setdefault(site_name(host_of(t.url)), []).append(t)
        made = 0
        for name, tabs in sites.items():
            there = next((g for g in self.groups.values() if g["name"] == name and g["ws"] == self.workspace), None)
            if there:
                for t in tabs:
                    self._join(t, there["id"])
                made += 1
            elif len(tabs) > 1:
                self.add_group(name, tabs)
                made += 1
        self.toast(f"{made} group{'s' if made != 1 else ''} arranged" if made else "No two loose tabs are from the same site")

    def cmd_collapse_groups(self):
        mine = [g for g in self.groups.values() if g["ws"] == self.workspace]
        fold = any(not g.get("collapsed") for g in mine)
        for g in mine:
            g["collapsed"] = fold
        self.refresh_tabs()
        self.app.save_later()

    # several tabs at once --------------------------------------------------------------------------
    def picked(self, tab):
        """The tabs an action on `tab` applies to."""
        marked = [t for t in self.visible_tabs() if t in self.strip.marked]
        return marked if tab in marked and len(marked) > 1 else [tab]

    def many_menu(self, tabs, at):
        m = QMenu(self)
        add = lambda name, fn, icon, menu=m: menu.addAction(theme.icon(icon, self.palette_["muted"], 16), name, lambda: (self.strip.marked.clear(), fn()))
        m.addSection(f"{len(tabs)} tabs")
        add("Group together…", lambda: self._new_group(tabs[0], tabs), "group")
        there = [g for g in self.groups.values() if g["ws"] == self.workspace]
        if there:
            sub = m.addMenu(theme.icon("folder", self.palette_["muted"], 16), "Add to group")
            for g in there:
                sub.addAction(dot(g["color"]), g["name"], lambda x=g: (self.strip.marked.clear(), [self._join(t, x["id"]) for t in tabs]))
        if 2 <= len(tabs) <= 4:
            add("Show side by side", lambda: self._split_all(tabs), "columns-2")
        if not self.private:
            add("Bookmark all…", lambda: self._bookmark_ask(tabs), "bookmark")
        add("Pin or unpin", lambda: [self._pin(t) for t in tabs], "pin")
        add("Put to sleep", lambda: [t.sleep() for t in tabs], "moon")
        add("Copy addresses", lambda: self._copy([t.url for t in tabs]), "copy")
        m.addSeparator()
        add("Close", lambda: [self.close_tab(t) for t in tabs], "x")
        m.exec(at)

    def _split_all(self, tabs):
        self.activate(tabs[0])
        for t in tabs[1:]:
            self.open_split(t)

    # sessions ----------------------------------------------------------------------------------------
    def cmd_save_session(self):
        """Remember every open window, to open again another day."""
        name, ok = QInputDialog.getText(self, "Save session", "Name for the tabs that are open now", text=time.strftime("%d %b, %H:%M"))
        if ok and name.strip():
            self.save_session_as(name.strip())
            self.toast("Session saved", "Show", lambda: self.run("tabs"))

    def save_session_as(self, name):
        windows = [w.state() for w in self.app.windows if not w.private]
        store = self.app.store
        saved = [s for s in store.kv("sessions", []) if s["name"] != name[:60]]
        saved.insert(0, {"id": secrets.token_hex(4), "name": name[:60], "windows": windows, "saved": time.time()})
        store.set_kv("sessions", saved[:50])
        self.app.push("tabs")

    # bookmarks ---------------------------------------------------------------------------------------
    def cmd_bookmark(self):
        if not self._is_web():
            return
        store, url = self.app.store, self.current.url
        mark = store.bookmark(url)
        fresh = not mark
        if fresh:
            store.add_bookmark(url, self.current.title, store.kv("last_folder", ""))
            mark = store.bookmark(url)
            self.app.push("bookmarks")
            self.app.bookmarks_changed()
        self.mark_card = card = BookmarkCard(self, mark, fresh)
        card.adjustSize()
        card.move(self.address.mapToGlobal(QPoint(self.address.width() - card.width(), self.address.height() + 6)))
        card.show()
        card.name.setFocus()

    def cmd_bookmark_all(self):
        self._bookmark_ask([t for t in self.visible_tabs() if not t.pinned])

    def _bookmark_ask(self, tabs):
        name, ok = QInputDialog.getText(self, "Bookmark tabs", "Folder for these bookmarks", text=time.strftime("Tabs %d %b"))
        if ok:
            self.bookmark_tabs(tabs, name)

    def bookmark_tabs(self, tabs, folder):
        store = self.app.store
        folder = store.clean_path(folder)
        n = 0
        for t in tabs:
            if t.url.startswith("http"):
                store.add_bookmark(t.url, t.title, folder)
                n += 1
        self.app.push("bookmarks")
        self.app.bookmarks_changed()
        self.toast(f"{n} page{'s' if n != 1 else ''} bookmarked" + (f" in {folder}" if folder else ""), "Show", lambda: self.run("bookmarks"))

    def folder_menu(self, button, path):
        """A bookmarks-bar folder, with its subfolders as submenus. Filled when opened, so big collections stay quick."""
        menu = QMenu(button)

        def fill(m, here):
            m.clear()
            store = self.app.store
            marks = [b for b in store.bookmarks() if b["folder"] == here]
            for sub in (f for f in store.folder_paths() if f.rpartition("/")[0] == here):
                child = m.addMenu(theme.icon("folder", store.folder_color(sub) or self.palette_["muted"], 16), sub.rpartition("/")[2].replace("&", "&&"))
                child.aboutToShow.connect(lambda c=child, s=sub: fill(c, s))
            for b in marks[:80]:
                icon = theme.legible(self.app.icon_cache.get(host_of(b["url"])), self.palette_["dark"]) or theme.icon("globe", self.palette_["muted"], 16)
                a = m.addAction(icon, b["title"][:60].replace("&", "&&"), lambda u=b["url"]: self.open_url(u))
                a.setToolTip(plain(b["url"]))
            if len(marks) > 1:
                m.addSeparator()
                m.addAction(theme.icon("group", self.palette_["muted"], 16), f"Open all {len(marks)} as a group",
                            lambda: self.open_together(marks, here.rpartition("/")[2]))
            elif not m.actions():
                m.addAction("Empty").setEnabled(False)
        menu.aboutToShow.connect(lambda: fill(menu, path))
        menu.addAction("…")
        button.setMenu(menu)

    def mark_menu(self, mark, at):
        """Right-click on a bookmark in the bar."""
        m, store = QMenu(self), self.app.store

        def edit():
            self.mark_card = card = BookmarkCard(self, mark, False)
            card.adjustSize()
            card.move(at)
            card.show()

        def delete():
            store.run("DELETE FROM bookmarks WHERE id=?", mark["id"])
            self.app.push("bookmarks")
            self.app.bookmarks_changed()
            self.toast("Bookmark deleted", "Undo", lambda: (store.restore_bookmarks([mark]), self.app.push("bookmarks"), self.app.bookmarks_changed()))
        m.addAction("Open in new tab", lambda: self.new_tab(mark["url"], after=self.current, activate=False))
        m.addAction("Open in split view", lambda: self.open_split(self.new_tab(mark["url"], after=self.current, activate=False)))
        m.addAction("Edit…", edit)
        m.addAction("Delete", delete)
        m.exec(at)
