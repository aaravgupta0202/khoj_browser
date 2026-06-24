from PyQt5.QtWebEngineCore import QWebEngineUrlRequestInterceptor
from PyQt5.QtCore import QUrl

class KhojAdBlocker(QWebEngineUrlRequestInterceptor):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.enabled = True
        # A lightweight list of common ad, tracking, and analytics domains.
        # For a full adblocker, this would load from Easylist/Easyprivacy formats.
        self.blocked_domains = {
            "google-analytics.com", "doubleclick.net", "adservice.google.com",
            "googlesyndication.com", "facebook.net", "facebook.com/tr/",
            "analytics.twitter.com", "scorecardresearch.com", "quantserve.com",
            "zedo.com", "adbrite.com", "popads.net", "popcash.net",
            "amazon-adsystem.com", "criteo.com", "outbrain.com", "taboola.com",
            "adnxs.com", "rubiconproject.com", "openx.net", "advertising.com",
            "moatads.com", "ads-twitter.com", "adsrvr.org", "mathtag.com"
        }

    def interceptRequest(self, info):
        if not self.enabled:
            return

        url = info.requestUrl()
        host = url.host().lower()

        # Check if the host ends with any of our blocked domains
        for domain in self.blocked_domains:
            if host == domain or host.endswith("." + domain):
                info.block(True)
                return
