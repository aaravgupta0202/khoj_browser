"""Application object: profiles, windows, sessions and startup."""
import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from collections import OrderedDict
from pathlib import Path

import psutil
import shiboken6
from PySide6.QtCore import QBuffer, QByteArray, QDateTime, QEvent, QIODevice, QLocale, QObject, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket, QNetworkCookie
from PySide6.QtWebEngineCore import (QWebEngineGlobalSettings, QWebEngineProfile, QWebEngineProfileBuilder, QWebEngineScript,
                                     QWebEngineSettings)
from PySide6.QtWidgets import QApplication

from .core import scheme, services
from .core.ai import PROVIDERS, Assistant
from .core.api import Api
from .core.downloads import Downloads
from .core.extensions import Extensions
from .core.guard import ascii_host
from .core.settings import FLAGS, Settings
from .core.shields import Interceptor, Shields, is_local, site_of
from .core.store import Store, host_of
from .core.tasks import run
from .core.vault import Vault
from .ui import motion, theme
from .ui.edge import Edge
from .ui.webview import content_script, script
from .ui.window import BrowserWindow

STARTUP_KEYS = ("flags", "flags.extra", "privacy.webrtc", "look.system_titlebar", "privacy.dns")


class CookieJar(QObject):
    """Mirror of a profile's cookies, because Qt only reports them as events, and not at all those saved by an earlier run."""
    def __init__(self, profile):
        super().__init__(profile)
        self.store, self.items = profile.cookieStore(), {}
        if not profile.isOffTheRecord():
            for c in self.saved(Path(profile.persistentStoragePath()) / "Cookies"):
                self.items[self._key(c)] = c
        self.store.cookieAdded.connect(self._add)
        self.store.cookieRemoved.connect(self._remove)
        self.store.loadAllCookies()

    @staticmethod
    def saved(file):
        """What the engine is about to load. Opened as immutable, so that the engine never meets a lock of ours."""
        if not file.exists():
            return []
        out, kinds = [], {0: QNetworkCookie.SameSite.None_, 1: QNetworkCookie.SameSite.Lax, 2: QNetworkCookie.SameSite.Strict}
        now, epoch = time.time(), 11644473600        # the file counts microseconds from 1601
        try:
            db = sqlite3.connect(f"{file.absolute().as_uri()}?immutable=1", uri=True)
            try:
                rows = db.execute("SELECT name, value, host_key, path, expires_utc, is_secure, is_httponly, samesite FROM cookies WHERE is_persistent = 1").fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            return []
        for name, value, host, path, expires, secure, http, site in rows:
            until = expires / 1e6 - epoch
            if until <= now:
                continue
            c = QNetworkCookie(name.encode(), value.encode())
            c.setDomain(host)
            c.setPath(path)
            c.setExpirationDate(QDateTime.fromSecsSinceEpoch(int(until)))
            c.setSecure(bool(secure))
            c.setHttpOnly(bool(http))
            c.setSameSitePolicy(kinds.get(site, QNetworkCookie.SameSite.Default))
            out.append(c)
        return out

    @staticmethod
    def _key(c):
        return (bytes(c.name()), c.domain(), c.path())

    def _add(self, c):
        self.items[self._key(c)] = c

    def _remove(self, c):
        self.items.pop(self._key(c), None)

    def summary(self):
        out = {}
        for c in list(self.items.values()):
            host = c.domain().lstrip(".")
            out[host] = out.get(host, 0) + 1
        return sorted(({"host": h, "n": n} for h, n in out.items()), key=lambda r: (-r["n"], r["host"]))

    def delete_host(self, host, exact=False):
        n = 0
        for c in list(self.items.values()):
            d = c.domain().lstrip(".").removeprefix("www.")
            h = host.removeprefix("www.")
            if d == h or (not exact and (h.endswith("." + d) or d.endswith("." + h))):
                self.store.deleteCookie(c)
                n += 1
        return n


