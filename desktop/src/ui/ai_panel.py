from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QLineEdit # type: ignore
from PyQt5.QtCore import QThread, pyqtSignal, Qt # type: ignore
from PyQt5.QtGui import QTextCursor # type: ignore
from core.ai_manager import AIManager

class AIWorker(QThread):
    finished = pyqtSignal(str)

    def __init__(self, manager: AIManager, history: list, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.history = history

    def run(self):
        response = self.manager.query(self.history)
        self.finished.emit(response)

class AISidebar(QWidget):
    close_requested = pyqtSignal()

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self.sm = settings_manager
        self.manager = AIManager(self.sm)
        self.history = []
        self._worker = None

        self.setMinimumWidth(320)
        self.setMaximumWidth(450)
        self.setStyleSheet("""
            AISidebar {
                background: #0d0d1a;
                border-left: 1px solid rgba(255,255,255,0.06);
            }
            QTextBrowser {
                background: transparent;
                border: none;
                color: #e0e0f0;
                font-family: 'Segoe UI', sans-serif;
                font-size: 13px;
                padding: 10px;
            }
            QLineEdit {
                background: rgba(255,255,255,0.06);
                border: 1.5px solid rgba(255,255,255,0.1);
                border-radius: 14px;
                color: #fff;
                padding: 10px 15px;
                font-size: 13px;
            }
            QLineEdit:focus {
                border-color: #7c6af7;
                background: rgba(124,106,247,0.1);
            }
            QPushButton#closeBtn {
                background: transparent;
                border: none;
                color: #888;
                font-size: 16px;
                font-weight: bold;
                border-radius: 12px;
            }
            QPushButton#closeBtn:hover {
                background: rgba(255,255,255,0.1);
                color: #eee;
            }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 14)
        lay.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        title = QLabel("✦ Khoj AI")
        title.setStyleSheet("font-size: 16px; font-weight: 600; color: #a78bfa;")
        
        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("closeBtn")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.clicked.connect(self.close_requested.emit)
        
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(self.close_btn)
        lay.addLayout(hdr)

        # Chat display
        self.chat_display = QTextBrowser()
        self.chat_display.setOpenExternalLinks(True)
        lay.addWidget(self.chat_display, 1)

        # Input
        self.inp = QLineEdit()
        self.inp.setPlaceholderText("Ask Khoj AI...")
        self.inp.returnPressed.connect(self._send)
        lay.addWidget(self.inp)

        self._append_html("<div style='color:#a78bfa; font-weight:bold; margin-bottom:8px;'>Khoj AI</div><div style='color:#bbb;'>Hello! How can I help you today?</div>")

    def _append_html(self, html: str):
        self.chat_display.append(html + "<br>")

    def _send(self):
        text = self.inp.text().strip()
        if not text or self._worker is not None: return

        self.inp.clear()
        self._append_html(f"<div style='color:#eee; font-weight:bold; margin-bottom:4px;'>You</div><div style='color:#ddd;'>{text}</div>")
        self.history.append({"role": "user", "content": text})

        # Append loading placeholder
        self.chat_display.append("<div id='loading' style='color:#777; font-style:italic;'>Khoj AI is thinking...</div>")

        self.inp.setPlaceholderText("Thinking...")
        self.inp.setEnabled(False)

        self._worker = AIWorker(self.manager, list(self.history), self)
        self._worker.finished.connect(self._on_reply)
        self._worker.start()

    def _on_reply(self, reply: str):
        self._worker = None
        self.inp.setEnabled(True)
        self.inp.setPlaceholderText("Ask Khoj AI...")
        self.inp.setFocus()
        
        self.history.append({"role": "assistant", "content": reply})
        
        # We need to remove the "thinking..." placeholder. 
        # A simple hack: undo the last append (which was the loading text) and append the new text.
        cursor = self.chat_display.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.select(QTextCursor.BlockUnderCursor)
        cursor.removeSelectedText()
        cursor.deletePreviousChar()

        self._append_html(f"<div style='color:#a78bfa; font-weight:bold; margin-bottom:4px; margin-top:8px;'>Khoj AI</div><div style='color:#eee;'>{reply}</div>")
