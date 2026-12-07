import json
import os
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, QObject, pyqtSlot
from PyQt5.QtGui import QColor, QDesktopServices

DIR = Path(__file__).parent.parent

class DownloadBridge(QObject):
    def __init__(self, downloads, parent=None):
        super().__init__(parent)
        self.active_downloads = downloads

    @pyqtSlot(str)
    def open_file(self, path):
        if os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    @pyqtSlot(str)
    def cancel_download(self, url_str):
        for dl in self.active_downloads:
            if dl.url().toString() == url_str:
                dl.cancel()
                break

class DownloadsPage(QWebEngineView):
    def __init__(self, downloads, history_file, parent=None):
        super().__init__(parent)
        self.active_downloads = downloads
        self.history_file = history_file
        self.page().setBackgroundColor(QColor("#0b0b16"))
        
        self.bridge = DownloadBridge(self.active_downloads, self)
        self._channel = QWebChannel(self.page())
        self._channel.registerObject("bridge", self.bridge)
        self.page().setWebChannel(self._channel)
        
        self._load()

    def _load(self):
        p = DIR / "assets" / "html" / "downloads.html"
        if not p.exists():
            self.setHtml("<h1>Downloads Page Under Construction</h1>", QUrl("khoj://downloads"))
            return
            
        html = p.read_text(encoding="utf-8")
        
        # Load history
        hist_data = []
        if self.history_file and self.history_file.exists():
            try:
                hist_data = json.loads(self.history_file.read_text(encoding="utf-8"))
            except:
                pass
                
        # Format active downloads for the frontend
        active_data = []
        for dl in self.active_downloads:
            active_data.append({
                "url": dl.url().toString(),
                "path": dl.path(),
                "state": dl.state()
            })
        
        data_js = f"<script>window.KHOJ_DL_HIST = {json.dumps(hist_data)}; window.KHOJ_DL_ACTIVE = {json.dumps(active_data)};</script>"
        if "</head>" in html:
            html = html.replace("</head>", data_js + "\n</head>", 1)
            
        self.setHtml(html, QUrl("khoj://downloads"))

