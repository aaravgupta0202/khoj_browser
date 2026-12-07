"""
Khoj Browser — UI Dialogs
===========================

Contains all the popup dialogs and overlay widgets used by the browser:
- ``HistoryDialog``: View and search browsing history.
- ``BookmarksDialog``: View, search, and delete bookmarks.
- ``SettingsDialog``: Tabbed configuration interface for browser settings, including AI config.
- ``ProfilesDialog``: Create, switch, and delete user profiles.
- ``FindBar``: Ctrl+F search overlay.
"""
import os, base64
from pathlib import Path
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, # type: ignore
                             QListWidget, QListWidgetItem, QMessageBox, QTabWidget, QWidget, 
                             QFormLayout, QCheckBox, QTextEdit, QComboBox, QSpinBox, QFrame, 
                             QGridLayout, QColorDialog, QFileDialog)
from PyQt5.QtCore import Qt, pyqtSignal # type: ignore
from PyQt5.QtGui import QPixmap, QIcon, QColor # type: ignore
from core.settings_manager import SettingsManager, SEARCH_ENGINES

ICON_DIR = Path(__file__).parent.parent / "assets" / "icons"

def _icon(name, size=16):
    p = ICON_DIR / f"{name}.png"
    if p.exists():
        px = QPixmap(str(p)).scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        return QIcon(px)
    return QIcon()

# Shared style
BASE = """
QDialog {
    background: #0b0b16;
    color: #ddd;
    font-family: 'Inter', 'Outfit', sans-serif;
    border-radius: 16px;
}
QLabel { color: #bbb; font-size: 13px; font-family: 'Inter', sans-serif; }
QLineEdit {
    background: rgba(255,255,255,.03);
    border: 1px solid rgba(255,255,255,.1);
    border-radius: 12px; color: #eee;
    padding: 9px 14px; font-size: 13px;
    font-family: 'Inter', sans-serif;
}
QLineEdit:focus {
    border-color: rgba(124,106,247,.75);
    background: rgba(124,106,247,.09);
}
QLineEdit::placeholder { color: rgba(180,180,255,.3); }
QListWidget {
    background: rgba(255,255,255,.02);
    border: 1px solid rgba(255,255,255,.05);
    border-radius: 14px; color: #ddd; font-size: 13px; outline: none;
    font-family: 'Inter', sans-serif;
}
QListWidget::item { padding: 10px 14px; border-bottom: 1px solid rgba(255,255,255,.04); }
QListWidget::item:selected { background: rgba(124,106,247,.2); color: #fff; border-radius: 8px; }
QListWidget::item:hover:!selected { background: rgba(255,255,255,.04); }
QPushButton {
    background: rgba(255,255,255,.05);
    color: #bbb; border: 1px solid rgba(255,255,255,.05); border-radius: 10px;
    padding: 9px 20px; font-size: 13px;
    font-family: 'Inter', sans-serif;
}
QPushButton:hover { background: rgba(255,255,255,.1); color: #eee; border-color: rgba(255,255,255,.1); }
QTabWidget::pane { border: none; background: transparent; }
QTabBar::tab {
    background: rgba(255,255,255,.02); color: #666;
    padding: 9px 20px; border-radius: 10px 10px 0 0; margin-right: 2px; font-size: 13px;
    font-family: 'Outfit', sans-serif; font-weight: 500;
}
QTabBar::tab:selected { background: rgba(255,255,255,.08); color: #eee; border-bottom: 2px solid #7c6af7; }
QComboBox {
    background: rgba(255,255,255,.03);
    border: 1px solid rgba(255,255,255,.1); border-radius: 12px;
    color: #eee; padding: 8px 14px; font-size: 13px;
    font-family: 'Inter', sans-serif;
}
QComboBox:focus { border-color: rgba(124,106,247,.75); }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox QAbstractItemView {
    background: #0b0b16; color: #ddd; border: 1px solid rgba(255,255,255,.08);
    selection-background-color: rgba(124,106,247,.3); border-radius: 10px;
}
QCheckBox { font-size: 13px; spacing: 10px; color: #bbb; font-family: 'Inter', sans-serif; }
QCheckBox::indicator {
    width: 20px; height: 20px;
    border: 1.5px solid rgba(255,255,255,.15); border-radius: 5px;
    background: rgba(255,255,255,.02);
}
QCheckBox::indicator:checked { background: #7c6af7; border-color: #7c6af7; }
QScrollBar:vertical { background: rgba(255,255,255,.03); width: 5px; border-radius: 3px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,.15); border-radius: 3px; min-height: 20px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QSpinBox {
    background: rgba(255,255,255,.03); border: 1px solid rgba(255,255,255,.1);
    border-radius: 10px; color: #eee; padding: 7px 12px; font-size: 13px;
    font-family: 'Inter', sans-serif;
}
"""

