"""
Landing page — dual-path search that is guaranteed to work.

Primary:   window.location = khoj://search/... → KhojWebPage.acceptNavigationRequest
           → khoj_nav signal → _on_khoj_nav → search_requested (synchronous, no async)

Fallback:  QWebChannel bridge → _arc.search(q) → search_requested
           (queued until channel ready; works if primary somehow fails)

Both paths emit search_requested which connects to main.handle_search().
"""
import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, pyqtSignal, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent


class KhojBridge(QObject):
    """Full bridge: navigate + search + save."""
    navigate_requested = pyqtSignal(str)
    search_requested   = pyqtSignal(str)
    action_requested   = pyqtSignal(str)
    save_requested     = pyqtSignal(str, str, str)

    @pyqtSlot(str)
    def navigate(self, url: str):
        self.navigate_requested.emit(url)

    @pyqtSlot(str)
    def search(self, query: str):
        self.search_requested.emit(query)

    @pyqtSlot(str)
    def action(self, name: str):
        self.action_requested.emit(name)

    @pyqtSlot(str, str, str)
    def save(self, section: str, key: str, json_val: str):
        self.save_requested.emit(section, key, json_val)


# Injected into <head>. Provides two independent paths so search always works.
BRIDGE_JS = r"""
<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
'use strict';

// ── Path 2: QWebChannel bridge (queued until ready, backup) ───────────────────
window._khoj = null;
window._khojQ = [];

function _flush() {
  var pending = window._khojQ.splice(0);
  for (var i = 0; i < pending.length; i++) {
    try { pending[i](); } catch(e) {}
  }
}

new QWebChannel(qt.webChannelTransport, function(ch) {
  window._khoj = ch.objects._khoj;
  _flush();
});

// ── Path 1: window.location (synchronous, works immediately) ──────────────────
window.khojNav = function(url) {
  function _do() { window._khoj.navigate(url); }
  if (window._khoj) { try { _do(); return; } catch(e) {} }
  window.location.href = url.startsWith('khoj://') ? url : ('khoj://navigate/' + url);
};

window.khojSearch = function(q) {
  function _do() { window._khoj.search(q); }
  if (window._khoj) { try { _do(); return; } catch(e) {} }
  window.location.href = 'khoj://search/' + encodeURIComponent(q);
};

window.khojAct = function(name) {
  function _do() { window._khoj.action(name); }
  if (window._khoj) { try { _do(); return; } catch(e) {} }
  window.location.href = 'khoj://' + name;
};

// khojSave — only goes through bridge (no navigation needed)
window.khojSave = function(section, key, val) {
  var encoded = JSON.stringify(val);
  function _do() { window._khoj.save(section, key, encoded); }
  if (window._khoj) { try { _do(); } catch(e) {} }
  else { window._khojQ.push(_do); }
};
</script>
"""


