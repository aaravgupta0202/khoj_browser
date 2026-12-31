"""Runs model files (GGUF) with the user's own copy of llama.cpp.

The model program starts with the first question and stops a few minutes after the last one, so an idle assistant
takes no memory. It listens on this computer only, behind a password made up for each run. Nothing is ever started
from a drive just because it is plugged in: the user picks the folder, and the program must still be the one picked.
"""
import ctypes
import hashlib
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import requests

EXE = "llama-server.exe" if sys.platform == "win32" else "llama-server"
WORDS = {"it": "", "instruct": "", "gguf": "", "chat": "", "llama": "Llama", "qwen": "Qwen", "deepseek": "DeepSeek", "phi": "Phi", "gemma": "Gemma"}


def nice_name(file):
    """'Qwen2.5-3B-Instruct-Q4_K_M.gguf' -> 'Qwen2.5 3B'"""
    stem = re.sub(r"[-._](i?q\d\w*|f16|f32|bf16|fp16)$", "", Path(file).stem, flags=re.I)
    words = [WORDS.get(w.lower(), w.upper() if re.fullmatch(r"[\d.]+b", w, re.I) else w[:1].upper() + w[1:]) for w in re.split(r"[-_ ]+", stem)]
    return " ".join(w for w in words if w) or stem


def list_models(folder):
    """Chat models in a folder and the folders inside it, smallest first."""
    root = Path(folder) if folder else None
    if not root or not root.is_dir():
        return []
    files = {p for pattern in ("*.gguf", "*/*.gguf", "*/*/*.gguf") for p in root.glob(pattern)}
    out = []
    for p in files:
        # helpers for pictures, search models, and all but the first part of a split file cannot chat
        if re.search(r"mmproj|embed|rerank|bge-|(?!00001)\d{5}-of-\d{5}", p.name, re.I):
            continue
        size = sum(q.stat().st_size for q in p.parent.glob(re.sub(r"00001(-of-\d{5})", r"*\1", p.name))) if "-of-" in p.name else p.stat().st_size
        if size > 50 * 2 ** 20:
            out.append({"id": p.relative_to(root).as_posix(), "name": nice_name(p), "size": size})
    return sorted(out, key=lambda m: m["size"])


def find_server(folder):
    """llama.cpp in, or right beside, the models folder; otherwise one that is installed."""
    root = Path(folder)
    for base in (root, root.parent):
        for place in (base, base / "llama.cpp", base / "llama.cpp/build/bin/Release", base / "llama.cpp/build/bin", base / "bin"):
            if (place / EXE).is_file():
                return str(place / EXE)
    return shutil.which("llama-server") or ""


def find_folder():
    """The usual places that hold models, on every drive."""
    home = Path.home()
    places = [home / "models", home / ".lmstudio/models", home / ".cache/lm-studio/models", home / "Downloads"]
    if sys.platform == "win32":
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        drives = [Path(f"{chr(65 + i)}:/") for i in range(2, 26) if mask >> i & 1 and ctypes.windll.kernel32.GetDriveTypeW(f"{chr(65 + i)}:\\") in (2, 3)]
        places = [d / "models" for d in drives] + places
    else:
        places += [p / "models" for root in ("/Volumes", "/media", "/mnt") for p in Path(root).glob("*")]
    found = []
    for p in places:
        try:
            found.append((bool(find_server(p)), len(list_models(p)), str(p)))
        except OSError:         # an empty card reader, or no permission
            continue
    best = max(found, default=(False, 0, ""), key=lambda x: x[:2])
    return best[2] if best[1] else ""


def fingerprint(server):
    """Changes when the program or the libraries beside it are swapped."""
    path = Path(server)
    h = hashlib.sha256(path.read_bytes())
    for lib in sorted(path.parent.glob("*.dll")) + sorted(path.parent.glob("*.so*")) + sorted(path.parent.glob("*.dylib")):
        h.update(f"{lib.name}:{lib.stat().st_size};".encode())
        if lib.stat().st_size < 20 * 2 ** 20:       # the graphics libraries are huge and on a slow drive
            h.update(lib.read_bytes())
    return h.hexdigest()


def graphics_memory(server):
    """Bytes on the largest graphics card llama.cpp can use, or 0."""
    try:
        out = subprocess.run([server, "--list-devices"], capture_output=True, text=True, errors="replace", timeout=40, creationflags=_quiet()).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    return max((int(m) for m in re.findall(r"\((\d+) MiB,", out)), default=0) * 2 ** 20


def recommend(models, memory):
    """The largest chat model that fits on the graphics card with room to work, or a small one when there is no card."""
    room = memory * 0.72 if memory else 2.2e9
    plain = [m for m in models if not re.search(r"vl\b|vl-|vision|coder|r1", m["id"], re.I)] or models
    fits = [m for m in plain if m["size"] <= room]
    return (fits[-1] if fits else plain[0])["id"] if plain else ""


def _quiet():
    return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


