"""Starts Khoj. PyInstaller uses this as its entry point; `python -m khoj` does the same."""
from khoj.app import main

if __name__ == "__main__":
    raise SystemExit(main())
