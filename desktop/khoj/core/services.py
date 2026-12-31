"""Live data for the new tab page and security checks. All sources are keyless and public."""
import hashlib
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import quote, urljoin, urlsplit

import requests

from .guard import is_home

UA = {"User-Agent": "Mozilla/5.0 KhojBrowser"}
_cache = {}


def cached(ttl):
    def wrap(fn):
        def inner(*a):
            key = (fn.__name__, *map(str, a))
            hit = _cache.get(key)
            if hit and time.time() - hit[0] < ttl:
                return hit[1]
            value = fn(*a)
            _cache[key] = (time.time(), value)
            return value
        return inner
    return wrap


def _json(url, **params):
    r = requests.get(url, params=params, headers=UA, timeout=12)
    r.raise_for_status()
    return r.json()


def find_city(name):
    data = _json("https://geocoding-api.open-meteo.com/v1/search", name=name, count=6)
    return [{"name": c["name"], "region": ", ".join(filter(None, [c.get("admin1"), c.get("country")])),
             "lat": c["latitude"], "lon": c["longitude"]} for c in data.get("results", [])]


@cached(900)
def weather(lat, lon, units):
    d = _json("https://api.open-meteo.com/v1/forecast", latitude=lat, longitude=lon, timezone="auto",
              temperature_unit=units, forecast_days=5,
              current="temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code,is_day",
              daily="weather_code,temperature_2m_max,temperature_2m_min")
    now, day = d["current"], d["daily"]
    return {"temp": now["temperature_2m"], "feels": now["apparent_temperature"],
            "humidity": now["relative_humidity_2m"], "wind": now["wind_speed_10m"],
            "code": now["weather_code"], "day": now["is_day"],
            "days": [{"date": a, "code": b, "hi": c, "lo": e} for a, b, c, e in
                     zip(day["time"], day["weather_code"], day["temperature_2m_max"], day["temperature_2m_min"])]}


def _text(node, *names):
    for child in node:
        if child.tag.rsplit("}", 1)[-1] in names:
            return (child.text or child.get("href") or "").strip()
    return ""


@cached(600)
def feed(url):
    r = requests.get(url, headers=UA, timeout=12, stream=True)
    r.raise_for_status()
    raw = r.raw.read(5_000_000, decode_content=True)
    if b"<!ENTITY" in raw:
        raise ValueError("feed uses XML entities")
    root = ET.fromstring(raw)
    tag = lambda n: n.tag.rsplit("}", 1)[-1]
    channel = next((n for n in root.iter() if tag(n) == "channel"), root)
    source = _text(channel, "title") or url
    items = []
    for n in root.iter():
        if tag(n) not in ("item", "entry"):
            continue
        link = _text(n, "link")
        if not link.startswith(("http://", "https://")):
            continue
        date, ts = _text(n, "pubDate", "published", "updated"), 0
        try:
            ts = parsedate_to_datetime(date).timestamp()
        except (ValueError, TypeError):
            try:
                from datetime import datetime
                ts = datetime.fromisoformat(date.replace("Z", "+00:00")).timestamp()
            except ValueError:
                pass
        image = next((c.get("url") for c in n.iter() if tag(c) in ("thumbnail", "content", "enclosure")
                      and (c.get("url") or "").startswith("https://")
                      and not (c.get("type") or "image").startswith(("audio", "video"))), "")
        items.append({"title": unescape(re.sub(r"<[^>]+>", "", _text(n, "title"))), "url": link,
                      "ts": ts, "image": image, "source": source})
        if len(items) >= 30:
            break
    return items


def news(feeds):
    items, errors = [], []
    for url in feeds[:8]:
        try:
            items += feed(url)
        except Exception as e:
            errors.append(f"{url}: {type(e).__name__}")
    if errors and not items:
        raise RuntimeError("; ".join(errors))
    return sorted(items, key=lambda i: -i["ts"])[:40]


LEAGUES = {
    "cricket": ("Cricket", None),
    "epl": ("Premier League", "soccer/eng.1"), "ucl": ("Champions League", "soccer/uefa.champions"),
    "laliga": ("La Liga", "soccer/esp.1"), "isl": ("Indian Super League", "soccer/ind.1"),
    "nba": ("NBA", "basketball/nba"), "nfl": ("NFL", "football/nfl"), "mlb": ("MLB", "baseball/mlb"),
    "nhl": ("NHL", "hockey/nhl"), "f1": ("Formula 1", "racing/f1"),
}


