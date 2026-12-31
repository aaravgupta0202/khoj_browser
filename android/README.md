# Khoj for Android: how it is put together

All code is in `app/src/main/java/com/aarav/khojbrowser`.

| File | Does |
|---|---|
| `Filters.kt` | Reads EasyList and uBlock rules and answers "block this?". No Android classes. |
| `Urls.kt` | Typed text to address, home-network check, link cleaning, file names, bookmark files. No Android classes. |
| `Shield.kt` | Downloads and refreshes the lists, holds the malware hosts, serves uBlock's stand-ins and page scripts. |
| `Web.kt` | One page view: its settings, and what happens on links, errors, certificates, pop-ups and questions. |
| `Browser.kt` | Tabs, groups, sleeping, private profile, downloads, permissions. Outlives the activity. |
| `Store.kt` | Settings, SQLite (bookmarks, history, open tabs, permissions) and the vault for API keys. |
| `Assistant.kt` | Chats with servers that speak the OpenAI format. |
| `MainActivity.kt`, `Front.kt`, `Tabs.kt`, `Lists.kt`, `Sheets.kt`, `Theme.kt` | The interface, in Jetpack Compose. |
| `assets/phone.js` | Runs first in every frame: hides adverts. Its bridge to the app is removed before the page's code starts. |

Things worth knowing:

- **Page scripts per site.** WebView takes start-up scripts only before a page loads, so `Web.prepare` adds a site's scripts when a link is followed. YouTube's are always in place.
- **What a request is for.** WebView does not say, so `Shield.kind` guesses from headers and the file ending.
- **Memory.** Only the last few pages stay loaded (1, 3 or 8). Others keep their history as a few kilobytes and load again when opened.
- **Private tabs** use a WebView profile with a new name each time. It is emptied when the last one closes and deleted at the next start.
- **The empty `X-Requested-With` header** looks like a way to hide the app's name, but IRCTC refuses pages asked for that way.
- **`src/debug`** holds `Probe`, which lets `tests/phone.py` drive the app. It is not in the release build.
- `mobile/` is an older React Native prototype. It cannot look at a page's requests, which is why this is a separate app.
