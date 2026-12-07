from PyQt5.QtWidgets import (  # type: ignore
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTextEdit, QListWidget, QListWidgetItem, QTabWidget, QLineEdit
)
from PyQt5.QtCore import Qt, pyqtSignal, QUrl, QTimer  # type: ignore
from PyQt5.QtGui import QFont, QIcon  # type: ignore

class ProductivitySidebar(QWidget):
    close_requested = pyqtSignal()
    navigate_requested = pyqtSignal(str)
    focus_mode_toggled = pyqtSignal(bool)

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self.sm = settings_manager
        self.setFixedWidth(340)
        self.setStyleSheet("""
            QWidget {
                background-color: #0b0b16;
                color: #ffffff;
                font-family: 'Inter', sans-serif;
            }
            QLabel { font-size: 14px; font-weight: 500; }
            QTabWidget::pane { border: none; border-top: 1px solid rgba(255,255,255,0.05); }
            QTabBar::tab {
                background: #0b0b16;
                color: #a0a0b0;
                padding: 8px 16px;
                border: none;
                font-size: 13px;
                font-family: 'Outfit', sans-serif;
            }
            QTabBar::tab:selected {
                color: #ffffff;
                border-bottom: 2px solid #7c6af7;
            }
            QTextEdit, QListWidget {
                background-color: #0f0f13;
                border: 1px solid #333;
                border-radius: 8px;
                padding: 8px;
            }
            QPushButton {
                background-color: rgba(255, 255, 255, 0.1);
                border: none;
                border-radius: 6px;
                padding: 8px 12px;
                color: #ffffff;
            }
            QPushButton:hover { background-color: rgba(255, 255, 255, 0.2); }
            QPushButton#primary {
                background-color: #7c6af7;
            }
            QPushButton#primary:hover {
                background-color: #9b8bf9;
            }
            QTextEdit, QListWidget, QLineEdit {
                background-color: #1a1a27;
                border: 1px solid rgba(255, 255, 255, 0.05);
                border-radius: 8px;
                padding: 8px;
            }
            QTextEdit:focus, QListWidget:focus, QLineEdit:focus {
                border-color: #7c6af7;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        # Header
        hl = QHBoxLayout()
        title = QLabel("Productivity")
        title.setStyleSheet("font-size: 18px; font-weight: 600; font-family: 'Outfit', sans-serif; color: #a78bfa;")
        hl.addWidget(title)
        hl.addStretch()
        
        from main import _qicon
        close_btn = QPushButton()
        close_btn.setIcon(_qicon("tab_close", 16))
        close_btn.setFixedSize(24, 24)
        close_btn.setStyleSheet("background: transparent; border: none;")
        close_btn.clicked.connect(self.close_requested.emit)
        hl.addWidget(close_btn)
        layout.addLayout(hl)

        # Tabs
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        self._setup_notes_tab()
        self._setup_reading_list_tab()
        self._setup_focus_tab()

    def _setup_notes_tab(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 12, 0, 0)

        self.notes_edit = QTextEdit()
        self.notes_edit.setPlaceholderText("Jot down quick notes here...")
        saved_notes = self.sm.get("productivity", "notes", "")
        self.notes_edit.setText(saved_notes)
        self.notes_edit.textChanged.connect(self._save_notes)

        l.addWidget(self.notes_edit)
        from main import _qicon
        self.tabs.addTab(w, _qicon("notepad", 16), "Notes")

    def _save_notes(self):
        self.sm.set("productivity", "notes", self.notes_edit.toPlainText())

    def _setup_reading_list_tab(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 12, 0, 0)

        self.rl_list = QListWidget()
        self.rl_list.itemClicked.connect(lambda item: self.navigate_requested.emit(item.data(Qt.UserRole)))
        
        add_btn = QPushButton("+ Add Current Tab")
        add_btn.setObjectName("primary")
        add_btn.clicked.connect(self._add_to_reading_list)

        l.addWidget(add_btn)
        l.addWidget(self.rl_list)
        from main import _qicon
        self.tabs.addTab(w, _qicon("bookmark_icon", 16), "Reading")

        self._load_reading_list()

    def _load_reading_list(self):
        self.rl_list.clear()
        items = self.sm.get("productivity", "reading_list", [])
        for title, url in items:
            item = QListWidgetItem(f"• {title}")
            item.setData(Qt.UserRole, url)
            self.rl_list.addItem(item)

    def _add_to_reading_list(self):
        window = self.window()
        if hasattr(window, "tabs"):
            w = window.tabs.currentWidget()
            if hasattr(w, "url") and hasattr(w, "title"):
                url = w.url().toString()
                title = w.title()
                if url:
                    items = self.sm.get("productivity", "reading_list", [])
                    items.append([title or url, url])
                    self.sm.set("productivity", "reading_list", items)
                    self._load_reading_list()

    def _setup_focus_tab(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 12, 0, 0)

        lbl = QLabel("Focus Mode")
        desc = QLabel("Blocks distractions and hides sidebars to keep you in the zone.")
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #8a8a93; font-size: 12px; margin-bottom: 12px;")
        
        self.focus_btn = QPushButton("Enter Focus Mode")
        self.focus_btn.setObjectName("primary")
        self.focus_btn.setCheckable(True)
        self.focus_btn.toggled.connect(self._on_focus_toggled)

        # Pomodoro
        pomo_lbl = QLabel("Pomodoro Timer")
        pomo_lbl.setStyleSheet("margin-top: 16px; font-weight: 600;")
        
        self.time_lbl = QLabel("25:00")
        self.time_lbl.setAlignment(Qt.AlignCenter)
        self.time_lbl.setStyleSheet("font-size: 32px; font-weight: bold; margin: 12px 0;")
        
        btn_layout = QHBoxLayout()
        self.pomo_start_btn = QPushButton("Start")
        self.pomo_start_btn.clicked.connect(self._toggle_pomodoro)
        self.pomo_reset_btn = QPushButton("Reset")
        self.pomo_reset_btn.clicked.connect(self._reset_pomodoro)
        btn_layout.addWidget(self.pomo_start_btn)
        btn_layout.addWidget(self.pomo_reset_btn)

        self.pomo_timer = QTimer(self)
        self.pomo_timer.timeout.connect(self._pomo_tick)
        self.time_left = 25 * 60

        l.addWidget(lbl)
        l.addWidget(desc)
        l.addWidget(self.focus_btn)
        l.addWidget(pomo_lbl)
        l.addWidget(self.time_lbl)
        l.addLayout(btn_layout)
        l.addStretch()

        from main import _qicon
        self.tabs.addTab(w, _qicon("clock", 16), "Focus")

    def _on_focus_toggled(self, checked):
        self.focus_btn.setText("Exit Focus Mode" if checked else "Enter Focus Mode")
        self.focus_mode_toggled.emit(checked)

    def _toggle_pomodoro(self):
        if self.pomo_timer.isActive():
            self.pomo_timer.stop()
            self.pomo_start_btn.setText("Resume")
        else:
            if self.time_left <= 0:
                self.time_left = 25 * 60
            self.pomo_timer.start(1000)
            self.pomo_start_btn.setText("Pause")

    def _reset_pomodoro(self):
        self.pomo_timer.stop()
        self.time_left = 25 * 60
        self._update_pomo_display()
        self.pomo_start_btn.setText("Start")

    def _pomo_tick(self):
        if self.time_left > 0:
            self.time_left -= 1
            self._update_pomo_display()
        else:
            self.pomo_timer.stop()
            self.pomo_start_btn.setText("Start")

    def _update_pomo_display(self):
        m = self.time_left // 60
        s = self.time_left % 60
        self.time_lbl.setText(f"{m:02d}:{s:02d}")