class LocalModels:
    IDLE = 5 * 60

    def __init__(self, settings):
        self.settings = settings
        self.lock = threading.RLock()
        self.process, self.running, self.base, self.key = None, None, "", ""
        self.busy, self.state = 0, "off"                # off | loading | ready
        self.used, self._job, self._closed = 0.0, None, False
        self._log = deque(maxlen=60)

    def models(self):
        return list_models(self.settings["ai.folder"])

    def set_up(self, folder):
        """Everything needed to use a folder the user has chosen. Slow: run it in a thread."""
        models, server = list_models(folder), find_server(folder)
        if not models:
            raise ValueError("There are no chat models (.gguf files) in that folder")
        if not server:
            raise ValueError(f"{len(models)} models found, but not llama.cpp, the program that runs them. Put its folder next to the models, named “llama.cpp”")
        self.stop()
        return {"ai.folder": str(folder), "ai.server": server, "ai.server_print": fingerprint(server),
                "ai.model": recommend(models, graphics_memory(server)), "ai.base": "", "ai.provider": "local"}

    # the model program -----------------------------------------------------------------------------------
    def acquire(self, stopped=lambda: False):
        """Address and password of a server running the chosen model, started if need be. Pair with `release`."""
        with self.lock:
            want = (self.settings["ai.folder"], self.settings["ai.model"], self.settings["ai.context"])
            if not (self.process and self.process.poll() is None and self.running == want):
                self._stop()
                self._start(want, stopped)
            self.busy += 1
            self.used = time.time()
            return self.base, self.key

    def release(self):
        with self.lock:
            self.busy = max(0, self.busy - 1)
            self.used = time.time()

    def _start(self, want, stopped):
        folder, model, context = want
        file, server = Path(folder) / model, self.settings["ai.server"]
        if not folder or not model:
            raise ValueError("Choose a model first")
        if not file.is_file() or not Path(server).is_file():
            raise ValueError(f"{nice_name(model)} is not there. If it is on a USB drive, plug the drive in and try again")
        if fingerprint(server) != self.settings["ai.server_print"]:
            raise ValueError("The program that runs your models has changed since you set it up. If you updated it yourself, choose the folder again in Settings, Assistant")
        self.state = "loading"
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.base, self.key = f"http://127.0.0.1:{port}/v1", secrets.token_urlsafe(24)
        args = self._command(server, str(file), port, context)
        self._log.clear()
        try:
            self.process = subprocess.Popen(args, cwd=Path(server).parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                            env={**os.environ, "LLAMA_API_KEY": self.key}, creationflags=_quiet())
            self._tie(self.process)
            threading.Thread(target=self._read, args=(self.process,), daemon=True).start()
            ends = time.time() + 240            # a slow USB stick needs a while
            while True:
                if self._closed or stopped():
                    raise InterruptedError
                if self.process.poll() is not None:
                    raise RuntimeError(self._reason())
                try:
                    if requests.get(f"http://127.0.0.1:{port}/health", timeout=2).ok:
                        break
                except requests.RequestException:
                    pass
                if time.time() > ends:
                    raise RuntimeError("The model took more than four minutes to load")
                time.sleep(0.15)
        except BaseException:
            self._stop()
            raise
        self.running, self.state = want, "ready"
        threading.Thread(target=self._watch, args=(self.process,), daemon=True).start()

    @staticmethod
    def _command(server, file, port, context):
        # One conversation, a compact context, and no second copy of the model in ordinary memory.
        return [server, "-m", file, "--host", "127.0.0.1", "--port", str(port), "-c", str(context), "-np", "1", "--cache-ram", "0",
                "--fit-target", "256", "-ctk", "q8_0", "-ctv", "q8_0", "--no-mmap", "--no-webui"]

    def warm(self):
        """Load the model now, because a question is being typed."""
        try:
            self.acquire()
            self.release()
        except Exception:       # the question itself will report it
            pass

    def _read(self, process):
        for line in process.stderr:
            self._log.append(line.decode("utf8", "replace").strip())

    def _reason(self):
        text = "\n".join(self._log)
        if re.search(r"out of memory|failed to allocate|unable to allocate|bad_alloc", text, re.I):
            return "There is not enough free memory for this model. Choose a smaller one, or close other programs"
        if "unknown model architecture" in text:
            return "Your copy of llama.cpp is too old for this model"
        last = next((x for x in reversed(self._log) if re.search("error|fail|invalid", x, re.I)), "")
        return f"The model could not start. {last[:200]}".strip()

    def _watch(self, process):
        while process.poll() is None:
            time.sleep(2)
            with self.lock:
                if self.process is not process:
                    return
                if not self.busy and time.time() - self.used > self.IDLE:
                    self._stop()
        with self.lock:
            if self.process is process:
                self._stop()

    def stop(self):
        with self.lock:
            self._stop()

    def close(self):
        """Khoj is quitting. Does not wait for a model that is still loading."""
        self._closed = True
        p = self.process
        if p and p.poll() is None:
            p.kill()

    def _stop(self):
        p, self.process, self.running, self.state = self.process, None, None, "off"
        if p and p.poll() is None:
            p.kill()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                pass

    def _tie(self, process):
        """Windows ends the model program together with Khoj, even if Khoj crashes."""
        if sys.platform != "win32":
            return
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        if not self._job:
            # JOBOBJECT_EXTENDED_LIMIT_INFORMATION; LimitFlags is at byte 16, and 0x2000 is KILL_ON_JOB_CLOSE
            info = ctypes.create_string_buffer(144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112)
            ctypes.c_uint32.from_buffer(info, 16).value = 0x2000
            self._job = k.CreateJobObjectW(None, None)
            k.SetInformationJobObject(self._job, 9, info, len(info))
        k.AssignProcessToJobObject(self._job, int(process._handle))
