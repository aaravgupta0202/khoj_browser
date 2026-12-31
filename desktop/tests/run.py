"""Runs every end-to-end suite side by side. Needs a desktop session and a network connection."""
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tidy import tidy

HERE = Path(__file__).resolve().parent
began = time.time()


def run(file):
    """Four at a time: more browsers at once than that starve each other, and checks then fail for no reason."""
    p = subprocess.Popen([sys.executable, str(file)], cwd=HERE.parent, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    try:
        out, _ = p.communicate(timeout=150)
    except subprocess.TimeoutExpired:
        p.kill()
        out = p.communicate()[0] + "\nFAIL  timed out"
    return file.name, p, out


bad = 0
for name, p, out in ThreadPoolExecutor(4).map(run, sorted(HERE.glob("e2e_*.py"))):
    lines = [x for x in out.splitlines() if x.startswith(("FAIL", "Traceback"))]
    failed = bool(p.returncode or lines)
    bad += failed
    print(f"{'FAIL' if failed else 'ok  '}  {name}  {sum(x.startswith('ok ') for x in out.splitlines())} checks passed")
    if failed:
        print("\n".join("      " + x for x in (lines or out.splitlines()[-15:])))
time.sleep(2)       # the last browser processes let go of their files
tidy(0)
print(f"{time.time() - began:.0f}s")
sys.exit(bool(bad))
