"""Request-level protection: ad and tracker blocking, malware hosts, HTTPS upgrades.

Uses Brave's adblock-rust engine with the lists Brave and uBlock Origin use. They are downloaded on first run,
cached in the profile and refreshed every few days. scriptlets.py covers the rules the engine cannot run.
"""
import hashlib
import ipaddress
import json
import marshal
import socket
import threading
import time
from array import array
from bisect import bisect_left
from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

from .. import __version__
from . import scriptlets
from .guard import ascii_host, reaches_home
from .store import host_of
from .tasks import run

try:
    import adblock
except ImportError:
    adblock = None

RAW = "https://raw.githubusercontent.com"
UASSETS, BRAVE = "https://ublockorigin.github.io/uAssets/filters", f"{RAW}/brave/adblock-lists/master/brave-lists"
CUSTOM = f"{RAW}/easylist/easylist/refs/heads/master/custom-lists"
# id: (name, what it does, addresses, trusted). Trusted lists may use scriptlets that rewrite page data and swap
# scripts for stand-ins; uBlock Origin gives that right only to its own lists, Brave also to its own.
LISTS = {
    "easylist": ("EasyList", "Ads", ["https://easylist.to/easylist/easylist.txt"], False),
    "easyprivacy": ("EasyPrivacy", "Trackers and analytics", ["https://easylist.to/easylist/easyprivacy.txt"], False),
    "ublock": ("uBlock filters", "Ads on YouTube, Twitch and other sites that need more than request blocking",
               [f"{UASSETS}/filters.min.txt", f"{UASSETS}/quick-fixes.min.txt", f"{UASSETS}/unbreak.min.txt"], True),
    "ublock-privacy": ("uBlock privacy", "Trackers that EasyPrivacy misses", [f"{UASSETS}/privacy.min.txt"], True),
    "brave": ("Brave filters", "First-party ads and fixes from the Brave browser",
              [f"{BRAVE}/brave-firstparty.txt", f"{RAW}/brave/adblock-lists/master/brave-unbreak.txt"], True),
    "cookies": ("Cookie notices", "Hides or declines cookie banners",
                ["https://secure.fanboy.co.nz/fanboy-cookiemonster_ubo.txt", f"{RAW}/uBlockOrigin/uAssets/master/filters/annoyances-cookies.txt",
                 f"{BRAVE}/brave-cookie-specific.txt"], True),
    "annoyances": ("Other annoyances", "Pop-ups, app promotions and \"turn off your ad blocker\" walls",
                   ["https://secure.fanboy.co.nz/fanboy-annoyance_ubo.txt", f"{RAW}/uBlockOrigin/uAssets/master/filters/annoyances-others.txt"], True),
    "social": ("Social widgets", "Share buttons and embedded like boxes", ["https://easylist-downloads.adblockplus.org/fanboy-social.txt"], False),
    "newsletter": ("Newsletter pop-ups", "Sign-up boxes that cover the page", ["https://secure.fanboy.co.nz/fanboy-newsletter.txt"], False),
    "ai": ("AI suggestions", "AI summaries and chat prompts added to sites",
           [f"{RAW}/easylist/easylist/refs/heads/master/fanboy-addon/fanboy_ai_suggestions.txt"], False),
    "yt-shorts": ("YouTube: hide Shorts", "Removes Shorts from the home page, search and sidebar", [f"{BRAVE}/yt-shorts.txt"], False),
    "yt-clean": ("YouTube: fewer distractions", "Hides Playables and the cards over the end of videos",
                 [f"{CUSTOM}/youtube-playables.txt", f"{CUSTOM}/youtube-endscreen-elements.txt"], False),
    "india": ("IndianList", "Ads on Indian sites", ["https://easylist-downloads.adblockplus.org/indianlist.txt"], False),
}
HAGEZI = "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/adblock"
CATEGORIES = {"adult": ("Adult sites", f"{HAGEZI}/nsfw.txt"), "gambling": ("Gambling sites", f"{HAGEZI}/gambling.mini.txt")}
FORMAT = 1         # raise when the layout of ready.bin changes
URL_RULES = {"debounce": f"{BRAVE}/debounce.json", "clean-urls": f"{BRAVE}/clean-urls.json"}
MALWARE = "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/adblock/tif.mini.txt"
MAX_AGE = 4 * 86400
# link counters of large sites, besides those on Brave's list
REDIRECTS = [{"include": [f"*://{where}*"], "exclude": [], "action": "redirect", "param": param} for where, param in (
    ("www.youtube.com/redirect?", "q"), ("l.facebook.com/l.php?", "u"), ("lm.facebook.com/l.php?", "u"), ("l.instagram.com/?", "u"),
    ("www.google.com/url?", "url"), ("www.google.com/url?", "q"), ("duckduckgo.com/l/?", "uddg"), ("slack-redir.net/link?", "url"))]
