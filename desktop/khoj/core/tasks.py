"""Run blocking work on background threads and deliver the result on the GUI thread.

One Qt object carries every result and lives as long as the program. Qt objects made for each job would be destroyed by
whichever thread lets go of them last, which now and then froze or crashed the app.
"""
import threading
from collections import deque
from queue import SimpleQueue

from PySide6.QtCore import QObject, Qt, Signal, Slot

class _Post(QObject):
    arrived = Signal()

    def __init__(self):
        super().__init__()
        self.arrived.connect(self.deliver, Qt.ConnectionType.QueuedConnection)

    @Slot()
    def deliver(self):
        callback, result, error = _done.popleft()       # one signal per result, so there is always one waiting
        callback(result, error)


class _Lane:
    """A queue with its own threads, started as they are needed."""
    def __init__(self, workers):
        self.workers, self.threads, self.pending = workers, 0, 0
        self.jobs, self.lock = SimpleQueue(), threading.Lock()

    def add(self, job):
        with self.lock:
            self.pending += 1
            more = self.pending > self.threads and self.threads < self.workers
            self.threads += more
        self.jobs.put(job)
        if more:
            threading.Thread(target=self.work, name="khoj-work", daemon=True).start()

    def work(self):
        while True:
            fn, callback = self.jobs.get()
            try:
                result, error = fn(), None
            except Exception as e:
                result, error = None, e
            with self.lock:
                self.pending -= 1
            _done.append((callback, result, error))
            fn = callback = result = error = None       # keep nothing alive while waiting for the next job
            try:
                _post.arrived.emit()
            except RuntimeError:
                return          # the app is shutting down


_done, _post = deque(), None
_usual, _quiet = _Lane(16), _Lane(2)


def run(fn, callback, quiet=False):
    """callback(result, error) is called on the GUI thread. Quiet jobs, which nobody waits for, run two at a time."""
    global _post
    if _post is None:
        _post = _Post()
    (_quiet if quiet else _usual).add((fn, callback))


class Later:
    """A value that arrives after the call returns."""
    def __init__(self):
        self._cb, self._out = None, None

    def resolve(self, result=None, error=None):
        self._out = (result, error)
        if self._cb:
            self._cb(result, error)

    def then(self, cb):
        self._cb = cb
        if self._out:
            cb(*self._out)

    @classmethod
    def thread(cls, fn):
        later = cls()
        run(fn, later.resolve)
        return later
