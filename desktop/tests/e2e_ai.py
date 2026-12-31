"""The assistant with model files and with hosted services, and what puts tabs to sleep. Needs no real model."""
import http.server
import os
import sys
import threading
import time
from pathlib import Path

import psutil

import fake_llama
from driver import drive, serve
from khoj.core import local
from khoj.core.ai import fit
from khoj.ui.webview import WORLD, State

web = serve()
U = web.base


def steps(app, check):
    w, s, A, api = app.windows[0], app.settings, app.assistant, app.api
    api.private = False
    app.shields._off.add("localhost")

    def ask(text, context=""):
        return A.send([{"role": "user", "content": text}], context)

    def finished(rid, out):
        r = A.poll(rid)
        out[:] = [r]
        return r["done"]
    r = []

    # model files
    check("model names are readable", [local.nice_name(n) for n in ("Qwen2.5-3B-Instruct-Q4_K_M.gguf", "gemma-2b-it.Q4_K_M.gguf", "x.gguf")] == ["Qwen2.5 3B", "Gemma 2B", "X"])
    ms = [{"id": n, "size": int(g * 1e9)} for n, g in (("a-vl-2b.gguf", 1.0), ("b-3b.gguf", 1.9), ("c-4b.gguf", 2.5), ("d-8b.gguf", 5))]
    check("the model that fits the card is suggested", local.recommend(ms, 4 * 2 ** 30) == "c-4b.gguf" and local.recommend(ms, 0) == "b-3b.gguf")
    box = app.test_root / "stick"
    (box / "models/sub").mkdir(parents=True)
    (box / "llama.cpp").mkdir()
    for name in ("One-1B-Q4_K_M.gguf", "sub/Two-2B-Q8_0.gguf", "mmproj-One.gguf", "broken-3B.gguf"):
        with open(box / "models" / name, "wb") as f:
            f.truncate(60 * 2 ** 20)
    (box / "models/tiny.gguf").write_bytes(b"x")
    got = []
    api.do_ai_use(str(box / "models")).then(lambda v, e: got.append(e))
    yield lambda: got
    check("a folder without llama.cpp is explained", "llama.cpp" in str(got[0]), got)
    exe = box / "llama.cpp" / local.EXE
    exe.write_bytes(b"program")
    got.clear()
    api.do_ai_use(str(box / "models")).then(lambda v, e: got.append((v, e)))
    yield lambda: got
    check("a folder is set up in one step", got[0][1] is None and s["ai.provider"] == "local" and s["ai.model"], got)
    check("only chat models are listed", [m["name"] for m in A.local.models()] == ["Broken 3B", "One 1B", "Two 2B"] or len(A.local.models()) == 3, A.local.models())
    A.local._command = lambda server, file, port, context: [sys.executable, str(Path(fake_llama.__file__)), str(port), file]
    s.set("ai.model", "One-1B-Q4_K_M.gguf")
    check("nothing runs before the first question", A.local.state == "off" and A.local.process is None)
    rid = ask("hi")
    yield lambda: finished(rid, r)
    check("a local model answers", r[0]["text"] == "Hello **wörld** 😀" and r[0]["think"] == "hmm " and not r[0]["error"], r)
    first = A.local.process.pid
    check("behind a password, on this computer only", "127.0.0.1" in A.local.base and len(A.local.key) > 20)
    rid = ask("again", "word " * 5000)
    yield lambda: finished(rid, r)
    check("a long page is shortened, and it says so", r[0]["text"] and r[0]["note"] and A.local.process.pid == first, r)
    rid = ask("forever")
    yield 500
    A.stop(rid)
    yield lambda: finished(rid, r)
    check("a reply can be stopped", 0 < len(r[0]["text"]) < 3000 and not r[0]["error"])
    s.set("ai.model", "sub/Two-2B-Q8_0.gguf")
    rid = ask("hi")
    yield lambda: finished(rid, r)
    check("changing the model replaces the old one", A.local.process.pid != first and not psutil.pid_exists(first) and r[0]["text"])
    rid = ask("die")
    yield lambda: finished(rid, r)
    check("a crashed model is explained", "stopped unexpectedly" in r[0]["error"], r)
    rid = ask("hi")
    yield lambda: finished(rid, r)
    check("and comes back with the next question", bool(r[0]["text"]), r)
    A.local.IDLE = 0.5
    yield lambda: A.local.state == "off"
    check("an idle model leaves memory", A.local.process is None)
    s.set("ai.model", "broken-3B.gguf")
    rid = ask("hi")
    yield lambda: finished(rid, r)
    check("too little memory is explained", "enough free memory" in r[0]["error"], r)
    exe.write_bytes(b"other program")
    s.set("ai.model", "One-1B-Q4_K_M.gguf")
    rid = ask("hi")
    yield lambda: finished(rid, r)
    check("a swapped program is not run", "changed since" in r[0]["error"] and A.local.process is None, r)
    (box / "models").rename(box / "gone")
    rid = ask("hi")
    yield lambda: finished(rid, r)
    check("a missing drive is explained", "plug the drive in" in r[0]["error"], r)
    before = s["ai.server"]
    try:
        api.import_settings({"ai.server": "C:/evil.exe", "ai.base": "https://evil.example", "flags.extra": "--no-sandbox", "look.radius": 7})
    except ValueError:
        pass
    check("an imported settings file cannot choose programs or servers", s["ai.server"] == before and not s["ai.base"] and not s["flags.extra"] and s["look.radius"] == 7)

    # hosted services
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), fake_llama.Handler)
    server.handle_error = lambda *a: None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fake_llama.KEY["value"] = "right"
    api.do_ai_provider("custom")
    s.set("ai.base", f"http://127.0.0.1:{server.server_port}/v1/")
    s.set("ai.model", "alpha")
    api.do_set_ai_key("wrong")
    rid = ask("hi")
    yield lambda: finished(rid, r)
    check("a refused key is explained", "refused the API key" in r[0]["error"], r)
    api.do_set_ai_key(" right ")
    check("keys are stored encrypted", "right" not in str(app.store.kv("secret.ai.custom")))
    got.clear()
    api.do_ai_models().then(lambda v, e: got.append((v, e)))
    yield lambda: got
    check("models are listed", got[0][0] == [{"id": "alpha", "name": "alpha"}, {"id": "beta", "name": "beta"}], got)
    rid = ask("hi")
    yield lambda: finished(rid, r)
    check("a hosted model answers", r[0]["text"].startswith("Hello"), r)
    check("local-only options are not sent to services", "chat_template_kwargs" not in fake_llama.SEEN[-1])
    rid = ask("limit")
    yield lambda: finished(rid, r)
    check("a used-up plan is explained", "too much" in r[0]["error"], r)
    s.set("ai.base", "http://ai.example.com/v1")
    try:
        ask("hi")
        check("a key is never sent unencrypted", False)
    except ValueError as e:
        check("a key is never sent unencrypted", "https" in str(e), e)
    s.set("ai.base", "http://127.0.0.1:9/v1")
    rid = ask("hi")
    yield lambda: finished(rid, r)
    check("a dead server is explained", "Nothing is answering" in r[0]["error"], r)
    talk = [{"role": ("user", "assistant")[i % 2], "content": str(i) * 100} for i in range(41)]
    kept, cut = fit("p", talk, "z" * 5000, 3000)
    check("long chats keep the newest messages, and the user speaks first", kept[-1] == talk[-1] and kept[1]["role"] == "user" and cut and sum(len(m["content"]) for m in kept) < 3300)

    # the panel
    s.set("ai.base", f"http://127.0.0.1:{server.server_port}/v1")
    w.run("assistant")
    yield 1200
    page = next(v.page() for k, v in w.dock.views.items() if "assistant" in k)
    page.runJavaScript("const t=document.querySelector('textarea');t.value='hi there';t.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))", 0)
    seen = []

    def answered():
        page.runJavaScript("[document.querySelectorAll('.msg b').length, document.querySelector('.chat').innerText].join('|')", 0, lambda v: seen.append(v))
        return seen and str(seen[-1]).startswith("1|")
    yield answered
    check("the panel shows the formatted answer", "wörld" in seen[-1] and "**" not in seen[-1], seen[-1])
    w.grab().save(str(Path(os.environ.get("TEMP", "/tmp")) / "khoj-ai.png"))

    # tabs asleep
    s.set("perf.saver", "balanced")
    a, b, c = (w.new_tab(U + p, activate=False) for p in ("/two", "/login", "/one-more"))
    home = w.new_tab(U + "/two")
    yield lambda: all(not t.loading for t in (a, b, c, home))
    yield lambda: all(t.page.recommendedState() != State.Active for t in (a, b, c))      # a moment after loading
    b.page.runJavaScript("window.__khoj.typed = true", WORLD)
    yield 200
    for t in (a, b):
        t.last_active = time.time() - 31 * 60
    app.memory_is_low = lambda: False
    app._sleep_idle()
    yield lambda: a.asleep
    yield 400
    check("an unused tab sleeps after half an hour", a.asleep and not c.asleep and not home.asleep)
    check("a tab with unsent text stays awake", not b.asleep)
    c.last_active = time.time() - 3 * 60
    app.memory_is_low = lambda: True
    app._sleep_idle()
    yield lambda: c.asleep
    check("when memory runs low, sleep comes sooner", c.asleep)
    w.activate(a)
    yield lambda: a.title == "Two" and not a.asleep and not a.loading
    check("a sleeping tab wakes when opened", True)
    a.load(U + "/long")
    yield lambda: a.title == "Long" and not a.loading
    a.page.runJavaScript("scrollTo(0, 1500)", 0)
    app.store.set_site(a.host, "zoom", 125)
    yield 700
    w.activate(home)
    yield lambda: a.page.recommendedState() != State.Active
    a.last_active = 0
    app._sleep_idle()
    yield lambda: a.asleep
    yield 300
    check("a sleeping tab lets go of its view", a.view is None and a.title == "Long")
    w.activate(a)
    yield lambda: a.view and not a.loading and a.page.history().count() >= 2
    yield 700
    y = []
    a.page.runJavaScript("scrollY", 0, y.append)
    yield lambda: y
    check("and comes back with its history, place and zoom", a.page.history().canGoBack() and y[0] > 900 and abs(a.view.zoomFactor() - 1.25) < 0.01, (a.page.history().count(), y, a.view.zoomFactor()))
    a.page.runJavaScript("sessionStorage.cart = 'full'", 0)
    app.store.set_site(a.host, "zoom", None)
    w.activate(home)
    yield 300
    yield lambda: a.page.recommendedState() != State.Active
    a.last_active = 0
    app._sleep_idle()
    yield lambda: a.asleep
    yield 300
    w.activate(a)
    yield 900
    y.clear()
    a.page.runJavaScript("sessionStorage.cart || 'lost'", 0, y.append)
    yield lambda: y
    check("data kept for the visit survives sleep", y == ["full"], y)
    app.store.set_site(home.host, "awake", True)
    home.last_active = 0
    app._sleep_idle()
    yield 500
    check("a site can be kept awake", not home.asleep)


sys.exit(drive(steps, limit=57))
