"""Builds a standalone Khoj into ../builds/Khoj with PyInstaller (pip install pyinstaller).

With --setup it also makes ../builds/Khoj-Setup-<version>.exe, if Inno Setup is installed. --setup-only skips the first part.

A folder build rather than a single file: a one-file build would unpack all of Chromium
to a temporary folder on every start.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).resolve().parent
BUILDS = HERE.parent / "builds"


def build():
    PyInstaller.__main__.run([
        str(HERE / "run_khoj.py"),
        "--name=Khoj",
        "--windowed",
        "--noconfirm",
        "--clean",
        f"--icon={HERE / 'khoj/assets/brand/khoj.ico'}",
        f"--add-data={HERE / 'khoj/assets'}{os.pathsep}khoj/assets",
        *(["--collect-all=pythonnet", "--collect-all=clr_loader", "--hidden-import=clr"] if os.name == "nt" else []),      # for the Edge engine
        "--exclude-module=PyQt5",
        "--exclude-module=PyQt6",
        "--exclude-module=tkinter",
        f"--distpath={BUILDS}",
        f"--workpath={HERE / 'build'}",
        f"--specpath={HERE / 'build'}",
    ])


def shortcut():
    """Puts Khoj on the Windows desktop. It points at the build, so a rebuild updates it too."""
    if os.name != "nt":
        return
    exe = BUILDS / "Khoj/Khoj.exe"
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Khoj.lnk'));"
              "$s.TargetPath = $env:KHOJ_EXE; $s.IconLocation = $env:KHOJ_EXE + ',0'; $s.WorkingDirectory = Split-Path $env:KHOJ_EXE; $s.Description = 'Khoj Browser'; $s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, "KHOJ_EXE": str(exe)}, check=True)
    print("Khoj is on the desktop")


def setup():
    """The installer: asks for the drive and folder, adds shortcuts and an uninstaller."""
    from PIL import Image

    logo = Image.open(HERE / "khoj/assets/brand/khoj.png").convert("RGBA")
    (HERE / "build").mkdir(exist_ok=True)
    large = Image.new("RGB", (656, 1256), "#0b0b0c")
    big = logo.resize((560, 560))
    large.paste(big, (48, 230), big)
    word = Image.open(HERE / "khoj/assets/brand/khoj-word.png").convert("RGBA").resize((400, 178))
    large.paste(word, (128, 830), word)
    large.save(HERE / "build/wizard-large.png")
    logo.resize((256, 256)).save(HERE / "build/wizard-small.png")
    version = re.search(r'__version__ = "(.+)"', (HERE / "khoj/__init__.py").read_text("utf8"))[1]
    places = [Path(os.environ.get(root, "")) / sub / f"Inno Setup {n}/ISCC.exe" for n in (7, 6)
              for root, sub in (("LOCALAPPDATA", "Programs"), ("ProgramFiles", ""), ("ProgramFiles(x86)", ""))]
    iscc = next((p for p in places if p.is_file()), None)
    if not iscc:
        sys.exit("Inno Setup was not found: winget install JRSoftware.InnoSetup.7")
    subprocess.run([str(iscc), "/Qp", f"/DVersion={version}", str(HERE / "setup.iss")], check=True)
    print(f"Setup is in {BUILDS}")


if __name__ == "__main__":
    if "--setup-only" not in sys.argv:
        build()
        shortcut()
    if "--setup" in sys.argv or "--setup-only" in sys.argv:
        setup()
