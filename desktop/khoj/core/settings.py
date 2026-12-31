"""Typed settings with change notification, plus the search-engine helpers."""
import re
from pathlib import Path
from urllib.parse import quote_plus

from PySide6.QtCore import QObject, Signal

ENGINES = [
    {"name": "Google", "key": "g", "url": "https://www.google.com/search?q=%s"},
    {"name": "DuckDuckGo", "key": "d", "url": "https://duckduckgo.com/?q=%s"},
    {"name": "Bing", "key": "b", "url": "https://www.bing.com/search?q=%s"},
    {"name": "Brave", "key": "br", "url": "https://search.brave.com/search?q=%s"},
    {"name": "Startpage", "key": "sp", "url": "https://www.startpage.com/sp/search?query=%s"},
    {"name": "Ecosia", "key": "e", "url": "https://www.ecosia.org/search?q=%s"},
    {"name": "Wikipedia", "key": "w", "url": "https://en.wikipedia.org/w/index.php?search=%s"},
    {"name": "YouTube", "key": "yt", "url": "https://www.youtube.com/results?search_query=%s"},
    {"name": "GitHub", "key": "gh", "url": "https://github.com/search?q=%s"},
]

DEFAULTS = {
    # look
    "look.mode": "system",              # system | dark | light
    "look.accent": "#7c6af7",
    "look.tint_a": "#2b2350",
    "look.tint_b": "#15343f",
    "look.tint_strength": 55,           # 0-100, how much tint shows in the window frame
    "look.radius": 12,
    "look.density": "cozy",             # compact | cozy | roomy
    "look.font_size": 13,
    "look.motion": True,
    "look.system_titlebar": False,
    # layout
    "layout.tabs": "vertical",          # vertical | horizontal
    "layout.side": "left",
    "layout.tab_width": 232,
    "layout.rail": True,
    "layout.compact": False,            # auto-hide the sidebar
    "layout.bookmarks_bar": True,       # takes no room until there is a bookmark
    "layout.toolbar": ["home", "reader", "shield", "star", "downloads", "assistant"],
    "layout.new_tab": "page",           # page | palette
    # start / new tab page
    "start.mode": "restore",            # restore | newtab | pages
    "start.pages": [],
    "home.name": "",
    "home.background": "tint",          # tint | bing | image | plain
    "home.image": "",
    "home.dim": 25,
    "home.clock24": True,
    "home.widgets": [
        {"id": "links", "w": 2}, {"id": "weather", "w": 1}, {"id": "todo", "w": 1},
        {"id": "news", "w": 2}, {"id": "sports", "w": 1}, {"id": "shield", "w": 1},
    ],
    "home.links": [
        {"title": "YouTube", "url": "https://www.youtube.com/"},
        {"title": "GitHub", "url": "https://github.com/"},
        {"title": "Gmail", "url": "https://mail.google.com/"},
        {"title": "Wikipedia", "url": "https://www.wikipedia.org/"},
    ],
    "home.city": {},                    # {"name","lat","lon"}
    "home.units": "celsius",
    "home.feeds": ["https://feeds.bbci.co.uk/news/rss.xml"],
    "home.league": "cricket",
    # search
    "search.engine": "d",
    "search.engines": ENGINES,
    "search.suggest": True,
    # privacy
    "privacy.shields": True,
    "privacy.cosmetic": True,
    "privacy.filters": ["easylist", "easyprivacy", "ublock", "ublock-privacy", "brave", "cookies"],
    "privacy.lists_extra": [],          # addresses of extra filter lists
    "privacy.categories": [],           # adult | gambling
    "privacy.blocked_sites": [],
    "privacy.cname": True,
    "privacy.home_network": True,       # stop public sites from reaching this computer and the local network
    "privacy.debounce": True,
    "privacy.farble": True,             # small random changes to what fingerprinting scripts read
    "privacy.rules": "",
    "privacy.malware": True,
    "privacy.https": True,
    "privacy.third_party_cookies": True,   # True = block
    "privacy.gpc": True,
    "privacy.strip_params": True,
    "privacy.webrtc": True,
    "privacy.canvas": False,
    "privacy.dns": "",                  # DoH template, "" = system
    "privacy.history": True,
    "privacy.clear_on_exit": [],        # history | cookies | cache | downloads
    # web
    "web.zoom": 100,
    "web.force_dark": False,
    "web.javascript": True,
    "web.popups": False,
    "web.autoplay": True,
    "web.pdf": True,
    "web.edge": True,                   # use Windows' own engine for sites that Qt's cannot play
    "web.gestures": False,
    "web.spellcheck": True,
    "web.language": "",
    "web.user_agent": "",
    # downloads
    "downloads.dir": str(Path.home() / "Downloads"),
    "downloads.ask": False,
    # performance
    "perf.saver": "balanced",          # off | balanced | max
    "perf.cache_mb": 512,
    "tabs.archive_hours": 0,            # close tabs unused for this long; 0 = never
    # passwords
    "passwords.offer": True,
    "passwords.autofill": True,
    # sidebar web panels
    "panels": [
        {"title": "ChatGPT", "url": "https://chatgpt.com/", "icon": "chatgpt"},
        {"title": "WhatsApp", "url": "https://web.whatsapp.com/", "icon": "whatsapp"},
        {"title": "Spotify", "url": "https://open.spotify.com/", "icon": "spotify"},
    ],
    # assistant
    "ai.provider": "local",            # a key of PROVIDERS in ai.py
    "ai.base": "",
    "ai.model": "",
    "ai.folder": "",                   # local models: their folder, and llama.cpp's server with its fingerprint
    "ai.server": "",
    "ai.server_print": "",
    "ai.context": 8192,
    "ai.think": False,
    "ai.prompt": "You are Khoj, a concise assistant built into a web browser.",
    # keyboard and flags
    "keys": {},
    "flags": {},
    "flags.extra": "",
    "welcomed": False,
}

