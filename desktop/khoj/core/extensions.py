"""Chrome extensions through Qt WebEngine's extension manager (Manifest V3 only).

The engine implements only part of the chrome.* API, so extensions built on content scripts tend
to work while ones that need tabs, contextMenus or commands may not. The page says so.
"""
import io
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

import requests
from PySide6.QtCore import QObject, Signal
from PySide6.QtWebEngineCore import qWebEngineChromiumVersion

from .tasks import Later

STORE_ID = re.compile(r"(?:^|/)([a-p]{32})(?:$|[/?#])")
# chrome.* namespaces this engine is known to lack
MISSING = {"contextMenus", "bookmarks", "history", "downloads", "notifications", "sidePanel", "commands",
           "tabGroups", "sessions", "identity", "debugger", "proxy", "omnibox", "nativeMessaging", "webNavigation"}


class Extensions(QObject):
    changed = Signal()

    def __init__(self, store, profile):
        super().__init__()
        self.store, self.manager = store, profile.extensionManager()
        self._waiting = []
        self._temp = {}
        if self.manager:
            self.manager.installFinished.connect(self._installed)
            self.manager.uninstallFinished.connect(lambda *_: self.changed.emit())
            self.manager.loadFinished.connect(self._loaded)

    def _apply(self, info):
        off = self.store.kv("extensions.off", [])
        if info.isLoaded() and info.isEnabled() == (info.id() in off):
            self.manager.setExtensionEnabled(info, info.id() not in off)

    def _loaded(self, info):
        self._apply(info)
        self.changed.emit()

    def restore(self):
        """Extensions come back disabled after a restart; switch on the ones that were on."""
        for info in self.manager.extensions() if self.manager else []:
            self._apply(info)

    def _installed(self, info):
        later = self._waiting.pop(0) if self._waiting else None
        error = info.error()
        if not error:
            self.store.set_kv("extensions.off", [i for i in self.store.kv("extensions.off", []) if i != info.id()])
            self.manager.setExtensionEnabled(info, True)
        if later:
            shutil.rmtree(self._temp.pop(id(later), ""), ignore_errors=True)
            later.resolve({"name": info.name()} if not error else None, RuntimeError(error) if error else None)
        self.changed.emit()

    def install_path(self, path):
        later = Later()
        if not self.manager:
            later.resolve(error=RuntimeError("Extensions are not available in private windows"))
            return later
        try:
            path = Path(path)
            if path.is_file():
                path = self._unpack(path.read_bytes(), later)
            check_manifest(path)
        except Exception as e:
            shutil.rmtree(self._temp.pop(id(later), ""), ignore_errors=True)
            later.resolve(error=e)
            return later
        self._waiting.append(later)
        self.manager.installExtension(str(path))
        return later

    def install_store(self, text):
        m = STORE_ID.search(text.strip())
        outer = Later()
        if not m:
            outer.resolve(error=ValueError("That is not a Chrome Web Store link or extension ID"))
            return outer
        url = ("https://clients2.google.com/service/update2/crx?response=redirect&acceptformat=crx2,crx3"
               f"&prodversion={qWebEngineChromiumVersion()}&x=id%3D{m.group(1)}%26uc")

        def fetch():
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            if not r.content.startswith(b"Cr24"):
                raise ValueError("The Web Store did not return an extension for that ID")
            f = tempfile.NamedTemporaryFile(suffix=".crx", delete=False)
            with f:
                f.write(r.content)
            return f.name

        def got(name, error):
            if error:
                outer.resolve(error=error)
                return
            inner = self.install_path(name)
            Path(name).unlink(missing_ok=True)
            inner.then(outer.resolve)

        Later.thread(fetch).then(got)
        return outer

    def _unpack(self, data, later):
        start = data.find(b"PK\x03\x04")
        if start < 0:
            raise ValueError("That file is not a .zip or .crx package")
        folder = tempfile.mkdtemp(prefix="khoj-ext-")
        self._temp[id(later)] = folder
        with zipfile.ZipFile(io.BytesIO(data[start:])) as z:
            if sum(i.file_size for i in z.infolist()) > 300_000_000:
                raise ValueError("The package is too large")
            z.extractall(folder)
        inner = list(Path(folder).glob("*/manifest.json"))
        return inner[0].parent if inner and not (Path(folder) / "manifest.json").exists() else Path(folder)

    def find(self, eid):
        return next((i for i in self.manager.extensions() if i.id() == eid), None) if self.manager else None

    def set_enabled(self, eid, on):
        info = self.find(eid)
        if info:
            off = set(self.store.kv("extensions.off", []))
            off.discard(eid) if on else off.add(eid)
            self.store.set_kv("extensions.off", sorted(off))
            self.manager.setExtensionEnabled(info, on)
            self.changed.emit()

    def remove(self, eid):
        info = self.find(eid)
        if info:
            self.manager.uninstallExtension(info)

    def list(self):
        out = []
        for info in self.manager.extensions() if self.manager else []:
            m = read_manifest(Path(info.path()))
            if not m or info.path().startswith(":"):
                continue        # built-in component extensions such as the PDF viewer
            perms = [p for p in m.get("permissions", []) if isinstance(p, str)]
            icons = m.get("icons") or {}
            out.append({"id": info.id(), "name": localised(info.name(), Path(info.path()), m), "version": m.get("version", ""),
                        "description": localised(info.description(), Path(info.path()), m), "enabled": info.isEnabled(),
                        "permissions": perms, "hosts": m.get("host_permissions", []), "popup": info.actionPopupUrl().toString(),
                        "unsupported": sorted(MISSING & set(perms) | ({"commands"} if "commands" in m else set())),
                        "error": info.error(), "icon": f"chrome-extension://{info.id()}/{list(icons.values())[-1].lstrip('/')}" if icons else ""})
        return out


def read_manifest(folder):
    try:
        return json.loads((folder / "manifest.json").read_text("utf-8-sig"))
    except (OSError, ValueError):
        return None


def localised(text, folder, manifest):
    m = re.fullmatch(r"__MSG_(\w+)__", text or "")
    if not m:
        return text
    try:
        messages = json.loads((folder / "_locales" / manifest.get("default_locale", "en") / "messages.json").read_text("utf-8-sig"))
        return {k.lower(): v for k, v in messages.items()}[m.group(1).lower()]["message"]
    except (OSError, ValueError, KeyError):
        return text


def check_manifest(folder):
    m = read_manifest(folder)
    if not m:
        raise ValueError("No readable manifest.json in that package")
    if m.get("manifest_version") != 3:
        raise ValueError("Only Manifest V3 extensions are supported")
