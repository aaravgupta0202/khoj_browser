import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, pyqtSignal, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class WidgetsBridge(QObject):
    save_requested = pyqtSignal(str, str, str)

    @pyqtSlot(str, str, str)
    def save(self, section: str, key: str, json_val: str):
        self.save_requested.emit(section, key, json_val)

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

window.khojSave = function(section, key, val) {
  var encoded = JSON.stringify(val);
  function _do() { window._khoj.save(section, key, encoded); }
  if (window._khoj) { try { _do(); } catch(e) {} }
  else { window._khojQ.push(_do); }
};
</script>
"""

class WidgetsPage(QWebEngineView):
    settings_changed = pyqtSignal()

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self.sm = settings_manager
        
        self.page().setBackgroundColor(QColor("#0b0b16"))
        
        self._bridge = WidgetsBridge(self)
        self._bridge.save_requested.connect(self._on_save)

        self._channel = QWebChannel(self.page())
        self._channel.registerObject("_khoj", self._bridge)
        self.page().setWebChannel(self._channel)

        self._load()

    def _load(self):
        p = DIR / "assets" / "html" / "widgets.html"
        html = p.read_text(encoding="utf-8")
        
        if "<head>" in html:
            html = html.replace("<head>", "<head>\n" + BRIDGE_JS, 1)
        else:
            html = BRIDGE_JS + html
            
        data_js = f"<script>window.KHOJ_DATA = {json.dumps(self.sm._data)};</script>"
        if "</head>" in html:
            html = html.replace("</head>", data_js + "\n</head>", 1)
            
        self.setHtml(html, QUrl("khoj://widgets"))

    def _on_save(self, section: str, key: str, json_val: str):
        try:
            val = json.loads(json_val)
            self.sm.set(section, key, val)
            self.settings_changed.emit()
        except Exception as e:
            print("[widgets] Save error:", e)
