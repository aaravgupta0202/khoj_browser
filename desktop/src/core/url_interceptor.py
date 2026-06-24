"""
Custom URL scheme handler for khoj:// protocol.
Instead of routing khoj:// to OS, we intercept via QWebEngineUrlSchemeHandler.
"""
from PyQt5.QtWebEngineCore import QWebEngineUrlSchemeHandler, QWebEngineUrlRequestJob, QWebEngineUrlScheme
from PyQt5.QtCore import QByteArray

def register_khoj_scheme():
    scheme = QWebEngineUrlScheme(b"arc")
    scheme.setFlags(
        QWebEngineUrlScheme.SecureScheme |
        QWebEngineUrlScheme.LocalScheme |
        QWebEngineUrlScheme.LocalAccessAllowed |
        QWebEngineUrlScheme.ContentSecurityPolicyIgnored
    )
    QWebEngineUrlScheme.registerScheme(scheme)


class KhojSchemeHandler(QWebEngineUrlSchemeHandler):
    """Handles khoj:// navigation — emits signals to the browser window."""
    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser

    def requestStarted(self, job: QWebEngineUrlRequestJob):
        url = job.requestUrl()
        url_str = url.toString()

        # Reply with empty OK so the web engine doesn't error
        job.reply(b"text/html", QByteArray(b"<html></html>"))

        # Route to browser after reply
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(0, lambda: self._route(url_str))

    def _route(self, url_str: str):
        b = self.browser
        host = url_str.split("://", 1)[-1].split("/")[0] if "://" in url_str else ""
        path = url_str.split("://", 1)[-1][len(host):]

        if host == "navigate":
            target = path.lstrip("/")
            if target:
                b.navigate_to_url(target)
        elif host == "search":
            from urllib.parse import unquote_plus
            query = unquote_plus(path.lstrip("/"))
            if query:
                b.handle_search(query)
        elif host in ("newtab", "new-tab", ""):
            b.add_landing_tab()
        elif host == "bookmarks":
            b.show_bookmarks()
        elif host == "history":
            b.show_history()
        elif host == "settings":
            b.show_settings()
        elif host == "downloads":
            b.show_downloads()
