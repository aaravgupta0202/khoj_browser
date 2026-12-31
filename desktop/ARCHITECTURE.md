# Khoj desktop architecture

Khoj is a Python application on PySide6 (Qt 6) and Qt WebEngine (Chromium). The code lives in `desktop/khoj`.

```
desktop/
├── khoj/
│   ├── app.py            application object: engine profiles, sessions, single instance, start and stop
│   ├── core/             no widgets here
│   │   ├── store.py          SQLite: history, bookmarks, notes, passwords, per-site settings
│   │   ├── settings.py       defaults, change notification, search engines, engine flags
│   │   ├── shields.py        request interceptor, filter lists, malware hosts, HTTPS upgrades
│   │   ├── scriptlets.py     the parts of uBlock-style lists the engine cannot run: scriptlets, element rules, stand-ins
│   │   ├── vault.py          password encryption and strength checks
│   │   ├── services.py       weather, news, scores, search suggestions, breach lookups
│   │   ├── ai.py             assistant, for any OpenAI-compatible server
│   │   ├── local.py          runs model files with the user's copy of llama.cpp
│   │   ├── guard.py          what counts as unsafe: address schemes, file types, look-alike names, the home network
│   │   ├── downloads.py  extensions.py  importer.py
│   │   ├── scheme.py         serves khoj:// pages
│   │   └── api.py            what khoj:// pages may ask for (one `do_*` method each)
│   ├── ui/               window, tab strip, split view (tiles), commands (tools), groups and bookmarks (collect), address bar,
│   │                     tabs moving between windows (merge), the second engine (edge), palette, popovers, animation (motion), theme
│   └── assets/
│       ├── pages/            khoj:// pages, one plain JavaScript module each
│       └── scripts/          runs inside web pages: element hiding, fingerprint blurring, password fill, reader view
├── tests/                end-to-end suites that drive a real window
├── run_khoj.py  build_exe.py and setup.iss (write to ../builds)  tools_logo.py (draws the logo for desktop and Android)
└── src/                  the earlier PyQt5 version, kept for reference
```

## How the main parts work

**khoj:// pages.** `scheme.py` answers `khoj://settings` with a small HTML shell under a strict content security
policy, which loads `assets/pages/settings.js`. The page calls `fetch('/api/<method>')`, which runs `Api.do_<method>`.
Only khoj:// pages can reach that API; web pages can neither call it nor navigate to khoj://. To add a page, add a
module to `assets/pages`, its title in `scheme.py`, and any `do_*` methods it needs.

