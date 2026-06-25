"""
Khoj Browser — Download Manager (UI + Persistence)
=====================================================

Contains:
- ``DownloadItem`` — a single-download progress widget with cancel/open.
- ``DownloadRecord`` — a serialisable record for the download history file.
- ``DownloadsPanel`` — a dialog showing active downloads and history.

File-type icons are mapped via extension for a visual overview.

The panel persists download history to ``downloads.json`` inside the active
profile directory (up to 500 records).
"""

import os
import json
import datetime
from pathlib import Path

from PyQt5.QtWidgets import *          # type: ignore
from PyQt5.QtWebEngineWidgets import QWebEngineDownloadItem  # type: ignore
from PyQt5.QtCore import *             # type: ignore
from PyQt5.QtGui import *              # type: ignore


# ── Formatting helpers ────────────────────────────────────────────────────────

def _fmt_size(b: int) -> str:
    """Convert bytes to a human-readable file-size string."""
    if b < 1024:       return f"{b} B"
    if b < 1048576:    return f"{b / 1024:.1f} KB"
    if b < 1073741824: return f"{b / 1048576:.1f} MB"
    return f"{b / 1073741824:.2f} GB"


def _fmt_speed(bps: float) -> str:
    """Convert bytes-per-second to a human-readable speed string."""
    if bps < 1024:    return f"{bps:.0f} B/s"
    if bps < 1048576: return f"{bps / 1024:.0f} KB/s"
    return f"{bps / 1048576:.1f} MB/s"


# ── File-type → emoji icon mapping ────────────────────────────────────────────

EXT_ICON: dict[str, str] = {
    '.pdf': '📄', '.html': '🌐', '.htm': '🌐',
    '.png': '🖼', '.jpg': '🖼', '.jpeg': '🖼', '.gif': '🖼',
    '.webp': '🖼', '.svg': '🖼',
    '.mp4': '🎬', '.mkv': '🎬', '.mov': '🎬', '.avi': '🎬',
    '.mp3': '🎵', '.wav': '🎵', '.flac': '🎵',
    '.zip': '📦', '.tar': '📦', '.gz': '📦', '.7z': '📦', '.rar': '📦',
    '.py':  '🐍', '.js': '📜', '.ts': '📜', '.css': '🎨',
    '.exe': '⚙', '.dmg': '⚙', '.deb': '⚙', '.AppImage': '⚙',
}


# ══════════════════════════════════════════════════════════════════════════════
# DownloadItem — live progress widget for a single download
# ══════════════════════════════════════════════════════════════════════════════