class LandingPage(QWebEngineView):
    search_requested = pyqtSignal(str)
    url_requested    = pyqtSignal(str)
    settings_changed = pyqtSignal()

    def __init__(self, bookmarks_manager=None, settings_manager=None,
                 khoj_page_class=None, news_articles=None):
        super().__init__()
        self.bm    = bookmarks_manager
        self.sm    = settings_manager
        self._news = news_articles or []

        # KhojWebPage intercepts khoj:// at acceptNavigationRequest (synchronous)
        if khoj_page_class is not None:
            page = khoj_page_class(self)
            page.khoj_nav.connect(self._on_khoj_nav)
            self.setPage(page)

        self.page().setBackgroundColor(QColor("#0b0b16"))

        # Bridge for khojSave() and backup search/nav
        self._bridge = KhojBridge(self)
        self._bridge.navigate_requested.connect(
            lambda u: self.url_requested.emit(u))
        self._bridge.search_requested.connect(
            lambda q: self.search_requested.emit(q))
        self._bridge.action_requested.connect(self._on_action)
        self._bridge.save_requested.connect(self._on_save)

        self._channel = QWebChannel(self.page())
        self._channel.registerObject("_khoj", self._bridge)
        self.page().setWebChannel(self._channel)

        self._load()

        # Auto-detect weather city if it's the default or empty
        city = self.sm.get("weather", "city", "") if self.sm else ""
        if not city or city == "Manipal":
            import threading
            threading.Thread(target=self._detect_city, daemon=True).start()

    def _detect_city(self):
        try:
            import requests
            res = requests.get("http://ip-api.com/json/", timeout=3).json()
            if "city" in res and res["city"]:
                if self.sm: self.sm.set("weather", "city", res["city"])
                from PyQt5.QtCore import QMetaObject, Qt
                QMetaObject.invokeMethod(self, "refresh", Qt.QueuedConnection)
        except Exception as e:
            print(f"[weather-detect] {e}")

    def _build_data(self) -> dict:
        from core.settings_manager import SettingsManager
        sm = self.sm
        bms = self.bm.get_bookmarks() if self.bm else []
        wk  = SettingsManager.weather_api_key()
        return {
            "bookmarks": bms,
            "weather": {
                "enabled": bool(wk) and (sm.get("weather","enabled",True) if sm else True),
                "api_key": wk,
                "city":    sm.get("weather","city","Manipal") if sm else "Manipal",
                "units":   sm.get("weather","units","metric") if sm else "metric"
            },
            "news": self._news,
            "dashboard": {
                "enabled_widgets": sm.get("dashboard", "enabled_widgets", ["weather", "bookmarks", "notes", "news", "sports"]) if sm else ["weather", "bookmarks", "notes", "news", "sports"]
            },
            "home": {
                "show_quick_links": sm.get("home","show_quick_links",True) if sm else True,
                "show_bookmarks":   sm.get("home","show_bookmarks",True)   if sm else True,
                "show_news":        sm.get("home","show_news",True)        if sm else True,
                "show_weather":     sm.get("home","show_weather",True)     if sm else True,
                "greeting_name":    sm.get("home","greeting_name","")      if sm else "",
                "accent":           sm.get("appearance","accent","#7c6af7") if sm else "#7c6af7",
                "font_size":        sm.get("appearance","font_size",14) if sm else 14,
                "bg_type":          sm.get("home","bg_type","gradient") if sm else "gradient",
                "bg_color":         sm.get("home","bg_color","#0b0b16") if sm else "#0b0b16",
                "bg_gradient":      sm.get("home","bg_gradient", "135deg,#0b0b16 0%,#110a24 55%,#091414 100%") if sm else "135deg,#0b0b16 0%,#110a24 55%,#091414 100%",
                "bg_img":           sm.get("home","bg_img","")   if sm else "",
                "quick_links":      sm.get("home","quick_links",[
                    {"label":"Google",  "url":"https://www.google.com",  "icon":"🔍"},
                    {"label":"YouTube", "url":"https://www.youtube.com", "icon":"▶"},
                    {"label":"GitHub",  "url":"https://github.com",      "icon":"⬡"},
                    {"label":"Gmail",   "url":"https://mail.google.com", "icon":"✉"},
                    {"label":"Reddit",  "url":"https://www.reddit.com",  "icon":"◉"},
                    {"label":"Twitter", "url":"https://twitter.com",     "icon":"𝕏"},
                ]) if sm else [],
                "news_category":  sm.get("news","category","technology") if sm else "",
                "search_engine":  sm.get("browser","search_engine","google") if sm else "google",
            }
        }

    def _load(self):
        data = self._build_data()
        # Inject data directly into HTML
        html = (DIR.parent / "assets" / "html" / "landing_page.html").read_text(encoding="utf-8")

        # Remove any old no-op stubs (belt & suspenders)
        kill = ["if (typeof khojNav", "if (typeof khojSearch",
                "if (typeof khojSave", "if (typeof khojAct"]
        html = "\n".join(
            l for l in html.splitlines()
            if not any(k in l for k in kill))

        inject = (f"<script>\nwindow.KHOJ_DATA = {json.dumps(data)};\n</script>\n"
                  + BRIDGE_JS)
        html = html.replace("</head>", inject + "\n</head>", 1)
        self.setHtml(html, QUrl.fromLocalFile(str(DIR.parent / "assets" / "html" / "landing_page.html")))

    def refresh(self):
        self._load()

    def set_news(self, articles):
        self._news = articles
        self._load()

    def _on_khoj_nav(self, s: str):
        """Handle ``khoj://`` URLs intercepted by KhojWebPage (synchronous path).

        This is the primary navigation intercept — it fires before the URL
        reaches the network layer.  The URL is parsed and dispatched to the
        appropriate signal.
        """
        from urllib.parse import unquote_plus
        s = s.strip()
        # len("khoj://navigate/") == 16
        if s.startswith("khoj://navigate/"):
            self.url_requested.emit(s[16:])
        # len("khoj://search/") == 14
        elif s.startswith("khoj://search/"):
            self.search_requested.emit(unquote_plus(s[14:]))
        elif "khoj://bookmarks" in s:
            self.url_requested.emit("khoj://bookmarks")
        elif "khoj://history" in s:
            self.url_requested.emit("khoj://history")
        elif "khoj://settings" in s:
            self.url_requested.emit("khoj://settings")
        elif "khoj://downloads" in s:
            self.url_requested.emit("khoj://downloads")

    def _on_action(self, name: str):
        if name == "upload_bg":
            self._upload_bg()
            return
        m = {"bookmarks":"khoj://bookmarks","history":"khoj://history",
             "settings":"khoj://settings","downloads":"khoj://downloads"}
        self.url_requested.emit(m.get(name, f"khoj://{name}"))

    def _upload_bg(self):
        from PyQt5.QtWidgets import QFileDialog
        from PyQt5.QtCore import QUrl
        import shutil
        path, _ = QFileDialog.getOpenFileName(self, "Select Background Image", "", "Images (*.png *.jpg *.jpeg *.webp *.gif)")
        if not path: return
        try:
            p_dir = self.sm.data_file.parent if getattr(self, 'sm', None) and self.sm.data_file else DIR
            dest = p_dir / f"bg_{Path(path).name}"
            shutil.copy2(path, dest)
            dest_url = QUrl.fromLocalFile(str(dest.resolve())).toString()
            self.page().runJavaScript(f"window.loadBgFile('{dest_url}');")
        except Exception as e:
            print(f"[upload_bg error] {e}")

    def _on_save(self, section: str, key: str, json_val: str):
        if self.sm:
            try:
                self.sm.set(section, key, json.loads(json_val))
                self.settings_changed.emit()
            except Exception as e:
                print(f"[bridge save] {e}")