ACCENT_BTN = """
    QPushButton {
        background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #7c6af7,stop:1 #a78bfa);
        color: #fff; border: none; border-radius: 11px;
        padding: 10px 24px; font-size: 13px; font-weight: 600;
    }
    QPushButton:hover { background: #8d7cf8; }
    QPushButton:pressed { padding-top: 11px; }
"""

DANGER_BTN = """
    QPushButton {
        background: rgba(220,50,50,.14); color: #ff9999;
        border: 1px solid rgba(220,50,50,.2);
        border-radius: 11px; padding: 9px 20px; font-size: 13px;
    }
    QPushButton:hover { background: rgba(220,50,50,.28); color: #ffbbbb; }
"""


# ── History Dialog ─────────────────────────────────────────────────────────────
class HistoryDialog(QDialog):
    navigate = pyqtSignal(str)

    def __init__(self, hm, parent=None):
        super().__init__(parent)
        self.hm = hm
        self.setWindowTitle("History")
        self.resize(780, 560)
        self.setStyleSheet(BASE + '''
        QTableWidget {
            background: rgba(255,255,255,.02);
            border: 1px solid rgba(255,255,255,.05);
            border-radius: 14px; color: #ddd; font-size: 13px; outline: none;
            font-family: 'Inter', sans-serif;
            gridline-color: rgba(255,255,255,.04);
        }
        QTableWidget::item { padding: 8px 12px; }
        QTableWidget::item:selected { background: rgba(124,106,247,.2); color: #fff; border-radius: 8px; }
        QHeaderView::section {
            background: rgba(255,255,255,.03);
            color: #bbb; border: none; padding: 6px 12px;
            border-bottom: 1px solid rgba(255,255,255,.05);
            font-weight: 500;
        }
        ''')

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 20)
        lay.setSpacing(14)

        hdr = QHBoxLayout()
        t = QLabel("History")
        t.setStyleSheet("font-size:22px;font-weight:700;color:#eee;letter-spacing:-.5px;")
        hdr.addWidget(t); hdr.addStretch()
        
        del_btn = QPushButton("Delete Selected")
        del_btn.setStyleSheet(DANGER_BTN)
        del_btn.clicked.connect(self._delete_selected)
        hdr.addWidget(del_btn)
        
        clr = QPushButton("Clear All")
        clr.setStyleSheet(DANGER_BTN)
        clr.clicked.connect(self._clear)
        hdr.addWidget(clr)
        lay.addLayout(hdr)

        self.srch = QLineEdit()
        self.srch.setPlaceholderText("Search history…")
        self.srch.textChanged.connect(self._filter)
        lay.addWidget(self.srch)

        from PyQt5.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView
        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Date", "Time", "Title", "URL"])
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl.setShowGrid(False)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.cellDoubleClicked.connect(self._open)
        lay.addWidget(self.tbl)

        self._populate(self.hm.get_history())

    def _populate(self, entries):
        self.tbl.setRowCount(0)
        from PyQt5.QtWidgets import QTableWidgetItem
        from PyQt5.QtCore import Qt
        for e in entries:
            ts = e.get("timestamp", "")[:16].split("T")
            date_str = ts[0] if len(ts) > 0 else ""
            time_str = ts[1] if len(ts) > 1 else ""
            title = e.get("title", e["url"])
            url = e["url"]
            
            r = self.tbl.rowCount()
            self.tbl.insertRow(r)
            
            i_d = QTableWidgetItem(date_str)
            i_t = QTableWidgetItem(time_str)
            i_ti = QTableWidgetItem(title)
            i_u = QTableWidgetItem(url)
            
            for item in (i_d, i_t, i_ti, i_u):
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            
            i_d.setData(Qt.UserRole, e)
            
            self.tbl.setItem(r, 0, i_d)
            self.tbl.setItem(r, 1, i_t)
            self.tbl.setItem(r, 2, i_ti)
            self.tbl.setItem(r, 3, i_u)

    def _filter(self, q):
        self._populate(self.hm.search(q) if q else self.hm.get_history())

    def _open(self, row, col):
        from PyQt5.QtCore import Qt
        item = self.tbl.item(row, 0)
        if item:
            e = item.data(Qt.UserRole)
            if e and "url" in e:
                self.navigate.emit(e["url"])
                self.accept()
                
    def _delete_selected(self):
        from PyQt5.QtCore import Qt
        rows = set(item.row() for item in self.tbl.selectedItems())
        if not rows: return
        to_delete = []
        for r in rows:
            item = self.tbl.item(r, 0)
            if item:
                to_delete.append(item.data(Qt.UserRole))
        
        current_history = self.hm.get_history()
        # A simple removal won't work well if history has duplicates, but timestamp usually unique.
        to_delete_urls = set(e["url"] for e in to_delete)
        to_delete_ts = set(e.get("timestamp", "") for e in to_delete)
        new_history = [e for e in current_history if not (e["url"] in to_delete_urls and e.get("timestamp", "") in to_delete_ts)]
        
        self.hm._history = new_history
        self.hm._save()
        self._populate(new_history)

    def _clear(self):
        from PyQt5.QtWidgets import QMessageBox
        if QMessageBox.question(self, "Clear History",
                "Delete all browsing history?",
                QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            self.hm.clear_history()
            self.tbl.setRowCount(0)



# ── Bookmarks Dialog ───────────────────────────────────────────────────────────
class BookmarksDialog(QDialog):
    navigate = pyqtSignal(str)

    def __init__(self, bm, parent=None):
        super().__init__(parent)
        self.bm = bm
        self.setWindowTitle("Bookmarks")
        self.resize(780, 560)
        self.setStyleSheet(BASE)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 20)
        lay.setSpacing(14)

        hdr = QHBoxLayout()
        t = QLabel("Bookmarks")
        t.setStyleSheet("font-size:22px;font-weight:700;color:#eee;letter-spacing:-.5px;")
        hdr.addWidget(t); hdr.addStretch()
        lay.addLayout(hdr)

        self.srch = QLineEdit()
        self.srch.setPlaceholderText("Search bookmarks…")
        self.srch.textChanged.connect(self._filter)
        lay.addWidget(self.srch)

        self.lst = QListWidget()
        self.lst.setSpacing(2)
        self.lst.itemDoubleClicked.connect(self._open)
        lay.addWidget(self.lst)

        foot = QHBoxLayout()
        del_btn = QPushButton("Delete Selected")
        del_btn.setStyleSheet(DANGER_BTN)
        del_btn.clicked.connect(self._delete)
        foot.addStretch(); foot.addWidget(del_btn)
        lay.addLayout(foot)

        self._populate(self.bm.get_bookmarks())

    def _populate(self, items):
        self.lst.clear()
        for b in items:
            item = QListWidgetItem(f"  {b['title']}\n  {b['url']}")
            item.setData(Qt.UserRole, b["url"])
            self.lst.addItem(item)

    def _filter(self, q):
        ql = q.lower()
        self._populate([b for b in self.bm.get_bookmarks()
                        if ql in b["title"].lower() or ql in b["url"].lower()])

    def _open(self, item):
        url = item.data(Qt.UserRole)
        if url: self.navigate.emit(url); self.accept()

    def _delete(self):
        item = self.lst.currentItem()
        if item:
            self.bm.remove_bookmark(item.data(Qt.UserRole))
            self.lst.takeItem(self.lst.row(item))


