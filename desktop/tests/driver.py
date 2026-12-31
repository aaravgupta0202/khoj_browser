"""Runs a generator of steps inside a real Khoj window, against a throwaway profile and a local web server.

A step yields a number of milliseconds to wait, or a callable to wait on until it returns true.
"""
import http.server
import shutil
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QTimer      # noqa: E402

from tidy import tidy                  # noqa: E402
from khoj import app as khoj_app       # noqa: E402
from khoj.core.store import Store      # noqa: E402

CACHE = Path(tempfile.gettempdir()) / "khoj-test-lists"
PAGES = {
    "/": "<title>One</title><body><a id=l href='/two'>two</a><p>hello world hello</p>",
    "/flaky": "<title>Flaky</title><link rel=stylesheet href='/flaky.css'><link rel=stylesheet href='/never.css'><p>styled?</p>",
    "/own": "<title>Own</title><script>document.cookie='mine=1';document.title='has:'+document.cookie</script>",
    "/embeds": "<title>E</title><script>const u='//track.localhost:'+location.port+'/pixel?';const go=n=>{const i=new Image;i.onload=()=>n?go(n-1):document.title='sent';i.src=u+n};go(2)</script>",
    "/dropout": "<title>Broken</title><script src='/late.js'></script>",
    "/two": "<title>Two</title><p>second</p>",
    "/login": "<title>Login</title><form action='/two' method=post><input name=u type=text><input name=p type=password><button>Go</button></form>",
    "/ads": "<title>Ads</title><div class='ad-banner' id='ad_top' style='height:50px'>AD</div><div id=keep style='height:50px'>text</div>"
            "<script src='https://www.google-analytics.com/analytics.js'></script>",
    "/article": "<title>Story</title><article><h1>Story</h1>" + "<p>" + "The quick brown fox jumps over the lazy dog, twice. " * 12 + "</p>" * 1 +
                "".join("<p>" + "Another paragraph with enough words to look like an article to a parser. " * 6 + "</p>" for _ in range(6)) + "</article>",
    "/cookie": "<title>Cookie</title><script>document.title='seen:'+document.cookie;document.cookie='who=me;max-age=9999'</script>",
    "/notify": "<title>Ask</title><button onclick='Notification.requestPermission().then(r=>document.title=r)'>ask</button>",
    "/auth": "<title>Inside</title>ok",
    "/scriptlet": "<title>S</title><script>window.first=typeof window.adsOn+':'+window.adsOn;window.adsOn=true</script><div class=card><p>Sponsored</p></div>"
                  "<div class=card id=real><p>Normal</p></div><div id=wide>w</div>",
    "/standin": "<title>SI</title><script src='/ads/tracker.js' onload=\"document.title='loaded'\" onerror=\"document.title='error'\"></script>",
    "/print-id": "<title>F</title><canvas id=c width=200 height=60></canvas><script>const x=c.getContext('2d');x.font='30px Arial';x.fillStyle='#f60';"
                 "x.fillText('Khoj print',4,40);let h=0;for(const k of c.toDataURL())h=h*31+k.charCodeAt(0)|0;document.title='fp'+h</script>",
    "/store": "<title>St</title><script>document.title='had:'+(localStorage.k||'-')+document.cookie;localStorage.k='v';document.cookie='z=1;max-age=9999'</script>",
    "/noscript": "<title>static</title><script>document.title='ran'</script>",
    "/openad": "<title>OA</title><button id=b style='width:200px;height:60px' onclick=\"window.open('http://popads.localhost:'+location.port+'/two')\">x</button>",
    "/outside": "<title>Out</title><body data-u='khojtest:hello'><button style='width:300px;height:200px' onclick=\"location=document.body.dataset.u\">x</button>",
    "/dialogs": "<title>D</title><script>setTimeout(()=>{alert('<b>one</b>');alert('two');alert('three');document.title='done'},300)</script>",
    "/evil-title": "<title>&lt;img src=x&gt;Bold</title>x",
    "/ask-geo": "<title>G</title><script>navigator.geolocation.getCurrentPosition(()=>document.title='yes',()=>document.title='no')</script>",
    "/vp": "<title>vp</title><script>window.first=innerWidth;window.sizes=[];addEventListener('resize',()=>sizes.push(innerWidth))</script><h1>hello</h1>",
    "/long": "<title>Long</title><body style='margin:0'><div style='height:3000px;background:#fff'>top</div><div style='height:40px;background:#f00'>end</div>",
    "/popup": "<title>Pop</title><script>window.open('/two')</script><a id=b target=_blank href='/two'>x</a>",
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/setup.exe":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", "5")
            self.end_headers()
            self.wfile.write(b"hello")
            return
        if path in ("/flaky.css", "/never.css"):
            hits = self.server.hits[path] = self.server.hits.get(path, 0) + 1
            if path == "/never.css" or hits < 3:        # hang up without an answer
                self.close_connection = True
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/css")
            self.end_headers()
            self.wfile.write(b"body{color:rgb(1,2,3)}")
            return
        if path == "/late.js":
            hits = self.server.hits[path] = self.server.hits.get(path, 0) + 1
            if hits < 2:
                time.sleep(2.8)
                self.close_connection = True
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript")
            self.end_headers()
            self.wfile.write(b"document.title='Whole'")
            return
        if path == "/to":           # redirects, leaving a cookie on the way
            self.send_response(302)
            self.send_header("Location", self.path.split("?", 1)[1])
            self.send_header("Set-Cookie", "hop=1; Path=/")
            self.end_headers()
            return
        if path == "/pixel":
            self.server.pixels.append(self.headers.get("Cookie") or "")
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Set-Cookie", "spy=1; Path=/")
            self.end_headers()
            self.wfile.write(b"<svg xmlns='http://www.w3.org/2000/svg'/>")
            return
        if path == "/file.bin":
            data = b"x" * 3_000_000
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", "attachment; filename=file.bin")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            for i in range(0, len(data), 300_000):
                try:
                    self.wfile.write(data[i:i + 300_000])
                except OSError:
                    return
                time.sleep(0.12)
            return
        if path == "/auth" and self.headers.get("Authorization") != "Basic bWU6cHc=":      # me:pw
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="test"')
            self.end_headers()
            return
        self.server.seen.append((self.path, dict(self.headers)))
        body = PAGES.get(path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write((body or "missing").encode())

    do_POST = do_GET

    def log_message(self, *a):
        pass


def serve():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.seen, s.hits, s.pixels = [], {}, []
    s.handle_error = lambda *a: None        # the browser may hang up at any time
    threading.Thread(target=s.serve_forever, daemon=True).start()
    s.base = f"http://localhost:{s.server_port}"
    return s


def drive(steps, limit=50, settings=None, prepare=None, data=None):
    tidy()
    root = Path(data or tempfile.mkdtemp(prefix="khoj-test-"))
    store = Store(root / "default")
    store.set_kv("settings", {**store.kv("settings", {}), "welcomed": True, "downloads.dir": str(root / "dl"), **(settings or {})})
    if prepare:
        prepare(store)
    store.close()
    cached = (CACHE / "brave.txt").exists() and time.time() - (CACHE / "brave.txt").stat().st_mtime < 86400
    if cached:
        shutil.copytree(CACHE, root / "default" / "lists", dirs_exist_ok=True)
    qt, app = khoj_app.create(khoj_app.parse_args(["--data-dir", str(root)]))
    app.start()
    app.test_root = root
    app.test_logs = []
    app.log = lambda text: (app.test_logs.append(text), print("log:", text, flush=True))
    failures, began = [], time.time()
    # the first run of a day downloads the real filter lists; later ones reuse them
    def keep_lists():
        if app.shields.status == "ready" and not cached:
            shutil.copytree(app.shields.dir, CACHE, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.tmp"))
    app.shields.status_changed.connect(keep_lists)

    def check(name, ok, detail=""):
        print(("ok    " if ok else "FAIL  ") + name + (f"  {detail}" if detail != "" and not ok else ""), flush=True)
        if not ok:
            failures.append(name)

    g = steps(app, check)

    def advance():
        if time.time() - began > limit:
            check("finished in time", False)
            app.quit()
            return
        try:
            step = next(g)
        except StopIteration:
            app.quit()
            return
        except Exception:
            traceback.print_exc()
            failures.append("exception")
            app.quit()
            return
        if not callable(step):
            QTimer.singleShot(step, advance)
            return
        end = time.time() + 12

        def poll():
            if step():
                advance()
            elif time.time() > end:
                check(f"wait at line {g.gi_frame.f_lineno}", False)
                advance()
            else:
                QTimer.singleShot(40, poll)
        poll()
    QTimer.singleShot(300, advance)
    qt.exec()
    print(f"{len(failures)} failed, {time.time() - began:.0f}s", flush=True)
    return 1 if failures else 0
