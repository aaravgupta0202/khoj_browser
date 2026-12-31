"""The parts of uBlock-style filter lists that adblock-rust's Python binding does not handle.

* Scriptlets (`site##+js(name, args)`): small functions that run in the page before its own code. They are what
  removes ads from YouTube's player data. The functions come from uBlock Origin (GPL-3.0), downloaded with the lists
  and kept in the profile; none of that code ships with Khoj.
* Stand-ins (`$redirect=noop.js`): harmless replacements for blocked scripts that a page cannot run without.
* Element rules that need more than CSS (`:has-text()`, `:upward()`, `:remove()` ...), run by content.js.
* `$removeparam`, and Brave's debounce and clean-urls data.
"""
import base64
import io
import json
import re
import zipfile
from collections import defaultdict
from functools import lru_cache
from urllib.parse import parse_qsl, unquote, urlsplit

SOURCE = "https://codeload.github.com/gorhill/uBlock/zip/refs/heads/master"
BRAVE = "https://raw.githubusercontent.com/brave/adblock-resources/master/dist/resources.json"
HELPERS = {f"src/js/{n}.js" for n in ("arglist-parser", "jsonpath", "urlskip")}
MIMES = {"js": "application/javascript", "html": "text/html", "css": "text/css", "txt": "text/plain", "gif": "image/gif",
         "png": "image/png", "mp3": "audio/mpeg", "mp4": "video/mp4", "json": "application/json", "xml": "text/xml"}
SPECIAL = re.compile(r":(?:has|has-text|-abp-contains|-abp-has|upward|nth-ancestor|xpath|matches-css(?:-before|-after)?|matches-attr|matches-path"
                     r"|matches-media|min-text-length|others|remove|remove-attr|remove-class|style)\(")