TRACKING = {"fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "mc_eid", "igshid", "yclid",
            "twclid", "ttclid", "_hsenc", "_hsmi", "vero_id", "mkt_tok", "oly_anon_id", "oly_enc_id"}

R = QWebEngineUrlRequestInfo.ResourceType
KINDS = {
    R.ResourceTypeMainFrame: "document", R.ResourceTypeSubFrame: "subdocument",
    R.ResourceTypeStylesheet: "stylesheet", R.ResourceTypeScript: "script",
    R.ResourceTypeImage: "image", R.ResourceTypeFontResource: "font", R.ResourceTypeMedia: "media",
    R.ResourceTypeObject: "object", R.ResourceTypeXhr: "xmlhttprequest", R.ResourceTypePing: "ping",
    R.ResourceTypeWebSocket: "websocket", R.ResourceTypeWorker: "script",
    R.ResourceTypeSharedWorker: "script", R.ResourceTypeServiceWorker: "script",
}


def is_local(host):
    host = host.strip("[]")
    if host == "localhost" or "." not in host and ":" not in host or host.endswith((".local", ".localhost", ".lan")):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def strip_tracking(url, extra=()):
    parts = urlsplit(url)
    if not parts.query:
        return url
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in pairs if k.lower() not in TRACKING and not k.lower().startswith("utm_") and k not in extra]
    if len(kept) == len(pairs):
        return url
    return urlunsplit(parts._replace(query=urlencode(kept)))


def site_of(host):
    """A rough registrable domain, good enough to tell two unrelated owners apart."""
    parts = host.split(".")
    n = 3 if len(parts) > 2 and len(parts[-1]) == 2 and len(parts[-2]) <= 3 else 2
    return ".".join(parts[-n:])


class HostSet:
    """Many host names in eight bytes each. A Python set of the malware list takes twenty times the memory."""
    def __init__(self, hosts=(), data=b""):
        self.hashes, self.extra = array("Q", data), set()
        if hosts:
            self.hashes = array("Q", sorted({self._hash(h) for h in hosts}))

    @staticmethod
    def _hash(host):
        return int.from_bytes(hashlib.blake2b(host.encode(), digest_size=8).digest(), "little")

    def __contains__(self, host):
        if host in self.extra:
            return True
        h = self._hash(host)
        i = bisect_left(self.hashes, h)
        return i < len(self.hashes) and self.hashes[i] == h

    def __len__(self):
        return len(self.hashes) + len(self.extra)


