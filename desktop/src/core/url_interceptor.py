"""
Khoj Browser — Custom URL Scheme Handler
=========================================

Registers and handles the ``khoj://`` internal URL scheme, allowing the browser
to intercept navigation to internal pages (e.g. ``khoj://newtab``,
``khoj://settings``) without the OS trying to resolve them externally.

Architecture:
    1. ``register_khoj_scheme()`` must be called **before** QApplication is
       created.  It registers ``khoj`` as a custom QWebEngineUrlScheme with
       appropriate security flags.
    2. ``KhojSchemeHandler`` is installed on the QWebEngineProfile and responds
       to any ``khoj://`` requests that make it past the page-level intercept.

Note:
    Most ``khoj://`` navigations are caught earlier by
    ``KhojWebPage.acceptNavigationRequest`` (in main.py), which fires
    synchronously.  This handler acts as a fallback for cases where the URL
    reaches the network layer (e.g. sub-resource requests or redirects).
"""

from PyQt5.QtWebEngineCore import (  # type: ignore
    QWebEngineUrlSchemeHandler,
    QWebEngineUrlRequestJob,
    QWebEngineUrlScheme,
    QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestInfo
)
from PyQt5.QtCore import QByteArray, QBuffer, QIODevice, QUrl  # type: ignore


def register_khoj_scheme() -> None:
    """Register the ``khoj://`` URL scheme with Qt WebEngine.

    This **must** be called before ``QApplication`` is instantiated, because
    Qt only allows scheme registration during static initialisation.

    The scheme is marked as:
    - SecureScheme — so pages served from it can use Secure-context APIs.
    - LocalScheme — treated as same-origin with ``file://``.
    - LocalAccessAllowed — can load local file resources.
    - ContentSecurityPolicyIgnored — CSP headers won't block inline scripts
      in our internal HTML pages.
    """
    scheme = QWebEngineUrlScheme(b"khoj")
    scheme.setFlags(
        QWebEngineUrlScheme.SecureScheme
        | QWebEngineUrlScheme.LocalScheme
        | QWebEngineUrlScheme.LocalAccessAllowed
        | QWebEngineUrlScheme.ContentSecurityPolicyIgnored
    )
    QWebEngineUrlScheme.registerScheme(scheme)