class Khoj(QObject):
    def __init__(self, qt, store, settings):
        super().__init__()
        self.qt, self.store, self.settings = qt, store, settings
        self.windows, self.active = [], None
        self._icon_tries = set()
        self.icon_cache, self.cert_ok, self.pending_question = {}, set(), None
        self._profiles, self._jars, self._quitting = {}, {}, False
        self._startup = {k: settings[k] for k in STARTUP_KEYS}
        self._private = None
        self._load_icons()
        self.vault = Vault(store)
        self.shields = Shields(store, settings)
        self.shields.status_changed.connect(self._shields_changed)
        self.shields.site_changed.connect(self._shields_changed)
        self.workspaces = store.kv("workspaces") or [{"id": "main", "name": "Main", "icon": "house", "isolated": False}]
        self.downloads = Downloads(store, settings)
        if settings["ai.model"] and settings["ai.provider"] == "local" and not settings["ai.folder"]:      # chosen when Ollama was the default
            settings.set("ai.provider", "ollama")
            settings.set("ai.base", settings["ai.base"] or PROVIDERS["ollama"][1])
        self.assistant = Assistant(settings, self.vault)
        self.edge = Edge(self)          # the second engine, started by the first site that needs it
        self.api = Api(self)
        self.extensions = Extensions(store, self.profile(False, "main"))
        QTimer.singleShot(1200, self.extensions.restore)
        self.shields.reload()

        self._save = QTimer(self, singleShot=True, interval=1500)
        self._save.timeout.connect(self.save_session)
        self._sleeper = QTimer(self, interval=30000)
        self._sleeper.timeout.connect(self._sleep_idle)
        self._sleeper.start()
        self._restyle = QTimer(self, singleShot=True, interval=40)
        self._restyle.timeout.connect(self._apply_look)
        settings.changed.connect(self._on_setting)
        motion.configure(settings["look.motion"])
        motion.Surfaces(qt)
        qt.styleHints().colorSchemeChanged.connect(lambda _: self._restyle.start())
        self.downloads.finished.connect(self._download_done)
        self.downloads.risky.connect(self._ask_download)
        self.downloads.changed.connect(lambda: self.push("downloads"))
        self.extensions.changed.connect(lambda: self.push("extensions"))
        qt.aboutToQuit.connect(self._shutdown)

    def log(self, text):
        print(f"[khoj] {text}", file=sys.stderr, flush=True)

    # engine profiles --------------------------------------------------------------
    def workspace(self, wid):
        return next((w for w in self.workspaces if w["id"] == wid), None)

    def profile(self, private, workspace="main"):
        if private:
            if self._private is None:
                self._private = self._configure(QWebEngineProfile(self), True)
            return self._private
        ws = self.workspace(workspace) or {}
        name = f"ws-{workspace}" if ws.get("isolated") else "web"
        if name not in self._profiles:
            b = QWebEngineProfileBuilder()
            b.setPersistentStoragePath(str(self.store.dir / name))
            b.setCachePath(str(self.store.dir / name / "cache"))
            b.setHttpCacheMaximumSize(self.settings["perf.cache_mb"] * 1024 * 1024)
            b.setPersistentPermissionsPolicy(QWebEngineProfile.PersistentPermissionsPolicy.StoreOnDisk)
            self._profiles[name] = self._configure(b.createProfile(name, self), False)
            self.cookies(self._profiles[name])      # start listening now, so that "forget this site" knows every cookie
        return self._profiles[name]

    def _configure(self, profile, private):
        profile._handler = scheme.SchemeHandler(self, private)
        profile._stubs = scheme.StubHandler(self.shields, profile)
        profile.installUrlSchemeHandler(b"khojstub", profile._stubs)
        profile._scriptlets, profile._farble = OrderedDict(), None
        profile.installUrlSchemeHandler(b"khoj", profile._handler)
        profile._interceptor = Interceptor(self.shields, private, profile)
        profile.setUrlRequestInterceptor(profile._interceptor)
        profile.cookieStore().setCookieFilter(self._cookie_allowed)
        if not private:
            profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)
        profile.scripts().insert(content_script())
        profile.scripts().insert(script("khoj-mend", (theme.ASSETS / "scripts/mend.js").read_text("utf8"), QWebEngineScript.InjectionPoint.DocumentCreation, frames=True))
        profile.scripts().insert(script("khoj-passkey", (theme.ASSETS / "scripts/passkey.js").read_text("utf8"), QWebEngineScript.InjectionPoint.DocumentCreation, world=0, frames=True))
        self._install_farble(profile)
        profile.downloadRequested.connect(lambda r: self.downloads.accept(r, private))
        profile.setNotificationPresenter(self._notify)
        self._web_settings(profile)
        return profile

    def install_scriptlets(self, profile, host):
        """Scriptlets go on the profile, not the page: only those are certain to run before a page's first line."""
        have = profile._scriptlets
        if host in have:
            have.move_to_end(host)
            return
        code = self.shields.script_for(host)
        s = script(f"khoj-scriptlets-{host}", code, QWebEngineScript.InjectionPoint.DocumentCreation, world=0, frames=True) if code else None
        have[host] = s
        if s:
            profile.scripts().insert(s)
        if len(have) > 40:
            _, old = have.popitem(last=False)
            if old:
                profile.scripts().remove(old)

    def _shields_changed(self):
        for profile in self.all_profiles():
            for s in filter(None, profile._scriptlets.values()):
                profile.scripts().remove(s)
            profile._scriptlets.clear()
            self._install_farble(profile)

    def all_profiles(self):
        return [*self._profiles.values(), *([self._private] if self._private else [])]

    def _install_farble(self, profile):
        if profile._farble:
            profile.scripts().remove(profile._farble)
            profile._farble = None
        if self.settings["privacy.farble"] and self.settings["privacy.shields"]:
            source = (theme.ASSETS / "scripts/farble.js").read_text("utf8")
            if not hasattr(profile, "_seed"):
                profile._seed = os.urandom(8).hex()
            source = source.replace("__SEED__", profile._seed).replace("__OFF__", json.dumps(sorted(self.shields._off)))
            profile._farble = script("khoj-farble", source, QWebEngineScript.InjectionPoint.DocumentCreation, world=0, frames=True)
            profile.scripts().insert(profile._farble)

    def _cookie_allowed(self, request):
        if not request.thirdParty or not self.settings["privacy.third_party_cookies"]:
            return True
        page = host_of(request.firstPartyUrl.toString())
        if not self.shields.enabled_for(page):
            return True
        start, site = site_of(request.firstPartyUrl.host()), site_of(request.origin.host())
        return any(p.arrived_from(start, site) for home in self.all_profiles() for p in list(getattr(home, "_pages", ())))

    def cookies(self, profile):
        key = id(profile)
        if key not in self._jars:
            self._jars[key] = CookieJar(profile)
        return self._jars[key]

    def _web_settings(self, profile):
        s, ws, A = self.settings, profile.settings(), QWebEngineSettings.WebAttribute
        for attr, on in {
            A.JavascriptEnabled: s["web.javascript"], A.JavascriptCanOpenWindows: s["web.popups"],
            A.PlaybackRequiresUserGesture: not s["web.autoplay"], A.PdfViewerEnabled: s["web.pdf"], A.PluginsEnabled: s["web.pdf"],
            A.WebRTCPublicInterfacesOnly: s["privacy.webrtc"], A.ReadingFromCanvasEnabled: not s["privacy.canvas"],
            A.FullScreenSupportEnabled: True, A.ScrollAnimatorEnabled: s["look.motion"], A.ScreenCaptureEnabled: True,
            A.BackForwardCacheEnabled: True, A.LocalContentCanAccessRemoteUrls: False, A.HyperlinkAuditingEnabled: False, A.LocalContentCanAccessFileUrls: False,
            A.DnsPrefetchEnabled: not s["privacy.dns"],
        }.items():
            ws.setAttribute(attr, on)
        ws.setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.AllowAllUnknownUrlSchemes)     # so that Page.acceptNavigationRequest is asked, which never says yes
        default = QWebEngineProfile.defaultProfile().httpUserAgent()
        custom = s["web.user_agent"]
        # Same engine and version as Chrome; only the Qt token goes, since some sites refuse unknown names.
        profile.setHttpUserAgent(custom or " ".join(p for p in default.split() if not p.startswith("QtWebEngine/")))
        # the engine sends no Accept-Language unless told to, so default to the system's languages
        profile.setHttpAcceptLanguage(s["web.language"] or accept_language(QLocale.system().uiLanguages()))
        profile.setSpellCheckEnabled(s["web.spellcheck"])

    def _notify(self, note):
        win = self.front_window(False)
        note.show()

        def click():
            note.click()
            win.raise_()
        win.toast(f"{ascii_host(note.origin())}: {note.title()}", "Open", click)

    # windows ------------------------------------------------------------------------
    def open_window(self, private=False, state=None, url=None, tabs=None, size=None):
        """`tabs` is (window, tabs to take from it)."""
        w = BrowserWindow(self, private, state)
        w.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.windows.append(w)
        if size:
            w.resize(size)
        if tabs:
            w.show()
            w.take_tabs(*tabs)
        if not w.tabs or url:
            w.new_tab(url or "khoj://newtab")
        w.showMaximized() if state and state.get("max") else w.show()
        self.active = w
        return w

    def front_window(self, private=False):
        if self.active in self.windows and self.active.private == private:
            return self.active
        return next((w for w in self.windows if w.private == private), None) or self.windows[-1]

    def window_closing(self, w):
        last_normal = not w.private and sum(not x.private for x in self.windows) == 1
        if last_normal and not self._quitting:
            self.save_session()
        if w in self.windows:
            self.windows.remove(w)
        if self.active is w:
            self.active = None
        if w.private and not any(x.private for x in self.windows):
            QTimer.singleShot(500, self._forget_private)
        elif not last_normal:
            self.save_later()

    def _forget_private(self):
        """Drop the whole private profile once its last window has gone."""
        if self._private and not any(w.private for w in self.windows):
            self._jars.pop(id(self._private), None)
            self._private.deleteLater()
            self._private = None

    def quit(self):
        self.save_session()
        self.assistant.local.close()
        self._quitting = True
        for w in list(self.windows):
            w._closing = True
            w.close()
        self.qt.quit()

    def spawn(self, args):
        base = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "khoj"]
        if self.root_arg:
            args = [*args, "--data-dir", self.root_arg]
        subprocess.Popen(base + args, cwd=None if getattr(sys, "frozen", False) else str(Path(__file__).resolve().parent.parent))

    root_arg = None

    def restart(self):
        self.save_session()
        self.server.close()
        self.spawn(["--profile", self.store.dir.name, "--wait", str(os.getpid())])
        self.quit()

    def needs_restart(self):
        return any(self.settings[k] != v for k, v in self._startup.items())

    @staticmethod
    def server_name(directory):
        return "khoj-" + hashlib.sha256(str(directory).lower().encode()).hexdigest()[:20]

    def profile_running(self, directory):
        s = QLocalSocket()
        s.connectToServer(self.server_name(directory))
        return s.waitForConnected(200)

    def listen(self):
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self.server_name(self.store.dir))
        self.server.newConnection.connect(self._incoming)
        self.server.listen(self.server_name(self.store.dir))

    def _incoming(self):
        sock = self.server.nextPendingConnection()

        def read():
            urls = bytes(sock.readAll()).decode().split("\n")
            w = self.front_window(False)
            for u in filter(None, urls):
                w.open_url(self.settings.resolve(u), new=True)
            w.setWindowState(w.windowState() & ~Qt.WindowState.WindowMinimized)
            w.raise_()
            w.activateWindow()
        sock.readyRead.connect(read)

    # session -------------------------------------------------------------------------
    def save_later(self):
        if not self._quitting:
            self._save.start()

    def save_session(self):
        if self._quitting:
            return
        self.push("tabs")
        states = [w.state() for w in self.windows if not w.private and w.tabs]
        if states:
            self.store.set_kv("session", states)

    def start(self, urls=()):
        mode, saved = self.settings["start.mode"], self.store.kv("session", [])
        crashed = self.store.kv("running", False)
        self.store.set_kv("running", True)
        if not self.settings["welcomed"]:
            w = self.open_window(url="khoj://welcome")
        elif mode == "restore" and saved:
            for state in saved:
                w = self.open_window(state=state)
        elif mode == "pages" and self.settings["start.pages"]:
            w = self.open_window(url=self.settings.resolve(self.settings["start.pages"][0]))
            for u in self.settings["start.pages"][1:]:
                w.new_tab(self.settings.resolve(u), activate=False)
        else:
            w = self.open_window()
            if crashed and saved:
                def bring_back():
                    for state in saved:
                        self.open_window(state=state)
                w.infobar("undo-2", "Khoj didn't close properly last time.", [("Restore tabs", bring_back)])
        for u in urls:
            w.open_url(self.settings.resolve(u), new=True)
        return w

    # settings and styling -----------------------------------------------------------------
    def palette(self, private=False):
        return theme.build(self.settings, private)

    def _on_setting(self, key):
        if key == "look.motion":
            motion.configure(self.settings[key])
        if key.startswith("look."):
            self._restyle.start()
        if key.startswith(("web.", "privacy.", "look.motion")):
            for p in [*self._profiles.values(), *([self._private] if self._private else [])]:
                self._web_settings(p)
        if key == "perf.cache_mb":
            for p in self._profiles.values():
                p.setHttpCacheMaximumSize(self.settings[key] * 1024 * 1024)
        if key.startswith("layout.") and key != "layout.new_tab" or key == "panels":
            for w in self.windows:
                w.veil.cover(w.rect())
                w.layout_chrome()
        if key == "keys":
            for w in self.windows:
                w.bind_keys()
        if key == "web.force_dark":
            for w in self.windows:
                if w.current and w.current.url.startswith("http"):
                    w.view.reload()
        if key in ("privacy.farble", "privacy.shields"):
            self._shields_changed()
        self.push("settings", key)

    def _apply_look(self):
        for w in self.windows:
            w.veil.cover(w.rect())
            w.apply_theme()
            w.layout_chrome()
        self.push("theme")

    def push(self, topic, detail=""):
        """Tell open khoj:// pages that something they may be showing has changed."""
        code = f"window.khojChanged && khojChanged({topic!r}, {detail!r})"
        for w in self.windows:
            pages = [t.page for t in w.tabs if t.page and t.url.startswith("khoj://") and not t.asleep]
            pages += [v.page() for k, v in w.dock.views.items() if not k.startswith("web:")]
            for p in pages:
                p.runJavaScript(code)

    def bookmarks_changed(self):
        for w in self.windows:
            w.refresh_bookmarks()
            w._refresh_toolbar()

    def workspaces_changed(self):
        self.store.set_kv("workspaces", self.workspaces)
        for w in self.windows:
            w._fill_rail()
            w.refresh_tabs()

    def delete_workspace(self, ws):
        self.workspaces = [w for w in self.workspaces if w["id"] != ws["id"]]
        for w in self.windows:
            for t in [t for t in w.tabs if t.workspace == ws["id"] and t is not w.current]:
                w.close_tab(t)
            if w.workspace == ws["id"]:
                doomed = w.current
                w.set_workspace("main")
                if doomed:
                    w.close_tab(doomed)
        if ws.get("isolated"):
            p = self.profile_by_name(f"ws-{ws['id']}")
            if p:
                p.cookieStore().deleteAllCookies()
                p.clearHttpCache()
            self.store.set_kv("trash", self.store.kv("trash", []) + [f"ws-{ws['id']}", f"edge/EBWebView/ws-{ws['id']}"])     # removed on next start
        self.workspaces_changed()

    def profile_by_name(self, name):
        return self._profiles.get(name)

    # housekeeping ---------------------------------------------------------------------------
    def _sleep_idle(self):
        hours = self.settings["tabs.archive_hours"]
        if hours:
            for w in self.windows:
                for t in list(w.tabs):
                    if t.last_active < time.time() - hours * 3600 and not (t.pinned or t.group or t.audible or t in w.shown_tabs):
                        w.close_tab(t)          # still there under "Reopen closed tab" and in history
        minutes = {"balanced": 30, "max": 5}.get(self.settings["perf.saver"])
        if not minutes:
            return
        if self.memory_is_low():
            minutes = 2
        cutoff = time.time() - minutes * 60
        for w in self.windows:
            for t in w.tabs:
                if t not in w.shown_tabs and t.last_active < cutoff and not t.asleep and not self.store.site(t.host, "awake"):
                    t.doze()

    @staticmethod
    def memory_is_low():
        m = psutil.virtual_memory()
        return m.available < max(m.total * 0.1, 700 * 2 ** 20)

    def _ask_download(self, did, name, site):
        decide = self.downloads.decide
        self.front_window(did < 0).infobar("shield-alert", f"{name} from {site or 'this page'} can run programs on this computer. Keep it only if you trust the site.",
                                           [("Discard", lambda: decide(did, False)), ("Keep", lambda: decide(did, True))])

    def _download_done(self, state, name):
        w = self.front_window(False)
        if state == "done":
            w.toast(f"Downloaded {name}", "Show", lambda: w.run("downloads"))
        elif state == "interrupted":
            w.toast(f"{name} failed to download", "Details", lambda: w.run("downloads"))

    def clear_data(self, what, since=0.0):
        if "history" in what:
            self.store.clear_history(since)
            self._profiles["web"].clearAllVisitedLinks()
        if "downloads" in what:
            self.store.run("DELETE FROM downloads WHERE state!='active' AND started>=?", since)
        if "stats" in what:
            self.store.run("DELETE FROM shield_days")
            self.store.run("DELETE FROM shield_hosts")
        for p in self._profiles.values():
            if "cookies" in what:
                p.cookieStore().deleteAllCookies()
            if "cache" in what:
                p.clearHttpCache()
        self.edge.clear(what)
        if "cookies" in what:
            for jar in self._jars.values():
                jar.items.clear()
        self.push("history")

    def _shutdown(self):
        self.shields.flush()
        self.store.set_kv("running", False)
        if self.settings["privacy.clear_on_exit"]:
            self.clear_data(self.settings["privacy.clear_on_exit"])
        # Pages must go before their profile, and the profile before the process: that is when the
        # engine writes recent cookies and site data to disk.
        for w in list(self.windows):
            w._closing = True
            w.close()
        self.edge.close()
        for w in self.qt.topLevelWidgets():
            w.deleteLater()
        for _ in range(3):
            self.qt.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        for profile in [*self._profiles.values(), *([self._private] if self._private else [])]:
            shiboken6.delete(profile)
        self._profiles, self._private = {}, None

    # favicons -----------------------------------------------------------------------------------
    def _load_icons(self):
        for r in self.store.rows("SELECT key,value FROM kv WHERE key LIKE 'icon.%'"):
            px = QPixmap()
            import base64
            if px.loadFromData(base64.b64decode(r["value"].strip('"'))):
                self.icon_cache[r["key"][5:]] = QIcon(px)

    def favicon_png(self, host):
        if host and "." not in host and (theme.ASSETS / "pages" / f"{host}.js").is_file():
            return (theme.ASSETS / "brand" / "khoj.png").read_bytes()
        ico = self.icon_cache.get(host) or self.icon_cache.get(host.removeprefix("www."))
        return self._png(theme.legible(ico, theme.build(self.settings)["dark"]).pixmap(QSize(64, 64)) if ico else self._letter(host))

    @staticmethod
    def _letter(host):
        """A coloured initial for sites whose icon we have not seen, so nothing is fetched just to draw one."""
        name = host.removeprefix("www.").removeprefix("mail.") or "?"
        px = QPixmap(64, 64)
        px.fill(Qt.GlobalColor.transparent)
        q = QPainter(px)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor.fromHsl(int(hashlib.md5(name.encode()).hexdigest()[:4], 16) % 360, 95, 95))
        q.drawRoundedRect(px.rect(), 16, 16)
        font = q.font()
        font.setPixelSize(34)
        font.setBold(True)
        q.setFont(font)
        q.setPen(QColor("white"))
        q.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, name[0].upper())
        q.end()
        return px

    @staticmethod
    def _png(px):
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        px.save(buf, "PNG")
        return bytes(data)

    def remember_icon(self, host, ico):
        if host:
            import base64
            self.icon_cache[host] = ico
            self.store.set_kv(f"icon.{host}", base64.b64encode(self._png(ico.pixmap(QSize(64, 64)))).decode())

    def fetch_icon(self, url):
        """Get the icon of a site that was saved but not visited yet, from the site itself. One try per site and run."""
        host = host_of(url)
        if not host or host in self.icon_cache or host in self._icon_tries or not url.startswith("https://") or is_local(host):
            return
        self._icon_tries.add(host)

        def got(data, error):
            px = QPixmap()
            if data and px.loadFromData(data) and not px.isNull() and host not in self.icon_cache:
                self.remember_icon(host, QIcon(px))
                self.push("icons")
                self.bookmarks_changed()
                for w in self.windows:
                    w._fill_rail()
        run(lambda: services.site_icon(url), got, quiet=True)


