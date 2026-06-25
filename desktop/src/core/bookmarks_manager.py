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
from pathlib import Path


class BookmarksManager:
    """Persist and query bookmarks for a single profile.

    Parameters
    ----------
    data_file : Path, optional
        Path to the JSON file.  Falls back to ``~/.khoj_bookmarks.json``
        if not provided.
    """

    def __init__(self, data_file: Path = None):
        self._file: Path = data_file or (Path.home() / ".khoj_bookmarks.json")
        self._data: list[dict] = self._load()

    # ── Persistence ───────────────────────────────────────────────────────

    def _load(self) -> list[dict]:
        """Load bookmarks from disk.  Returns an empty list on error."""
        if self._file.exists():
            try:
                return json.loads(self._file.read_text())
            except Exception:
                pass
        return []

    def _save(self) -> None:
        """Write the current bookmark list to disk."""
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(json.dumps(self._data, indent=2))
        except Exception:
            pass

    # ── Public API ────────────────────────────────────────────────────────

    def add_bookmark(self, title: str, url: str, folder: str = "") -> bool:
        """Add a new bookmark.  Returns ``False`` if the URL already exists."""
        if any(b["url"] == url for b in self._data):
            return False
        self._data.append({
            "title":  title,
            "url":    url,
            "folder": folder,
            "added":  datetime.datetime.now().isoformat(),
        })
        self._save()
        return True

    def remove_bookmark(self, url: str) -> None:
        """Remove the bookmark matching *url*."""
        self._data = [b for b in self._data if b["url"] != url]
        self._save()

    def is_bookmarked(self, url: str) -> bool:
        """Check whether *url* is already bookmarked."""
        return any(b["url"] == url for b in self._data)

    def get_bookmarks(self, folder: str = None) -> list[dict]:
        """Return bookmarks, optionally filtered by *folder*.

        If *folder* is ``None``, all bookmarks are returned.
        """
        if folder is not None:
            return [b for b in self._data if b.get("folder", "") == folder]
        return list(self._data)

    def get_folders(self) -> list[str]:
        """Return a sorted list of unique non-empty folder names."""
        return sorted(
            {b.get("folder", "") for b in self._data if b.get("folder")}
        )
