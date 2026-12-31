"""Methods that khoj:// pages can call. Every page is a thin view over these."""
import json
import os
import platform
import shutil
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import psutil
from PySide6.QtCore import QSysInfo, QUrl, qVersion
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWebEngineCore import QWebEnginePermission, qWebEngineChromiumSecurityPatchVersion, qWebEngineChromiumVersion
from PySide6.QtWidgets import QFileDialog

from .. import __version__
from ..ui import theme
from ..ui.commands import COMMANDS, shortcut
from . import importer, services
from .ai import PROVIDERS
from .local import find_folder
from .settings import FLAGS
from .guard import is_home
from .shields import CATEGORIES, LISTS, strip_tracking
from .store import host_of
from .tasks import Later, run
from .vault import generate, weakness


class Api:
    def __init__(self, app):
        self.app = app
        self._procs = {}
        self._breaches = {}

    def call(self, method, args, private):
        name = method.replace(".", "_")
        fn = getattr(self, f"do_{name}", None)
        if not fn:
            raise ValueError(f"no such method: {method}")
        self.private = private
        return fn(**args)

    @property
    def win(self):
        return self.app.front_window(self.private)

    # navigation -------------------------------------------------------------------
    def do_open(self, url, new=False, background=False):
        if background:
            self.win.new_tab(url, after=self.win.current, activate=False)
        else:
            self.win.open_url(url, typed=True, new=new)

    def do_go(self, text):
        self.win.open_url(self.app.settings.resolve(text), typed=True)

    def do_run(self, command):
        if command not in {c[0] for c in COMMANDS}:
            raise ValueError("unknown command")
        self.win.run(command)

    def do_suggest(self, text):
        local = [{"title": r["title"] or r["url"], "url": r["url"], "kind": r["kind"]} for r in self.app.store.suggest(text, 5)]
        if self.private or not self.app.settings["search.suggest"] or len(text) < 2:
            return {"pages": [] if self.private else local, "words": []}

        def fetch():
            try:
                return {"pages": local, "words": services.suggest(text)}
            except Exception:
                return {"pages": local, "words": []}
        return Later.thread(fetch)

    # settings ---------------------------------------------------------------------
    def do_settings(self):
        s = self.app.settings
        return {"values": s.all(), "presets": theme.PRESETS, "flags": FLAGS, "providers": {k: {"name": v[0], "base": v[1], "key": v[2], "about": v[3]} for k, v in PROVIDERS.items()},
                "lists": {k: {"name": v[0], "about": v[1]} for k, v in LISTS.items()}, "leagues": {k: v[0] for k, v in services.LEAGUES.items()},
                "commands": [{"id": c[0], "title": c[1], "key": shortcut(s, c[0]), "default": c[2]} for c in COMMANDS],
                "ai_key": bool(self.app.store.kv(f"secret.ai.{s['ai.provider']}")), "vault_error": self.app.vault.error,
                "categories": {k: v[0] for k, v in CATEGORIES.items()}, "shields": self._shield_state(), "restart": self.app.needs_restart()}

    def do_set(self, key, value):
        if key == "keys":
            seen = {}
            for c in COMMANDS:
                k = value.get(c[0], c[2])
                if k and k in seen:
                    raise ValueError(f"{k} is already used by “{seen[k]}”")
                seen[k] = c[1]
        self.app.settings.set(key, value)

    def do_reset(self):
        self.app.settings.reset()

    def do_restart(self):
        self.app.restart()

    def do_export_settings(self):
        name, _ = QFileDialog.getSaveFileName(self.win, "Export settings", "khoj-settings.json", "JSON (*.json)")
        if name:
            Path(name).write_text(json.dumps({k: v for k, v in self.app.settings.overrides().items() if k not in self.app.settings.LOCAL}, indent=2), "utf8")
        return bool(name)

    def do_import_settings(self):
        name, _ = QFileDialog.getOpenFileName(self.win, "Import settings", "", "JSON (*.json)")
        if not name:
            return False
        return self.import_settings(json.loads(Path(name).read_text("utf8")))

    def import_settings(self, data):
        bad = []
        for k, v in data.items():
            if k in self.app.settings.LOCAL:
                continue
            try:
                self.app.settings.set(k, v)
            except (KeyError, TypeError):
                bad.append(k)
        if bad:
            raise ValueError("Skipped unknown entries: " + ", ".join(bad[:6]))
        return True

    def do_pick_folder(self):
        name = QFileDialog.getExistingDirectory(self.win, "Download folder", self.app.settings["downloads.dir"])
        if name:
            self.app.settings.set("downloads.dir", name)
        return name

    def do_pick_image(self):
        name, _ = QFileDialog.getOpenFileName(self.win, "Choose a background", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)")
        if not name:
            return False
        img = QImage(name)
        if img.isNull():
            raise ValueError("That file could not be read as an image")
        if img.width() > 2560:
            from PySide6.QtCore import Qt
            img = img.scaledToWidth(2560, Qt.TransformationMode.SmoothTransformation)
        img.save(str(self.app.store.dir / "home-image"), "JPG", 88)
        self.app.settings.set("home.image", str(int(time.time())))
        self.app.settings.set("home.background", "image")
        return True

    def do_set_ai_key(self, value):
        self.app.vault.set_secret(f"ai.{self.app.settings['ai.provider']}", value.strip())

    def do_default_browser(self):
        if sys.platform == "win32":
            os.startfile("ms-settings:defaultapps")

    # new tab page --------------------------------------------------------------------
    def do_home(self):
        s = self.app.settings
        self.do_icons([x["url"] for x in s["home.links"]])
        return {"settings": {k: v for k, v in s.all().items() if k.startswith("home.")}, "private": self.private,
                "engine": (s.engine() or {}).get("name", "the web"), "accent": s["look.accent"],
                "tints": [self.app.palette(self.private)["a"].name(), self.app.palette(self.private)["b"].name()],
                "leagues": {k: v[0] for k, v in services.LEAGUES.items()}}

    def do_icons(self, urls):
        """Get the site icons that are missing. The page hears about each one through its "icons" topic."""
        if not self.private:
            for url in urls[:60]:
                self.app.fetch_icon(url)

    def do_bing(self):
        return Later.thread(services.bing)

    def do_find_city(self, name):
        return Later.thread(lambda: services.find_city(name))

    def do_weather(self):
        c, units = self.app.settings["home.city"], self.app.settings["home.units"]
        if not c:
            return None
        return Later.thread(lambda: {**services.weather(c["lat"], c["lon"], units), "city": c["name"]})

    def do_news(self):
        feeds = list(self.app.settings["home.feeds"])
        return Later.thread(lambda: services.news(feeds))

    def do_sports(self):
        league = self.app.settings["home.league"]
        return Later.thread(lambda: services.sports(league))

    def do_top_sites(self):
        return [] if self.private else self.app.store.top_sites(8)

    def do_recent(self):
        return [] if self.private else self.app.store.rows("SELECT url,title,host,last FROM history ORDER BY last DESC LIMIT 8")

    # to-dos, notes, reading list ----------------------------------------------------------
    def do_todos(self):
        return self.app.store.rows("SELECT * FROM todos ORDER BY done, id DESC LIMIT 200")

    def do_todo_add(self, text):
        self.app.store.run("INSERT INTO todos(text,added) VALUES(?,?)", text[:500], time.time())

    def do_todo_set(self, id, done):
        self.app.store.run("UPDATE todos SET done=? WHERE id=?", int(done), id)

    def do_todo_delete(self, id):
        self.app.store.run("DELETE FROM todos WHERE id=?", id)

    def do_notes(self):
        return self.app.store.rows("SELECT * FROM notes ORDER BY updated DESC")

    def do_note_save(self, body, id=None):
        if id is None:
            return self.app.store.run("INSERT INTO notes(body,updated) VALUES(?,?)", body, time.time()).lastrowid
        self.app.store.run("UPDATE notes SET body=?, updated=? WHERE id=?", body, time.time(), id)
        return id

    def do_note_delete(self, id):
        self.app.store.run("DELETE FROM notes WHERE id=?", id)

    def do_reading(self):
        return self.app.store.rows("SELECT * FROM reading ORDER BY done, added DESC")

    def do_reading_set(self, url, done):
        self.app.store.run("UPDATE reading SET done=? WHERE url=?", int(done), url)

    def do_reading_delete(self, url):
        self.app.store.run("DELETE FROM reading WHERE url=?", url)

    # history ----------------------------------------------------------------------------------
    def do_history(self, q="", before=None, host=""):
        return self.app.store.history(q, 150, before, host)

    def do_history_stats(self):
        store, now = self.app.store, datetime.now()
        since = (now - timedelta(days=91)).replace(hour=0, minute=0, second=0).timestamp()
        days = {r["d"]: r["n"] for r in store.rows("SELECT date(ts,'unixepoch','localtime') d, count(*) n FROM visits WHERE ts>=? GROUP BY d", since)}
        hours = {int(r["h"]): r["n"] for r in store.rows("SELECT strftime('%H',ts,'unixepoch','localtime') h, count(*) n FROM visits WHERE ts>=? GROUP BY h", since)}
        return {"days": days, "hours": [hours.get(h, 0) for h in range(24)], "top": store.top_sites(8),
                "total": store.one("SELECT count(*) n FROM visits")["n"]}

    def do_history_delete(self, ids):
        for i in ids:
            self.app.store.forget_visit(i)

    def do_history_delete_host(self, host):
        self.app.store.clear_history(host=host)

    # bookmarks ----------------------------------------------------------------------------------
    def do_bookmarks(self):
        return self.app.store.bookmarks()

    def _marks(self):
        self.app.bookmarks_changed()

    def do_bookmark_save(self, url, title, folder="", tags="", id=None):
        url = self.app.settings.resolve(url)
        if id is None:
            self.app.store.add_bookmark(url, title, folder, tags)
        else:
            self.app.store.edit_bookmark(id, url, title, folder, tags)
        self._marks()

    def do_bookmark_delete(self, ids):
        gone = [b for b in self.app.store.rows("SELECT * FROM bookmarks") if b["id"] in set(ids)]
        for i in ids:
            self.app.store.run("DELETE FROM bookmarks WHERE id=?", i)
        self._marks()
        return gone

    def do_bookmark_restore(self, rows, folders=()):
        self.app.store.restore_bookmarks(rows)
        for b in rows:      # they may still exist, moved up out of a deleted folder
            self.app.store.run("UPDATE bookmarks SET folder=? WHERE id=?", b["folder"], b["id"])
        for path in folders:
            self.app.store.save_folder(path)
        self._marks()

    def do_bookmarks_move(self, ids, folder):
        folder = self.app.store.clean_path(folder)
        for i in ids:
            self.app.store.run("UPDATE bookmarks SET folder=? WHERE id=?", folder, i)
        self._marks()

    def do_bookmarks_open(self, ids, name):
        rows = {b["id"]: b for b in self.app.store.bookmarks()}
        items = [rows[i] for i in ids if i in rows]
        if items:
            self.win.open_together(items, name[:40] or "Bookmarks")

    def do_folders(self):
        store = self.app.store
        colors = {r["path"]: r["color"] for r in store.rows("SELECT path,color FROM folders")}
        return [{"path": p, "color": colors.get(p, "")} for p in store.folder_paths()]

    def do_folder_save(self, path, old=None, color=None):
        store = self.app.store
        if not store.clean_path(path):
            raise ValueError("Give the folder a name")
        if old:
            path = store.move_folder(old, path)
        path = store.save_folder(path, color)
        self._marks()
        return path

    def do_folder_delete(self, path, keep):
        folders = [p for p in self.app.store.folder_paths() if p == path or p.startswith(path + "/")]
        rows = self.app.store.delete_folder(path, keep)
        self._marks()
        return {"rows": rows, "folders": folders}

    def do_bookmarks_check(self, web=False):
        """Bookmarks that point to the same page, and, when asked, ones whose page is gone."""
        rows, seen, twins = self.app.store.bookmarks(), {}, []
        for b in rows:
            key = strip_tracking(b["url"]).split("#")[0].split("://", 1)[-1].removeprefix("www.").rstrip("/").lower()
            if key in seen:
                twins.append(b["id"])
            seen.setdefault(key, b["id"])
        if not web:
            return {"twins": twins, "dead": []}
        links = [(b["id"], b["url"]) for b in rows if b["url"].startswith("http") and not is_home(host_of(b["url"]))][:1500]
        return Later.thread(lambda: {"twins": twins, "dead": services.dead_links(links)})

    # tabs, groups and sessions --------------------------------------------------------------------------
    def do_tabs(self):
        kv, windows = self.app.store.kv, []
        for i, w in enumerate(x for x in self.app.windows if x.private == self.private):
            windows.append({"id": id(w), "name": f"Window {i + 1}", "groups": w.groups, "tabs": [
                {"id": id(t), "title": t.title, "url": t.url, "host": t.host, "group": t.group, "pinned": t.pinned, "asleep": t.asleep,
                 "sound": t.audible, "current": t is w.current, "used": t.last_active,
                 "ws": (self.app.workspace(t.workspace) or {}).get("name", "Main")} for t in w.tabs if not t.url.startswith("khoj://tabs")]})
        if self.private or not windows:
            return {"windows": windows, "closed": [], "groups": [], "sessions": []}
        return {"windows": windows, "closed": [{"title": d["title"] or d["url"], "url": d["url"], "host": host_of(d["url"])} for d, _ in reversed(self.win.closed)][:25],
                "groups": kv("saved_groups", []),
                "sessions": [{"id": s["id"], "name": s["name"], "saved": s["saved"], "windows": len(s["windows"]),
                              "tabs": sum(len(w["tabs"]) for w in s["windows"])} for s in kv("sessions", [])]}

    def do_tabs_act(self, ids, what, name=""):
        for w in list(self.app.windows):
            if w.private != self.private:
                continue
            tabs = [t for t in w.tabs if id(t) in ids]
            if not tabs:
                continue
            if what == "go":
                w.activate(tabs[0])
                w.raise_()
                w.activateWindow()
            elif what == "close":
                for t in tabs:
                    w.close_tab(t)
            elif what == "sleep":
                for t in tabs:
                    t.sleep()
            elif what == "group":
                here = [t for t in tabs if t.workspace == w.workspace]
                if here:
                    w.add_group(name[:40] or "Group", here)
            elif what == "bookmark" and not self.private:
                w.bookmark_tabs(tabs, name)

    def do_closed_open(self, url):
        w = self.win
        w.closed = [c for c in w.closed if c[0]["url"] != url]
        w.new_tab(url, after=w.current)

    def do_group_open(self, id):
        self.win.open_saved_group(id)

    def do_group_edit(self, id, name="", delete=False):
        store = self.app.store
        saved = store.kv("saved_groups", [])
        if delete:
            saved = [g for g in saved if g["id"] != id]
        for g in saved:
            if g["id"] == id and name:
                g["name"] = name[:40]
        store.set_kv("saved_groups", saved)

    def do_session_save(self, name):
        if not name.strip():
            raise ValueError("Give the session a name")
        self.win.save_session_as(name.strip())

    def do_session_open(self, id):
        s = next((x for x in self.app.store.kv("sessions", []) if x["id"] == id), None)
        for state in s["windows"] if s else []:
            if state["tabs"]:
                self.app.open_window(state=state)

    def do_session_delete(self, id):
        self.app.store.set_kv("sessions", [s for s in self.app.store.kv("sessions", []) if s["id"] != id])

    def do_bookmark_move(self, id, before=None, folder=None):
        store = self.app.store
        if folder is not None:
            store.run("UPDATE bookmarks SET folder=? WHERE id=?", folder, id)
        if before is not None:
            order = [r["id"] for r in store.rows("SELECT id FROM bookmarks ORDER BY pos") if r["id"] != id]
            order.insert(order.index(before), id)
            for pos, i in enumerate(order):
                store.run("UPDATE bookmarks SET pos=? WHERE id=?", pos, i)
        self._marks()

    def do_bookmarks_import(self):
        name, _ = QFileDialog.getOpenFileName(self.win, "Import bookmarks", "", "Bookmarks (*.html *.htm)")
        if not name:
            return ""
        out = importer.import_html(name, self.app.store)
        self._marks()
        return out

    def do_bookmarks_export(self):
        name, _ = QFileDialog.getSaveFileName(self.win, "Export bookmarks", "khoj-bookmarks.html", "Bookmarks (*.html)")
        if name:
            importer.export_html(name, self.app.store)
        return "Bookmarks exported" if name else ""

    def do_import_sources(self):
        return importer.sources()

    def do_import(self, source):
        out = importer.run_import(source, self.app.store, self.app.vault)
        self._marks()
        return out

    # downloads ---------------------------------------------------------------------------------------
    def do_downloads(self, q=""):
        return self.app.downloads.list(q)

    def do_download_action(self, id, what):
        if what == "retry":
            row = self.app.store.one("SELECT url FROM downloads WHERE id=?", id)
            self.app.store.run("DELETE FROM downloads WHERE id=?", id)
            self.app.profile(False, "main")
            self.win.current.load(row["url"])
            return
        self.app.downloads.action(id, what)

    def do_downloads_clear(self):
        self.app.downloads.clear()

    # privacy ----------------------------------------------------------------------------------------------
    def _shield_state(self):
        sh = self.app.shields
        return {"status": sh.status, "rules": sh.rule_count, "malware": len(sh.malware), "updated": sh.updated()}

    def do_privacy(self):
        store = self.app.store
        self.app.shields.flush()
        first = (date.today() - timedelta(days=29)).isoformat()
        days = {}
        for r in store.rows("SELECT * FROM shield_days WHERE day>=?", first):
            days.setdefault(r["day"], {})[r["kind"]] = r["n"]
        totals = {r["kind"]: r["n"] for r in store.rows("SELECT kind,sum(n) n FROM shield_days GROUP BY kind")}
        perms = [{"origin": p.origin().toString(), "kind": p.permissionType().name, "granted": p.state() == QWebEnginePermission.State.Granted}
                 for p in self.app.profile(False, "main").listAllPermissions()
                 if p.state() in (QWebEnginePermission.State.Granted, QWebEnginePermission.State.Denied)]
        return {"days": [{"day": (d := (date.today() - timedelta(days=29 - i)).isoformat()), **days.get(d, {})} for i in range(30)],
                "totals": totals, "hosts": store.rows("SELECT * FROM shield_hosts ORDER BY n DESC LIMIT 10"),
                "shields": self._shield_state(), "permissions": perms, "cookies": self.app.cookies(self.app.profile(False, "main")).summary(),
                "off": [r["host"] for r in store.rows("SELECT host FROM sites WHERE key='shields'")]}

    def do_permission_reset(self, origin, kind):
        for p in self.app.profile(False, "main").listAllPermissions():
            if p.origin().toString() == origin and p.permissionType().name == kind:
                p.reset()

    def do_cookies_delete(self, host):
        self.app.edge.delete_host(host)
        return self.app.cookies(self.app.profile(False, "main")).delete_host(host, exact=True)

    def do_shield_on(self, host):
        self.app.shields.set_site(host, True)

    def do_update_lists(self):
        self.app.shields.reload(force=True)

    def do_clear(self, hours, what):
        self.app.clear_data(what, 0 if not hours else time.time() - hours * 3600)

    # security -----------------------------------------------------------------------------------------------
    def do_security(self):
        s, sh = self.app.settings, self.app.shields
        rows = self.app.vault.all() if self.app.vault.ready else []
        weak, seen, reused = 0, {}, 0
        for r in rows:
            pw = self.app.vault.reveal(r)
            weak += bool(weakness(pw))
            seen.setdefault(pw, set()).add(r["origin"])
        reused = sum(len(v) for v in seen.values() if len(v) > 1)
        lists_ok = sh.status == "ready"
        checks = [
            {"id": "engine", "ok": True, "info": True, "title": f"Chromium {qWebEngineChromiumVersion()}",
             "text": f"Security fixes backported up to Chromium {qWebEngineChromiumSecurityPatchVersion()}. Update with: pip install -U PySide6"},
            {"id": "sandbox", "ok": "--no-sandbox" not in os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "") and not os.environ.get("QTWEBENGINE_DISABLE_SANDBOX"),
             "title": "Page sandbox", "text": "Each site renders in a restricted process."},
            {"id": "malware", "ok": s["privacy.malware"] and bool(sh.malware), "title": "Dangerous-site blocking", "setting": "privacy.malware",
             "text": f"{len(sh.malware):,} known malware, phishing and scam addresses are blocked." if sh.malware else "The list has not loaded."},
            {"id": "https", "ok": s["privacy.https"], "title": "HTTPS-only mode", "setting": "privacy.https",
             "text": "Khoj asks before opening any page over an unencrypted connection."},
            {"id": "shields", "ok": s["privacy.shields"] and lists_ok, "title": "Ad and tracker blocking", "setting": "privacy.shields",
             "text": f"{sh.rule_count:,} rules loaded." if lists_ok else f"Filter lists: {sh.status}"},
            {"id": "cookies", "ok": s["privacy.third_party_cookies"], "title": "Third-party cookies blocked", "setting": "privacy.third_party_cookies",
             "text": "Stops the most common way of following you between sites."},
            {"id": "dns", "ok": bool(s["privacy.dns"]), "title": "Encrypted DNS", "link": "khoj://settings/#privacy",
             "text": "Your network can't see which sites you look up." if s["privacy.dns"] else "Your network can see which sites you look up. Choose a resolver in Settings."},
            {"id": "vault", "ok": self.app.vault.ready, "title": "Password encryption",
             "text": "Saved passwords use AES-256, with the key locked to your account on this computer." if self.app.vault.ready else self.app.vault.error},
            {"id": "weak", "ok": not weak, "title": "Password strength", "link": "khoj://passwords",
             "text": f"{weak} of {len(rows)} saved passwords are weak." if weak else f"{len(rows)} saved, none weak." if rows else "No passwords saved."},
            {"id": "reused", "ok": not reused, "title": "Password reuse", "link": "khoj://passwords",
             "text": f"{reused} sites share a password with another site." if reused else "No password is used on more than one site."},
        ]
        return {"checks": checks}

    # passwords --------------------------------------------------------------------------------------------------
    def do_passwords(self):
        vault, out, uses = self.app.vault, [], {}
        rows = vault.all() if vault.ready else []
        plain = {r["id"]: vault.reveal(r) for r in rows}
        for r in rows:
            uses.setdefault(plain[r["id"]], set()).add(r["origin"])
        for r in rows:
            pw = plain[r["id"]]
            out.append({"id": r["id"], "origin": r["origin"], "username": r["username"], "added": r["added"], "weak": weakness(pw),
                        "reused": len(uses[pw]) - 1, "breached": self._breaches.get(r["id"])})
        return {"items": out, "error": vault.error}

    def _login(self, id):
        return self.app.store.one("SELECT * FROM passwords WHERE id=?", id)

    def do_password_reveal(self, id):
        return self.app.vault.reveal(self._login(id))

    def do_password_copy(self, id):
        clip, pw = QGuiApplication.clipboard(), self.do_password_reveal(id)
        clip.setText(pw)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(45000, lambda: clip.clear() if clip.text() == pw else None)

    def do_password_save(self, origin, username, password):
        url = QUrl(self.app.settings.resolve(origin))
        if not url.host() or not password:
            raise ValueError("Enter a site and a password")
        port = f":{url.port()}" if url.port() != -1 else ""
        self.app.vault.save(f"{url.scheme()}://{url.host()}{port}", username, password)

    def do_password_delete(self, id):
        self.app.store.run("DELETE FROM passwords WHERE id=?", id)

    def do_password_generate(self, length=20):
        return generate(min(64, int(length)))

    def do_password_breaches(self):
        items = {r["id"]: self.app.vault.reveal(r) for r in self.app.vault.all()}
        later = Later()

        def got(result, error):
            if result is not None:
                self._breaches = result
            later.resolve(sum(1 for n in (result or {}).values() if n), error)
        Later.thread(lambda: {i: services.breached(p) for i, p in items.items()}).then(got)
        return later

    # extensions --------------------------------------------------------------------------------------------------
    def do_extensions(self):
        return self.app.extensions.list()

    def do_extension_folder(self):
        name = QFileDialog.getExistingDirectory(self.win, "Unpacked extension folder")
        return self.app.extensions.install_path(name) if name else None

    def do_extension_file(self):
        name, _ = QFileDialog.getOpenFileName(self.win, "Extension package", "", "Extensions (*.crx *.zip)")
        return self.app.extensions.install_path(name) if name else None

    def do_extension_store(self, text):
        return self.app.extensions.install_store(text)

    def do_extension_enable(self, id, on):
        self.app.extensions.set_enabled(id, on)

    def do_extension_remove(self, id):
        self.app.extensions.remove(id)

    # task manager ---------------------------------------------------------------------------------------------------
    def do_tasks(self):
        me, now = os.getpid(), {}
        try:
            kids = psutil.Process(me).children(recursive=True)
        except psutil.Error:
            kids = []
        for proc in [psutil.Process(me), *kids]:
            p = self._procs.get(proc.pid)
            p = now[proc.pid] = p if p and p == proc else proc
            try:
                p.cpu = p.cpu_percent() / psutil.cpu_count()
                p.mem = getattr(p.memory_info(), "private", None) or p.memory_info().rss
                if not hasattr(p, "kind"):
                    cmd = p.cmdline()
                    p.kind = next((a[7:] for a in cmd if a.startswith("--type=")), "browser" if p.pid == me else "helper")
                    p.sub = next((a.split("=", 1)[1].split(".")[0] for a in cmd if a.startswith("--utility-sub-type=")), "")
            except psutil.Error:
                p.cpu, p.mem, p.kind, p.sub = 0, 0, getattr(p, "kind", "helper"), ""
        self._procs = now
        tabs = []
        for wi, w in enumerate(self.app.windows):
            for t in w.tabs:
                pid = t.page.renderProcessPid() if t.page and not t.asleep else 0
                p = now.get(pid)
                tabs.append({"key": id(t), "title": "Private tab" if w.private and not self.private else t.title, "host": "" if w.private and not self.private else t.host,
                             "pid": pid, "cpu": p.cpu if p else 0, "mem": p.mem if p else 0, "asleep": t.asleep, "audible": t.audible,
                             "current": t is w.current, "page": t.url.startswith("khoj://")})
        used = {t["pid"] for t in tabs}
        names = {"browser": "Khoj itself", "gpu-process": "Graphics", "utility": "Service", "renderer": "Panels and background pages", "crashpad-handler": "Crash handler"}
        other = [{"name": names.get(p.kind, p.kind) + (f" ({p.sub})" if p.sub else ""), "pid": p.pid, "cpu": p.cpu, "mem": p.mem}
                 for p in now.values() if p.pid not in used]
        vm = psutil.virtual_memory()
        return {"tabs": tabs, "other": sorted(other, key=lambda p: -p["mem"]), "mem": sum(p.mem for p in now.values()),
                "cpu": sum(p.cpu for p in now.values()), "ram_used": vm.percent, "ram_total": vm.total}

    def _tab(self, key):
        return next(((w, t) for w in self.app.windows for t in w.tabs if id(t) == key), (None, None))

    def do_task_action(self, key, what):
        w, t = self._tab(key)
        if t:
            if what == "close":
                w.close_tab(t)
            elif what == "show":
                w.activate(t)
                w.raise_()
                w.activateWindow()
            elif what == "sleep":
                return t.sleep()

    # assistant -----------------------------------------------------------------------------------------------------------
    def do_ai_models(self):
        return Later.thread(self.app.assistant.models())

    def do_ai_provider(self, value):
        s = self.app.settings
        for key, v in (("ai.model", ""), ("ai.base", PROVIDERS[value][1]), ("ai.provider", value)):
            s.set(key, v)

    def do_ai_setup(self, pick=False):
        """Use the model files in a folder the user picks, or in the usual place they agree to."""
        folder = ""
        if pick:
            folder = QFileDialog.getExistingDirectory(self.win, "Folder with your model files", self.app.settings["ai.folder"])
            if not folder:
                return None
        return self._ai_folder(folder)

    def do_ai_look(self):
        return Later.thread(find_folder)

    def do_ai_use(self, folder):
        return self._ai_folder(folder)

    def _ai_folder(self, folder):
        later, local = Later(), self.app.assistant.local

        def done(result, error):
            for k, v in (result or {}).items():
                self.app.settings.set(k, v)
            later.resolve(result and result["ai.folder"], error)
        run(lambda: local.set_up(folder), done)
        return later

    def do_ai_warm(self):
        s, local = self.app.settings, self.app.assistant.local
        if s["ai.provider"] == "local" and s["ai.model"] and local.state == "off":
            run(local.warm, lambda *_: self.app.push("assistant"))

    def do_ai_unload(self):
        return Later.thread(self.app.assistant.local.stop)

    def do_ai_status(self):
        s = self.app.settings
        q, self.app.pending_question = self.app.pending_question, None
        cur = self.win.current
        local = s["ai.provider"] == "local"
        return {"model": s["ai.model"], "label": self.app.assistant.label(), "provider": PROVIDERS.get(s["ai.provider"], ("Custom",))[0], "question": q,
                "files": local, "loaded": local and self.app.assistant.local.state, "think": s["ai.think"],
                "local": local or host_of(s["ai.base"]) in ("localhost", "127.0.0.1"),
                "page": {"title": cur.title, "host": cur.host} if cur and cur.url.startswith("http") else None,
                "chat": self.app.store.kv("ai.chat", []) if not self.private else []}

    def do_ai_send(self, messages, use_page=False):
        cur = self.win.current
        if not use_page or not cur or not cur.page:
            return self.app.assistant.send(messages)
        later = Later()

        def got(text):
            try:
                later.resolve(self.app.assistant.send(messages, f"{cur.title}\n{cur.url}\n\n{text}"))
            except Exception as e:
                later.resolve(error=e)
        cur.page.toPlainText(got)
        return later

    def do_ai_poll(self, id):
        return self.app.assistant.poll(id)

    def do_ai_stop(self, id):
        self.app.assistant.stop(id)

    def do_ai_save(self, chat):
        if not self.private:
            self.app.store.set_kv("ai.chat", chat[-60:])

    # profiles, about --------------------------------------------------------------------------------------------------------
    def do_profiles(self):
        root = self.app.store.dir.parent
        return {"current": self.app.store.dir.name, "items": sorted(p.name for p in root.iterdir() if (p / "khoj.db").exists())}

    def do_profile_open(self, name):
        name = "".join(c for c in name if c.isalnum() or c in " -_").strip()[:40]
        if not name:
            raise ValueError("Use letters and numbers for the name")
        self.app.spawn(["--profile", name])

    def do_profile_delete(self, name):
        root = self.app.store.dir.parent
        path = root / name
        if path.parent != root or name == self.app.store.dir.name or not (path / "khoj.db").exists():
            raise ValueError("That profile can't be deleted")
        if self.app.profile_running(path):
            raise ValueError("Close that profile's windows first")
        shutil.rmtree(path)

    def do_about(self):
        return {"version": __version__, "qt": qVersion(), "chromium": qWebEngineChromiumVersion(), "patched": qWebEngineChromiumSecurityPatchVersion(),
                "python": platform.python_version(), "os": QSysInfo.prettyProductName(), "data": str(self.app.store.dir)}


