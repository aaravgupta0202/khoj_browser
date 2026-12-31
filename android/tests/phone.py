"""Drives the test build on a phone or emulator:  python tests/phone.py  (needs adb, `pip install websocket-client`).

A small web server on this computer plays the difficult sites. The emulator reaches it as 10.0.2.2, a real phone through `adb reverse`.
This clears the test app's own tabs, bookmarks and history.
"""
import base64, http.server, json, os, re, socketserver, ssl, subprocess, sys, threading, time, urllib.request
import websocket

ADB = os.environ.get("ADB_EXE") or os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe")
PKG, PORT = "com.aarav.khojbrowser", 8765
SITE = f"http://10.0.2.2:{PORT}"
seen, good, bad = [], 0, 0


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, body=b"", mime="text/html", code=200, **h):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(code); self.send_header("Content-Type", mime); self.send_header("Content-Length", str(len(body)))
        for k, v in h.items(): self.send_header(k.replace("_", "-"), v)
        self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", 0))); seen.append((self.path, dict(self.headers), data))
        if self.path.endswith("/chat/completions"):
            if self.headers.get("Authorization") == "Bearer wrong": return self.reply('{"error":{"message":"bad key"}}', "application/json", 401)
            q = json.loads(data)["messages"]
            parts = ["Hello ", "**there**. ", "Page seen." if "Secret word: mango" in q[0]["content"] else "No page."]
            return self.reply("".join("data: " + json.dumps({"choices": [{"delta": {"content": p}}]}) + "\n\n" for p in parts) + "data: [DONE]\n\n", "text/event-stream")
        self.reply("ok")
    def do_GET(self):
        seen.append((self.path, dict(self.headers), b"")); p = self.path.split("?")[0]
        page = lambda b, t="Page": self.reply(f"<!doctype html><meta name=viewport content='width=device-width'><title>{t}</title>{b}")
        if p == "/": page("<h1>Test</h1><p>Secret word: mango</p><div class='ad-breaker'>AD</div><a id=n href=/two>two</a>" + "<p>line</p>" * 200, "Test page")
        elif p == "/two": page("<h1>Two</h1>", "Second")
        elif p == "/hop": self.reply(code=302, Location="/two?utm_source=x")
        elif p == "/v1/models": self.reply('{"data":[{"id":"tiny"},{"id":"models/big"}]}', "application/json")
        elif p == "/auth": self.reply(code=401, WWW_Authenticate='Basic realm="x"') if self.headers.get("Authorization") != "Basic " + base64.b64encode(b"me:pw").decode() else page("in", "Signed in")
        elif p == "/file.pdf": self.reply(b"%PDF-1.4 x" * 200, "application/pdf", Content_Disposition='attachment; filename="../../evil\u202e.pdf"'.encode().decode("latin1"))
        elif p == "/app.apk": self.reply(b"PK" * 99, "application/vnd.android.package-archive")
        elif p == "/article": page("<nav>menu</nav><article><h1>Mangoes</h1>" + "<p>" + "The mango is a stone fruit grown in the tropics, and it has many names. " * 12 + "</p>" * 1 + "<p>" + "People eat it in summer, often cold, and argue about which kind is best. " * 12 + "</p></article>", "Mangoes")
        elif p == "/cookie": self.reply(self.headers.get("Cookie", "none"), Set_Cookie="k=v; Max-Age=9999")
        else: self.reply("gone", code=404)


def adb(*a, t=60): return subprocess.run([ADB, *a], capture_output=True, text=True, encoding="utf8", errors="replace", timeout=t).stdout
def op(name, a="", b=""):
    q = lambda s: "'" + str(s).replace("'", "'\\''") + "'"
    r = adb("shell", f"am broadcast -n {PKG}/.Probe --es op {name} --es a {q(a)} --es b {q(b)}")
    m = re.search(r'data="(.*)"\s*$', r, re.S)
    return m[1] if m else r
def st(): return json.loads(op("state"))
def wait(f, t=15):
    end = time.time() + t
    while time.time() < end:
        s = st()
        if f(s): return s
        time.sleep(.25)
    return st()
def go(path, t=20):
    op("go", path if "://" in path else SITE + path); time.sleep(.6); return wait(lambda s: s.get("error") != "wait" and (not s["loading"] or s.get("error") or s.get("sheet")), t)
