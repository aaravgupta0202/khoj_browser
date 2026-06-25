"""
Khoj Browser — Profiles Manager
=================================

Manages isolated browsing profiles, each stored in its own subdirectory under
``~/.khoj_profiles/<slug>/``.  Every profile gets its own settings, history,
bookmarks, download records, and cache — so switching profiles gives a
completely fresh browsing environment (similar to Chrome/Firefox profiles).

Directory layout::

    ~/.khoj_profiles/
    ├── default/
    │   ├── profile.json      ← name, email, avatar colour
    │   ├── settings.json
    │   ├── history.json
    │   ├── bookmarks.json
    │   ├── downloads.json
    │   └── cache/
    └── work/
        └── ...
"""

import json
import os
import re
import datetime
import shutil
from pathlib import Path

# Base directory for all profiles
BASE: Path = Path.home() / ".khoj_profiles"

# Preset avatar colours offered in the "New Profile" dialog
COLORS: list[str] = [
    "#7c6af7", "#e879f9", "#f97316", "#10b981",
    "#3b82f6", "#ef4444", "#f59e0b", "#06b6d4",
]


def _slug(name: str) -> str:
    """Convert a human-readable profile name into a filesystem-safe slug.

    Example: ``"My Work Profile"`` → ``"my_work_profile"``
    """
    return re.sub(r"[^a-z0-9_]", "_", name.lower().strip())[:40] or "profile"


class Profile:
    """Represents a single user profile.

    Parameters
    ----------
    name : str
        Display name shown in the profile picker.
    email : str, optional
        Optional email (currently for display only).
    avatar_color : str, optional
        Hex colour used for the avatar circle (defaults to Khoj purple).
    """

    def __init__(self, name: str, email: str = "", avatar_color: str = "#7c6af7"):
        self.name: str         = name
        self.email: str        = email
        self.avatar_color: str = avatar_color
        self.created: str      = datetime.datetime.now().isoformat()

    @property
    def dir(self) -> Path:
        """Return (and lazily create) the profile's data directory."""
        d = BASE / _slug(self.name)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def initials(self) -> str:
        """Return one- or two-letter initials for the avatar badge."""
        parts = self.name.split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        return self.name[:2].upper() if self.name else "??"

    def to_dict(self) -> dict:
        """Serialise profile metadata for JSON storage."""
        return {
            "name":         self.name,
            "email":        self.email,
            "avatar_color": self.avatar_color,
            "created":      self.created,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        """Deserialise a profile from its ``profile.json`` contents."""
        p = cls(d["name"], d.get("email", ""), d.get("avatar_color", "#7c6af7"))
        p.created = d.get("created", "")
        return p


class ProfilesManager:
    """Discovers, creates, deletes, and switches between profiles.

    On initialisation it scans ``~/.khoj_profiles/`` for existing profile
    directories, loading each one that contains a valid ``profile.json``.
    If no profiles exist, a default "Default" profile is created.
    """

    def __init__(self):
        BASE.mkdir(parents=True, exist_ok=True)
        self.profiles: list[Profile] = []
        self._current: Profile = None  # type: ignore[assignment]
        self._load()

    # ── Current profile property ──────────────────────────────────────────
    # Exposed as both ``.current`` and ``.current_profile`` so that callers
    # written against either convention work without changes.

    @property
    def current(self) -> Profile:
        """The currently active profile."""
        return self._current

    @current.setter
    def current(self, v: Profile) -> None:
        self._current = v

    @property
    def current_profile(self) -> Profile:
        """Alias for ``current`` (backwards compatibility)."""
        return self._current

    @current_profile.setter
    def current_profile(self, v: Profile) -> None:
        self._current = v

    # ── Discovery & persistence ───────────────────────────────────────────

    def _load(self) -> None:
        """Scan the profiles directory and load all valid profiles."""
        self.profiles = []
        for entry in sorted(BASE.iterdir()):
            if not entry.is_dir():
                continue
            pf = entry / "profile.json"
            if pf.exists():
                try:
                    self.profiles.append(
                        Profile.from_dict(json.loads(pf.read_text()))
                    )
                except Exception:
                    pass  # skip corrupted profile silently

        # Ensure there's always at least one profile
        if not self.profiles:
            default = Profile("Default", avatar_color="#7c6af7")
            self.add_profile(default)

        self._current = self.profiles[0]

    def _save_profile(self, p: Profile) -> None:
        """Write a profile's metadata to its ``profile.json``."""
        (p.dir / "profile.json").write_text(json.dumps(p.to_dict(), indent=2))

    # ── CRUD operations ──────────────────────────────────────────────────

    def add_profile(self, p: Profile) -> None:
        """Create a new profile and persist its metadata."""
        self.profiles.append(p)
        self._save_profile(p)

    def delete_profile(self, p: Profile) -> bool:
        """Delete a profile and its data directory.

        The "Default" profile and the last remaining profile cannot be deleted.
        Returns ``True`` on success, ``False`` otherwise.
        """
        if p.name == "Default" or len(self.profiles) <= 1:
            return False
        d = BASE / _slug(p.name)
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
        self.profiles = [x for x in self.profiles if x.name != p.name]
        if self._current and self._current.name == p.name:
            self._current = self.profiles[0]
        return True

    def switch_to(self, name: str) -> bool:
        """Switch to the profile with the given *name*.

        Returns ``True`` if the profile was found and activated.
        """
        for p in self.profiles:
            if p.name == name:
                self._current = p
                return True
        return False

    # ── Per-profile data paths ────────────────────────────────────────────

    def history_file(self) -> Path:
        """Path to the current profile's history JSON."""
        return self._current.dir / "history.json"

    def bookmarks_file(self) -> Path:
        """Path to the current profile's bookmarks JSON."""
        return self._current.dir / "bookmarks.json"

    def settings_file(self) -> Path:
        """Path to the current profile's settings JSON."""
        return self._current.dir / "settings.json"

    def downloads_file(self) -> Path:
        """Path to the current profile's download history JSON."""
        return self._current.dir / "downloads.json"

    def cache_dir(self) -> Path:
        """Path to the current profile's web cache directory."""
        d = self._current.dir / "cache"
        d.mkdir(exist_ok=True)
        return d
