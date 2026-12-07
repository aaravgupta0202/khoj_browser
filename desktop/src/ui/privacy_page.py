import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView, QWebEngineProfile
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, pyqtSignal, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class PrivacyBridge(QObject):
    update_requested = pyqtSignal()
    
    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page

    @pyqtSlot()
    def request_update(self):
        self.update_requested.emit()

    @pyqtSlot()
    def clear_cookies(self):
        profile = QWebEngineProfile.defaultProfile()
        profile.cookieStore().deleteAllCookies()

    @pyqtSlot()
    def clear_cache(self):
        profile = QWebEngineProfile.defaultProfile()
        profile.clearHttpCache()

BRIDGE_JS = r"""
<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
'use strict';
window._khoj = null;
window._khojQ = [];

function _flush() {
  var pending = window._khojQ.splice(0);
  for (var i = 0; i < pending.length; i++) {
    try { pending[i](); } catch(e) {}
  }
}

new QWebChannel(qt.webChannelTransport, function(ch) {
  window._khoj = ch.objects._khoj;
  _flush();
});
</script>
"""

class PrivacyPage(QWebEngineView):
    def __init__(self, settings_manager, adblocker=None, parent=None):
        super().__init__(parent)
        self.sm = settings_manager
        self.adblocker = adblocker
        
        self.page().setBackgroundColor(QColor("#0b0b18"))
        
        self._bridge = PrivacyBridge(self, self)
        self._bridge.update_requested.connect(self._send_update)

        self._channel = QWebChannel(self.page())
        self._channel.registerObject("_khoj", self._bridge)
        self.page().setWebChannel(self._channel)
        
        self._load()

    def _get_metrics(self):
        trackers = self.adblocker.metrics.get("trackers_blocked", 0) if self.adblocker else 0
        https = self.adblocker.metrics.get("https_upgrades", 0) if self.adblocker else 0
        
        # Calculate privacy score (dummy logic similar to security score)
        score = 50
        if self.sm.get("privacy", "adblock_enabled", True):
            score += 25
        if self.sm.get("privacy", "do_not_track", True):
            score += 25
            
        return {
            "block_ads": self.sm.get("privacy", "adblock_enabled", True),
            "dnt": self.sm.get("privacy", "do_not_track", True),
            "trackers_blocked": trackers,
            "https_upgrades": https,
            "score": score
        }

    def _load(self):
        p = DIR / "assets" / "html" / "privacy_center.html"
        if not p.exists():
            self.setHtml("<h1>Privacy Center Under Construction</h1>", QUrl("khoj://privacy"))
            return
            
        html = p.read_text(encoding="utf-8")
        
        if "<head>" in html:
            html = html.replace("<head>", "<head>\n" + BRIDGE_JS, 1)
        else:
            html = BRIDGE_JS + html
            
        metrics = self._get_metrics()
        data_js = f"<script>window.onload = () => {{ if (window.refreshData) window.refreshData('{json.dumps(metrics)}'); }};</script>"
        
        if "</head>" in html:
            html = html.replace("</head>", data_js + "\n</head>", 1)
            
        self.setHtml(html, QUrl("khoj://privacy"))

    def _send_update(self):
        metrics = self._get_metrics()
        js = f"if (window.refreshData) window.refreshData('{json.dumps(metrics)}');"
        self.page().runJavaScript(js)
