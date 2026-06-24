import json, os, urllib.parse
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass

SEARCH_ENGINES = {
    "google":     ("Google",     "https://www.google.com/search?q="),
    "bing":       ("Bing",       "https://www.bing.com/search?q="),
    "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/?q="),
    "brave":      ("Brave",      "https://search.brave.com/search?q="),
    "ecosia":     ("Ecosia",     "https://www.ecosia.org/search?q="),
    "startpage":  ("Startpage",  "https://www.startpage.com/search?query="),
}

DEFAULT_QUICK_LINKS = [
    {"label":"Google",  "url":"https://www.google.com",  "icon":"🔍"},
    {"label":"YouTube", "url":"https://www.youtube.com", "icon":"▶"},
    {"label":"GitHub",  "url":"https://github.com",      "icon":"⬡"},
    {"label":"Gmail",   "url":"https://mail.google.com", "icon":"✉"},
    {"label":"Reddit",  "url":"https://www.reddit.com",  "icon":"◉"},
    {"label":"Twitter", "url":"https://twitter.com",     "icon":"𝕏"},
]

DEFAULTS = {
    "appearance": {"accent":"#7c6af7","show_bookmarks_bar":True,"font_size":14},
    "browser": {
        "search_engine":"google","default_zoom":1.0,
        "enable_cache":True,"clear_cache_on_exit":False,
        "enable_javascript":True,"block_popups":True,
        "download_path":str(Path.home()/"Downloads"),
        "ask_download_location":False,
        "user_agent": "",   # empty = use our modern spoofed UA
    },
    "privacy": {"do_not_track":True,"save_history":True},
    "weather": {"enabled":True,"city":"Manipal","units":"metric"},
    "news":    {"enabled":True,"category":"technology","country":"in"},
    "home": {
        "show_quick_links":True,"show_bookmarks":True,
        "show_news":True,"show_weather":True,
        "greeting_name":"","bg_gradient":"135deg,#0b0b16 0%,#110a24 55%,#091414 100%",
        "quick_links":DEFAULT_QUICK_LINKS,
        "bg_image": "",  # base64 data URL for custom background image
    },
}

# Modern Firefox UA — bypasses Chromium bot checks since we are running an older QtWebEngine Chromium
MODERN_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) "
    "Gecko/20100101 Firefox/126.0"
)


class SettingsManager:
    def __init__(self, data_file: Path = None):
        self._file = data_file
        self._data = self._load()

    def _load(self):
        base = {s: dict(v) for s, v in DEFAULTS.items()}
        src = self._file
        if src and src.exists():
            try:
                saved = json.loads(src.read_text())
                for sec, vals in saved.items():
                    base.setdefault(sec, {}).update(vals)
            except Exception:
                pass
        return base

    def save(self):
        if self._file:
            try: self._file.write_text(json.dumps(self._data, indent=2))
            except Exception: pass

    def get(self, section, key, default=None):
        return self._data.get(section, {}).get(key, default)

    def set(self, section, key, value):
        self._data.setdefault(section, {})[key] = value
        self.save()

    @staticmethod
    def weather_api_key(): return os.environ.get("OPENWEATHER_API_KEY", "")
    @staticmethod
    def news_api_key():    return os.environ.get("NEWS_API_KEY", "")

    def get_user_agent(self):
        custom = self.get("browser", "user_agent", "")
        return custom if custom else MODERN_UA

    def get_search_url(self, query):
        engine = self.get("browser", "search_engine", "google")
        base = SEARCH_ENGINES.get(engine, SEARCH_ENGINES["google"])[1]
        return base + urllib.parse.quote_plus(query)