# ── Settings Dialog ────────────────────────────────────────────────────────────
class SettingsDialog(QDialog):
    settings_changed = pyqtSignal()

    def __init__(self, sm: SettingsManager, parent=None):
        super().__init__(parent)
        self.sm = sm
        self.setWindowTitle("Settings")
        self.resize(660, 580)
        self.setStyleSheet(BASE)

        main = QVBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 16); main.setSpacing(0)

        tabs = QTabWidget()
        tabs.addTab(self._appearance_tab(), "  Appearance  ")
        tabs.addTab(self._home_tab(),       "  Home Page  ")
        tabs.addTab(self._browser_tab(),    "  Browser  ")
        tabs.addTab(self._privacy_tab(),    "  Privacy  ")
        tabs.addTab(self._weather_tab(),    "  Weather  ")
        tabs.addTab(self._news_tab(),       "  News  ")
        tabs.addTab(self._ai_tab(),         "  Khoj AI  ")
        main.addWidget(tabs)

        foot = QHBoxLayout()
        foot.setContentsMargins(20, 14, 20, 0)
        cancel = QPushButton("Cancel"); cancel.clicked.connect(self.reject)
        save = QPushButton("Save Changes"); save.setStyleSheet(ACCENT_BTN)
        save.clicked.connect(self._save)
        foot.addStretch(); foot.addWidget(cancel); foot.addSpacing(8); foot.addWidget(save)
        main.addLayout(foot)

    def _form(self):
        w = QWidget(); f = QFormLayout(w)
        f.setContentsMargins(24, 20, 24, 20); f.setSpacing(16)
        f.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        return w, f

    def _appearance_tab(self):
        w, f = self._form()
        self.accent = QLineEdit(self.sm.get("appearance","accent","#7c6af7"))
        f.addRow("Accent color:", self.accent)
        self.bbar = QCheckBox("Show bookmarks bar")
        self.bbar.setChecked(self.sm.get("appearance","show_bookmarks_bar",True))
        f.addRow("", self.bbar)
        return w

    def _home_tab(self):
        w, f = self._form()
        self.q_links_edit = QTextEdit()
        self.q_links_edit.setAcceptRichText(False)
        self.q_links_edit.setFixedHeight(140)
        ql = self.sm.get("home", "quick_links", [
            {"label":"Google",  "url":"https://www.google.com",  "icon":"🔍"},
            {"label":"YouTube", "url":"https://www.youtube.com", "icon":"▶"},
            {"label":"GitHub",  "url":"https://github.com",      "icon":"⬡"},
            {"label":"Gmail",   "url":"https://mail.google.com", "icon":"✉"},
            {"label":"Reddit",  "url":"https://www.reddit.com",  "icon":"◉"},
            {"label":"Twitter", "url":"https://twitter.com",     "icon":"𝕏"}
        ])
        
        lines = []
        for q in ql:
            lines.append(f"{q.get('label','')}, {q.get('url','')}, {q.get('icon','')}")
        self.q_links_edit.setPlainText("\n".join(lines))
        
        self.q_links_edit.setStyleSheet("font-size: 13px; background: rgba(0,0,0,0.2); border-radius: 8px;")
        f.addRow("Quick Links:", self.q_links_edit)
        
        note = QLabel("Format: Label, URL, Icon (one per line)")
        note.setStyleSheet("color:#aaa;font-size:11px;")
        f.addRow("", note)
        return w

    def _browser_tab(self):
        w, f = self._form()
        self.engine_combo = QComboBox()
        self.engine_keys = list(SEARCH_ENGINES.keys())
        for k in self.engine_keys: self.engine_combo.addItem(SEARCH_ENGINES[k][0])
        cur = self.sm.get("browser","search_engine","google")
        if cur in self.engine_keys: self.engine_combo.setCurrentIndex(self.engine_keys.index(cur))
        f.addRow("Search engine:", self.engine_combo)

        self.dl_path = QLineEdit(self.sm.get("browser","download_path",str(Path.home()/"Downloads")))
        f.addRow("Download folder:", self.dl_path)

        self.ask_dl = QCheckBox("Ask where to save each file")
        self.ask_dl.setChecked(self.sm.get("browser","ask_download_location",False))
        f.addRow("", self.ask_dl)

        self.js = QCheckBox("Enable JavaScript")
        self.js.setChecked(self.sm.get("browser","enable_javascript",True))
        f.addRow("", self.js)

        self.popups = QCheckBox("Block pop-ups")
        self.popups.setChecked(self.sm.get("browser","block_popups",True))
        f.addRow("", self.popups)

        self.zoom = QSpinBox(); self.zoom.setRange(25,300); self.zoom.setSuffix("%")
        self.zoom.setValue(int(self.sm.get("browser","default_zoom",1.0)*100))
        f.addRow("Default zoom:", self.zoom)
        return w

    def _privacy_tab(self):
        w, f = self._form()
        self.dnt = QCheckBox("Send Do Not Track")
        self.dnt.setChecked(self.sm.get("privacy","do_not_track",True))
        f.addRow("", self.dnt)
        
        self.adblock = QCheckBox("Enable Built-in Adblocker")
        self.adblock.setChecked(self.sm.get("privacy","adblock_enabled",True))
        f.addRow("", self.adblock)
        
        self.ad_blocklist = QTextEdit("\n".join(self.sm.get("privacy","custom_blocklist",[])))
        self.ad_blocklist.setPlaceholderText("example.com\nads.server.net")
        self.ad_blocklist.setMaximumHeight(60)
        f.addRow("Custom Blocklist:", self.ad_blocklist)

        self.ad_whitelist = QTextEdit("\n".join(self.sm.get("privacy","custom_whitelist",[])))
        self.ad_whitelist.setPlaceholderText("safe-site.com")
        self.ad_whitelist.setMaximumHeight(60)
        f.addRow("Custom Allowlist:", self.ad_whitelist)

        self.hist = QCheckBox("Save browsing history")
        self.hist.setChecked(self.sm.get("privacy","save_history",True))
        f.addRow("", self.hist)
        self.cache = QCheckBox("Enable disk cache (256 MB)")
        self.cache.setChecked(self.sm.get("browser","enable_cache",True))
        f.addRow("", self.cache)
        self.c_exit = QCheckBox("Clear cache on exit")
        self.c_exit.setChecked(self.sm.get("browser","clear_cache_on_exit",False))
        f.addRow("", self.c_exit)
        return w

    def _weather_tab(self):
        w, f = self._form()
        self.w_en = QCheckBox("Show weather on new tab")
        self.w_en.setChecked(self.sm.get("weather","enabled",True)); f.addRow("", self.w_en)
        self.w_city = QLineEdit(self.sm.get("weather","city","Manipal")); f.addRow("City:", self.w_city)
        self.w_units = QComboBox()
        self.w_units.addItems(["Celsius (metric)","Fahrenheit (imperial)"])
        self.w_units.setCurrentIndex(0 if self.sm.get("weather","units","metric")=="metric" else 1)
        f.addRow("Units:", self.w_units)
        note = QLabel("API key is loaded automatically from your .env file  ✓")
        note.setStyleSheet("color:#5a9a5a;font-size:12px;"); f.addRow("", note)
        return w

    def _news_tab(self):
        w, f = self._form()
        self.n_en = QCheckBox("Show news on new tab")
        self.n_en.setChecked(self.sm.get("news","enabled",True)); f.addRow("", self.n_en)
        self.n_cat = QComboBox()
        cats = ["general","business","entertainment","health","science","sports","technology"]
        self.n_cat.addItems([c.title() for c in cats])
        cur = self.sm.get("news","category","technology")
        if cur in cats: self.n_cat.setCurrentIndex(cats.index(cur))
        f.addRow("Category:", self.n_cat)
        self.n_country = QComboBox()
        countries = [("in","India"),("us","United States"),("gb","UK"),
                     ("au","Australia"),("ca","Canada"),("sg","Singapore")]
        for code, name in countries: self.n_country.addItem(name, code)
        cur_c = self.sm.get("news","country","in")
        for i,(c,_) in enumerate(countries):
            if c == cur_c: self.n_country.setCurrentIndex(i)
        f.addRow("Country:", self.n_country)
        note = QLabel("API key is loaded automatically from your .env file  ✓")
        note.setStyleSheet("color:#5a9a5a;font-size:12px;"); f.addRow("", note)
        return w

    def _ai_tab(self):
        w, f = self._form()
        self.ai_mode = QComboBox()
        self.ai_mode.addItems(["Cloud API (OpenAI compatible)", "Local llama.cpp (Offline)"])
        self.ai_mode.setCurrentIndex(1 if self.sm.get("ai", "mode", "api") == "local" else 0)
        f.addRow("AI Mode:", self.ai_mode)

        sep = QFrame(); sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("background:rgba(255,255,255,.05);border:none;margin:10px 0;")
        f.addRow(sep)

        lbl_api = QLabel("Cloud API Settings")
        lbl_api.setStyleSheet("color:#a78bfa;font-weight:bold;font-size:12px;")
        f.addRow("", lbl_api)
        
        self.ai_api_key = QLineEdit(self.sm.get("ai", "api_key", ""))
        self.ai_api_key.setPlaceholderText("sk-...")
        self.ai_api_key.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        f.addRow("API Key:", self.ai_api_key)

        self.ai_api_endpoint = QLineEdit(self.sm.get("ai", "api_endpoint", "https://api.openai.com/v1/chat/completions"))
        f.addRow("Endpoint URL:", self.ai_api_endpoint)

        self.ai_api_model = QLineEdit(self.sm.get("ai", "api_model", "gpt-3.5-turbo"))
        f.addRow("Model Name:", self.ai_api_model)

        f.addRow(sep)

        lbl_local = QLabel("Local llama.cpp Settings")
        lbl_local.setStyleSheet("color:#a78bfa;font-weight:bold;font-size:12px;")
        f.addRow("", lbl_local)

        self.ai_cpp_path = QLineEdit(self.sm.get("ai", "cpp_path", ""))
        self.ai_cpp_path.setPlaceholderText("C:/path/to/llama-cli.exe")
        
        btn_cpp = QPushButton("Browse")
        btn_cpp.clicked.connect(lambda _, le=self.ai_cpp_path: self._browse_file(le, "Executable (*.exe);;All Files (*)"))
        row1 = QHBoxLayout(); row1.addWidget(self.ai_cpp_path); row1.addWidget(btn_cpp)
        f.addRow("llama.cpp Path:", row1)

        self.ai_model_path = QLineEdit(self.sm.get("ai", "model_path", ""))
        self.ai_model_path.setPlaceholderText("C:/path/to/model.gguf")
        
        btn_mod = QPushButton("Browse")
        btn_mod.clicked.connect(lambda _, le=self.ai_model_path: self._browse_file(le, "GGUF Models (*.gguf);;All Files (*)"))
        row2 = QHBoxLayout(); row2.addWidget(self.ai_model_path); row2.addWidget(btn_mod)
        f.addRow("Model (.gguf):", row2)

        return w

    def _browse_file(self, line_edit, filt):
        path, _ = QFileDialog.getOpenFileName(self, "Select File", "", filt)
        if path: line_edit.setText(path)

    def _save(self):
        s = self.sm
        s.set("appearance","accent",              self.accent.text().strip() or "#7c6af7")
        s.set("appearance","show_bookmarks_bar",  self.bbar.isChecked())
        s.set("browser","search_engine",          self.engine_keys[self.engine_combo.currentIndex()])
        s.set("browser","download_path",           self.dl_path.text().strip())
        s.set("browser","ask_download_location",   self.ask_dl.isChecked())
        s.set("browser","enable_javascript",       self.js.isChecked())
        s.set("browser","block_popups",            self.popups.isChecked())
        s.set("browser","default_zoom",            self.zoom.value()/100)
        s.set("privacy","do_not_track",            self.dnt.isChecked())
        s.set("privacy","adblock_enabled",         self.adblock.isChecked())
        s.set("privacy","custom_blocklist",        [x.strip() for x in self.ad_blocklist.toPlainText().split('\n') if x.strip()])
        s.set("privacy","custom_whitelist",        [x.strip() for x in self.ad_whitelist.toPlainText().split('\n') if x.strip()])
        s.set("privacy","save_history",            self.hist.isChecked())
        s.set("browser","enable_cache",            self.cache.isChecked())
        s.set("browser","clear_cache_on_exit",     self.c_exit.isChecked())

        ql = []
        for line in self.q_links_edit.toPlainText().split('\n'):
            if not line.strip(): continue
            parts = [p.strip() for p in line.split(',', 2)]
            if len(parts) >= 2:
                ql.append({
                    "label": parts[0],
                    "url": parts[1],
                    "icon": parts[2] if len(parts) == 3 else ""
                })
        if ql:
            s.set("home", "quick_links", ql)
        s.set("weather","enabled",  self.w_en.isChecked())
        s.set("weather","city",     self.w_city.text().strip())
        s.set("weather","units",   "metric" if self.w_units.currentIndex()==0 else "imperial")
        s.set("news","enabled",     self.n_en.isChecked())
        cats = ["general","business","entertainment","health","science","sports","technology"]
        s.set("news","category",    cats[self.n_cat.currentIndex()])
        s.set("news","country",     self.n_country.currentData())
        
        s.set("ai", "mode", "local" if self.ai_mode.currentIndex() == 1 else "api")
        
        api_key = self.ai_api_key.text().strip()
        endpoint = self.ai_api_endpoint.text().strip()
        model = self.ai_api_model.text().strip()

        if api_key.startswith("AIzaSy"):
            endpoint = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            if model == "gpt-3.5-turbo" or not model:
                model = "gemini-1.5-flash"

        s.set("ai", "api_key", api_key)
        s.set("ai", "api_endpoint", endpoint)
        s.set("ai", "api_model", model)
        s.set("ai", "cpp_path", self.ai_cpp_path.text().strip())
        s.set("ai", "model_path", self.ai_model_path.text().strip())
        
        self.settings_changed.emit(); self.accept()


