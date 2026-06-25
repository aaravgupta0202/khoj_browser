"""
Khoj Browser — AI Sidebar Panel
=================================

A collapsible chat sidebar that lets the user interact with an AI assistant
directly inside the browser.  Messages are displayed in a ``QTextBrowser``
and inference runs on a background ``QThread`` so the UI never freezes.

Security note:
    User input and AI responses are **HTML-escaped** before rendering to
    prevent XSS/injection via crafted prompts.
"""

import html as _html  # stdlib HTML escaping

from PyQt5.QtWidgets import (  # type: ignore
    QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTextBrowser, QLineEdit,
)
from PyQt5.QtCore import QThread, pyqtSignal, Qt  # type: ignore
from PyQt5.QtGui import QTextCursor  # type: ignore

from core.ai_manager import AIManager


class AIWorker(QThread):
    """Background thread that calls ``AIManager.query()``.

    Emits ``finished(str)`` with the AI response (or error message)
    when the query completes.
    """

    finished = pyqtSignal(str)

    def __init__(self, manager: AIManager, history: list, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.history = history

    def run(self):
        """Execute the AI query (blocking).  Called automatically by Qt."""
        response = self.manager.query(self.history)
        self.finished.emit(response)


class AISidebar(QWidget):
    """Collapsible AI chat panel shown on the right side of the browser.

    Signals
    -------
    close_requested
        Emitted when the user clicks the ✕ button so the main window can
        hide the sidebar.
    """

    close_requested = pyqtSignal()

    def __init__(self, settings_manager, parent=None):
        super().__init__(parent)
        self.sm = settings_manager
        self.manager = AIManager(self.sm)
        self.history: list[dict] = []     # conversation messages
        self._worker: AIWorker = None     # reference to the active thread

        self.setMinimumWidth(320)
        self.setMaximumWidth(450)

        # ── Stylesheet ────────────────────────────────────────────────────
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

        # ── Layout ────────────────────────────────────────────────────────
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 14)
        lay.setSpacing(10)

        # Header with title and close button
        hdr = QHBoxLayout()
        title = QLabel("✦ Khoj AI")
        title.setStyleSheet(
            "font-size: 16px; font-weight: 600; color: #a78bfa;"
        )
        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("closeBtn")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.clicked.connect(self.close_requested.emit)
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(self.close_btn)
        lay.addLayout(hdr)

        # Chat display (HTML-rendered)
        self.chat_display = QTextBrowser()
        self.chat_display.setOpenExternalLinks(True)
        lay.addWidget(self.chat_display, 1)

        # Input field
        self.inp = QLineEdit()
        self.inp.setPlaceholderText("Ask Khoj AI...")
        self.inp.returnPressed.connect(self._send)
        lay.addWidget(self.inp)

        # Welcome message
        self._append_html(
            "<div style='color:#a78bfa; font-weight:bold; margin-bottom:8px;'>"
            "Khoj AI</div>"
            "<div style='color:#bbb;'>Hello! How can I help you today?</div>"
        )

    def prompt_ai(self, text: str):
        self.inp.setText(text)
        self._send()

    # ── Helpers ───────────────────────────────────────────────────────────

    def _append_html(self, html_str: str):
        """Append an HTML block to the chat display."""
        self.chat_display.append(html_str + "<br>")

    @staticmethod
    def _escape(text: str) -> str:
        """Escape a string for safe HTML rendering.

        Converts ``<``, ``>``, ``&``, ``"`` and ``'`` to their HTML entity
        equivalents, then replaces newlines with ``<br>`` for multi-line
        messages.
        """
        return _html.escape(text, quote=True).replace("\n", "<br>")

    # ── Send / receive ────────────────────────────────────────────────────

    def _send(self):
        """Send the user's message to the AI backend."""
        text = self.inp.text().strip()
        if not text or self._worker is not None:
            return

        self.inp.clear()

        # Display the user's message (escaped to prevent HTML injection)
        safe_text = self._escape(text)
        self._append_html(
            f"<div style='color:#eee; font-weight:bold; margin-bottom:4px;'>"
            f"You</div><div style='color:#ddd;'>{safe_text}</div>"
        )

        self.history.append({"role": "user", "content": text})

        # Show a "thinking" placeholder
        self.chat_display.append(
            "<div id='loading' style='color:#777; font-style:italic;'>"
            "Khoj AI is thinking…</div>"
        )

        self.inp.setPlaceholderText("Thinking…")
        self.inp.setEnabled(False)

        # Launch the AI query on a background thread
        self._worker = AIWorker(self.manager, list(self.history), self)
        self._worker.finished.connect(self._on_reply)
        self._worker.start()

    def _on_reply(self, reply: str):
        """Handle the AI response when the background thread finishes."""
        self._worker = None
        self.inp.setEnabled(True)
        self.inp.setPlaceholderText("Ask Khoj AI...")
        self.inp.setFocus()

        self.history.append({"role": "assistant", "content": reply})

        # Remove the "thinking…" placeholder by clearing the last block
        cursor = self.chat_display.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.select(QTextCursor.BlockUnderCursor)
        cursor.removeSelectedText()
        cursor.deletePreviousChar()

        # Display the AI reply (escaped to prevent HTML injection)
        safe_reply = self._escape(reply)
        self._append_html(
            f"<div style='color:#a78bfa; font-weight:bold; "
            f"margin-bottom:4px; margin-top:8px;'>Khoj AI</div>"
            f"<div style='color:#eee;'>{safe_reply}</div>"
        )