class Shields(QObject):
    status_changed = Signal()
    site_changed = Signal()

    def __init__(self, store, settings):
        super().__init__()
        self.store, self.settings = store, settings
        self.dir = store.dir / "lists"
        self.dir.mkdir(exist_ok=True)
        self.engine, self.extras = None, scriptlets.Extras()
        self.malware, self.categories = HostSet(), {}
        self.aliases, self._asked = OrderedDict(), set()        # DNS: host -> its canonical name
        self.status = "starting"
        self.rule_count = 0
        self.page_counts = Counter()        # first-party host -> blocked this session
        self._pending, self._hosts = Counter(), Counter()
        self.allowed_malware, self.http_ok = set(), set()
        self._off = {r["host"] for r in store.rows("SELECT host FROM sites WHERE key='shields' AND value='false'")}
        self._generation = 0
        self._flush_timer = QTimer(self, interval=5000)
        self._flush_timer.timeout.connect(self.flush)
        self._flush_timer.start()
        self._refresh = QTimer(self, interval=6 * 3600 * 1000)
        self._refresh.timeout.connect(self.reload)
        self._refresh.start()
        settings.changed.connect(self._on_setting)

    def _on_setting(self, key):
        if key in ("privacy.filters", "privacy.lists_extra", "privacy.rules", "privacy.malware", "privacy.categories"):
            self.reload()

    # engine --------------------------------------------------------------------
    def reload(self, force=False):
        self._generation += 1
        gen = self._generation
        names = [n for n in self.settings["privacy.filters"] if n in LISTS]
        wanted = [(LISTS[n][0], [(f"{n}-{i}" if i else n, u) for i, u in enumerate(LISTS[n][2])], LISTS[n][3]) for n in names]
        wanted += [(u, [("custom-" + hashlib.sha256(u.encode()).hexdigest()[:12], u)], False)
                   for u in self.settings["privacy.lists_extra"] if u.startswith("https://")]
        kinds = [k for k in self.settings["privacy.categories"] if k in CATEGORIES]
        rules, malware = self.settings["privacy.rules"], self.settings["privacy.malware"]
        self.status = "updating"
        self.status_changed.emit()
        run(lambda: self._build(wanted, kinds, rules, malware, force), lambda r, e: self._built(gen, r, e))

    def _fetch(self, name, url, force, check=None):
        return self._file(name, url, force, check).read_text("utf8")

    def _file(self, name, url, force, check=None):
        path = self.dir / f"{name}.txt"
        fresh = path.exists() and time.time() - path.stat().st_mtime < MAX_AGE
        if fresh and not force:
            return path
        try:
            r = requests.get(url, timeout=(10, 60))
            r.raise_for_status()
            text = r.content.decode("utf8", "replace")
            if check:
                text = check(r.content)
            elif text.lstrip("\ufeff \r\n")[:1] in ("<", "{") or len(text) < 20:
                raise ValueError("not a filter list")
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, "utf8")
            tmp.replace(path)
        except (requests.RequestException, ValueError):
            if not path.exists():
                raise
        return path

    def _build(self, wanted, kinds, rules, malware, force):
        """Download what is missing, then load the prepared copy, or prepare one.

        Preparing takes twice the memory of the result, so it happens only when a list or a setting has changed."""
        errors = []
        with ThreadPoolExecutor(8) as pool:         # the first run downloads about fifteen files
            jobs = {n: pool.submit(self._try, n, u, force) for _, urls, _ in wanted for n, u in urls}
            jobs["scriptlets"] = pool.submit(self._try, "scriptlets", scriptlets.SOURCE, force, lambda data: json.dumps(
                scriptlets.pack(data, requests.get(scriptlets.BRAVE, timeout=(10, 60)).text)))
            for name, url in URL_RULES.items():
                jobs[name] = pool.submit(self._try, name, url, force, lambda data: json.dumps(json.loads(data)))
            if malware:
                jobs["malware"] = pool.submit(self._try, "malware", MALWARE, force)
            for kind in kinds:
                jobs[kind] = pool.submit(self._try, kind, CATEGORIES[kind][1], force)
            got = {n: j.result() for n, j in jobs.items()}
        titles = {n: title for title, urls, _ in wanted for n, _ in urls} | {k: CATEGORIES[k][0] for k in kinds} | {"malware": "Malware list"}
        errors += [f"{titles.get(n, n)}: {type(p).__name__}" for n, p in got.items() if isinstance(p, Exception)]
        got = {n: p for n, p in got.items() if not isinstance(p, Exception)}
        if not adblock:
            errors.append("the 'adblock' package is not installed")
        stamp = [(n, p.stat().st_mtime_ns, p.stat().st_size) for n, p in sorted(got.items())]
        key = hashlib.sha256(repr((FORMAT, __version__, getattr(adblock, "__version__", ""), wanted, kinds, rules, malware, stamp)).encode()).hexdigest()
        ready = self._load(key)
        if not ready:
            self._prepare(key, got, wanted, kinds, rules, malware)
            ready = self._load(key)
        if not ready:
            raise RuntimeError("the prepared filter lists could not be read back")
        return (*ready, errors)

    def _load(self, key):
        try:
            with open(self.dir / "ready.bin", "rb") as f:
                if f.read(64) != key.encode():
                    return None
                extras, malware, categories, count = marshal.load(f)
            extras = scriptlets.Extras.unpack(extras)
            engine = None
            if adblock:
                engine = adblock.Engine(adblock.FilterSet())
                engine.deserialize_from_file(str(self.dir / "engine.bin"))
                names = defaultdict(list)
                for alias, name in extras.library["aliases"].items():
                    names[name].append(alias)
                for name, (mime, content) in extras.library["stubs"].items():
                    try:
                        engine.add_resource(name, mime, content, names[name])
                    except Exception:       # a type the engine does not know
                        continue
                    extras.redirects[f"data:{mime};base64,{content}"] = name
            return engine, extras, HostSet(data=malware), {k: HostSet(data=v) for k, v in categories.items()}, count
        except Exception:       # missing, cut short, or from another version: prepare it again
            return None

    def _prepare(self, key, got, wanted, kinds, rules, malware):
        def read(name, default):
            return json.loads(got[name].read_text("utf8")) if name in got else default

        def hosts(name):
            if name not in got:
                return b""
            with got[name].open(encoding="utf8") as f:
                return HostSet(line[2:].split("^")[0].strip() for line in f if line.startswith("||")).hashes.tobytes()
        extras, count = scriptlets.Extras(read("scriptlets", None)), 0
        extras.debounce, extras.clean = read("debounce", []), read("clean-urls", [])
        (self.dir / "ready.bin").unlink(missing_ok=True)        # never leave the old key beside a new engine
        if adblock:
            filters = adblock.FilterSet()
            texts = [(got[n].read_text("utf8"), trusted) for _, urls, trusted in wanted for n, _ in urls if n in got]
            for text, trusted in texts:
                text = scriptlets.preprocess(text)
                filters.add_filter_list(scriptlets.mend(text), include_redirect_urls=trusted)
                extras.read(text, trusted)
                count += sum(1 for line in text.splitlines() if line and line[0] not in "![")
            if rules.strip():
                filters.add_filter_list(rules)
                extras.read(rules, False)
                count += len(rules.strip().splitlines())
            adblock.Engine(filters).serialize_to_file(str(self.dir / "engine.bin"))
        tmp = self.dir / "ready.tmp"
        with open(tmp, "wb") as f:
            f.write(key.encode())
            marshal.dump((extras.packed(), hosts("malware") if malware else b"", {k: hosts(k) for k in kinds if k in got}, count), f)
        tmp.replace(self.dir / "ready.bin")

    def _try(self, name, url, force, check=None):
        try:
            return self._file(name, url, force, check)
        except Exception as e:
            return e

    def _built(self, gen, result, error):
        if gen != self._generation:
            return
        if error:
            self.status = f"error: {error}"
        else:
            self.engine, self.extras, self.malware, self.categories, self.rule_count, errors = result
            self.status = "error: " + "; ".join(errors) if errors else "ready"
        self.status_changed.emit()

    def updated(self):
        times = [p.stat().st_mtime for p in self.dir.glob("*.txt")]
        return min(times) if times else None

    # decisions -------------------------------------------------------------------
    def enabled_for(self, host):
        return self.settings["privacy.shields"] and host not in self._off

    def set_site(self, host, on):
        self._off.discard(host) if on else self._off.add(host)
        self.store.set_site(host, "shields", None if on else False)
        self.site_changed.emit()

    def is_malware(self, host):
        if host in self.allowed_malware:
            return False
        parts = (host if host.isascii() else ascii_host("http://" + host)).split(".")
        return any(".".join(parts[i:]) in self.malware for i in range(len(parts) - 1))

    def refuses(self, host):
        """Why a page on this host should not open: 'malware', a category id, 'mine' (the user's own list), or None."""
        if self.is_malware(host):
            return "malware"
        if host in self.allowed_malware:
            return None
        names = {".".join(host.split(".")[i:]) for i in range(host.count(".") + 1)}
        if names & {h.strip().lower().removeprefix("www.") for h in self.settings["privacy.blocked_sites"]}:
            return "mine"
        return next((k for k, hosts in self.categories.items() if any(n in hosts for n in names)), None)

    def upgrade(self, url: QUrl):
        """The https version of a plain-http page, or None if it should be left alone."""
        host = url.host()
        if (url.scheme() != "http" or not self.settings["privacy.https"] or is_local(host)
                or host in self.http_ok or self.store.site(host_of(url.toString()), "http")):
            return None
        out = QUrl(url)
        out.setScheme("https")
        if url.port() == 80:
            out.setPort(-1)
        return out

    def check(self, url, source, kind):
        """(block?, name of a stand-in to serve instead or None)"""
        if not self.engine:
            return False, None
        try:
            r = self.engine.check_network_urls(url, source, kind)
        except Exception:       # adblock raises on URLs it cannot parse
            return False, None
        return r.matched, self.extras.redirects.get(r.redirect) if r.redirect else None

    def should_block(self, url, source, kind):
        return self.check(url, source, kind)[0]

    def cloaked(self, url, host, source, kind):
        """True if `host` is a first-party name that DNS points at a known tracker (CNAME cloaking).

        Looking a name up takes time, so the first request goes through and later ones are caught."""
        real = self.aliases.get(host)
        if real is None:
            # with encrypted DNS on, asking the system resolver would give away the very names it hides
            if host not in self._asked and self.settings["privacy.cname"] and not self.settings["privacy.dns"]:
                self._asked.add(host)
                threading.Thread(target=self._resolve, args=(host,), daemon=True).start()
            return False
        return bool(real) and self.should_block(url.replace(host, real, 1), source, kind)

    def _resolve(self, host):
        try:
            name, others, _ = socket.gethostbyname_ex(host)
        except OSError:
            return
        self.aliases[host] = name if name != host and site_of(name) != site_of(host) else ""
        if len(self.aliases) > 3000:
            self.aliases.popitem(last=False)

    def judge(self, url, page, kind, private):
        """What to do with a request a page makes: False lets it through, True blocks it, a string names a stand-in to serve."""
        page_host, host = host_of(page.toString()), url.host()
        stat = (page_host, "" if private else host)
        if self.settings["privacy.home_network"] and reaches_home(page.host(), host) and not self.store.site(page_host, "home_network"):
            self.count("home", *stat)
            return True
        if not self.enabled_for(page_host):
            return False
        if self.is_malware(host):
            self.count("malware", *stat)
            return True
        encoded = QUrl.ComponentFormattingOption.FullyEncoded
        text, source = url.toString(encoded), page.toString(encoded)
        block, stand_in = self.check(text, source, kind)
        if not block and host != page.host() and site_of(host) == site_of(page.host()):
            block = self.cloaked(text, host, source, kind)
        if not block:
            return False
        self.count("blocked", *stat)
        return stand_in or True

    def is_popup_ad(self, host):
        return any(".".join(host.split(".")[i:]) in self.extras.popups for i in range(host.count(".")))

    def clean_link(self, url):
        """The address without anything that only exists to track who shared it."""
        return strip_tracking(url, scriptlets.clean_params(self.extras.clean, url) | set(self.extras.params.get(host_of(url))))

    def destination(self, url):
        """Where a navigation should really go: past click-loggers and without tracking tags."""
        if self.settings["privacy.debounce"]:
            for _ in range(5):
                onward = scriptlets.debounce(REDIRECTS + self.extras.debounce, url)
                if not onward:
                    break
                url = onward
        if self.settings["privacy.strip_params"]:
            url = strip_tracking(url, self.extras.params.get(host_of(url)))
        return url

    def script_for(self, host):
        return self.extras.script_for(host) if self.enabled_for(host.removeprefix("www.")) else ""

    def elements_for(self, url):
        """Element rules for this page that plain CSS or the engine cannot express."""
        host = host_of(url)
        if not (self.settings["privacy.cosmetic"] and self.enabled_for(host)):
            return []
        return self.extras.elements.get(urlsplit(url).hostname or host)

    def cosmetic(self, url):
        host = host_of(url)
        if not (self.engine and self.settings["privacy.cosmetic"] and self.enabled_for(host)):
            return [], True, []
        r = self.engine.url_cosmetic_resources(url)
        return list(r.hide_selectors), r.generichide, list(r.exceptions)

    def cosmetic_generic(self, url, classes, ids):
        _, off, exceptions = self.cosmetic(url)
        if off:
            return []
        return self.engine.hidden_class_id_selectors(classes, ids, set(exceptions))

    # statistics --------------------------------------------------------------------
    def count(self, kind, page_host="", host=""):
        self._pending[kind] += 1
        if page_host:
            self.page_counts[page_host] += 1
        if host:
            self._hosts[host] += 1

    def flush(self):
        if not self._pending and not self._hosts:
            return
        day = date.today().isoformat()
        for kind, n in self._pending.items():
            self.store.run("INSERT INTO shield_days VALUES(?,?,?) ON CONFLICT(day,kind) DO UPDATE SET n=n+excluded.n",
                           day, kind, n)
        for host, n in self._hosts.items():
            self.store.run("INSERT INTO shield_hosts VALUES(?,?) ON CONFLICT(host) DO UPDATE SET n=n+excluded.n",
                           host, n)
        self._pending.clear()
        self._hosts.clear()


class Interceptor(QWebEngineUrlRequestInterceptor):
    def __init__(self, shields, private=False, parent=None):
        super().__init__(parent)
        self.shields, self.private = shields, private

    def interceptRequest(self, info):
        s = self.shields
        url = info.requestUrl()
        if url.scheme() not in ("http", "https", "ws", "wss"):
            return
        kind = KINDS.get(info.resourceType(), "other")
        if s.settings["privacy.gpc"]:
            info.setHttpHeader(b"DNT", b"1")
            info.setHttpHeader(b"Sec-GPC", b"1")
        if kind == "document":
            return
        verdict = s.judge(url, info.firstPartyUrl(), kind, self.private)
        if verdict is True:
            info.block(True)
        elif verdict:
            info.redirect(QUrl(f"khojstub:{verdict}"))
