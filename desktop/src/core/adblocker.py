"""
Khoj Browser — Ad Blocker
==========================

A lightweight, domain-based ad and tracker blocker that operates at the
network-request level via ``QWebEngineUrlRequestInterceptor``.

How it works:
    Every outgoing request's host is checked against a blocklist of known
    advertising, analytics, and tracking domains.  If the host matches
    (exact or subdomain), the request is silently blocked.

Limitations:
    This is intentionally simple — it doesn't parse EasyList/ABP filter
    syntax or support cosmetic rules.  For a full-featured blocker you'd
    integrate a library like ``adblock-rust`` via Python bindings.

The blocker can be toggled on/off via Settings → Privacy → "Enable
Built-in Adblocker".
"""

from PyQt5.QtWebEngineCore import QWebEngineUrlRequestInterceptor  # type: ignore
from PyQt5.QtCore import QUrl  # type: ignore


class KhojAdBlocker(QWebEngineUrlRequestInterceptor):
    """Intercepts network requests and blocks known ad/tracking domains.

    Parameters
    ----------
    parent : QObject, optional
        Qt parent for garbage-collection hierarchy.

    Attributes
    ----------
    enabled : bool
        Master switch — when ``False``, no requests are blocked.
    blocked_domains : set[str]
        Set of domain strings to block.  A request is blocked if its host
        matches exactly or is a subdomain of any entry.
    """

    def __init__(self, settings_manager=None, parent=None):
        super().__init__(parent)
        self.sm = settings_manager
        self.enabled: bool = True
        self.https_only: bool = True
        self.metrics = {
            "ads_blocked": 0,
            "trackers_blocked": 0,
            "https_upgrades": 0
        }

        # ── Blocklist ─────────────────────────────────────────────────────
        # Curated list of the most common ad-serving, analytics, and
        # tracking domains.  Expand this set or load from a file for
        # broader coverage.
        self.base_blocked_domains: set[str] = {
            # Google ads & analytics
            "google-analytics.com",
            "doubleclick.net",
            "adservice.google.com",
            "googlesyndication.com",
            "googleadservices.com",
            "pagead2.googlesyndication.com",
            # Facebook / Meta tracking
            "facebook.net",
            "connect.facebook.net",
            # Twitter / X analytics
            "analytics.twitter.com",
            "ads-twitter.com",
            # General ad networks
            "scorecardresearch.com",
            "quantserve.com",
            "zedo.com",
            "adbrite.com",
            "popads.net",
            "popcash.net",
            "amazon-adsystem.com",
            "criteo.com",
            "outbrain.com",
            "taboola.com",
            "adnxs.com",
            "rubiconproject.com",
            "openx.net",
            "advertising.com",
            "moatads.com",
            "adsrvr.org",
            "mathtag.com",
            # Additional trackers
            "hotjar.com",
            "mixpanel.com",
            "segment.io",
            "amplitude.com",
            "newrelic.com",
            "bugsnag.com",
            "sentry.io",
        }
        
        # ── Malicious Domains Blocklist ───────────────────────────────────
        self.malicious_domains: set[str] = {
            "malware.testing.machine",
            "phishing.example.com",
            "evil-tracking.com",
            "stealer.net",
            "crypto-miner.io",
            # Additional basic known bad domains can be added here
        }
        self.metrics["malicious_blocked"] = 0
        
        self.custom_blocked_domains: set[str] = set()
        self.custom_whitelisted_domains: set[str] = set()
        self.update_rules()

    def update_rules(self):
        """Reload custom rules from SettingsManager."""
        if self.sm:
            self.enabled = self.sm.get("privacy", "adblock_enabled", True)
            self.https_only = self.sm.get("privacy", "https_only", True)
            b = self.sm.get("privacy", "custom_blocklist", [])
            w = self.sm.get("privacy", "custom_whitelist", [])
            self.custom_blocked_domains = {d.strip().lower() for d in b if d.strip()}
            self.custom_whitelisted_domains = {d.strip().lower() for d in w if d.strip()}

    def interceptRequest(self, info) -> None:
        """Called by Qt for every network request. Blocks the request if
        the host matches a domain in the blocklist and is not whitelisted."""
        url = info.requestUrl()
        host = url.host().lower()
        scheme = url.scheme().lower()
        if not host:
            return

        # 1. HTTPS-Only Mode
        if self.https_only and scheme == "http" and host not in ("localhost", "127.0.0.1") and not host.startswith("192.168.") and not host.startswith("10."):
            url.setScheme("https")
            info.redirect(url)
            self.metrics["https_upgrades"] += 1
            return

        if not self.enabled:
            return

        # Check whitelist first
        for wd in self.custom_whitelisted_domains:
            if host == wd or host.endswith("." + wd):
                return
                
        # Check Malicious domains first (highest priority block)
        for md in self.malicious_domains:
            if host == md or host.endswith("." + md):
                info.block(True)
                self.metrics["malicious_blocked"] += 1
                return

        # Check custom blocklist
        for d in self.custom_blocked_domains:
            if host == d or host.endswith("." + d):
                info.block(True)
                self.metrics["ads_blocked"] += 1
                return

        # Check base blocklist
        for d in self.base_blocked_domains:
            if host == d or host.endswith("." + d):
                info.block(True)
                # Roughly categorize as tracker or ad depending on domain, for now just increment both or one
                self.metrics["trackers_blocked"] += 1
                return
