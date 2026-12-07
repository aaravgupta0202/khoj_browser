import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class SecurityBridge(QObject):
    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser

    @pyqtSlot(result=str)
    def get_security_data(self):
        # Calculate unified security score
        score = 100
        
        sm = self.browser.sm
        if not sm.get("privacy", "adblock_enabled", True):
            score -= 20
        if not sm.get("privacy", "https_only", True):
            score -= 20
            
        metrics = self.browser._adblocker.metrics
        
        # Check password leaks mock
        leaks = 0
        pm = getattr(self.browser, 'pwd_manager', None)
        if pm:
            # simple mock leak detection: if any password is "123456" or "password"
            all_pwds = pm.get_all()
            for host, p in all_pwds.items():
                if p in ("123456", "password", "qwerty", "12345678"):
                    leaks += 1
                    
        score -= (leaks * 10)
        score = max(0, min(100, score))
        
        data = {
            "score": score,
            "metrics": metrics,
            "leaks": leaks,
            "adblock_enabled": sm.get("privacy", "adblock_enabled", True),
            "https_only": sm.get("privacy", "https_only", True)
        }
        return json.dumps(data)

    @pyqtSlot(str, bool)
    def update_setting(self, key, value):
        if key in ["adblock_enabled", "https_only"]:
            self.browser.sm.set("privacy", key, value)
            self.browser._adblocker.update_rules()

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
  window.bridge = ch.objects.bridge;
  if(window.fetchData) window.fetchData();
  _flush();
});
</script>
"""

class SecurityPage(QWebEngineView):
    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser
        self.page().setBackgroundColor(QColor("#0b0b16"))
        
        self.bridge = SecurityBridge(self.browser, self)
        self._channel = QWebChannel(self.page())
        self._channel.registerObject("bridge", self.bridge)
        self.page().setWebChannel(self._channel)
        
        self._load()

    def _load(self):
        p = DIR / "assets" / "html" / "security.html"
        if not p.exists():
            self.setHtml("<h1>Security Page Under Construction</h1>", QUrl("khoj://security"))
            return
            
        html = p.read_text(encoding="utf-8")
        
        if "<head>" in html:
            html = html.replace("<head>", "<head>\n" + BRIDGE_JS, 1)
        else:
            html = BRIDGE_JS + html
            
        self.setHtml(html, QUrl("khoj://security"))
