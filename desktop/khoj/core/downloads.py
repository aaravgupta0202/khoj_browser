"""Download tracking on top of Qt WebEngine's download requests."""
import os
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest as Req
from PySide6.QtWidgets import QFileDialog

from .guard import RISKY, ascii_host

def is_risky(name):
    return Path(name.rstrip(". ")).suffix.lower() in RISKY       # Windows ignores dots and spaces at the end


def unique(path: Path) -> Path:
    n, out = 1, path
    while out.exists() or out.with_name(out.name + ".crdownload").exists():
        out = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return out


class Downloads(QObject):
    changed = Signal()
    started = Signal(str)
    risky = Signal(int, str, str)   # id, file name, site
    finished = Signal(str, str)     # state, file name

    def __init__(self, store, settings):
        super().__init__()
        self.store, self.settings = store, settings
        self.live = {}              # id -> dict
        self._next_private = -1
        store.run("UPDATE downloads SET state='interrupted', error='Khoj was closed' WHERE state='active'")

    def accept(self, req, private=False):
        if req.isSavePageDownload():
            req.accept()
            target = Path(req.downloadDirectory()) / req.downloadFileName()
        else:
            folder = Path(self.settings["downloads.dir"])
            target = unique(folder / Path(req.suggestedFileName() or "download").name)
            if self.settings["downloads.ask"]:
                chosen, _ = QFileDialog.getSaveFileName(None, "Save file", str(target))
                if not chosen:
                    req.cancel()
                    return
                target = Path(chosen)
            target.parent.mkdir(parents=True, exist_ok=True)
            req.setDownloadDirectory(str(target.parent))
            req.setDownloadFileName(target.name)
        if private:
            did, self._next_private = self._next_private, self._next_private - 1
        else:
            did = self.store.run("INSERT INTO downloads(url,path,mime,size,state,started) VALUES(?,?,?,?,?,?)",
                                 req.url().toString(), str(target), req.mimeType(), req.totalBytes(),
                                 "active", time.time()).lastrowid
        self.live[did] = {"req": req, "path": str(target), "private": private, "mark": (time.time(), 0), "speed": 0.0,
                          "url": req.url().toString(), "started": time.time(), "mime": req.mimeType()}
        req.receivedBytesChanged.connect(lambda: self._progress(did))
        req.isPausedChanged.connect(self.changed)
        req.stateChanged.connect(lambda state: self._state(did, state))
        if not req.isSavePageDownload():
            req.accept()
            if is_risky(target.name):       # held back until the user says yes
                req.pause()
                self.live[did]["held"] = True
                self.risky.emit(did, target.name, ascii_host(req.url()))
        self.started.emit(target.name)
        self.changed.emit()

    def decide(self, did, keep):
        d = self.live.get(did)
        if d:
            d["held"] = False
            d["req"].resume() if keep else d["req"].cancel()
        elif not keep:          # a small file can arrive before the pause takes effect
            row = self.store.one("SELECT path FROM downloads WHERE id=?", did)
            if row:
                Path(row["path"]).unlink(missing_ok=True)
                self.store.run("UPDATE downloads SET state='cancelled' WHERE id=?", did)
        self.changed.emit()

    def _progress(self, did):
        d = self.live.get(did)
        if not d:
            return
        now, got = time.time(), d["req"].receivedBytes()
        t0, b0 = d["mark"]
        if now - t0 >= 0.5:
            speed = (got - b0) / (now - t0)
            d["speed"] = speed if not d["speed"] else d["speed"] * 0.6 + speed * 0.4
            d["mark"] = (now, got)
            self.changed.emit()

    def _state(self, did, state):
        S = Req.DownloadState
        names = {S.DownloadCompleted: "done", S.DownloadCancelled: "cancelled", S.DownloadInterrupted: "interrupted"}
        if state not in names or did not in self.live:
            return
        d = self.live.pop(did)
        req, name = d["req"], names[state]
        if not d["private"]:
            self.store.run("UPDATE downloads SET state=?, error=?, size=?, finished=? WHERE id=?", name,
                           req.interruptReasonString() if name == "interrupted" else "",
                           max(req.totalBytes(), req.receivedBytes()), time.time(), did)
        self.finished.emit(name, Path(d["path"]).name)
        self.changed.emit()

    def progress(self):
        """Overall fraction for the toolbar button, or None when idle."""
        got = total = 0
        for d in self.live.values():
            if d["req"].totalBytes() > 0:
                got += d["req"].receivedBytes()
                total += d["req"].totalBytes()
        return (got / total if total else 0) if self.live else None

    def list(self, q=""):
        out = []
        for did, d in self.live.items():
            r = d["req"]
            left = r.totalBytes() - r.receivedBytes()
            out.append({"id": did, "url": d["url"], "path": d["path"], "mime": d["mime"], "state": "active",
                        "paused": r.isPaused(), "got": r.receivedBytes(), "size": r.totalBytes(), "speed": d["speed"],
                        "eta": left / d["speed"] if d["speed"] > 0 and r.totalBytes() > 0 else None,
                        "started": d["started"]})
        out += self.store.rows("SELECT * FROM downloads WHERE state!='active' ORDER BY started DESC LIMIT 500")
        for d in out:
            p = Path(d["path"])
            d["name"], d["folder"] = p.name, str(p.parent)
            d["risky"] = is_risky(p.name)
            d["exists"] = d["state"] == "active" or p.exists()
        return [d for d in out if q.lower() in d["name"].lower() or q.lower() in d["url"].lower()]

    def action(self, did, what):
        live = self.live.get(did)
        if live:
            {"pause": live["req"].pause, "resume": live["req"].resume, "cancel": live["req"].cancel}[what]()
            return
        row = self.store.one("SELECT * FROM downloads WHERE id=?", did)
        if not row:
            return
        path = Path(row["path"])
        if what == "open" and path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        elif what == "folder":
            show_in_folder(path)
        elif what == "remove":
            self.store.run("DELETE FROM downloads WHERE id=?", did)
            self.changed.emit()

    def clear(self):
        self.store.run("DELETE FROM downloads WHERE state!='active'")
        self.changed.emit()


def show_in_folder(path):
    if sys.platform == "win32" and path.exists():
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
    elif sys.platform == "darwin" and path.exists():
        subprocess.Popen(["open", "-R", str(path)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