class KhojSchemeHandler(QWebEngineUrlSchemeHandler):
    """Handles ``khoj://`` requests that reach the network layer.

    When a ``khoj://`` URL isn't intercepted at the page level (see
    ``KhojWebPage.acceptNavigationRequest``), this handler catches it,
    replies with an empty HTML body so the engine doesn't error, and then
    routes the URL to the appropriate browser action via ``_route()``.

    Parameters
    ----------
    browser : KhojBrowser
        The main browser window instance, used to invoke navigation methods.
    parent : QObject, optional
        Qt parent object for correct garbage-collection hierarchy.
    """

    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser

    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:
        """Called by Qt when a ``khoj://`` network request begins."""
        url = job.requestUrl()
        url_str = url.toString()
        host = url.host()
        
        from pathlib import Path
        base_dir = Path(__file__).resolve().parent.parent / "assets"
        
        if url_str.endswith(".css"):
            filename = Path(url.path()).name
            p = base_dir / "css" / filename
            if p.exists():
                with open(p, "rb") as f:
                    buf = QBuffer(job)
                    buf.setData(f.read())
                    buf.open(QIODevice.ReadOnly)
                    job.reply(b"text/css", buf)
                return
                
        if url_str.endswith(".js"):
            filename = Path(url.path()).name
            p = base_dir / "js" / filename
            if p.exists():
                with open(p, "rb") as f:
                    buf = QBuffer(job)
                    buf.setData(f.read())
                    buf.open(QIODevice.ReadOnly)
                    job.reply(b"application/javascript", buf)
                return
                
        if url_str.endswith(".png") or url_str.endswith(".svg"):
            filename = Path(url.path()).name
            p = base_dir / "icons" / filename
            if not p.exists():
                p2 = base_dir / "icons" / "browser" / filename
                if p2.exists(): p = p2
            if p.exists():
                ext = p.suffix.lower()
                mime = b"image/svg+xml" if ext == ".svg" else b"image/png"
                with open(p, "rb") as f:
                    buf = QBuffer(job)
                    buf.setData(f.read())
                    buf.open(QIODevice.ReadOnly)
                    job.reply(mime, buf)
                return

        if host == "settings":
            p = base_dir / "html" / "settings.html"
            if p.exists():
                with open(p, "rb") as f:
                    buf = QBuffer(job)
                    buf.setData(f.read())
                    buf.open(QIODevice.ReadOnly)
                    job.reply(b"text/html", buf)
                return
        elif host == "bookmarks":
            p = base_dir / "html" / "bookmarks_manager.html"
            if p.exists():
                with open(p, "rb") as f:
                    buf = QBuffer(job)
                    buf.setData(f.read())
                    buf.open(QIODevice.ReadOnly)
                    job.reply(b"text/html", buf)
                return
        elif host == "privacy":
            p = base_dir / "html" / "privacy_center.html"
            if p.exists():
                with open(p, "rb") as f:
                    buf = QBuffer(job)
                    buf.setData(f.read())
                    buf.open(QIODevice.ReadOnly)
                    job.reply(b"text/html", buf)
                return
        elif host == "customize":
            p = base_dir / "html" / "customize.html"
            if p.exists():
                with open(p, "rb") as f:
                    buf = QBuffer(job)
                    buf.setData(f.read())
                    buf.open(QIODevice.ReadOnly)
                    job.reply(b"text/html", buf)
                return

        # Reply with empty OK so the web engine doesn't show a load error
        empty_buf = QBuffer(job)
        empty_buf.setData(b"<html></html>")
        empty_buf.open(QIODevice.ReadOnly)
        job.reply(b"text/html", empty_buf)

        # Route to the appropriate browser action on the next event-loop tick
        from PyQt5.QtCore import QTimer  # type: ignore
        QTimer.singleShot(0, lambda: self._route(url_str))

    def _route(self, url_str: str) -> None:
        """Parse a ``khoj://`` URL and invoke the corresponding browser action.

        Supported routes:
        - ``khoj://navigate/<url>``   — open a web URL in the current tab
        - ``khoj://search/<query>``   — perform a search query
        - ``khoj://newtab``           — open a new landing tab
        - ``khoj://bookmarks``        — open the bookmarks dialog
        - ``khoj://history``          — open the history dialog
        - ``khoj://settings``         — open the settings dialog
        - ``khoj://downloads``        — open the downloads panel
        """
        b = self.browser

        # Split the URL into host and path components
        # e.g. "khoj://navigate/https://example.com" → host="navigate", path="/https://example.com"
        host = url_str.split("://", 1)[-1].split("/")[0] if "://" in url_str else ""
        path = url_str.split("://", 1)[-1][len(host):]

        idx = b.tabs.currentIndex()

        if host == "navigate":
            # Strip the leading slash and navigate to the target URL
            target = path.lstrip("/")
            if target:
                b.navigate_to_url(target)
        elif host == "search":
            from urllib.parse import unquote_plus
            query = unquote_plus(path.lstrip("/"))
            if query:
                b.handle_search(query)
        elif host in ("newtab", "new-tab", ""):
            b.add_landing_tab(replace_idx=idx)
        elif host == "bookmarks":
            b.add_bookmarks_tab(replace_idx=idx) if hasattr(b, 'add_bookmarks_tab') else b.show_bookmarks()
        elif host == "history":
            b.add_history_tab(replace_idx=idx)
        elif host == "settings":
            b.add_settings_tab(replace_idx=idx) if hasattr(b, 'add_settings_tab') else b.show_settings()
        elif host == "downloads":
            b.add_downloads_tab(replace_idx=idx)
        elif host == "security":
            b.add_security_tab(replace_idx=idx)
        elif host == "workspaces":
            b.add_workspaces_tab(replace_idx=idx)
        elif host == "ai":
            b.toggle_ai_sidebar()