def engine_flags(settings):
    chosen = settings["flags"]
    args = [f["arg"] for f in FLAGS if chosen.get(f["id"])]
    return " ".join([*args, settings["flags.extra"]]).strip()


def remove_trash(store):
    import shutil
    for name in store.kv("trash", []):
        last = name.removeprefix("edge/EBWebView/")
        if last.startswith("ws-") and last.removeprefix("ws-").isalnum():
            shutil.rmtree(store.dir / name, ignore_errors=True)
    store.del_kv("trash")


def parse_args(argv):
    p = argparse.ArgumentParser(prog="khoj", description="Khoj Browser")
    p.add_argument("urls", nargs="*", help="addresses to open")
    p.add_argument("--profile", default="default", help="profile name")
    p.add_argument("--data-dir", help="folder that holds all profiles (default: ~/.khoj)")
    p.add_argument("--private", action="store_true", help="open a private window")
    p.add_argument("--wait", type=int, help=argparse.SUPPRESS)
    return p.parse_args(argv)


def accept_language(tags):
    """['en-IN', 'hi-IN'] -> 'en-IN,en;q=0.9,hi-IN;q=0.8,hi;q=0.7'"""
    out = []
    for tag in tags:
        # skip script variants such as en-Latn-IN that Qt adds
        if tag.count("-") <= 1 and len(tag.split("-")[-1]) != 4:
            out += [t for t in (tag, tag.split("-")[0]) if t not in out]
    out = out[:6] or ["en-US", "en"]
    return ",".join(t if i == 0 else f"{t};q={1 - i / 10:.1f}" for i, t in enumerate(out))