class DownloadItem(QFrame):
    """Widget displaying the progress of a single ``QWebEngineDownloadItem``.

    Shows filename, progress bar, speed, and a cancel/open button.
    Transitions automatically from "downloading" → "complete"/"failed".
    """

    def __init__(self, dl: QWebEngineDownloadItem, parent=None):
        super().__init__(parent)
        self.dl       = dl
        self._done    = False
        self._t_start = QDateTime.currentMSecsSinceEpoch()
        self._last_b  = 0     # bytes received at last speed sample
        self._last_t  = self._t_start  # timestamp of last speed sample

        self.setObjectName("dlItem")
        self.setMinimumHeight(68)
        self.setCursor(Qt.ArrowCursor)

        # ── Layout ────────────────────────────────────────────────────────
        outer = QHBoxLayout(self)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(12)

        # File type icon (emoji based on extension)
        fname = os.path.basename(dl.path()) or "download"
        ext   = os.path.splitext(fname)[1].lower()
        ico   = EXT_ICON.get(ext, '📁')
        ico_lbl = QLabel(ico)
        ico_lbl.setFixedSize(36, 36)
        ico_lbl.setAlignment(Qt.AlignCenter)
        ico_lbl.setStyleSheet(
            "background:rgba(124,106,247,.12);border-radius:10px;font-size:18px;"
        )
        outer.addWidget(ico_lbl)

        # Info column: name, progress bar, status
        info = QVBoxLayout()
        info.setSpacing(3)

        self.name_lbl = QLabel(fname)
        self.name_lbl.setStyleSheet("color:#eee;font-size:13px;font-weight:500;")
        self.name_lbl.setMaximumWidth(340)

        self.prog_bar = QProgressBar()
        self.prog_bar.setFixedHeight(4)
        self.prog_bar.setTextVisible(False)
        self.prog_bar.setRange(0, 100)
        self.prog_bar.setStyleSheet("""
            QProgressBar           { background:#1e1e32; border-radius:2px; }
            QProgressBar::chunk   { background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                                      stop:0 #7c6af7,stop:1 #a78bfa); border-radius:2px; }
        """)

        self.status_lbl = QLabel("Starting…")
        self.status_lbl.setStyleSheet("color:#777;font-size:11px;")

        info.addWidget(self.name_lbl)
        info.addWidget(self.prog_bar)
        info.addWidget(self.status_lbl)
        outer.addLayout(info, 1)

        # Action button (Cancel → Open / Remove)
        self.action_btn = QPushButton("Cancel")
        self.action_btn.setFixedSize(80, 30)
        self.action_btn.setStyleSheet("""
            QPushButton { background:#252540;color:#bbb;border:none;border-radius:8px;font-size:12px; }
            QPushButton:hover { background:#32324e;color:#eee; }
        """)
        self.action_btn.clicked.connect(self._action)
        outer.addWidget(self.action_btn, alignment=Qt.AlignTop)

        self.setStyleSheet("""
            #dlItem { background:rgba(255,255,255,.03); border-radius:12px;
                      border:1px solid rgba(255,255,255,.06); }
        """)

        # ── Signals ───────────────────────────────────────────────────────
        dl.downloadProgress.connect(self._progress)
        dl.stateChanged.connect(self._state_changed)

        # Poll for completion (stateChanged sometimes fires late on some Qt versions)
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._poll_state)
        self._poll.start(500)

    # ── Progress & state ──────────────────────────────────────────────────

    def _progress(self, received: int, total: int):
        """Update the progress bar and speed display."""
        now = QDateTime.currentMSecsSinceEpoch()
        dt  = max(1, now - self._last_t)
        speed = (received - self._last_b) * 1000 / dt
        self._last_b, self._last_t = received, now

        if total > 0:
            pct = int(received * 100 / total)
            self.prog_bar.setValue(pct)
            self.status_lbl.setText(
                f"{_fmt_size(received)} / {_fmt_size(total)}  •  {_fmt_speed(speed)}"
            )
        else:
            self.prog_bar.setValue(0)
            self.status_lbl.setText(
                f"{_fmt_size(received)} downloaded  •  {_fmt_speed(speed)}"
            )

    def _state_changed(self, state):
        """Forwarded to the polling handler."""
        self._poll_state()

    def _poll_state(self):
        """Check the download state and update the UI accordingly."""
        if self._done:
            return
        state = self.dl.state()

        if state == QWebEngineDownloadItem.DownloadCompleted:
            self._done = True
            self._poll.stop()
            self.prog_bar.setValue(100)
            # Show the actual file size from disk
            path = self.dl.path()
            try:
                size = os.path.getsize(path)
                self.status_lbl.setText(f"Done  •  {_fmt_size(size)}")
            except Exception:
                self.status_lbl.setText("Download complete")
            self.status_lbl.setStyleSheet("color:#6aaa6a;font-size:11px;")
            self.action_btn.setText("Open")
            self.action_btn.setStyleSheet("""
                QPushButton { background:#7c6af7;color:#fff;border:none;border-radius:8px;font-size:12px; }
                QPushButton:hover { background:#8d7cf8; }
            """)

        elif state == QWebEngineDownloadItem.DownloadCancelled:
            self._done = True
            self._poll.stop()
            self.status_lbl.setText("Cancelled")
            self.status_lbl.setStyleSheet("color:#aa6666;font-size:11px;")
            self.action_btn.setText("Remove")

        elif state == QWebEngineDownloadItem.DownloadInterrupted:
            self._done = True
            self._poll.stop()
            self.status_lbl.setText("Failed — interrupted")
            self.status_lbl.setStyleSheet("color:#cc5555;font-size:11px;")
            self.action_btn.setText("Remove")

    def _action(self):
        """Handle the action button click — open file or cancel/remove."""
        if self._done:
            if self.dl.state() == QWebEngineDownloadItem.DownloadCompleted:
                QDesktopServices.openUrl(QUrl.fromLocalFile(self.dl.path()))
            else:
                self.setParent(None)
                self.deleteLater()
        else:
            self.dl.cancel()