def js(code, gesture=True):
    pid = adb("shell", "pidof", PKG).split()[0]; adb("forward", "tcp:9444", f"localabstract:webview_devtools_remote_{pid}")
    ps = [p for p in json.load(urllib.request.urlopen("http://127.0.0.1:9444/json")) if p["type"] == "page"]
    p = next((p for p in ps if json.loads(p.get("description") or "{}").get("visible")), ps[0])
    w = websocket.create_connection(p["webSocketDebuggerUrl"], suppress_origin=True, timeout=20)
    w.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {"expression": code, "awaitPromise": True, "returnByValue": True, "userGesture": gesture}}))
    while True:
        r = json.loads(w.recv())
        if r.get("id") == 1: w.close(); return r.get("result", {}).get("result", {}).get("value")
def check(name, ok, note=""):
    global good, bad
    good, bad = good + bool(ok), bad + (not ok); print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else f"   {note}"), flush=True)
def launch(): adb("shell", "am", "start", "-W", "-n", f"{PKG}/.MainActivity"); time.sleep(2)
def section(n): print(n, flush=True)


def main():
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    srv = socketserver.ThreadingTCPServer(("0.0.0.0", PORT), Server); srv.daemon_threads = True; threading.Thread(target=srv.serve_forever, daemon=True).start()
    adb("logcat", "-b", "crash", "-c"); launch(); op("answer"); op("screen"); op("clear"); op("closeall")
    s = wait(lambda s: s["rules"] > 100000, 90); check("filter lists are loaded", s["rules"] > 100000, s)

    section("Pages")
    s = go("/"); check("a page opens", s["title"] == "Test page", s)
    s0 = js("getComputedStyle(document.querySelector('.ad-breaker')).display"); check("adverts in the page are hidden", s0 == "none", s0)
    check("the app's bridge is out of reach of pages", js("typeof khojBridge") == "undefined")
    js("document.getElementById('n').click()"); s = wait(lambda s: s["title"] == "Second"); check("a link opens", s["title"] == "Second" and s["back"], s)
    op("back"); check("back", wait(lambda s: s["title"] == "Test page")["title"] == "Test page")
    s = go("/hop"); check("a redirect is followed", "/two" in s["url"], s)
    seen.clear(); go("/two?id=1&utm_source=mail&fbclid=2"); check("tracking parts leave the address", any(p == "/two?id=1" for p, *_ in seen), seen[:2])
    h = {k.lower(): v for k, v in seen[-1][1].items()} if seen else {}
    check("sites see an ordinary Chromium", "wv" not in h.get("user-agent", "") and "Version/4.0" not in h.get("user-agent", ""), h)
    print("        app name sent to sites by this WebView:", h.get("x-requested-with", "no"))
    go("/"); op("find", "line"); time.sleep(1); check("find in page counts", "200" in st()["find"], st()["find"]); op("back")
    go("/article"); op("reader"); time.sleep(2); check("reader view opens", js("!!document.getElementById('khoj-reader')")); op("back"); time.sleep(.5); check("back closes it", not js("!!document.getElementById('khoj-reader')"))
    op("desktop"); time.sleep(2); check("desktop site", "X11; Linux" in js("navigator.userAgent")); op("desktop"); time.sleep(1.5); check("and back to mobile", "Mobile" in js("navigator.userAgent"))
    op("pref", "script", "10.0.2.2"); seen.clear(); js("location.reload()"); time.sleep(2); op("pref", "script", "10.0.2.2")

    section("Dangers")
    s = go("https://expired.badssl.com/"); check("an expired certificate stops the page", s.get("error") == "cert", s)
    s = go("https://wrong.host.badssl.com/"); check("a certificate of another site too", s.get("error") == "cert", s)
    s = go("http://http.badssl.com/"); check("no encryption: asks first", s.get("error") == "plain", s)
    s = go("https://no-such-site-khoj.invalid/"); check("an unknown name is explained", s.get("error") in ("name", "offline"), s)
    s = go(f"http://10.0.2.2:{PORT + 7}/"); check("a silent server is explained", s.get("error") == "refused", s)
    s = go("https://example.com/"); check("an ordinary secure site opens", s["title"] == "Example Domain" and not s.get("error"), s)
    seen.clear(); js(f"location.href='{SITE}/router'"); time.sleep(1.5); check("a public site cannot send you to the home network", not seen and "home network" in (st().get("toast") or ""), (seen, st().get("toast")))
    js(f"new Image().src='{SITE}/pixel'; fetch('{SITE}/x',{{mode:'no-cors'}}).catch(()=>0)"); time.sleep(1); check("nor fetch from it", not seen, seen)
    for u, why in (("intent://x#Intent;scheme=file;end", "file link"), ("content://settings/system", "content link"), ("javascript:document.title='x'", "script address")):
        op("go", u) if u.startswith("javascript") else js(f"location.href={json.dumps(u)}"); time.sleep(1.2); s = st(); check(f"{why} goes nowhere", not s.get("sheet") and s["title"] != "x", s)
        if s["url"] != "https://example.com/": go("https://example.com/")
    js("location.href='intent://dial#Intent;scheme=tel;action=android.intent.action.CALL;component=com.android.phone/.X;end'"); time.sleep(1); s = st(); check("other apps open only after a question", s.get("sheet") in (None, "Open another app?"), s); op("answer", "no")
    n = st()["n"]; js("window.open('https://example.org')", False); time.sleep(1.2); check("no window without a tap", st()["n"] == n, st()["n"])
    js("window.open('https://example.org')"); s = wait(lambda s: s["n"] == n + 1 and "example.org" in s["url"]); check("a window after a tap is a new tab", s["n"] == n + 1 and "example.org" in s["url"], s); op("back")
    r = js("(async()=>{const o=[];for(const u of ['https://www.google-analytics.com/analytics.js','https://securepubads.g.doubleclick.net/tag/js/gpt.js','https://code.jquery.com/jquery-3.7.1.min.js'])try{o.push((await(await fetch(u)).text()).includes('uBlock')||0)}catch{o.push('x')}return o.join()})()") if go("https://example.com/") else ""
    check("trackers get a stand-in, libraries pass", r == "true,true,0", r)
    op("shield"); time.sleep(3); r = js("fetch('https://sb.scorecardresearch.com/beacon.js').then(r=>r.text()).then(t=>t.includes('uBlock')).catch(()=>'x')"); check("protection can be turned off for a site", r is not True, r); op("shield"); time.sleep(2)

    section("Questions")
    go("/auth"); s = wait(lambda s: s.get("sheet")); check("a password question", s.get("sheet") == "Login", s); op("answer", "me", "pw"); check("signs in", wait(lambda s: s["title"] == "Signed in")["title"] == "Signed in")
    go("https://example.com/"); js("navigator.geolocation.getCurrentPosition(()=>window.g='yes',()=>window.g='no');1"); s = wait(lambda s: s.get("sheet"), 6); check("location is asked for", s.get("sheet") == "Allow location?", s)
    op("answer", "no"); time.sleep(1); check("and can be refused", js("window.g") == "no", js("window.g")); js("navigator.geolocation.getCurrentPosition(()=>window.g='yes',()=>window.g='no2');1"); time.sleep(1); check("the refusal is remembered", js("window.g") == "no2" and not st().get("sheet"))
    go("/"); js("const a=document.createElement('a');a.href='/file.pdf';document.body.append(a);a.click()"); s = wait(lambda s: s.get("sheet"), 6); check("a download is asked for, with a safe name", s.get("sheet") == "Download this file?" and ".." not in s["text"] and "\u202e" not in s["text"], s)
    op("answer", "yes"); time.sleep(3); f = adb("shell", "ls", "/sdcard/Download"); check("and lands in Downloads", ".pdf" in f, f)
    js("const b=document.createElement('a');b.href='/app.apk';document.body.append(b);b.click()"); s = wait(lambda s: s.get("sheet"), 6); check("apps come with a warning", s.get("sheet") == "Download an app?", s); op("answer", "no")
    js("const c=document.createElement('a');c.href=URL.createObjectURL(new Blob(['made here'],{type:'text/plain'}));c.download='note.txt';document.body.append(c);c.click()"); s = wait(lambda s: s.get("sheet"), 6); op("answer", "yes"); time.sleep(2)
    f = adb("shell", "cat /sdcard/Download/download*.txt"); check("files made by a page are saved", "made here" in f, (s, f))

    section("Tabs")
    op("closeall"); go("/"); op("new", SITE + "/two"); time.sleep(1); op("new", SITE + "/article"); time.sleep(1.5); op("new", "https://example.com/"); wait(lambda s: s["title"] == "Example Domain"); s = st()
    check("only three pages stay in memory", s["live"] <= 3 and s["n"] == 5 - (s["n"] == 4), (s["live"], s["n"]))
    op("group", "10.0.2.2", "Local"); s = st(); check("a group", s["groups"] == ["Local"] and sum(t.get("group") == "Local" for t in s["tabs"]) == 3, s["tabs"])
    i = next(i for i, t in enumerate(s["tabs"]) if t["url"].endswith("/two")); op("close", i); check("close", st()["n"] == s["n"] - 1); op("undo"); s2 = st(); check("undo puts it back in its place", s2["n"] == s["n"] and s2["tabs"][i]["url"].endswith("/two") and s2["tabs"][i].get("group") == "Local", s2["tabs"])
    op("trim"); i = next(i for i, t in enumerate(s2["tabs"]) if t["url"].endswith(":8765/")); op("select", i); s = wait(lambda s: s["title"] == "Test page" and not s["loading"]); check("a sleeping tab wakes", s["title"] == "Test page", s)
    js("document.getElementById('n').click()"); wait(lambda s: s["title"] == "Second"); op("save"); time.sleep(1.5); adb("shell", "am", "force-stop", PKG); launch()
    s = wait(lambda s: s["title"] == "Second" and not s["loading"]); check("tabs and groups return after a restart", s["n"] == s2["n"] and s["groups"] == ["Local"] and s["title"] == "Second", s)
    op("back"); s = wait(lambda s: s["title"] == "Test page", 8); check("with their history", s["title"] == "Test page", s)
    op("kill"); time.sleep(3); s = wait(lambda s: s["title"] == "Test page" and not s["loading"], 10); check("a crashed page comes back", s["title"] == "Test page", s)

    section("Private tabs")
    if st()["canPrivate"]:
        go("/cookie"); go("/cookie"); body = js("document.body.innerText"); check("cookies are kept in ordinary tabs", body == "k=v", body)
        op("new", SITE + "/cookie", "private"); time.sleep(1.5); s = wait(lambda s: not s["loading"]); body = js("document.body.innerText"); check("a private tab does not have them", s["private"] and body == "none", (s, body))
        check("no screenshots of private tabs", s["secure"]); go("/two?private=1"); hist = op("history", "private=1"); check("not in the history", hist == "[]", hist)
        i = next(i for i, t in enumerate(st()["tabs"]) if t["private"]); go("/cookie"); op("close", i); time.sleep(1); check("screenshots allowed again", not st()["secure"])
        op("new", SITE + "/cookie", "private"); time.sleep(1.5); wait(lambda s: not s["loading"]); body = js("document.body.innerText"); check("the next private tab starts empty", body == "none", body)
        op("save"); time.sleep(1); adb("shell", "am", "force-stop", PKG); launch(); s = st(); check("private tabs are not saved", not any(t["private"] for t in s["tabs"]), s["tabs"])
    else: print("  skipped: this phone's WebView is too old for private tabs")

    section("Bookmarks and keys")
    n = op("import", "<DL><p><DT><H3>Work</H3><DL><p><DT><A HREF=\"https://a.example/\">A</A></DL><DT><A HREF=\"https://b.example/\">B</A></DL>"); check("import", n in ("2", "0"), n)
    x = op("export"); check("export has the folder", "<H3>Work</H3>" in x and "https://a.example/" in x, x[:300]); check("importing twice adds nothing", op("import", '<A HREF="https://a.example/">A</A>') == "0")
    check("keys survive being sealed", op("vault", "ai.test", "sk-secret") == "sk-secret"); f = adb("shell", "run-as", PKG, "cat", "shared_prefs/vault.xml"); check("and are unreadable on disk", "ai.test" in f and "sk-secret" not in f, f)
    op("vault", "ai.test")

    section("Assistant")
    op("pref", "ai", "computer"); op("pref", "aiBase", SITE + "/v1"); op("pref", "aiModel", "tiny"); go("/")
    def chat(q, page=""): op("ask", q, page); end = time.time() + 15; r = {}; time.sleep(.5); \
        exec("while time.time() < end:\n r.update(json.loads(op('chat')))\n if not r['busy']: break\n time.sleep(.3)", globals() | {"end": end, "r": r}); return r
    r = chat("hi"); check("answers", r["lines"][-1].startswith("Hello **there**. No page"), r); r = chat("what is here", "page"); check("reads the page when asked", "Page seen" in r["lines"][-1], r)
    op("pref", "ai", "custom"); op("vault", "ai.custom", "wrong"); r = chat("hi"); check("a refused key is explained", "refused the API key" in r["error"], r)
    op("pref", "aiBase", "http://example.com/v1"); seen.clear(); r = chat("hi"); check("a key never travels unencrypted", "unencrypted" in r["error"], r); op("vault", "ai.custom"); op("pref", "aiBase", ""); op("pref", "aiModel", ""); op("pref", "ai", "gemini")

    crash = adb("logcat", "-d", "-b", "crash"); check("the app never crashed", PKG not in crash or "chrome://crash" in crash and "FATAL EXCEPTION" not in crash, crash[-1500:])
    print(f"\n{good} passed, {bad} failed"); return bad > 0


if __name__ == "__main__":
    sys.exit(main())
