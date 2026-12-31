"""Deletes the temporary browser profiles that test runs leave behind. Each one holds about 45 MB."""
import shutil
import tempfile
import time
from pathlib import Path

NAMES = ("khoj-test-", "khoj-restart-", "khoj-ext-src-")
KEEP = "khoj-test-lists"        # the filter lists, kept so that they are downloaded once a day


def tidy(older_than=600):
    """The age keeps clear of suites that are still running side by side."""
    for d in Path(tempfile.gettempdir()).glob("khoj-*"):
        try:
            if d.is_dir() and d.name.startswith(NAMES) and d.name != KEEP and time.time() - d.stat().st_ctime > older_than:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
