import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, pyqtSignal, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class ProfilesBridge(QObject):
    update_requested = pyqtSignal()
    switch_requested = pyqtSignal(str)
    create_requested = pyqtSignal(str, str)
    delete_requested = pyqtSignal(str)
    
    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page

    @pyqtSlot()
    def request_update(self):
        self.update_requested.emit()

    @pyqtSlot(str)
    def switch_profile(self, name):
        self.switch_requested.emit(name)

    @pyqtSlot(str, str)
    def create_profile(self, name, color):
        self.create_requested.emit(name, color)

    @pyqtSlot(str)
    def delete_profile(self, name):
        self.delete_requested.emit(name)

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

class ProfilesPage(QWebEngineView):
    def __init__(self, profiles_manager, browser, parent=None):
        super().__init__(parent)
        self.pm = profiles_manager
        self.browser = browser
        
        self.page().setBackgroundColor(QColor("#0b0b18"))
        
        self._bridge = ProfilesBridge(self, self)
        self._bridge.update_requested.connect(self._send_update)
        self._bridge.switch_requested.connect(self._on_switch)
        self._bridge.create_requested.connect(self._on_create)
        self._bridge.delete_requested.connect(self._on_delete)

        self._channel = QWebChannel(self.page())
        self._channel.registerObject("_khoj", self._bridge)
        self.page().setWebChannel(self._channel)
        
        self._load()

    def _load(self):
        html_path = DIR / "assets" / "html" / "profiles.html"
        if html_path.exists():
            html = html_path.read_text(encoding="utf-8")
            html = html.replace("</head>", f"{BRIDGE_JS}</head>")
            self.setHtml(html, QUrl("khoj://profiles"))
        else:
            self.setHtml("<h1 style='color:white;'>profiles.html missing</h1>", QUrl("khoj://profiles"))

    def _send_update(self):
        data = {
            "profiles": [
                {
                    "name": p.name,
                    "avatar_color": p.avatar_color,
                    "is_current": (p.name == self.pm.current.name)
                }
                for p in self.pm.profiles
            ]
        }
        js = f"if (window.refreshData) window.refreshData('{json.dumps(data)}');"
        self.page().runJavaScript(js)

    def _on_switch(self, name):
        if name != self.pm.current.name:
            if self.pm.switch_to(name):
                if hasattr(self.browser, "restart_browser"):
                    self.browser.restart_browser()
                else:
                    print("Restart required to switch profiles")
                
    def _on_create(self, name, color):
        from core.profiles_manager import Profile
        if not any(p.name == name for p in self.pm.profiles):
            p = Profile(name, avatar_color=color)
            self.pm.add_profile(p)
            self._send_update()
            
    def _on_delete(self, name):
        for p in self.pm.profiles:
            if p.name == name:
                if self.pm.delete_profile(p):
                    self._send_update()
                break
