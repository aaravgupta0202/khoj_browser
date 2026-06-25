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
)
from PyQt5.QtCore import QByteArray  # type: ignore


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
        """Called by Qt when a ``khoj://`` network request begins.

        We immediately reply with an empty HTML document so the web engine
        doesn't show an error, then schedule the actual routing for the next
        event-loop tick (to avoid re-entrancy issues).
        """
        url = job.requestUrl()
        url_str = url.toString()

        # Reply with empty OK so the web engine doesn't show a load error
        job.reply(b"text/html", QByteArray(b"<html></html>"))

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
            b.add_landing_tab()
        elif host == "bookmarks":
            b.show_bookmarks()
        elif host == "history":
            b.show_history()
        elif host == "settings":
            b.show_settings()
        elif host == "downloads":
            b.show_downloads()
