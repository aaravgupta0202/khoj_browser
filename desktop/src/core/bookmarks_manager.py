"""
Khoj Browser — Bookmarks Manager
==================================

Stores user bookmarks as a flat JSON list.  Each bookmark has a title, URL,
optional folder name, and creation timestamp.  The bookmarks file lives inside
the active profile directory (e.g. ``~/.khoj_profiles/default/bookmarks.json``).

Features:
- Add / remove bookmarks
- Check if a URL is already bookmarked (used by the ribbon star icon)
- Folder-based filtering (for future folder-tree UI)
"""

import json
import datetime
import sqlite3
from pathlib import Path


class BookmarksManager:
    """Persist and query bookmarks for a single profile using SQLite."""

    def __init__(self, data_file: Path = None):
        self._file: Path = data_file or (Path.home() / ".khoj_bookmarks.json")
        self._db_path = self._file.with_suffix(".db")
        self._init_db()

    def _init_db(self):
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._db_path) as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS bookmarks (
                    url TEXT PRIMARY KEY,
                    title TEXT,
                    folder TEXT,
                    collection TEXT,
                    color TEXT,
                    favicon TEXT,
                    description TEXT,
                    tags TEXT,
                    is_favorite INTEGER DEFAULT 0,
                    added TEXT
                )
            ''')
            # Migrate JSON if exists
            if self._file.exists() and self._file.suffix == '.json':
                try:
                    c = conn.cursor()
                    c.execute("SELECT COUNT(*) FROM bookmarks")
                    if c.fetchone()[0] == 0:
                        saved = json.loads(self._file.read_text())
                        for b in saved:
                            conn.execute(
                                "INSERT INTO bookmarks (url, title, folder, added) VALUES (?, ?, ?, ?)",
                                (b.get("url"), b.get("title"), b.get("folder", ""), b.get("added", ""))
                            )
                        self._file.rename(self._file.with_suffix(".json.bak"))
                except Exception:
                    pass

    def _row_to_dict(self, row):
        return {
            "url": row[0],
            "title": row[1],
            "folder": row[2] or "",
            "collection": row[3] or "",
            "color": row[4] or "",
            "favicon": row[5] or "",
            "description": row[6] or "",
            "tags": json.loads(row[7]) if row[7] else [],
            "is_favorite": bool(row[8]),
            "added": row[9] or ""
        }

    def add_bookmark(self, title: str, url: str, folder: str = "", collection: str = "", color: str = "", favicon: str = "", description: str = "", tags: list = None, is_favorite: bool = False) -> bool:
        """Add or update a bookmark."""
        tags_str = json.dumps(tags or [])
        try:
            with sqlite3.connect(self._db_path) as conn:
                conn.execute('''
                    INSERT OR REPLACE INTO bookmarks 
                    (url, title, folder, collection, color, favicon, description, tags, is_favorite, added)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (url, title, folder, collection, color, favicon, description, tags_str, int(is_favorite), datetime.datetime.now().isoformat()))
            return True
        except Exception:
            return False

    def remove_bookmark(self, url: str) -> None:
        """Remove the bookmark matching *url*."""
        try:
            with sqlite3.connect(self._db_path) as conn:
                conn.execute("DELETE FROM bookmarks WHERE url = ?", (url,))
        except Exception:
            pass

    def is_bookmarked(self, url: str) -> bool:
        """Check whether *url* is already bookmarked."""
        try:
            with sqlite3.connect(self._db_path) as conn:
                c = conn.cursor()
                c.execute("SELECT 1 FROM bookmarks WHERE url = ?", (url,))
                return c.fetchone() is not None
        except Exception:
            return False

    def get_bookmarks(self, folder: str = None) -> list[dict]:
        """Return bookmarks, optionally filtered by *folder*."""
        try:
            with sqlite3.connect(self._db_path) as conn:
                c = conn.cursor()
                if folder is not None:
                    c.execute("SELECT url, title, folder, collection, color, favicon, description, tags, is_favorite, added FROM bookmarks WHERE folder = ?", (folder,))
                else:
                    c.execute("SELECT url, title, folder, collection, color, favicon, description, tags, is_favorite, added FROM bookmarks")
                return [self._row_to_dict(row) for row in c.fetchall()]
        except Exception:
            return []

    def get_folders(self) -> list[str]:
        """Return a sorted list of unique non-empty folder names."""
        try:
            with sqlite3.connect(self._db_path) as conn:
                c = conn.cursor()
                c.execute("SELECT DISTINCT folder FROM bookmarks WHERE folder != ''")
                return sorted([row[0] for row in c.fetchall() if row[0]])
        except Exception:
            return []
