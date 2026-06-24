"""Per-profile isolated storage. ~/.khoj_profiles/<slug>/"""
import json, os, re, datetime, shutil
from pathlib import Path

BASE = Path.home() / ".khoj_profiles"
COLORS = ["#7c6af7","#e879f9","#f97316","#10b981","#3b82f6","#ef4444","#f59e0b","#06b6d4"]

def _slug(name):
    return re.sub(r'[^a-z0-9_]', '_', name.lower().strip())[:40] or "profile"


class Profile:
    def __init__(self, name, email='', avatar_color='#7c6af7'):
        self.name         = name
        self.email        = email
        self.avatar_color = avatar_color
        self.created      = datetime.datetime.now().isoformat()

    @property
    def dir(self) -> Path:
        d = BASE / _slug(self.name)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def initials(self):
        parts = self.name.split()
        return ((parts[0][0] + parts[-1][0]).upper() if len(parts) >= 2
                else self.name[:2].upper() if self.name else "??")

    def to_dict(self):
        return {'name': self.name, 'email': self.email,
                'avatar_color': self.avatar_color, 'created': self.created}

    @classmethod
    def from_dict(cls, d):
        p = cls(d['name'], d.get('email', ''), d.get('avatar_color', '#7c6af7'))
        p.created = d.get('created', '')
        return p


class ProfilesManager:
    def __init__(self):
        BASE.mkdir(parents=True, exist_ok=True)
        self.profiles: list = []
        self._current: Profile = None
        self._load()

    # Expose as both .current and .current_profile for full compatibility
    @property
    def current(self) -> Profile:
        return self._current

    @current.setter
    def current(self, v):
        self._current = v

    @property
    def current_profile(self) -> Profile:
        return self._current

    @current_profile.setter
    def current_profile(self, v):
        self._current = v

    def _load(self):
        self.profiles = []
        for entry in sorted(BASE.iterdir()):
            if not entry.is_dir():
                continue
            pf = entry / "profile.json"
            if pf.exists():
                try:
                    self.profiles.append(Profile.from_dict(json.loads(pf.read_text())))
                except Exception:
                    pass
        if not self.profiles:
            default = Profile("Default", avatar_color="#7c6af7")
            self.add_profile(default)
        self._current = self.profiles[0]

    def _save_profile(self, p: Profile):
        (p.dir / "profile.json").write_text(json.dumps(p.to_dict(), indent=2))

    def add_profile(self, p: Profile):
        self.profiles.append(p)
        self._save_profile(p)

    def delete_profile(self, p: Profile) -> bool:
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
        for p in self.profiles:
            if p.name == name:
                self._current = p
                return True
        return False

    # Per-profile data paths
    def history_file(self)   -> Path: return self._current.dir / "history.json"
    def bookmarks_file(self) -> Path: return self._current.dir / "bookmarks.json"
    def settings_file(self)  -> Path: return self._current.dir / "settings.json"
    def downloads_file(self) -> Path: return self._current.dir / "downloads.json"
    def cache_dir(self)      -> Path:
        d = self._current.dir / "cache"
        d.mkdir(exist_ok=True)
        return d