FLAGS = [
    {"id": "gpu-off", "name": "Disable GPU acceleration", "arg": "--disable-gpu",
     "about": "Use if pages flicker or show black areas."},
    {"id": "smooth-off", "name": "Disable smooth scrolling", "arg": "--disable-smooth-scrolling",
     "about": "Jump straight to the scroll position."},
    {"id": "gpu-raster", "name": "Force GPU rasterization", "arg": "--enable-gpu-rasterization",
     "about": "Draw page content on the GPU even on unlisted hardware."},
    {"id": "ignore-blocklist", "name": "Ignore GPU blocklist", "arg": "--ignore-gpu-blocklist",
     "about": "Override Chromium's list of problem graphics drivers."},
    {"id": "experimental-web", "name": "Experimental web platform features",
     "arg": "--enable-experimental-web-platform-features",
     "about": "Turn on web APIs that are still in development."},
    {"id": "no-throttle", "name": "Disable background throttling",
     "arg": "--disable-background-timer-throttling",
     "about": "Keep timers in background tabs running at full speed. Uses more battery."},
    {"id": "webrtc-strict", "name": "Force WebRTC through proxy only",
     "arg": "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
     "about": "Stops WebRTC from revealing your IP. Some calls will fail."},
    {"id": "reduced-motion", "name": "Tell sites to reduce motion", "arg": "--force-prefers-reduced-motion",
     "about": "Sites that honour the preference skip their animations."},
]


class Settings(QObject):
    changed = Signal(str)

    def __init__(self, store):
        super().__init__()
        self.store = store
        self._data = store.kv("settings", {})
        old = self._data.pop("privacy.lists", None)         # before 4.1 there were only four lists
        if old is not None:
            self._data["privacy.filters"] = list(dict.fromkeys(DEFAULTS["privacy.filters"] + old))

    def get(self, key):
        return self._data.get(key, DEFAULTS[key])

    __getitem__ = get

    # These name programs to run and servers that get a key, so a settings file from elsewhere must not carry them.
    LOCAL = {"ai.folder", "ai.server", "ai.server_print", "ai.base", "ai.provider", "ai.model", "flags", "flags.extra"}

    def set(self, key, value):
        if key not in DEFAULTS:
            raise KeyError(f"unknown setting {key}")
        want = type(DEFAULTS[key])
        if want is int and isinstance(value, float):
            value = int(value)
        if type(value) is not want:
            raise TypeError(f"{key} expects {want.__name__}")
        if value == self.get(key):
            return
        if value == DEFAULTS[key]:
            self._data.pop(key, None)
        else:
            self._data[key] = value
        self.store.set_kv("settings", self._data)
        self.changed.emit(key)

    def reset(self, keep=("welcomed",)):
        old = self._data
        self._data = {k: v for k, v in old.items() if k in keep}
        self.store.set_kv("settings", self._data)
        for key in old:
            if key not in self._data:
                self.changed.emit(key)

    def all(self):
        return {**DEFAULTS, **self._data}

    def overrides(self):
        return dict(self._data)

    # address-bar parsing ----------------------------------------------------
    def engine(self, key=None):
        engines = self["search.engines"] or ENGINES
        key = key or self["search.engine"]
        return next((e for e in engines if e["key"] == key), None)

    def search_url(self, query, key=None):
        engine = self.engine(key) or self.engine() or ENGINES[0]
        return engine["url"].replace("%s", quote_plus(query))

    def shortcut(self, text):
        """'@w tea' or 'w tea' -> (engine, 'tea')."""
        head, _, rest = text.strip().partition(" ")
        engine = self.engine(head.lstrip("@").lower()) if rest.strip() else None
        return (engine, rest.strip()) if engine else None

    def resolve(self, text):
        """Turn whatever was typed into a URL."""
        text = text.strip()
        hit = self.shortcut(text)
        if hit:
            return self.search_url(hit[1], hit[0]["key"])
        url = as_url(text)
        return url or self.search_url(text)


_HOST = re.compile(
    r"^(localhost|\d{1,3}(\.\d{1,3}){3}|\[[0-9a-f:]+\]|([\w-]+\.)+[^\W\d_][\w-]+)\.?(:\d+)?([/?#].*)?$", re.I)


def as_url(text):
    if re.match(r"^(https?|file|khoj|view-source|chrome-extension|ftp)://?\S", text, re.I) or text == "about:blank":
        return text
    if re.match(r"^[a-z]:[\\/]", text, re.I) and Path(text).exists():
        return Path(text).as_uri()
    if " " in text:
        return None
    m = _HOST.match(text)
    if not m:
        return None
    local = m.group(1) == "localhost" or m.group(2) or text.startswith("[")
    return ("http://" if local else "https://") + text
