import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, pyqtSignal, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class WorkspacesBridge(QObject):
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
    def switch_workspace(self, name):
        self.switch_requested.emit(name)

    @pyqtSlot(str, str)
    def create_workspace(self, name, color):
        self.create_requested.emit(name, color)

    @pyqtSlot(str)
    def delete_workspace(self, name):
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

class WorkspacesPage(QWebEngineView):
    def __init__(self, profiles_manager, browser, parent=None):
        super().__init__(parent)
        self.pm = profiles_manager
        self.browser = browser
        
        self.page().setBackgroundColor(QColor("#0b0b18"))
        
        self._bridge = WorkspacesBridge(self, self)
        self._bridge.update_requested.connect(self._send_update)
        self._bridge.switch_requested.connect(self._on_switch)
        self._bridge.create_requested.connect(self._on_create)
        self._bridge.delete_requested.connect(self._on_delete)

        self._channel = QWebChannel(self.page())
        self._channel.registerObject("_khoj", self._bridge)
        self.page().setWebChannel(self._channel)
        
        self._load()

    def _get_data(self):
        profiles_data = []
        for p in self.pm.profiles:
            profiles_data.append({
                "name": p.name,
                "color": p.avatar_color,
                "initials": p.initials(),
                "is_current": p.name == self.pm.current.name
            })
        return {"profiles": profiles_data}

    def _load(self):
        p = DIR / "assets" / "html" / "workspaces.html"
        if not p.exists():
            self.setHtml("<h1>Workspaces Page Under Construction</h1>", QUrl("khoj://workspaces"))
            return
            
        html = p.read_text(encoding="utf-8")
        
        if "<head>" in html:
            html = html.replace("<head>", "<head>\n" + BRIDGE_JS, 1)
        else:
            html = BRIDGE_JS + html
            
        data = self._get_data()
        data_js = f"<script>window.onload = () => {{ if (window.refreshData) window.refreshData('{json.dumps(data)}'); }};</script>"
        
        if "</head>" in html:
            html = html.replace("</head>", data_js + "\n</head>", 1)
            
        self.setHtml(html, QUrl("khoj://workspaces"))

    def _send_update(self):
        data = self._get_data()
        js = f"if (window.refreshData) window.refreshData('{json.dumps(data)}');"
        self.page().runJavaScript(js)

    def _on_switch(self, name):
        if name != self.pm.current.name:
            if self.pm.switch_to(name):
                # Trigger a browser restart to fully load the new profile
                if hasattr(self.browser, "restart_browser"):
                    self.browser.restart_browser()
                else:
                    print("Restart required to switch workspaces")
                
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
