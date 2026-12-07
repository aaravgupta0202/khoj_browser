import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class HistoryBridge(QObject):
    def __init__(self, hm, parent=None):
        super().__init__(parent)
        self.hm = hm

    @pyqtSlot(str)
    def delete_entry(self, url):
        self.hm.remove_entry(url)

    @pyqtSlot()
    def clear_all(self):
        self.hm.clear_history()

class HistoryPage(QWebEngineView):
    def __init__(self, history_manager, parent=None):
        super().__init__(parent)
        self.hm = history_manager
        self.page().setBackgroundColor(QColor("#0b0b16"))
        
        self.bridge = HistoryBridge(self.hm, self)
        self._channel = QWebChannel(self.page())
        self._channel.registerObject("bridge", self.bridge)
        self.page().setWebChannel(self._channel)
        
        self._load()

    def _load(self):
        p = DIR / "assets" / "html" / "history.html"
        if not p.exists():
            self.setHtml("<h1>History Page Under Construction</h1>", QUrl("khoj://history"))
            return
            
        html = p.read_text(encoding="utf-8")
        
        # Inject history data
        history_data = self.hm.get_history()
        
        data_js = f"<script>window.KHOJ_HISTORY = {json.dumps(history_data)};</script>"
        if "</head>" in html:
            html = html.replace("</head>", data_js + "\n</head>", 1)
            
        self.setHtml(html, QUrl("khoj://history"))

