from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtCore import QUrl
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class ExtensionsPage(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.page().setBackgroundColor(QColor("#0b0b16"))
        self._load()

    def _load(self):
        p = DIR / "assets" / "html" / "extensions.html"
        html = p.read_text(encoding="utf-8")
        self.setHtml(html, QUrl("khoj://extensions"))
