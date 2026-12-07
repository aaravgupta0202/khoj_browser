import json
import os
from pathlib import Path

class SessionManager:
    def __init__(self, profile_dir: Path):
        self.session_file = profile_dir / "session.json"
        
    def save_session(self, tabs):
        urls = []
        for i in range(tabs.count()):
            w = tabs.widget(i)
            if hasattr(w, 'url'):
                urls.append(w.url().toString())
            else:
                urls.append("khoj://newtab")
        
        try:
            with open(self.session_file, "w") as f:
                json.dump(urls, f)
        except Exception:
            pass

    def load_session(self):
        if not self.session_file.exists():
            return []
        try:
            with open(self.session_file, "r") as f:
                return json.load(f)
        except Exception:
            return []

    def clear_session(self):
        if self.session_file.exists():
            try:
                os.remove(self.session_file)
            except OSError:
                pass
