import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, pyqtSignal, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class BookmarksBridge(QObject):
    navigate_requested = pyqtSignal(str)
    delete_requested = pyqtSignal(str)
    add_requested = pyqtSignal(str, str, str, str)

    @pyqtSlot(str)
    def navigate(self, url: str):
        self.navigate_requested.emit(url)

    @pyqtSlot(str)
    def delete_bookmark(self, url: str):
        self.delete_requested.emit(url)

    @pyqtSlot(str, str, str, str)
    def add_bookmark(self, url: str, title: str, folder: str, tags_str: str):
        self.add_requested.emit(url, title, folder, tags_str)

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

window.khojNavigate = function(url) {
  function _do() { window._khoj.navigate(url); }
  if (window._khoj) { try { _do(); } catch(e) {} }
  else { window._khojQ.push(_do); }
};

window.khojDeleteBookmark = function(url) {
  function _do() { window._khoj.delete_bookmark(url); }
  if (window._khoj) { try { _do(); } catch(e) {} }
  else { window._khojQ.push(_do); }
};

window.khojAddBookmark = function(url, title, folder, tags) {
  function _do() { window._khoj.add_bookmark(url, title, folder, JSON.stringify(tags || [])); }
  if (window._khoj) { try { _do(); } catch(e) {} }
  else { window._khojQ.push(_do); }
};
</script>
"""

class BookmarksPage(QWebEngineView):
    navigate = pyqtSignal(str)

    def __init__(self, bookmarks_manager, parent=None):
        super().__init__(parent)
        self.bm = bookmarks_manager
        
        self.page().setBackgroundColor(QColor("#0b0b16"))
        
        self._bridge = BookmarksBridge(self)
        self._bridge.navigate_requested.connect(self.navigate.emit)
        self._bridge.delete_requested.connect(self._on_delete)
        self._bridge.add_requested.connect(self._on_add)

        self._channel = QWebChannel(self.page())
        self._channel.registerObject("_khoj", self._bridge)
        self.page().setWebChannel(self._channel)

        self._load()

    def _load(self):
        p = DIR / "assets" / "html" / "bookmarks_manager.html"
        html = p.read_text(encoding="utf-8")
        if "<head>" in html:
            html = html.replace("<head>", "<head>\n" + BRIDGE_JS, 1)
        else:
            html = BRIDGE_JS + html
            
        data = {
            "bookmarks": self.bm.get_bookmarks(),
            "folders": self.bm.get_folders()
        }
        data_js = f"<script>window.KHOJ_BM_DATA = {json.dumps(data)};</script>"
        if "</head>" in html:
            html = html.replace("</head>", data_js + "\n</head>", 1)
            
        self.setHtml(html, QUrl("khoj://bookmarks"))

    def _on_delete(self, url: str):
        self.bm.remove_bookmark(url)
        # We don't necessarily need to reload, JS can update the UI

    def _on_add(self, url: str, title: str, folder: str, tags_str: str):
        tags = []
        try:
            tags = json.loads(tags_str)
        except Exception:
            pass
        self.bm.add_bookmark(title=title, url=url, folder=folder, tags=tags)