# ══════════════════════════════════════════════════════════════════════════════
# DownloadRecord — serialisable history entry
# ══════════════════════════════════════════════════════════════════════════════

class DownloadRecord:
    """A saved record of a completed download for the history tab.

    Attributes
    ----------
    name : str  — filename
    path : str  — full path on disk
    size : int  — file size in bytes
    url  : str  — original download URL
    ts   : str  — ISO-8601 timestamp
    """

    def __init__(self, name: str, path: str, size: int, url: str, ts: str):
        self.name = name
        self.path = path
        self.size = size
        self.url  = url
        self.ts   = ts

    def to_dict(self) -> dict:
        """Serialise to a JSON-friendly dict."""
        return {
            'name': self.name, 'path': self.path,
            'size': self.size, 'url': self.url, 'ts': self.ts,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "DownloadRecord":
        """Deserialise from a dict."""
        return cls(d['name'], d['path'], d.get('size', 0),
                   d.get('url', ''), d.get('ts', ''))


# ══════════════════════════════════════════════════════════════════════════════
# DownloadsPanel — dialog with Active and History tabs
# ══════════════════════════════════════════════════════════════════════════════

class DownloadsPanel(QDialog):
    """Dialog showing active downloads and a persisted download history.

    Parameters
    ----------
    active_downloads : list[QWebEngineDownloadItem]
        Currently active download items to display.
    history_file : Path, optional
        Path to the JSON file for persisting download history.
    parent : QWidget, optional
        Parent widget.
    """

    def __init__(self, active_downloads, history_file: Path = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Downloads")
        self.resize(560, 560)
        self._hist_file  = history_file
        self._hist_items = self._load_hist()

        # ── Stylesheet ────────────────────────────────────────────────────
        self.setStyleSheet("""
            QDialog { background:#0d0d1a; color:#ddd; }
            QScrollArea { background:transparent; border:none; }
            QTabWidget::pane { border:none; background:#0d0d1a; }
            QTabBar::tab {
                background:#13131f;color:#666;padding:8px 18px;
                border-radius:8px 8px 0 0;font-size:13px;
            }
            QTabBar::tab:selected { background:#0d0d1a;color:#eee; }
            QPushButton {
                background:#1e1e30;color:#bbb;border:none;
                border-radius:9px;padding:8px 18px;font-size:13px;
            }
            QPushButton:hover { background:#28283e;color:#eee; }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        t = QLabel("Downloads")
        t.setStyleSheet("font-size:20px;font-weight:600;color:#eee;")
        hdr.addWidget(t)
        hdr.addStretch()
        clr = QPushButton("Clear Completed")
        clr.setStyleSheet(
            "background:#1a1a28;color:#999;border:none;"
            "border-radius:8px;padding:7px 14px;font-size:12px;"
        )
        clr.clicked.connect(self._clear_completed)
        hdr.addWidget(clr)
        lay.addLayout(hdr)

        # Tabs: Active | History
        tabs = QTabWidget()
        lay.addWidget(tabs)

        # Active tab
        active_w = QWidget()
        active_lay = QVBoxLayout(active_w)
        active_lay.setContentsMargins(0, 0, 0, 0)
        active_lay.setSpacing(0)
        scroll_a = QScrollArea()
        scroll_a.setWidgetResizable(True)
        self.active_container = QWidget()
        self.active_vbox = QVBoxLayout(self.active_container)
        self.active_vbox.setSpacing(6)
        self.active_vbox.setContentsMargins(0, 4, 0, 4)
        self.active_vbox.addStretch()
        scroll_a.setWidget(self.active_container)
        active_lay.addWidget(scroll_a)
        tabs.addTab(active_w, "Active")

        # History tab
        hist_w = QWidget()
        hist_lay = QVBoxLayout(hist_w)
        hist_lay.setContentsMargins(0, 0, 0, 0)
        scroll_h = QScrollArea()
        scroll_h.setWidgetResizable(True)
        self.hist_container = QWidget()
        self.hist_vbox = QVBoxLayout(self.hist_container)
        self.hist_vbox.setSpacing(6)
        self.hist_vbox.setContentsMargins(0, 4, 0, 4)
        self.hist_vbox.addStretch()
        scroll_h.setWidget(self.hist_container)
        hist_lay.addWidget(scroll_h)
        tabs.addTab(hist_w, "History")

        # Populate
        self._active_items: list[DownloadItem] = []
        for dl in active_downloads:
            self.add_download(dl)
        self._render_hist()

    # ── Active downloads ──────────────────────────────────────────────────

    def add_download(self, dl: QWebEngineDownloadItem):
        """Add a download widget to the active tab."""
        item = DownloadItem(dl, self.active_container)
        self.active_vbox.insertWidget(self.active_vbox.count() - 1, item)
        self._active_items.append(item)
        # Record in history when finished
        dl.finished.connect(lambda _dl=dl: self._record(_dl))

    def _record(self, dl: QWebEngineDownloadItem):
        """Save a completed download to the history file."""
        if dl.state() != QWebEngineDownloadItem.DownloadCompleted:
            return
        try:
            size = os.path.getsize(dl.path())
        except Exception:
            size = 0
        rec = DownloadRecord(
            os.path.basename(dl.path()), dl.path(), size,
            dl.url().toString(), datetime.datetime.now().isoformat(),
        )
        self._hist_items.insert(0, rec)
        self._save_hist()
        self._render_hist()

    def _clear_completed(self):
        """Remove all completed download widgets from the active tab."""
        for item in list(self._active_items):
            if item._done:
                item.setParent(None)
                item.deleteLater()
                self._active_items.remove(item)

    # ── History ───────────────────────────────────────────────────────────

    def _render_hist(self):
        """Rebuild the history tab from the saved records."""
        # Clear existing widgets (keep the stretch at the end)
        while self.hist_vbox.count() > 1:
            item = self.hist_vbox.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for rec in self._hist_items[:100]:
            card = QFrame()
            card.setStyleSheet(
                "QFrame{background:rgba(255,255,255,.03);"
                "border-radius:10px;border:1px solid rgba(255,255,255,.05);}"
            )
            card_lay = QHBoxLayout(card)
            card_lay.setContentsMargins(12, 8, 12, 8)
            card_lay.setSpacing(10)

            ext = os.path.splitext(rec.name)[1].lower()
            ico_c = QLabel(EXT_ICON.get(ext, '📁'))
            ico_c.setFixedSize(32, 32)
            ico_c.setAlignment(Qt.AlignCenter)
            ico_c.setStyleSheet(
                "background:rgba(124,106,247,.1);border-radius:8px;font-size:16px;"
            )
            card_lay.addWidget(ico_c)

            txt = QVBoxLayout()
            txt.setSpacing(2)
            n = QLabel(rec.name)
            n.setStyleSheet("color:#eee;font-size:13px;font-weight:500;")
            n.setMaximumWidth(320)
            s = QLabel(
                f"{_fmt_size(rec.size)}  •  {rec.ts[:16].replace('T', ' ')}"
            )
            s.setStyleSheet("color:#555;font-size:11px;")
            txt.addWidget(n)
            txt.addWidget(s)
            card_lay.addLayout(txt, 1)

            open_btn = QPushButton("Open")
            open_btn.setFixedSize(60, 28)
            open_btn.setStyleSheet(
                "background:#7c6af7;color:#fff;border:none;"
                "border-radius:7px;font-size:11px;"
            )
            open_btn.clicked.connect(
                lambda _, p=rec.path: QDesktopServices.openUrl(
                    QUrl.fromLocalFile(p)
                )
            )
            card_lay.addWidget(open_btn)
            self.hist_vbox.insertWidget(self.hist_vbox.count() - 1, card)

    def _load_hist(self) -> list[DownloadRecord]:
        """Load download history from disk."""
        if self._hist_file and self._hist_file.exists():
            try:
                return [
                    DownloadRecord.from_dict(d)
                    for d in json.loads(self._hist_file.read_text())
                ]
            except Exception:
                pass
        return []

    def _save_hist(self):
        """Persist download history to disk (max 500 records)."""
        if self._hist_file:
            try:
                self._hist_file.write_text(
                    json.dumps(
                        [r.to_dict() for r in self._hist_items[:500]],
                        indent=2,
                    )
                )
            except Exception:
                pass