@cached(45)
def sports(league):
    name, path = LEAGUES[league]
    if league == "cricket":
        data = _json("https://site.web.api.espn.com/apis/personalized/v2/scoreboard/header",
                     sport="cricket", region="in", lang="en")
        events = [(lg.get("name", ""), e) for sp in data.get("sports", []) for lg in sp.get("leagues", [])
                  for e in lg.get("events", [])]
        out = [{"note": lg, "status": e.get("summary") or e.get("fullStatus", {}).get("type", {}).get("detail", ""),
                "state": e.get("status", ""), "url": e.get("link", ""), "date": e.get("date", ""),
                "teams": [{"name": t.get("abbreviation") or t.get("displayName", ""), "score": t.get("score", ""),
                           "logo": t.get("logo", ""), "winner": bool(t.get("winner"))}
                          for t in e.get("competitors", [])]} for lg, e in events]
    else:
        data = _json(f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard")
        out = []
        for e in data.get("events", []):
            comp = e["competitions"][-1]
            st = comp.get("status", e.get("status", {})).get("type", {})
            teams = [{"name": (c.get("team") or c.get("athlete") or {}).get("abbreviation")
                      or (c.get("team") or c.get("athlete") or {}).get("shortName", ""),
                      "score": c.get("score", "") if st.get("state") != "pre" else "",
                      "logo": (c.get("team") or {}).get("logo", ""), "winner": bool(c.get("winner"))}
                     for c in comp.get("competitors", [])][:3]
            out.append({"note": e.get("name", "") if path.startswith("racing") else "",
                        "status": st.get("shortDetail", ""), "state": st.get("state", ""), "date": e.get("date", ""),
                        "url": next((x["href"] for x in e.get("links", []) if x.get("href")), ""), "teams": teams})
    order = {"in": 0, "pre": 1, "post": 2}
    return {"league": name, "events": sorted(out, key=lambda e: order.get(e["state"], 3))[:12]}


@cached(3600)
def bing():
    img = _json("https://www.bing.com/HPImageArchive.aspx", format="js", idx=0, n=1, mkt="en-US")["images"][0]
    return {"url": "https://www.bing.com" + img["urlbase"] + "_1920x1080.jpg", "credit": img["copyright"]}


def suggest(text):
    data = _json("https://duckduckgo.com/ac/", q=text, type="list")
    return [s for s in data[1] if s.lower() != text.lower()][:6]


def breached(password):
    """How many times a password appears in known breaches.

    Only the first five characters of its SHA-1 hash leave the machine (k-anonymity).
    """
    digest = hashlib.sha1(password.encode()).hexdigest().upper()
    r = requests.get(f"https://api.pwnedpasswords.com/range/{digest[:5]}",
                     headers={**UA, "Add-Padding": "true"}, timeout=12)
    r.raise_for_status()
    for line in r.text.splitlines():
        suffix, _, n = line.partition(":")
        if suffix == digest[5:]:
            return int(n)
    return 0


def translate_url(url):
    return "https://translate.google.com/translate?sl=auto&tl=en&u=" + quote(url, safe="")


def dead_links(links):
    """Ids of (id, url) pairs whose page is certainly gone. A site that is merely slow, busy or closed to robots is not dead."""
    from concurrent.futures import ThreadPoolExecutor

    def gone(item):
        try:
            r = requests.get(item[1], timeout=(6, 8), stream=True, headers={"User-Agent": "Mozilla/5.0"})
            r.close()
            return r.status_code in (404, 410)
        except requests.exceptions.ConnectionError as e:
            return any(s in str(e) for s in ("NameResolutionError", "getaddrinfo", "Name or service not known"))
        except requests.exceptions.RequestException:
            return False
    try:        # without a connection every link would look dead
        requests.head("https://www.wikipedia.org", timeout=5)
    except requests.exceptions.RequestException:
        raise ValueError("There is no internet connection") from None
    with ThreadPoolExecutor(12) as pool:
        return [i for (i, _), bad in zip(links, pool.map(gone, links)) if bad]


# site icons ------------------------------------------------------------------------------------------
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"}


def _bytes(url, limit):
    """Up to `limit` bytes from a public https address, or None."""
    with requests.get(url, headers=BROWSER, timeout=(6, 8), stream=True) as r:
        if not r.ok or not r.url.startswith("https://") or is_home(urlsplit(r.url).hostname or ""):
            return None, r.url
        data = b""
        for part in r.iter_content(32768):
            data += part
            if len(data) >= limit:
                break
        return data[:limit], r.url


def _owner(host):
    return ".".join((host or "").split(".")[-2:])


def icon_links(html, base):
    """Addresses of a page's icons, the one that suits a small tile first."""
    found = []
    for tag in re.findall(r"<link\b[^>]*>", html, re.I):
        at = {k.lower(): unescape(a or b or c) for k, a, b, c in re.findall(r"([\w-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", tag)}
        rel = at.get("rel", "").lower().split()
        if not at.get("href") or not ({"icon", "apple-touch-icon"} & set(rel)):
            continue
        size = max([int(n) for n in re.findall(r"(\d+)x", at.get("sizes", ""))] or [0])
        svg = "svg" in at.get("type", "") or at["href"].split("?")[0].endswith(".svg")
        score = (0 if "icon" in rel else 2, 0 if svg or 48 <= size <= 256 else 1, -size)
        found.append((score, urljoin(base, at["href"])))
    return [u for _, u in sorted(found) if u.startswith("https://")]


def site_icon(url):
    """The icon a site shows in browser tabs, asked from the site itself rather than from an icon service."""
    root = "https://" + urlsplit(url).netloc
    try:
        page, base = _bytes(url, 400_000)
    except requests.RequestException:
        page, base = None, root
    where = urlsplit(base).hostname or ""
    here = page and _owner(where) == _owner(urlsplit(url).hostname) and where.split(".")[0] not in SIGN_IN
    links = icon_links(page.decode("utf8", "replace"), base) if here else []
    for link in [*links[:3], root + "/favicon.ico"]:
        try:
            data, _ = _bytes(link, 500_000)
        except requests.RequestException:
            continue
        if data and (data[:4] in (b"\x89PNG", b"\0\0\1\0", b"GIF8", b"RIFF") or data[:3] == b"\xff\xd8\xff" or b"<svg" in data[:2000]):
            return data
    return None


SIGN_IN = {"accounts", "login", "auth", "id", "signin"}       # sent to a sign-in page: its icon is not the site's
