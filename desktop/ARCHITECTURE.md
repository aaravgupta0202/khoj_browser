# Khoj Desktop Architecture

The desktop version of Khoj Browser is built on Python using PyQt5 and the QtWebEngine.

## Core Structure

```
desktop/
├── src/
│   ├── main.py              # Application entry point, QMainWindow orchestration
│   ├── core/                # Backend logic
│   │   ├── adblocker.py         # Network interceptor for ad/tracker blocking
│   │   ├── ai_manager.py        # OpenAI/llama.cpp inference wrappers
│   │   ├── bookmarks_manager.py # JSON-backed bookmarks
│   │   ├── download_manager.py  # Download handling and history
│   │   ├── history_manager.py   # JSON-backed browsing history
│   │   ├── news_fetcher.py      # Background thread fetching NewsAPI/RSS
│   │   ├── profiles_manager.py  # Multi-profile isolation system
│   │   ├── settings_manager.py  # Profile settings persistence
│   │   ├── system_theme.py      # Cross-platform OS dark mode detection
│   │   └── url_interceptor.py   # Custom khoj:// URI scheme handling
│   ├── ui/                  # Frontend Qt widgets
│   │   ├── ai_panel.py          # AI Chat sidebar
│   │   ├── dialogs.py           # Popups (Settings, History, Bookmarks)
│   │   ├── internal_pages.py    # Interceptors for internal khoj:// pages
│   │   ├── landing_page.py      # New tab page wrapper/bridge
│   │   └── modern_ribbon.py     # Address bar and navigation toolbar
│   └── assets/              # Static assets
│       ├── icons/               # PNG icons
│       └── html/                # Built-in pages (new tab, errors, settings)
└── build_exe.py             # PyInstaller packaging script
```

## Key Mechanisms

### `khoj://` Internal Scheme
All internal navigation uses the custom `khoj://` scheme (e.g. `khoj://settings`, `khoj://newtab`). 
These are intercepted in two ways:
1. **`KhojWebPage`**: Synchronously blocks navigations to `khoj://` and emits a signal to prevent network requests.
2. **`KhojSchemeHandler`**: A fallback registered with the `QWebEngineUrlScheme` that catches network-level requests.

### Profiles System
Khoj supports isolated profiles (like Chrome). Each profile lives in `~/.khoj_profiles/<slug>/` and maintains its own `settings.json`, `bookmarks.json`, `history.json`, and QtWebEngine Cache path.

### Reactivity
The main loop is entirely driven by Qt's event loop. Background tasks like `news_fetcher` and `ai_manager` use Python threads (`threading.Thread` and `QThread`) to avoid blocking the UI, communicating back via Qt signals. This ensures smooth scrolling and rendering in the WebEngine View.

### File Documentation
Each Python file in `src/core/` and `src/ui/` contains module-level docstrings that outline its specific responsibilities and external dependencies. Refer to those files for low-level implementation details.
