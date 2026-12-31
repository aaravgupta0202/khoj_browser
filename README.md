<picture><source media="(prefers-color-scheme: dark)" srcset="docs/khoj-dark.svg"><img src="docs/khoj-light.svg" alt="Khoj" width="240"></picture>

# Khoj Browser

An open source browser that is easy to use and yours to customise. Choose where the tabs go, how it looks, what the start page shows and which tools stay within reach.

Free, for Windows and Android. Made by **Aarav Gupta** ([portfolio](https://aarav-cc.netlify.app/), [LinkedIn](https://www.linkedin.com/in/aarav-gupta-230269375/)).

![New tab page](docs/screenshots/new-tab.png)

## Download

Get the latest version from [Releases](https://github.com/aaravgupta0202/khoj_browser/releases/latest).

- **Windows 10 and 11 (64-bit):** run `Khoj-Setup-….exe`. It asks which drive and folder to use, adds shortcuts, and can be uninstalled from Windows Settings. The setup is not signed with a paid certificate, so Windows may show "Windows protected your PC". Choose **More info**, then **Run anyway**.
- **Android 8 or later:** open `Khoj-…-Android.apk` on the phone and allow installing from that source.

## Features

- **Look:** eight themes, light and dark, your own colours, corner rounding, density, toolbar buttons and shortcuts.
- **New tab page:** search, quick links, weather, news, live scores and to-dos. Turn off whatever you don't want.
- **Tabs:** vertical or horizontal, with pinning, renaming and drag to reorder. Ctrl+click or Shift+click picks several tabs to group, split, bookmark, sleep or close together. Drag a tab into another window, or drop a whole window onto another one to combine them. Pages keep running while they move.
- **Groups and sessions:** coloured tab groups, by hand or by site. Save a group and close it, or save every open window as a session, and open them again later. The Tabs page (Ctrl+Shift+A) searches all of it.
- **Split view:** up to four tabs at once in columns, rows or a grid. Drag a tab onto the page to add it. A split stays together when you switch away, and comes back after a restart.
- **Workspaces:** separate sets of tabs. A workspace can have its own cookies and logins.
- **Bookmarks:** nested, coloured folders, tags, drag and drop, undo, opening a folder as a tab group, and a check for duplicates and dead links.
- **Tools:** command palette (Ctrl+K), reader view, notes, reading list, assistant, task manager, find in page, per-site styles, element hiding, read aloud, whole-page screenshots, mouse gestures, sound controls for every tab, and web panels beside the page.
- **Video and music:** YouTube, Spotify, Netflix and similar sites open in the Edge engine that is part of Windows, which has the video and sound formats they need. Khoj's blocking, passwords and downloads work there too, and you can switch engines per site from the address bar.
- **Assistant:** chats, and summarises the page beside it. It runs model files (GGUF) from a folder or USB drive with llama.cpp, or uses Ollama, LM Studio, or your own API key for OpenAI, Gemini, OpenRouter and similar services.
- **Passwords:** saved with AES-256 encryption and filled in for you. Khoj flags weak, reused and breached ones.
- **Protection:** ads, trackers, pop-up ads and cookie notices blocked with the EasyList, uBlock Origin and Brave lists, including the page scripts that YouTube and Twitch ads need. Fingerprints are blurred, tracking redirects skipped, disguised trackers uncovered and known malware sites blocked. You can also block adult or gambling sites, or any site you choose. Public websites cannot reach your router or programs on your computer, risky downloads wait for your approval, and look-alike addresses are shown as they are. The privacy report shows what was blocked.
- **Light on memory:** unused tabs go to sleep, sooner when the computer runs low, but never while they play sound or hold unsent text. A local model leaves memory after five quiet minutes.
- **Motion:** smooth transitions throughout, which follow the Windows animation setting and can be turned off.

| | |
|---|---|
| ![Split view and tab groups](docs/screenshots/split-view.png) | ![Settings](docs/screenshots/settings.png) |
| ![Reader view](docs/screenshots/reader.png) | ![Command palette](docs/screenshots/command-palette.png) |

## Run it from source

The desktop app is built with Python, PySide6 and Chromium (Qt WebEngine). You need Python 3.10 or later.

```bash
git clone https://github.com/aaravgupta0202/khoj_browser.git
cd khoj_browser/desktop
pip install -r requirements.txt
python -m khoj
```

Add `--private` for a private window or `--profile NAME` for a separate profile. To build a standalone app, run `pip install pyinstaller`, then `python build_exe.py`. The app lands in `builds/Khoj`, and on Windows a Khoj shortcut appears on the desktop. `python build_exe.py --setup` also makes the setup file, with [Inno Setup](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup.7`).

### Use a model on your own computer

1. Put `.gguf` model files in a folder, and the [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) program in it or next to it, in a folder named `llama.cpp`.
2. In Khoj, open Settings, Assistant, and choose **Find for me** or **Choose folder**. Khoj suggests the model that suits your graphics card.

Khoj has been tested on Windows 11. The code has macOS and Linux paths, but they are untested.

## Khoj for Android

A separate, native app in [android/](android/), written in Kotlin on Android's own Chromium (WebView). The APK is about 1.6 MB and runs on Android 8 or later.

![Khoj on Android: start page, grouped tabs, a warning about a bad certificate, and colour settings](docs/screenshots/android.png)

It has eight colour themes, an address bar at the top or bottom, tab groups, private tabs, bookmarks with folders, history, downloads, a reader, dark pages, protection from ads and trackers, and an assistant that uses your own API key or a model server on your computer. Bookmark files move between phone and desktop with Import and Export.

To build it you need JDK 21 and the Android SDK (platform 36):

```bash
cd android
./gradlew assembleRelease        # app/build/outputs/apk/release/app-release.apk
./gradlew testDebugUnitTest      # rules for blocking and addresses
python tests/phone.py            # drives the debug build on a phone or emulator
```

To sign with your own key, put `file`, `password` and `alias` in `android/keystore.properties`. Neither that file nor the key is committed. Without them the build uses the debug key.

Limits on Android:

- Private tabs need Android System WebView with profile support. Version 133 has it, 113 does not.
- WebView sends the app's package name to sites in some versions, even though Khoj asks it not to.
- WebView does not let apps filter WebSocket connections.
- There are no extensions, sync or saved-password manager. Android's own autofill works in pages.

## Known limits

These apply to the desktop app.

- The PySide6 build of Chromium cannot play H.264 video or AAC sound. On Windows, Khoj opens known video and music sites in the Edge engine (WebView2) instead, and offers it when another site needs it. YouTube and Spotify were tested; Netflix and Prime Video were not. On macOS and Linux those formats don't play.
- Fingerprint blurring, Khoj's encrypted DNS setting and extensions don't work in tabs that use the Edge engine. You can turn that engine off in Settings, Web pages.
- Google Search may show a robot check, so DuckDuckGo is the default. You can change it in Settings.
- Only Manifest V3 extensions load, and many Chrome extension features are missing from the engine.
- YouTube changes how it serves ads often. If ads come back, choose Settings, Privacy and security, Update lists now. Spotify's sound ads have not been tested.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [desktop/ARCHITECTURE.md](desktop/ARCHITECTURE.md). Run `python tests/run.py` from `desktop/` before opening a pull request.

## License

MIT. See [LICENSE](LICENSE).
