"""
Khoj Browser — Settings Manager
================================

Centralised settings storage for the Khoj Browser.  Settings are persisted to
a per-profile JSON file and organised into logical sections (``appearance``,
``browser``, ``privacy``, etc.).

This module also:
- Defines all supported search engines and their query-URL templates.
- Provides the default quick-links shown on the new-tab page.
- Loads API keys from ``.env`` via ``python-dotenv``.
- Exposes a modern Firefox-based User-Agent string to work around older
  Qt WebEngine Chromium bot-detection issues.

Usage::

    sm = SettingsManager(data_file=Path("~/.khoj_profiles/default/settings.json"))
    engine = sm.get("browser", "search_engine", "google")
    sm.set("appearance", "accent", "#e879f9")
"""

import json
import os
import urllib.parse
from pathlib import Path

# ---------------------------------------------------------------------------
# Load environment variables from the project-root .env file.
# The .env lives two directories above core/ (i.e. desktop/../.env → repo root).
# ---------------------------------------------------------------------------
try:
    from dotenv import load_dotenv

    # Walk up from  core/  →  src/  →  desktop/  →  repo root
    _env_path = Path(__file__).resolve().parent.parent.parent.parent / ".env"
    load_dotenv(_env_path)
except ImportError:
    pass  # python-dotenv is optional; keys can be set via shell env instead


# ---------------------------------------------------------------------------
# Search engine registry
# ---------------------------------------------------------------------------
SEARCH_ENGINES: dict[str, tuple[str, str]] = {
    "google":     ("Google",     "https://www.google.com/search?q="),
    "bing":       ("Bing",       "https://www.bing.com/search?q="),
    "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/?q="),
    "brave":      ("Brave",      "https://search.brave.com/search?q="),
    "ecosia":     ("Ecosia",     "https://www.ecosia.org/search?q="),
    "startpage":  ("Startpage",  "https://www.startpage.com/search?query="),
}

# ---------------------------------------------------------------------------
# Default quick-links shown on the new-tab page
# ---------------------------------------------------------------------------
DEFAULT_QUICK_LINKS: list[dict] = [
    {"label": "Google",  "url": "https://www.google.com",  "icon": "🔍"},
    {"label": "YouTube", "url": "https://www.youtube.com", "icon": "▶"},
    {"label": "GitHub",  "url": "https://github.com",      "icon": "⬡"},
    {"label": "Gmail",   "url": "https://mail.google.com", "icon": "✉"},
    {"label": "Reddit",  "url": "https://www.reddit.com",  "icon": "◉"},
    {"label": "Twitter", "url": "https://twitter.com",     "icon": "𝕏"},
]

# ---------------------------------------------------------------------------
# Default values for every settings section
# ---------------------------------------------------------------------------
DEFAULTS: dict[str, dict] = {
    "appearance": {
        "accent": "#7c6af7",
        "show_bookmarks_bar": True,
        "font_size": 14,
    },
    "browser": {
        "search_engine": "google",
        "default_zoom": 1.0,
        "enable_cache": True,
        "clear_cache_on_exit": False,
        "enable_javascript": True,
        "block_popups": True,
        "download_path": str(Path.home() / "Downloads"),
        "ask_download_location": False,
        "user_agent": "",  # empty → use our modern spoofed UA below
    },
    "privacy": {
        "do_not_track": True,
        "save_history": True,
        "adblock_enabled": True,  # controls the built-in ad-blocker
        "custom_blocklist": [],
        "custom_whitelist": [],
    },
    "weather": {
        "enabled": True,
        "city": "Manipal",
        "units": "metric",
    },
    "news": {
        "enabled": True,
        "category": "technology",
        "country": "in",
    },
    "home": {
        "show_quick_links": True,
        "show_bookmarks": True,
        "show_news": True,
        "show_weather": True,
        "greeting_name": "",
        "bg_gradient": "135deg,#0b0b16 0%,#110a24 55%,#091414 100%",
        "quick_links": DEFAULT_QUICK_LINKS,
        "bg_image": "",  # base64 data-URL for a custom background image
    },
}

# ---------------------------------------------------------------------------
# Modern Firefox User-Agent string
# Qt WebEngine ships an older Chromium, which some sites flag as a bot.
# Spoofing a modern Firefox UA avoids those issues.
# ---------------------------------------------------------------------------
MODERN_UA: str = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


class SettingsManager:
    """Read/write browser settings backed by a JSON file.

    Parameters
    ----------
    data_file : Path, optional
        Absolute path to the JSON file.  If ``None``, settings exist only
        in memory and are never persisted.

    Examples
    --------
    >>> sm = SettingsManager(data_file=Path("/tmp/settings.json"))
    >>> sm.get("browser", "search_engine", "google")
    'google'
    >>> sm.set("browser", "search_engine", "brave")
    """

    def __init__(self, data_file: Path = None):
        self._file = data_file
        self._data = self._load()

    @property
    def data_file(self) -> Path:
        """Return the underlying JSON data file path."""
        return self._file

    # ── Persistence ───────────────────────────────────────────────────────

    def _load(self) -> dict:
        """Load settings from disk, merging with defaults for any missing keys."""
        base = {section: dict(vals) for section, vals in DEFAULTS.items()}
        src = self._file
        if src and src.exists():
            try:
                saved = json.loads(src.read_text())
                for sec, vals in saved.items():
                    base.setdefault(sec, {}).update(vals)
            except Exception:
                pass  # corrupted file → fall back to defaults silently
        return base

    def save(self) -> None:
        """Persist current settings to disk."""
        if self._file:
            try:
                self._file.parent.mkdir(parents=True, exist_ok=True)
                self._file.write_text(json.dumps(self._data, indent=2))
            except Exception:
                pass  # best-effort; don't crash the browser

    # ── Accessors ─────────────────────────────────────────────────────────

    def get(self, section: str, key: str, default=None):
        """Return a single setting value, falling back to *default*."""
        return self._data.get(section, {}).get(key, default)

    def set(self, section: str, key: str, value) -> None:
        """Update a single setting and persist to disk immediately."""
        self._data.setdefault(section, {})[key] = value
        self.save()

    # ── API keys (loaded from .env or shell environment) ──────────────────

    @staticmethod
    def weather_api_key() -> str:
        """Return the OpenWeatherMap API key from the environment."""
        return os.environ.get("OPENWEATHER_API_KEY", "")

    @staticmethod
    def news_api_key() -> str:
        """Return the NewsAPI key from the environment."""
        return os.environ.get("NEWS_API_KEY", "")

    # ── Derived helpers ───────────────────────────────────────────────────

    def get_user_agent(self) -> str:
        """Return the User-Agent string.  Uses the custom one if set, else
        falls back to ``MODERN_UA``."""
        custom = self.get("browser", "user_agent", "")
        return custom if custom else MODERN_UA

    def get_search_url(self, query: str) -> str:
        """Build a full search URL for *query* using the configured engine."""
        engine = self.get("browser", "search_engine", "google")
        base = SEARCH_ENGINES.get(engine, SEARCH_ENGINES["google"])[1]
        return base + urllib.parse.quote_plus(query)
