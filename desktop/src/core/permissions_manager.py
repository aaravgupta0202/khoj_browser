import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEnginePage # type: ignore

class PermissionsManager:
    def __init__(self, profile_dir: Path):
        self.data_file = profile_dir / "permissions.json"
        self.permissions = self._load()

    def _load(self):
        if not self.data_file.exists():
            return {}
        try:
            with open(self.data_file, "r") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save(self):
        try:
            with open(self.data_file, "w") as f:
                json.dump(self.permissions, f)
        except Exception:
            pass

    def get_permission(self, host: str, feature: int):
        feature_key = str(feature)
        return self.permissions.get(host, {}).get(feature_key, None)

    def set_permission(self, host: str, feature: int, granted: bool):
        feature_key = str(feature)
        if host not in self.permissions:
            self.permissions[host] = {}
        self.permissions[host][feature_key] = granted
        self._save()
