"""Bring data in from other browsers and the previous Khoj, and bookmarks in or out as HTML."""
import base64
import json
import os
import sqlite3
import sys
from datetime import datetime
from html import escape
from html.parser import HTMLParser
from pathlib import Path

LEGACY = Path.home() / ".khoj_profiles" / "default"


def chromium_sources():
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", home))
        dirs = {"Chrome": base / "Google/Chrome/User Data", "Edge": base / "Microsoft/Edge/User Data",
                "Brave": base / "BraveSoftware/Brave-Browser/User Data"}
    elif sys.platform == "darwin":
        base = home / "Library/Application Support"
        dirs = {"Chrome": base / "Google/Chrome", "Edge": base / "Microsoft Edge", "Brave": base / "BraveSoftware/Brave-Browser"}
    else:
        base = home / ".config"
        dirs = {"Chrome": base / "google-chrome", "Chromium": base / "chromium", "Brave": base / "BraveSoftware/Brave-Browser"}
    return {n: d / "Default" / "Bookmarks" for n, d in dirs.items() if (d / "Default" / "Bookmarks").exists()}


def sources():
    out = [{"id": n, "label": f"Bookmarks from {n}"} for n in chromium_sources()]
    if LEGACY.exists():
        out.insert(0, {"id": "legacy", "label": "Bookmarks, history and passwords from the previous Khoj"})
    return out


def run_import(name, store, vault):
    return _legacy(store, vault) if name == "legacy" else _chromium(chromium_sources()[name], store)


def _chromium(path, store):
    n = 0

    def walk(node, folder):
        nonlocal n
        for c in node.get("children", []):
            if c.get("type") == "url" and c["url"].startswith(("http://", "https://")):
                if not store.bookmark(c["url"]):
                    store.add_bookmark(c["url"], c["name"], folder)
                    n += 1
            elif c.get("type") == "folder":
                walk(c, f"{folder}/{c['name']}".strip("/"))
    for root in json.loads(path.read_text("utf8"))["roots"].values():
        if isinstance(root, dict):
            walk(root, "")
    return f"{n} bookmarks imported"


def _legacy(store, vault):
    marks = visits = pwds = 0

    def read(name, sql):
        path = LEGACY / name
        if not path.exists():
            return []
        db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        try:
            return db.execute(sql).fetchall()
        except sqlite3.Error:
            return []
        finally:
            db.close()
    for url, title, folder in read("bookmarks.db", "SELECT url,title,folder FROM bookmarks"):
        if url and not store.bookmark(url):
            store.add_bookmark(url, title, folder or "")
            marks += 1
    try:
        entries = json.loads((LEGACY / "history.json").read_text())
    except (OSError, ValueError):
        entries = []
    for h in entries:
        ts = datetime.fromisoformat(h["timestamp"]).timestamp()
        if not store.one("SELECT 1 FROM visits WHERE url=? AND ts=?", h["url"], ts):
            store.visit(h["url"], h.get("title", ""), ts=ts)
            visits += 1
    for host, user, secret in read("passwords.db", "SELECT host,username,password FROM passwords"):
        if host and secret and vault.ready:
            vault.save(f"https://{host}", user or "", base64.b64decode(secret).decode())
            pwds += 1
    return f"{marks} bookmarks, {visits} visits and {pwds} passwords imported"


class _Marks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.path, self._link, self._head, self._pending = [], [], None, False, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and (a.get("href") or "").startswith(("http://", "https://")):
            self._link = {"url": a["href"], "title": "", "tags": a.get("tags") or "", "folder": "/".join(p for p in self.path if p)}
        elif tag == "h3":
            self._head, self._pending = True, ""
        elif tag == "dl":
            self.path.append(self._pending or "")
            self._pending = None

    def handle_endtag(self, tag):
        if tag == "a" and self._link:
            self.out.append(self._link)
            self._link = None
        elif tag == "h3":
            self._head = False
        elif tag == "dl" and self.path:
            self.path.pop()

    def handle_data(self, data):
        if self._link is not None:
            self._link["title"] += data
        elif self._head:
            self._pending += data


def import_html(path, store):
    p = _Marks()
    p.feed(Path(path).read_text("utf8", errors="replace"))
    fresh = [b for b in p.out if not store.bookmark(b["url"])]
    for b in fresh:
        store.add_bookmark(b["url"], b["title"], b["folder"], b["tags"])
    return f"{len(fresh)} bookmarks imported"


def export_html(path, store):
    tree = {}
    for b in store.bookmarks():
        node = tree
        for part in filter(None, b["folder"].split("/")):
            node = node.setdefault(part, {})
        node.setdefault(None, []).append(b)

    def render(node, depth):
        pad = "    " * depth
        lines = [f'{pad}<DT><A HREF="{escape(b["url"])}" ADD_DATE="{int(b["added"] or 0)}" TAGS="{escape(b["tags"] or "")}">'
                 f'{escape(b["title"])}</A>' for b in node.get(None, [])]
        for name, child in node.items():
            if name is not None:
                lines += [f"{pad}<DT><H3>{escape(name)}</H3>", f"{pad}<DL><p>", *render(child, depth + 1), f"{pad}</DL><p>"]
        return lines
    head = ['<!DOCTYPE NETSCAPE-Bookmark-file-1>', '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
            "<TITLE>Bookmarks</TITLE>", "<H1>Bookmarks</H1>", "<DL><p>"]
    Path(path).write_text("\n".join(head + render(tree, 1) + ["</DL><p>"]), "utf8")