**Blocking.** `adblock` (Brave's Rust engine) loads the lists in `shields.LISTS`, plus a malware host list. Lists are
cached in the profile and refreshed every four days. Requests are checked in `Interceptor`; leftover ad boxes are
hidden by `content.js`. The Python binding ignores several kinds of uBlock rule, so `scriptlets.py` reads those itself:

- `##+js(...)` scriptlets run in the page's own JavaScript world, because they have to change what the page sees. They
  are added to the profile in `acceptNavigationRequest`, which is early enough to run before the page's first line.
- `$redirect` rules point the request at `khojstub:<name>`, which serves a harmless stand-in for the blocked file.
- Element rules such as `:has-text()` and `:style()` are run by `content.js`. `$popup` and `$removeparam` rules are handled too.
- Only lists marked trusted may use `trusted-*` scriptlets. Lists added by the user are never trusted.

The scriptlets (uBlock Origin, GPL-3.0; Brave, MPL-2.0) are downloaded with the lists and never shipped with Khoj.

Preparing the lists takes far more memory than using them, so the result is kept in `lists/engine.bin` and
`lists/ready.bin` and prepared again only when a list or setting changes. `HostSet` holds host names as 8-byte hashes.

**Cookies after a redirect.** When an address redirects to another domain, the engine keeps naming the first one as the
page in cookie requests, so a plain third-party check would refuse the new site's own cookies. `Page.arrived_from` knows
which redirects a tab went through. It applies only while the tab shows that site, so a tracker that passes visitors on gains nothing.

**The second engine.** Qt's Chromium comes without H.264 and AAC, and YouTube cuts it off after a minute. `edge.py` shows such
sites in WebView2, the Edge engine that is part of Windows, through pythonnet and the two DLLs in `assets/edge`. `Edge.wants(url)`
decides: a choice for the site first, then the `SITES` list. `EdgeView` stands in for both the view and the page of a tab, so most
of the window code does not know which engine it talks to. Blocking uses the same `shields.judge()`.

- Its window lies above everything Qt draws. `Cutouts` cuts holes in it for menus, messages and rounded corners.
- The first time a site opens there, `bring_cookies` copies that site's cookies, so a login still counts. Khoj's data for this engine is in `edge/`.
- `window.open` without a click is refused by a script, because the engine reports those windows as wanted by the user.

**Saved cookies.** Qt does not report cookies saved by an earlier run, so `CookieJar` reads them from the profile's file at start.

**Moving tabs.** `merge.py` hands live tabs from one window to another, without loading them again. `frame.py` passes on the
Windows messages about a window being moved, and dropping it on another window's tabs joins the two.

**Site icons.** `Khoj.fetch_icon` asks a site for its icon once, from the site itself. `theme.legible` puts a plate behind logos that would vanish.

**Lost files.** `mend.js` asks again for stylesheets that failed. If a page lost styles or scripts to a connection or name
lookup that timed out, `Tab._check_lost` waits until the names can be found and reloads the page once. If the page is
already in use, it offers a Reload button instead.

**Passkeys.** `passkey.js` lets a site open the Windows passkey window only after a click on the page.

**Page size.** A page lays itself out as it loads, so it must have its final size from the start. New panes get
`window.page_size()`, hidden panes ignore resizing, and `Tiles.arranging` swallows the sizes in between. Never animate the
size of a web page: change it at once and fade a picture of the old state over it (`motion.Veil`).

**Sleeping tabs.** `Tab.doze` is the automatic path. It leaves pages with unsent text, sound or calls alone, then discards
the page. If the page keeps nothing in session storage, the view goes too, and only its history and scroll position stay.

**Local models.** `LocalModels` starts llama.cpp with the first question and stops it after five idle minutes. It listens on
127.0.0.1 behind a random key, and a Windows job object ends it together with Khoj. The user picks the folder. The program's
fingerprint is stored then and checked before every start, and settings files cannot carry these entries.

**Fingerprints.** `farble.js` makes small changes to canvas, WebGL, offline audio and hardware readings. They are the
same on one site until Khoj restarts and different on every other site.

**Split view.** A tab's `split` id names the split it belongs to, and `window.splits` holds each split's layout.
`Tiles` moves the visible panes into rows; everything else stays hidden where it was.

**Profiles.** Use `page.home`, never `page.profile()`: PySide ties the object that call returns to the page's lifetime,
so closing that tab would destroy the shared engine profile.

**Isolation.** Khoj's scripts run in a separate JavaScript world, so pages cannot see them or the bridge they use.
A workspace marked isolated gets its own engine profile, so its cookies and logins are separate.
Private windows use an in-memory profile that is dropped when the last one closes.

**Passwords.** Each secret is encrypted with AES-256-GCM. The key is protected by Windows DPAPI, or by the system
keyring on macOS and Linux. The breach check sends only the first five characters of a SHA-1 hash.

**Data.** Everything is in `~/.khoj/<profile>/`: `khoj.db` for Khoj's data, `web/` and `edge/` for cookies and site storage.

## Tests

`python tests/run.py` (from `desktop/`) runs the suites, four at a time, in about a minute, using temporary profiles
and a local web server. It opens real windows and needs a network connection. A suite can also be run alone,
for example `python tests/e2e_tabs.py`.
