from PyQt5.QtWidgets import *  # type: ignore
from PyQt5.QtCore import *  # type: ignore
from PyQt5.QtGui import *  # type: ignore

class CommandPalette(QDialog):
    """VSCode-style Command Palette for quick browser actions."""
    
    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        
        # Center in the parent window
        if parent:
            pw = parent.width()
            ph = parent.height()
            self.setFixedSize(600, 400)
            self.move(parent.geometry().x() + (pw - 600) // 2,
                      parent.geometry().y() + 100)
                      
        self._setup_ui()
        self._init_commands()
        
    def _setup_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        
        container = QFrame()
        container.setObjectName("container")
        container.setStyleSheet("""
            #container {
                background: #1a1a27;
                border: 1px solid rgba(255,255,255,0.1);
                border-radius: 12px;
            }
        """)
        lay.addWidget(container)
        
        inner_lay = QVBoxLayout(container)
        inner_lay.setContentsMargins(12, 12, 12, 12)
        inner_lay.setSpacing(10)
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Type a command (e.g., 'Settings', 'History', 'Dark Mode')")
        self.search_input.setFixedHeight(50)
        self.setStyleSheet("""
            QDialog {
                background-color: #0b0b16;
                border: 1px solid rgba(255,255,255,0.1);
                border-radius: 12px;
            }
            QLineEdit {
                background: rgba(255,255,255,0.03);
                border: 1px solid rgba(255,255,255,0.1);
                border-radius: 8px;
                padding: 12px;
                color: white;
                font-size: 16px;
                font-family: 'Inter', sans-serif;
            }
            QLineEdit:focus {
                border-color: #7c6af7;
            }
            QListWidget {
                background: transparent;
                border: none;
                color: #a0a0b0;
                font-size: 14px;
                font-family: 'Inter', sans-serif;
            }
            QListWidget::item {
                padding: 12px 16px;
                border-radius: 8px;
            }
            QListWidget::item:selected, QListWidget::item:hover {
                background: rgba(255,255,255,0.08);
                color: white;
            }
        """)
        self.search_input.textChanged.connect(self._filter)
        inner_lay.addWidget(self.search_input)
        
        self.list_widget = QListWidget()
        self.list_widget.itemActivated.connect(self._execute)
        self.list_widget.itemClicked.connect(self._execute)
        inner_lay.addWidget(self.list_widget)
        
    def _init_commands(self):
        self.commands = [
            {"title": "Open Settings", "icon": "settings", "action": lambda: self.browser.navigate_to_url("khoj://settings")},
            {"title": "Open Security Dashboard", "icon": "shield", "action": lambda: self.browser.navigate_to_url("khoj://security")},
            {"title": "Open Profiles", "icon": "profile", "action": lambda: self.browser.navigate_to_url("khoj://profiles")},
            {"title": "Open Workspaces", "icon": "layers", "action": lambda: self.browser.navigate_to_url("khoj://workspaces")},
            {"title": "Open Extensions Manager", "icon": "puzzle", "action": lambda: self.browser.navigate_to_url("khoj://extensions")},
            {"title": "Open Widget Store", "icon": "layers", "action": lambda: self.browser.navigate_to_url("khoj://widgets")},
            {"title": "Open History", "icon": "history", "action": lambda: self.browser.navigate_to_url("khoj://history")},
            {"title": "Open Downloads", "icon": "download", "action": lambda: self.browser.navigate_to_url("khoj://downloads")},
            {"title": "Open Bookmarks", "icon": "bookmark_icon", "action": lambda: self.browser.navigate_to_url("khoj://bookmarks")},
            {"title": "Privacy Center", "icon": "shield", "action": lambda: self.browser.navigate_to_url("khoj://privacy")},
            {"title": "Developer Tools (Flags)", "icon": "cpu", "action": lambda: self.browser.navigate_to_url("khoj://flags")},
            {"title": "Performance Monitor", "icon": "cpu", "action": lambda: self.browser.navigate_to_url("khoj://performance")},
            {"title": "New Tab", "icon": "new_tab", "action": self.browser.add_landing_tab},
            {"title": "New Window", "icon": "new_tab", "action": self.browser.new_window},
            {"title": "New Incognito Window", "icon": "incognito", "action": self.browser.new_incognito_window},
            {"title": "Toggle AI Sidebar", "icon": "sparkle", "action": self.browser.toggle_ai_sidebar},
            {"title": "Toggle Productivity Sidebar", "icon": "check-circle", "action": self.browser.toggle_prod_sidebar},
            {"title": "Clear Browsing Data", "icon": "trash", "action": self.browser.hm.clear_history},
        ]
        self._filter("")
        
    def _filter(self, text):
        from pathlib import Path
        assets_dir = Path(__file__).parent.parent / "assets" / "icons"
        
        def _get_icon(name):
            for ext in (".png", ".svg"):
                if (assets_dir / f"{name}{ext}").exists():
                    return QIcon(str(assets_dir / f"{name}{ext}"))
            return QIcon()

        self.list_widget.clear()
        query = text.lower()
        for cmd in self.commands:
            if query in cmd["title"].lower():
                item = QListWidgetItem(cmd["title"])
                item.setIcon(_get_icon(cmd["icon"]))
                item.setData(Qt.UserRole, cmd)
                self.list_widget.addItem(item)
                
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)
            
    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        elif event.key() == Qt.Key_Down:
            r = self.list_widget.currentRow()
            if r < self.list_widget.count() - 1:
                self.list_widget.setCurrentRow(r + 1)
        elif event.key() == Qt.Key_Up:
            r = self.list_widget.currentRow()
            if r > 0:
                self.list_widget.setCurrentRow(r - 1)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._execute(self.list_widget.currentItem())
        else:
            super().keyPressEvent(event)
            
    def _execute(self, item):
        if item:
            cmd = item.data(Qt.UserRole)
            if cmd and cmd["action"]:
                self.close()
                cmd["action"]()
