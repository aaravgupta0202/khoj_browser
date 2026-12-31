"""Per-profile SQLite storage: history, bookmarks, downloads, notes, stats, site prefs.

Everything runs on the GUI thread, so a single autocommit connection is enough.
"""
import json
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS history(url TEXT PRIMARY KEY, title TEXT, host TEXT,
    visits INTEGER DEFAULT 0, typed INTEGER DEFAULT 0, last REAL);
CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY, url TEXT, ts REAL);
CREATE INDEX IF NOT EXISTS visits_ts ON visits(ts);
CREATE INDEX IF NOT EXISTS visits_url ON visits(url);
CREATE INDEX IF NOT EXISTS history_last ON history(last);
CREATE TABLE IF NOT EXISTS bookmarks(id INTEGER PRIMARY KEY, url TEXT UNIQUE, title TEXT,
    folder TEXT DEFAULT '', tags TEXT DEFAULT '', pos REAL, added REAL);
CREATE TABLE IF NOT EXISTS folders(path TEXT PRIMARY KEY, color TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS downloads(id INTEGER PRIMARY KEY, url TEXT, path TEXT, mime TEXT,
    size INTEGER, state TEXT, error TEXT, started REAL, finished REAL);
CREATE TABLE IF NOT EXISTS reading(url TEXT PRIMARY KEY, title TEXT, added REAL, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, body TEXT, url TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS todos(id INTEGER PRIMARY KEY, text TEXT, done INTEGER DEFAULT 0, added REAL);
CREATE TABLE IF NOT EXISTS shield_days(day TEXT, kind TEXT, n INTEGER, PRIMARY KEY(day, kind));
CREATE TABLE IF NOT EXISTS shield_hosts(host TEXT PRIMARY KEY, n INTEGER);
CREATE TABLE IF NOT EXISTS sites(host TEXT, key TEXT, value TEXT, PRIMARY KEY(host, key));
CREATE TABLE IF NOT EXISTS passwords(id INTEGER PRIMARY KEY, origin TEXT, username TEXT,
    secret BLOB, added REAL, used REAL, UNIQUE(origin, username));
"""


def host_of(url: str) -> str:
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


class Store:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.dir = directory
        self.db = sqlite3.connect(str(directory / "khoj.db"), isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)

    def rows(self, sql, *args) -> list[dict]:
        return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, sql, *args):
        r = self.db.execute(sql, args).fetchone()
        return dict(r) if r else None

    def run(self, sql, *args):
        return self.db.execute(sql, args)

    def close(self):
        self.db.close()

    # key/value -----------------------------------------------------------
    def kv(self, key, default=None):
        r = self.one("SELECT value FROM kv WHERE key=?", key)
        return json.loads(r["value"]) if r else default

    def set_kv(self, key, value):
        self.run("INSERT OR REPLACE INTO kv VALUES(?,?)", key, json.dumps(value))

    def del_kv(self, key):
        self.run("DELETE FROM kv WHERE key=?", key)

    # history -------------------------------------------------------------
    def visit(self, url, title="", typed=False, ts=None):
        ts = ts or time.time()
        self.run(
            "INSERT INTO history(url,title,host,visits,typed,last) VALUES(?,?,?,1,?,?) "
            "ON CONFLICT(url) DO UPDATE SET visits=visits+1, typed=typed+excluded.typed, "
            "last=max(last,excluded.last), "
            "title=CASE WHEN excluded.title!='' THEN excluded.title ELSE title END",
            url, title, host_of(url), int(typed), ts)
        self.run("INSERT INTO visits(url,ts) VALUES(?,?)", url, ts)

    def set_title(self, url, title):
        self.run("UPDATE history SET title=? WHERE url=?", title, url)

    def history(self, q="", limit=200, before=None, host=""):
        sql = ("SELECT v.id, v.ts, h.url, h.title, h.host, h.visits FROM visits v "
               "JOIN history h ON h.url=v.url WHERE 1")
        args = []
        for word in q.split():
            sql += " AND (h.url LIKE ? ESCAPE '\\' OR h.title LIKE ? ESCAPE '\\')"
            args += [like(word)] * 2
        if before:
            sql += " AND v.ts<?"
            args.append(before)
        if host:
            sql += " AND h.host=?"
            args.append(host)
        return self.rows(sql + " ORDER BY v.ts DESC LIMIT ?", *args, limit)

    def forget_visit(self, visit_id):
        r = self.one("SELECT url FROM visits WHERE id=?", visit_id)
        if not r:
            return
        self.run("DELETE FROM visits WHERE id=?", visit_id)
        left = self.one("SELECT count(*) n FROM visits WHERE url=?", r["url"])["n"]
        if left:
            self.run("UPDATE history SET visits=? WHERE url=?", left, r["url"])
        else:
            self.run("DELETE FROM history WHERE url=?", r["url"])

    def clear_history(self, since=0.0, host=None):
        if host is not None:
            self.run("DELETE FROM visits WHERE url IN (SELECT url FROM history WHERE host=?)", host)
        else:
            self.run("DELETE FROM visits WHERE ts>=?", since)
        self.run("DELETE FROM history WHERE url NOT IN (SELECT url FROM visits)")

    def suggest(self, text, limit=8):
        """History and bookmarks ranked by frecency: typed and recent pages float up."""
        now = time.time()
        out = {}
        words = text.split()
        cond = " AND ".join(["(url LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\')"] * len(words)) or "1"
        args = [a for w in words for a in (like(w), like(w))]
        for r in self.rows(f"SELECT url,title,host,visits,typed,last FROM history WHERE {cond} "
                           "ORDER BY last DESC LIMIT 400", *args):
            age = (now - r["last"]) / 86400
            r["score"] = (r["visits"] + 4 * r["typed"]) / (1 + age / 7)
            if r["host"].startswith(text.lower()):
                r["score"] = r["score"] * 3 + 5
            r["kind"] = "history"
            out[r["url"]] = r
        for r in self.rows(f"SELECT url,title FROM bookmarks WHERE {cond} LIMIT 100", *args):
            prev = out.get(r["url"], {"score": 0})
            out[r["url"]] = {**r, "score": prev["score"] * 1.5 + 3, "kind": "bookmark"}
        return sorted(out.values(), key=lambda r: -r["score"])[:limit]

    def top_sites(self, limit=8):
        return self.rows(
            "SELECT host, max(title) title, sum(visits) visits, "
            "(SELECT url FROM history h2 WHERE h2.host=h.host ORDER BY visits DESC, length(url) LIMIT 1) url "
            "FROM history h WHERE host!='' GROUP BY host ORDER BY visits DESC LIMIT ?", limit)

    # bookmarks -----------------------------------------------------------
    def bookmark(self, url):
        return self.one("SELECT * FROM bookmarks WHERE url=?", url)

    def add_bookmark(self, url, title, folder="", tags="", added=None):
        pos = self.one("SELECT coalesce(max(pos),0)+1 p FROM bookmarks")["p"]
        self.run("INSERT INTO bookmarks(url,title,folder,tags,pos,added) VALUES(?,?,?,?,?,?) "
                 "ON CONFLICT(url) DO UPDATE SET title=excluded.title, folder=excluded.folder, "
                 "tags=CASE WHEN excluded.tags='' THEN tags ELSE excluded.tags END",
                 url, title or url, self.clean_path(folder), tags, pos, added or time.time())

    def bookmarks(self):
        return self.rows("SELECT b.*, coalesce(h.visits,0) visits FROM bookmarks b "
                         "LEFT JOIN history h ON h.url=b.url ORDER BY b.pos")

    def edit_bookmark(self, id, url, title, folder, tags):
        folder = self.clean_path(folder)
        self.run("UPDATE OR REPLACE bookmarks SET url=?,title=?,folder=?,tags=? WHERE id=?", url, title.strip() or url, folder, tags.strip(), id)
        self.set_kv("last_folder", folder)

    def restore_bookmarks(self, rows):
        for b in rows:
            self.run("INSERT OR IGNORE INTO bookmarks(id,url,title,folder,tags,pos,added) VALUES(?,?,?,?,?,?,?)",
                     *(b[k] for k in ("id", "url", "title", "folder", "tags", "pos", "added")))

    # A folder exists because a bookmark is in it or because it was made by hand; only the second kind can be empty.
    @staticmethod
    def clean_path(path):
        return "/".join(p for p in (x.strip()[:60] for x in (path or "").split("/")[:8]) if p)

    def folder_paths(self):
        found = {r["path"] for r in self.rows("SELECT path FROM folders")} | {r["folder"] for r in self.rows("SELECT DISTINCT folder FROM bookmarks")}
        return sorted({"/".join(p.split("/")[:i + 1]) for p in found if p for i in range(p.count("/") + 1)}, key=str.lower)

    def folder_color(self, path):
        r = self.one("SELECT color FROM folders WHERE path=?", path)
        return r["color"] if r else ""

    def save_folder(self, path, color=None):
        path = self.clean_path(path)
        if path:
            self.run("INSERT OR IGNORE INTO folders(path) VALUES(?)", path)
            if color is not None:
                self.run("UPDATE folders SET color=? WHERE path=?", color, path)
        return path

    def move_folder(self, old, new):
        """Rename or move a folder with everything in it. Moving onto an existing folder merges the two."""
        new = self.clean_path(new)
        if not new or new == old:
            return old
        if new.startswith(old + "/"):
            raise ValueError("A folder can't go inside itself")
        color = self.folder_color(old)
        for table, col in (("bookmarks", "folder"), ("folders", "path")):
            for r in self.rows(f"SELECT DISTINCT {col} p FROM {table}"):
                if r["p"] == old or r["p"].startswith(old + "/"):
                    self.run(f"UPDATE OR REPLACE {table} SET {col}=? WHERE {col}=?", new + r["p"][len(old):], r["p"])
        self.save_folder(new, color or self.folder_color(new))
        return new

    def delete_folder(self, path, keep):
        """keep=True leaves its bookmarks in the folder above. Returns the bookmarks as they were, for undo."""
        inside = [b for b in self.rows("SELECT * FROM bookmarks") if b["folder"] == path or b["folder"].startswith(path + "/")]
        above = path.rpartition("/")[0]
        for b in inside:
            if keep:
                self.run("UPDATE bookmarks SET folder=? WHERE id=?", above, b["id"])
            else:
                self.run("DELETE FROM bookmarks WHERE id=?", b["id"])
        for r in self.rows("SELECT path FROM folders"):
            if r["path"] == path or r["path"].startswith(path + "/"):
                self.run("DELETE FROM folders WHERE path=?", r["path"])
        return inside

    # per-site preferences --------------------------------------------------
    def site(self, host, key, default=None):
        r = self.one("SELECT value FROM sites WHERE host=? AND key=?", host, key)
        return json.loads(r["value"]) if r else default

    def set_site(self, host, key, value):
        if value is None:
            self.run("DELETE FROM sites WHERE host=? AND key=?", host, key)
        else:
            self.run("INSERT OR REPLACE INTO sites VALUES(?,?,?)", host, key, json.dumps(value))


def like(word):
    esc = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"
