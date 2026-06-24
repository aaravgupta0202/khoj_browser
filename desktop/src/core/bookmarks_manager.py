import json, datetime
from pathlib import Path

class BookmarksManager:
    def __init__(self, data_file: Path = None):
        self._file = data_file or (Path.home() / ".khoj_bookmarks.json")
        self._data = self._load()

    def _load(self):
        if self._file.exists():
            try: return json.loads(self._file.read_text())
            except Exception: pass
        return []

    def _save(self):
        try: self._file.write_text(json.dumps(self._data, indent=2))
        except Exception: pass

    def add_bookmark(self, title, url, folder=''):
        if any(b['url'] == url for b in self._data): return False
        self._data.append({'title': title, 'url': url, 'folder': folder,
                           'added': datetime.datetime.now().isoformat()})
        self._save(); return True

    def remove_bookmark(self, url):
        self._data = [b for b in self._data if b['url'] != url]; self._save()

    def is_bookmarked(self, url): return any(b['url'] == url for b in self._data)
    def get_bookmarks(self, folder=None):
        if folder is not None:
            return [b for b in self._data if b.get('folder','') == folder]
        return list(self._data)
    def get_folders(self):
        return sorted({b.get('folder','') for b in self._data if b.get('folder')})