def create(args):
    """Build the application without entering the event loop. Tests use this too."""
    if args.wait:
        import psutil
        try:
            psutil.Process(args.wait).wait(15)
        except psutil.Error:
            pass
    root = Path(args.data_dir) if args.data_dir else Path.home() / ".khoj"
    store = Store((root / args.profile).resolve())
    remove_trash(store)
    settings = Settings(store)
    flags = engine_flags(settings)
    if flags:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', '')} {flags}".strip()
    scheme.register()
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Khoj.Browser")
    # the Edge engine needs a native window; the widgets beside it must not become native too
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings)
    qt = QApplication.instance() or QApplication(sys.argv[:1])
    qt.setApplicationName("Khoj")
    qt.setStyle("Fusion")
    qt.setWindowIcon(theme.brand("khoj"))

    sock = QLocalSocket()
    sock.connectToServer(Khoj.server_name(store.dir))
    if sock.waitForConnected(300):
        sock.write("\n".join(args.urls).encode() or b"\n")
        sock.waitForBytesWritten(1000)
        return qt, None
    dns = settings["privacy.dns"]
    if dns:
        mode = QWebEngineGlobalSettings.DnsMode()
        mode.secureMode = QWebEngineGlobalSettings.SecureDnsMode.SecureOnly
        mode.serverTemplates = [dns]
        QWebEngineGlobalSettings.setDnsMode(mode)
    app = Khoj(qt, store, settings)
    app.root_arg = args.data_dir
    app.listen()
    return qt, app


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    qt, app = create(args)
    if app is None:
        return 0        # handed over to the running instance
    app.start(args.urls)
    if args.private:
        app.open_window(private=True)
    return qt.exec()