# reading uBlock's source ---------------------------------------------------------------------------
def pack(data, brave="[]"):
    """uBlock's source archive and Brave's resource file -> the parts Khoj uses."""
    fns, names, stubs, aliases, files = {}, {}, {}, {}, {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            path = info.filename.split("/", 1)[-1]
            if info.file_size > 400_000:
                continue
            if path.startswith("src/js/resources/") and path.endswith(".js") or path in HELPERS:
                _module(z.read(info).decode("utf8"), fns, names)
            elif path.startswith("src/web_accessible_resources/") and not info.is_dir():
                name = path.rsplit("/", 1)[-1]
                if name == "empty" or name.rsplit(".", 1)[-1] in MIMES:
                    stubs[name] = [MIMES.get(name.rsplit(".", 1)[-1], "text/plain"), base64.b64encode(z.read(info)).decode()]
            elif path == "src/js/redirect-resources.js":
                for name, body in re.findall(r"\[ '([^']+)', \{(.*?)\n    \} \]", z.read(info).decode("utf8"), re.S):
                    m = re.search(r"alias: (\[.*?\]|'[^']+')", body, re.S)
                    for a in re.findall(r"'([^']+)'", m[1]) if m else []:
                        aliases[a] = name
    if "safeSelf" not in fns or "json-prune.js" not in names:
        raise ValueError("uBlock's source has changed shape")
    # some scriptlets are whole files rather than functions: uBlock's stand-ins, and everything from Brave
    files = {n: base64.b64decode(c).decode("utf8") for n, (mime, c) in stubs.items() if mime == MIMES["js"]}
    for r in json.loads(brave):
        if len(r["content"]) < 140_000:
            files[r["name"]] = base64.b64decode(r["content"]).decode("utf8", "replace")
    return {"fns": fns, "names": names, "stubs": stubs, "aliases": aliases, "files": files}


def _module(text, fns, names):
    for m in re.finditer(r"^(?:export )?((?:async )?(?:function|class) (\w+)\b.*?^\})", text, re.S | re.M):
        fns[m[2]] = {"src": m[1], "deps": []}
    details = [(m[1], m[2]) for m in re.finditer(r"^registerScriptlet\((\w+)\s*, \{(.*?)^\}\);", text, re.S | re.M)]
    for m in re.finditer(r"^builtinScriptlets\.push\(\{(.*?)^\}\);", text, re.S | re.M):
        fn = re.search(r"\bfn: (\w+)", m[1])
        if fn:
            details.append((fn[1], m[1]))
    for fn, body in details:
        name = re.search(r"name: '([^']+)'", body)
        if fn not in fns or not name:
            continue
        lists = {k: re.search(k + r": \[(.*?)\]", body, re.S) for k in ("dependencies", "aliases")}
        fns[fn]["deps"] = re.findall(r"[\w.\-]+", lists["dependencies"][1]) if lists["dependencies"] else []
        fns[fn]["trusted"] = "requiresTrust: true" in body
        for n in [name[1], *(re.findall(r"'([^']+)'", lists["aliases"][1]) if lists["aliases"] else [])]:
            names[n] = fn


# reading filter lists --------------------------------------------------------------------------------
KNOWN = {"env_chromium", "env_desktop", "ext_ublock", "cap_user_stylesheet", "true"}


def preprocess(text, include=None):
    """Apply `!#if` blocks as uBlock would in a desktop Chromium browser, and pull in `!#include` files."""
    if "!#" not in text:
        return text
    out, stack = [], []
    for line in text.splitlines():
        if line.startswith("!#if "):
            expr = " ".join(re.findall(r"&&|\|\||!|\(|\)|\w+", line[5:]))
            expr = re.sub(r"\w+", lambda m: str(m[0] in KNOWN), expr).replace("&&", " and ").replace("||", " or ").replace("!", " not ")
            try:
                stack.append(bool(eval(expr, {"__builtins__": {}})))    # only True, False, and/or/not and brackets are left
            except (SyntaxError, TypeError):
                stack.append(False)
        elif line.startswith("!#else"):
            if stack:
                stack[-1] = not stack[-1]
        elif line.startswith("!#endif"):
            if stack:
                stack.pop()
        elif not all(stack):
            continue
        elif line.startswith("!#include ") and include:
            out.append(preprocess(include(line[10:].strip()), include))
        else:
            out.append(line)
    return "\n".join(out)


def mend(text):
    """The engine reads `$ghide,domain=a.com|~www.a.com` as "every site", which would switch hiding off everywhere."""
    def fix(m):
        names = m[2].split("|")
        wanted = [n for n in names if not n.startswith("~")]
        return m[1] + "|".join(wanted or names)
    return re.sub(r"^(@@.*\$.*(?:hide).*(?:domain|from)=)([^,\s]+)", fix, text, flags=re.M)


def split_args(text):
    """Scriptlet arguments: commas separate, `\\,` is a comma, and an argument may be quoted."""
    out, i, n = [], 0, len(text)
    while i <= n:
        while i < n and text[i] == " ":
            i += 1
        if i < n and text[i] in "'\"`":
            m = re.compile(r"((?:\\.|(?!%s).)*)%s\s*(?=,|$)" % (text[i], text[i])).match(text, i + 1)
            if m:
                out.append(m[1].replace("\\" + text[i], text[i]))
                i = m.end() + 1
                continue
        j = i
        while j < n and text[j] != ",":
            j += 2 if text[j] == "\\" else 1
        out.append(text[i:j].strip().replace("\\,", ","))
        i = j + 1
    return out


def host_keys(host):
    """Everything a filter could call this host: itself, its parents, and `name.*` forms."""
    parts, keys = host.split("."), []
    for i in range(len(parts)):
        keys.append(".".join(parts[i:]))
        for j in range(i + 1, len(parts)):
            if len(parts) - j <= 2:
                keys.append(".".join(parts[i:j]) + ".*")
    return keys


class HostTable:
    """Rules looked up by host, with exceptions."""
    def __init__(self):
        self.by_host, self.patterns, self.allow, self.never = defaultdict(list), [], defaultdict(set), defaultdict(set)

    def add(self, domains, rule, exception=False):
        for d in domains or ["*"]:
            if d.startswith("~"):
                self.never[rule].add(d[1:])
            elif exception:
                self.allow[d].add(rule)
            elif d.startswith("/") and d.endswith("/") and len(d) > 2:
                try:
                    self.patterns.append((re.compile(d[1:-1]), rule))
                except re.error:
                    pass
            else:
                self.by_host[d].append(rule)
        if domains and all(d.startswith("~") for d in domains):
            self.by_host["*"].append(rule)

    def packed(self):
        return dict(self.by_host), [(p.pattern, r) for p, r in self.patterns], dict(self.allow), dict(self.never)

    @classmethod
    def unpack(cls, data):
        table = cls()
        table.by_host, patterns, table.allow, table.never = data
        table.patterns = [(re.compile(p), r) for p, r in patterns]
        return table

    def get(self, host):
        keys = [*host_keys(host), "*"]
        off = set().union(*(self.allow.get(k, ()) for k in keys))
        found = [r for k in keys for r in self.by_host.get(k, ())] + [r for p, r in self.patterns if p.search(host)]
        return [] if "" in off else [r for r in dict.fromkeys(found) if r not in off and not self.never.get(r, set()) & set(keys)]


class Extras:
    """Rules gathered from every enabled list."""
    LINE = re.compile(r"^([^#\s]*)#(@?)(\??)#(?!\^)(.+)$")

    def __init__(self, library=None):
        self.library = library or {"fns": {}, "names": {}, "stubs": {}, "aliases": {}, "files": {}}
        self.scripts, self.elements, self.params = HostTable(), HostTable(), HostTable()
        self.redirects, self.popups = {}, set()
        self.debounce, self.clean, self.count = [], [], 0

    def packed(self):
        """Plain values only, for `marshal`."""
        return (self.library, [t.packed() for t in (self.scripts, self.elements, self.params)], self.popups, self.debounce, self.clean, self.count)

    @classmethod
    def unpack(cls, data):
        library, tables, popups, debounce, clean, count = data
        extras = cls(library)
        extras.scripts, extras.elements, extras.params = map(HostTable.unpack, tables)
        extras.popups, extras.debounce, extras.clean, extras.count = popups, debounce, clean, count
        return extras

    def read(self, text, trusted):
        for line in text.splitlines():
            if not line or line[0] in "![":
                continue
            if "#" in line:
                m = self.LINE.match(line)
                if m:
                    self._element(m, trusted)
                    continue
            if "popup" in line:
                m = re.fullmatch(r"\|\|([\w.\-]+)\^\$(?:[\w\-]+,)*popup(?:,(?:third-party|3p|script|other))*", line)
                if m:
                    self.popups.add(m[1])
            if "removeparam" in line:
                self._param(line)

    def _element(self, m, trusted):
        domains, exception, rule = [d for d in m[1].split(",") if d], bool(m[2]), m[4].strip()
        if rule.startswith("+js("):
            args = split_args(rule[4:-1]) if len(rule) > 5 else [""]
            if exception and args == [""]:
                self.scripts.add(domains, "", True)
                return
            fn = self.library["names"].get(args[0]) or self.library["names"].get(args[0] + ".js")
            if not domains and not exception or fn and self.library["fns"][fn].get("trusted") and not trusted:
                return
            if not fn:
                fn = next((n for n in (args[0], args[0] + ".js", self.stub(args[0])) if n in self.library["files"]), None)
                if not fn or not trusted:
                    return
            self.scripts.add(domains, (fn, *args[1:]), exception)
        elif m[3] or SPECIAL.search(rule):
            if not domains and not exception:
                return      # uBlock does not run these on every site either
            self.elements.add(domains, rule, exception)
        else:
            return
        self.count += not exception

    def _param(self, line):
        body, _, options = line.removeprefix("@@").rpartition("$")
        opts = options.split(",")
        names = [o.partition("=")[2] for o in opts if o.startswith("removeparam=")]
        if not names or line.startswith("@@") or set(o.split("=")[0] for o in opts) - {"removeparam", "domain", "document", "doc", "important"}:
            return
        hosts = next((o[7:].split("|") for o in opts if o.startswith("domain=")), [])
        m = re.fullmatch(r"\|\|([\w.\-*]+)\^?", body)
        if body and body != "*" and not m:
            return
        if not names[0].startswith("~") and "/" not in names[0][:1]:
            self.params.add([m[1]] if m else hosts, names[0])

    # answers --------------------------------------------------------------------------------------
    def script_for(self, host):
        """JavaScript that runs this host's scriptlets, or an empty string."""
        rules = self.scripts.get(host)
        if not rules:
            return ""
        files = [r[0] for r in rules if r[0] in self.library["files"]]
        rules = [r for r in rules if r[0] not in files]
        need, queue = [], [r[0] for r in rules]
        while queue:
            name = queue.pop()
            name = self.library["names"].get(name, name)
            if name in need or name not in self.library["fns"]:
                continue
            need.append(name)
            queue += self.library["fns"][name]["deps"]
        calls = "\n".join(f"try{{{r[0]}({','.join(json.dumps(a) for a in r[1:])})}}catch(e){{}}" for r in rules)
        calls += "".join(f"\ntry{{(function(){{{self.library['files'][n]}\n}})()}}catch(e){{}}" for n in files)
        # `const scriptletGlobals` is what uBlock's own functions expect to find around them
        return ("(function(){if(location.hostname!==%s)return;const scriptletGlobals={};\n%s\n%s\n})();"
                % (json.dumps(host), "\n".join(self.library["fns"][n]["src"] for n in need), calls))

    def stub(self, name):
        name = name.split(":")[0]
        for n in (name, self.library["aliases"].get(name), name + ".js"):
            if n in self.library["stubs"]:
                return n
        return None


# Brave's URL rules ------------------------------------------------------------------------------------
@lru_cache(4000)
def _glob(pattern):
    """Chrome match pattern -> regex."""
    scheme, _, rest = pattern.partition("://")
    host, slash, path = rest.partition("/")
    scheme = "https?" if scheme == "*" else re.escape(scheme)
    host = ".*" if host == "*" else r"([^/]+\.)?" + re.escape(host[2:]) if host.startswith("*.") else re.escape(host)
    return re.compile(f"^{scheme}://{host}(:\\d+)?" + ".*".join(re.escape(x) for x in (slash + path).split("*")) + "$", re.S)


def _applies(rule, url):
    return any(_glob(p).search(url) for p in rule["include"]) and not any(_glob(p).search(url) for p in rule["exclude"])


def debounce(rules, url):
    """If `url` only exists to log a click before forwarding, return where it forwards to."""
    for r in rules:
        if not _applies(r, url):
            continue
        parts, value = urlsplit(url), None
        if r["action"] == "regex-path":
            try:
                m = re.search(r["param"], parts.path + ("?" + parts.query if parts.query else ""))
            except re.error:
                continue
            value = unquote("".join(g or "" for g in m.groups())) if m else None
        elif r["action"] in ("redirect", "base64,redirect"):
            value = next((v for k, v in parse_qsl(parts.query) if k == r["param"]), None)
            if value and r["action"].startswith("base64"):
                try:
                    value = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_").decode()
                except ValueError:
                    value = None
        if value and r.get("prepend_scheme") and "://" not in value:
            value = f"{r['prepend_scheme']}://{value}"
        target = urlsplit(value) if value else None
        # the same limits Brave applies: a real web address on a different site
        if target and target.scheme in ("http", "https") and "." in (target.hostname or "") and target.hostname != parts.hostname:
            return value
    return None


def clean_params(rules, url):
    return {p for r in rules if _applies(r, url) for p in r["params"]}
