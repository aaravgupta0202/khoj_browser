"""
Khoj Browser — News Fetcher
=============================

Fetches news headlines for the new-tab page.

Supports two data sources:
1. **NewsAPI** (Primary) — Requires an API key in the ``.env`` file
   (``NEWS_API_KEY``). Fetches localized, categorized top headlines.
2. **RSS Feeds** (Fallback) — If the API key is missing or the request fails,
   it falls back to a curated list of public RSS feeds (BBC, NYT, Ars Technica)
   and parses them locally.

Execution happens on a background daemon thread to avoid blocking the UI.
Results are cached to disk for 15 minutes (per category/country combination)
to minimize API usage and speed up new-tab loads.
"""

import json
import time
import threading
import urllib.request
import re
from pathlib import Path

try:
    import requests as _req
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

# Cache expiration in seconds (15 mins)
CACHE_TTL = 15 * 60

# Fallback RSS feeds by category
RSS_SOURCES: dict[str, list[str]] = {
    "technology":    [
        "https://feeds.arstechnica.com/arstechnica/technology-lab",
        "https://techcrunch.com/feed/"
    ],
    "general":       [
        "https://feeds.bbci.co.uk/news/rss.xml",
        "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"
    ],
    "science":       [
        "https://www.sciencedaily.com/rss/all.xml"
    ],
    "business":      [
        "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"
    ],
    "sports":        [
        "https://feeds.bbci.co.uk/sport/rss.xml"
    ],
    "health":        [
        "https://rss.nytimes.com/services/xml/rss/nyt/Health.xml"
    ],
    "entertainment": [
        "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml"
    ],
}


def _cache_path(cat: str, country: str) -> Path:
    """Return the filesystem path for the cache file."""
    return Path.home() / f".khoj_news_{cat}_{country}.json"


def _load_cache(cat: str, country: str) -> list[dict] | None:
    """Load articles from the disk cache if they haven't expired."""
    try:
        f = _cache_path(cat, country)
        if f.exists():
            d = json.loads(f.read_text())
            if time.time() - d.get("ts", 0) < CACHE_TTL:
                return d.get("articles", [])
    except Exception:
        pass
    return None


def _save_cache(articles: list[dict], cat: str, country: str) -> None:
    """Save the fetched articles to the disk cache."""
    try:
        _cache_path(cat, country).write_text(
            json.dumps({"ts": time.time(), "articles": articles})
        )
    except Exception:
        pass


def _parse_rss(xml: str, source: str = "") -> list[dict]:
    """Parse a basic RSS XML feed using regex and return article dicts."""
    articles = []
    # Only grab the first 8 items
    for item in re.findall(r'<item>(.*?)</item>', xml, re.DOTALL)[:8]:
        def tag(t):
            m = re.search(
                rf'<{t}[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{t}>',
                item, re.DOTALL
            )
            return m.group(1).strip() if m else ""

        title = tag("title")
        link  = tag("link") or tag("guid")
        pub   = tag("pubDate")
        if not title or not link:
            continue

        try:
            from email.utils import parsedate_to_datetime
            pub_iso = parsedate_to_datetime(pub).isoformat()
        except Exception:
            pub_iso = ""

        articles.append({
            "title": title,
            "url": link.strip(),
            "source": source,
            "published": pub_iso,
        })
    return articles


def _try_rss(cat: str) -> list[dict]:
    """Fetch and parse RSS feeds for the given category."""
    for url in RSS_SOURCES.get(cat, RSS_SOURCES["general"]):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "KhojBrowser/3.0"}
            )
            with urllib.request.urlopen(req, timeout=8) as r:
                xml = r.read().decode("utf-8", errors="replace")

            host = url.split("//")[1].split("/")[0].replace("feeds.", "").replace("rss.", "")
            arts = _parse_rss(xml, host)
            if arts:
                return arts
        except Exception:
            pass
    return []


def _try_newsapi(api_key: str, cat: str, country: str, n: int) -> list[dict] | None:
    """Fetch top headlines from NewsAPI."""
    if not HAS_REQUESTS:
        return None
    url = (f"https://newsapi.org/v2/top-headlines"
           f"?category={cat}&country={country}&pageSize={n}&apiKey={api_key}")
    try:
        r = _req.get(url, timeout=10, headers={"User-Agent": "KhojBrowser/3.0"})
        r.raise_for_status()
        d = r.json()
        if d.get("status") == "ok":
            return [
                {
                    "title": a["title"],
                    "url": a["url"],
                    "source": a.get("source", {}).get("name", ""),
                    "published": a.get("publishedAt", ""),
                }
                for a in d.get("articles", [])
                if a.get("title") and a["title"] != "[Removed]"
            ][:n]
    except Exception:
        pass
    return None


def fetch_news(
    api_key: str = "",
    category: str = "technology",
    country: str = "in",
    page_size: int = 6,
    callback=None
):
    """Fetch news asynchronously and invoke the callback with results.

    Checks the disk cache first. If empty, tries NewsAPI. If that fails
    (or no key is provided), falls back to public RSS feeds.
    """
    cached = _load_cache(category, country)
    if cached is not None:
        if callback:
            callback(cached)
        return

    def _run():
        articles = []
        if api_key:
            result = _try_newsapi(api_key, category, country, page_size)
            if result:
                articles = result

        if not articles:
            articles = _try_rss(category)

        _save_cache(articles, category, country)
        if callback:
            callback(articles)

    threading.Thread(target=_run, daemon=True).start()
