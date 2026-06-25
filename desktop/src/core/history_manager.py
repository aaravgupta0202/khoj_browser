"""
Khoj Browser — History Manager
===============================

Manages the user's browsing history.  Entries are stored as a flat JSON list
of dicts, capped at 5 000 items to prevent unbounded growth.  Each entry
records the URL, page title, ISO-8601 timestamp, and date.

The history file lives inside the active profile directory
(e.g. ``~/.khoj_profiles/default/history.json``).
"""

import json
import datetime
from pathlib import Path


class HistoryManager:
    """Persist and query browsing history for a single profile.

    Parameters
    ----------
    data_file : Path, optional
        Path to the JSON file.  Falls back to ``~/.khoj_history.json`` if
        not provided (used only when running outside the profile system).
    """

    # Maximum number of entries retained in the history file
    _MAX_ENTRIES = 5000

    def __init__(self, data_file: Path = None):
        self._file: Path = data_file or (Path.home() / ".khoj_history.json")
        self._data: list[dict] = self._load()

    # ── Persistence ───────────────────────────────────────────────────────

    def _load(self) -> list[dict]:
        """Load history entries from disk.  Returns an empty list on error."""
        if self._file.exists():
            try:
                return json.loads(self._file.read_text())
            except Exception:
                pass  # corrupted file — start fresh
        return []

    def _save(self) -> None:
        """Write history to disk, keeping only the most recent entries."""
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(
                json.dumps(self._data[-self._MAX_ENTRIES:], indent=2)
            )
        except Exception:
            pass  # best-effort; don't crash the browser

    # ── Public API ────────────────────────────────────────────────────────

    def add_entry(self, url: str, title: str) -> None:
        """Record a page visit.

        If the most recent entry has the same URL, its title and timestamp
        are updated instead of creating a duplicate.  Internal URLs
        (``about:blank``, ``khoj://…``) are ignored.
        """
        if not url or url in ("about:blank",) or url.startswith("khoj://"):
            return

        now_iso = datetime.datetime.now().isoformat()

        # De-duplicate consecutive visits to the same page
        if self._data and self._data[-1]["url"] == url:
            self._data[-1]["title"] = title or url
            self._data[-1]["timestamp"] = now_iso
            self._save()
            return

        self._data.append({
            "url":       url,
            "title":     title or url,
            "timestamp": now_iso,
            "date":      datetime.date.today().isoformat(),
        })
        self._save()

    def get_history(self) -> list[dict]:
        """Return all history entries in reverse chronological order."""
        return list(reversed(self._data))

    def search(self, query: str) -> list[dict]:
        """Filter history by *query* (case-insensitive substring match on
        both URL and title).  Returns newest-first."""
        ql = query.lower()
        return [
            h for h in reversed(self._data)
            if ql in h["url"].lower() or ql in h.get("title", "").lower()
        ]

    def clear_history(self) -> None:
        """Delete all history entries."""
        self._data.clear()
        self._save()

    def remove_entry(self, url: str) -> None:
        """Remove all entries matching *url*."""
        self._data = [h for h in self._data if h["url"] != url]
        self._save()
