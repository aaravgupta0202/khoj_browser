"""Serves khoj:// pages and answers their API calls.

The scheme is local, so web pages cannot open, embed or fetch it. Each API call is also checked to
come from a khoj:// page. Arguments travel in a request header because Qt's request-body device is
unreliable from Python.
"""
import base64
import json
from urllib.parse import unquote

import shiboken6
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtWebEngineCore import QWebEngineUrlRequestJob, QWebEngineUrlScheme, QWebEngineUrlSchemeHandler

from ..ui import theme
from .tasks import Later

MIME = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}
PAGES = theme.ASSETS / "pages"
CSP = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' https: data: chrome-extension:; connect-src 'self'; base-uri 'none'; form-action 'none'\">")

SHELL = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">{CSP}
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Khoj</title>
<link rel="stylesheet" href="/_/theme.css" id="theme"><link rel="stylesheet" href="/_/khoj.css"></head>
<body data-page="NAME"><main id="app"></main><script type="module" src="/_/NAME.js"></script></body></html>"""


def register():
    F, s = QWebEngineUrlScheme.Flag, QWebEngineUrlScheme(b"khoj")
    s.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    s.setFlags(F.SecureScheme | F.LocalScheme | F.LocalAccessAllowed | F.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(s)
    # Stand-ins for blocked scripts. Pages may load these, and there is nothing private behind them.
    s = QWebEngineUrlScheme(b"khojstub")
    s.setSyntax(QWebEngineUrlScheme.Syntax.Path)
    s.setFlags(F.SecureScheme | F.CorsEnabled | F.ContentSecurityPolicyIgnored | F.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(s)


class StubHandler(QWebEngineUrlSchemeHandler):
    def __init__(self, shields, parent):
        super().__init__(parent)
        self.shields = shields

    def requestStarted(self, job):
        stub = self.shields.extras.library["stubs"].get(job.requestUrl().path())
        if not stub:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        job.setAdditionalResponseHeaders({QByteArray(b"Access-Control-Allow-Origin"): [QByteArray(b"*")]})
        body = QBuffer(job)
        body.setData(base64.b64decode(stub[1]))
        body.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(stub[0].encode(), body)


class SchemeHandler(QWebEngineUrlSchemeHandler):
    def __init__(self, app, private):
        super().__init__(app)
        self.app, self.private = app, private

    def requestStarted(self, job):
        url = job.requestUrl()
        name, path = url.host(), url.path().strip("/")
        try:
            if path.startswith("api/"):
                self._api(job, name, path[4:])
            elif path == "_/theme.css":
                self._send(job, theme.css_variables(self.app.palette(self.private)).encode(), "text/css")
            elif path.startswith("_/icons/"):
                self._file(job, theme.ASSETS / "icons", path[8:])
            elif path.startswith("_/brand/"):
                self._file(job, theme.ASSETS / "brand", path[8:])
            elif path == "_/favicon":
                self._send(job, self.app.favicon_png(unquote(url.query().split("&")[0])), "image/png")
            elif path == "_/home-image":
                data = self.app.store.dir / "home-image"
                self._send(job, data.read_bytes(), "image/jpeg") if data.exists() else self._missing(job)
            elif path.startswith("_/"):
                self._file(job, PAGES, path[2:])
            elif name.isalnum() and (PAGES / f"{name}.js").is_file() and not path:
                self._send(job, SHELL.replace("NAME", name).encode(), "text/html")
            else:
                self._missing(job)
        except Exception as e:
            self.app.log(f"khoj://{name}/{path}: {e!r}")
            job.fail(QWebEngineUrlRequestJob.Error.RequestFailed)

    def _missing(self, job):
        job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)

    def _file(self, job, root, name):
        path = (root / name).resolve()
        if root.resolve() not in path.parents or not path.is_file():
            self._missing(job)
            return
        self._send(job, path.read_bytes(), MIME.get(path.suffix) or "application/octet-stream")

    @staticmethod
    def _send(job, data, mime):
        if not shiboken6.isValid(job):
            return      # the page went away while we were working
        buf = QBuffer(job)
        buf.setData(data)
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(mime.encode(), buf)

    def _api(self, job, page, method):
        if job.initiator().scheme() != "khoj" or job.initiator().host() != page:
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        headers = {bytes(k).lower(): bytes(v) for k, v in job.requestHeaders().items()}
        args = json.loads(unquote(headers.get(b"x-khoj-args", b"{}").decode()))

        def answer(result=None, error=None):
            if error:
                self.app.log(f"api {method}: {error!r}")
            body = {"error": str(error) or type(error).__name__} if error else {"ok": result}
            self._send(job, json.dumps(body).encode(), "application/json")
        try:
            result = self.app.api.call(method, args, self.private)
        except Exception as e:
            answer(error=e)
            return
        result.then(answer) if isinstance(result, Later) else answer(result)
