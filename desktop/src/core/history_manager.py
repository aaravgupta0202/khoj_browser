import json, datetime
from pathlib import Path

class HistoryManager:
    def __init__(self, data_file: Path = None):
        self._file = data_file or (Path.home() / ".khoj_history.json")
        self._data = self._load()

    def _load(self):
        if self._file.exists():
            try: return json.loads(self._file.read_text())
            except Exception: pass
        return []

    def _save(self):
        try: self._file.write_text(json.dumps(self._data[-5000:], indent=2))
        except Exception: pass

    def add_entry(self, url, title):
        if not url or url in ('about:blank',) or url.startswith('khoj://'):
            return
        if self._data and self._data[-1]['url'] == url:
            self._data[-1]['title'] = title or url
            self._data[-1]['timestamp'] = datetime.datetime.now().isoformat()
            self._save(); return
        self._data.append({
            'url': url, 'title': title or url,
            'timestamp': datetime.datetime.now().isoformat(),
            'date': datetime.date.today().isoformat()
        })
        self._save()

    def get_history(self): return list(reversed(self._data))
    def search(self, q):
        ql = q.lower()
        return [h for h in reversed(self._data)
                if ql in h['url'].lower() or ql in h.get('title','').lower()]
    def clear_history(self): self._data.clear(); self._save()
    def remove_entry(self, url):
        self._data = [h for h in self._data if h['url'] != url]
        self._save()