# ── Profiles Dialog ────────────────────────────────────────────────────────────
class ProfilesDialog(QDialog):
    switched = pyqtSignal(str)

    def __init__(self, pm, parent=None):
        super().__init__(parent)
        self.pm = pm
        self.setWindowTitle("Profiles")
        self.resize(620, 540)
        self.setStyleSheet(BASE)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24); lay.setSpacing(16)

        title = QLabel("Profiles")
        title.setStyleSheet("font-size:22px;font-weight:700;color:#eee;letter-spacing:-.5px;")
        lay.addWidget(title)

        self.grid = QGridLayout(); self.grid.setSpacing(12)
        lay.addLayout(self.grid)

        sep = QFrame(); sep.setFixedHeight(1)
        sep.setStyleSheet("background:rgba(255,255,255,.07);")
        lay.addWidget(sep)

        new_lbl = QLabel("New Profile")
        new_lbl.setStyleSheet("color:#444;font-size:11px;letter-spacing:2px;")
        lay.addWidget(new_lbl)

        row = QHBoxLayout(); row.setSpacing(8)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Profile name…")
        self.name_edit.returnPressed.connect(self._add)

        self._color = "#7c6af7"
        self.color_btn = QPushButton()
        self.color_btn.setFixedSize(42, 42)
        self.color_btn.setToolTip("Pick avatar color")
        self.color_btn.setCursor(Qt.PointingHandCursor)
        self.color_btn.setStyleSheet(
            f"background:{self._color};border-radius:13px;border:2px solid rgba(255,255,255,.15);")
        self.color_btn.clicked.connect(self._pick_color)

        add_btn = QPushButton("Create"); add_btn.setStyleSheet(ACCENT_BTN)
        add_btn.clicked.connect(self._add)

        row.addWidget(self.name_edit, 1); row.addWidget(self.color_btn); row.addWidget(add_btn)
        lay.addLayout(row)
        lay.addStretch()

        self._refresh()

    def _refresh(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget(): it.widget().deleteLater()
        for i, p in enumerate(self.pm.profiles):
            self.grid.addWidget(self._card(p), i // 4, i % 4)

    def _card(self, profile):
        # Safely get current profile — handles both .current and .current_profile
        cur = getattr(self.pm, "current", None) or getattr(self.pm, "current_profile", None)
        is_cur = cur is not None and cur.name == profile.name

        card = QFrame()
        card.setFixedSize(128, 148)
        card.setCursor(Qt.PointingHandCursor)
        card.setStyleSheet(f"""
            QFrame {{
                background: {"rgba(124,106,247,.16)" if is_cur else "rgba(255,255,255,.04)"};
                border-radius: 20px;
                border: 2px solid {"#7c6af7" if is_cur else "rgba(255,255,255,.08)"};
            }}
        """)

        vl = QVBoxLayout(card)
        vl.setContentsMargins(8, 14, 8, 10); vl.setSpacing(6)
        vl.setAlignment(Qt.AlignCenter)

        av = QLabel(profile.initials())
        av.setAlignment(Qt.AlignCenter); av.setFixedSize(50, 50)
        av.setStyleSheet(
            f"background:{profile.avatar_color};border-radius:25px;"
            f"font-size:18px;font-weight:700;color:#fff;")
        vl.addWidget(av, alignment=Qt.AlignCenter)

        nm = QLabel(profile.name)
        nm.setAlignment(Qt.AlignCenter); nm.setWordWrap(True)
        nm.setStyleSheet("color:#eee;font-size:11px;font-weight:500;")
        vl.addWidget(nm)

        if is_cur:
            badge = QLabel("✓ Active")
            badge.setAlignment(Qt.AlignCenter)
            badge.setStyleSheet("color:#7c6af7;font-size:10px;font-weight:700;")
            vl.addWidget(badge)
        else:
            sw = QPushButton("Switch"); sw.setFixedHeight(28)
            sw.setStyleSheet("""
                QPushButton{background:#7c6af7;color:#fff;border:none;border-radius:10px;
                            font-size:11px;font-weight:600;}
                QPushButton:hover{background:#8d7cf8;}
            """)
            sw.clicked.connect(lambda _, n=profile.name: self._switch(n))
            vl.addWidget(sw)

            if profile.name != "Default":
                del_btn = QPushButton("Delete"); del_btn.setFixedHeight(24)
                del_btn.setStyleSheet("""
                    QPushButton{background:rgba(200,50,50,.15);color:#ff9999;border:none;
                                border-radius:8px;font-size:10px;}
                    QPushButton:hover{background:rgba(200,50,50,.3);}
                """)
                del_btn.clicked.connect(lambda _, p=profile: self._delete(p))
                vl.addWidget(del_btn)
        return card

    def _switch(self, name):
        self.pm.switch_to(name)
        self.switched.emit(name)
        self._refresh()

    def _delete(self, profile):
        if QMessageBox.question(self, "Delete Profile",
                f"Delete '{profile.name}'? This cannot be undone.",
                QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            self.pm.delete_profile(profile)
            self._refresh()

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self._color), self, "Pick Avatar Color")
        if c.isValid():
            self._color = c.name()
            self.color_btn.setStyleSheet(
                f"background:{self._color};border-radius:13px;border:2px solid rgba(255,255,255,.15);")

    def _add(self):
        name = self.name_edit.text().strip()
        if not name: return
        if any(p.name == name for p in self.pm.profiles):
            QMessageBox.warning(self, "Error", "A profile with that name already exists.")
            return
        from core.profiles_manager import Profile
        self.pm.add_profile(Profile(name, avatar_color=self._color))
        self.name_edit.clear()
        self._refresh()


# ── Find Bar ──────────────────────────────────────────────────────────────────
class FindBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setVisible(False)
        self.setFixedHeight(48)
        self._view = None
        self.setStyleSheet("""
            FindBar {
                background: rgba(12,12,24,.97);
                border-top: 1px solid rgba(255,255,255,.07);
                
            }
            QLineEdit {
                background: rgba(255,255,255,.07);
                border: 1.5px solid rgba(255,255,255,.12);
                border-radius: 12px;
                color: #eee;
                padding: 6px 13px;
                font-size: 13px;
                min-width: 240px;
            }
            QLineEdit:focus { border-color: rgba(124,106,247,.75); }
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 8px;
                color: #777;
                font-size: 14px;
                padding: 5px 10px;
            }
            QPushButton:hover { background: rgba(255,255,255,.08); color: #eee; }
            QLabel { color: #555; font-size: 12px; }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 14, 6); lay.setSpacing(6)

        self.inp = QLineEdit()
        self.inp.setPlaceholderText("Find in page…")
        self.inp.textChanged.connect(self._find)
        self.inp.returnPressed.connect(self._next)

        self.count = QLabel("")
        prev = QPushButton("↑"); prev.setFixedSize(32,32); prev.clicked.connect(self._prev)
        nxt  = QPushButton("↓"); nxt.setFixedSize(32,32);  nxt.clicked.connect(self._next)
        cls  = QPushButton("✕"); cls.setFixedSize(32,32);  cls.clicked.connect(self.hide_bar)

        lay.addWidget(self.inp); lay.addWidget(self.count)
        lay.addWidget(prev); lay.addWidget(nxt)
        lay.addStretch(); lay.addWidget(cls)

    def show_bar(self, view):
        self._view = view
        self.setVisible(True)
        self.inp.setFocus(); self.inp.selectAll()

    def hide_bar(self):
        self.setVisible(False)
        if self._view: self._view.findText("")

    def _find(self):
        if self._view: self._view.findText(self.inp.text())

    def _next(self):
        if self._view: self._view.findText(self.inp.text())

    def _prev(self):
        if self._view:
            from PyQt5.QtWebEngineWidgets import QWebEnginePage # type: ignore
            self._view.findText(self.inp.text(), QWebEnginePage.FindBackward)
