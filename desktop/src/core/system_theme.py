"""
Khoj Browser — System Theme Detection
=======================================

Cross-platform utility to detect whether the operating system is in
dark mode.  Supports Windows, macOS, and Linux (GNOME / KDE / GTK).

Used by ``main.py`` to inject the correct ``color-scheme`` meta tag into
web pages so that sites like Google automatically render in their dark
theme when the OS is dark.
"""

import sys
import os


def is_system_dark() -> bool:
    """Return ``True`` if the operating system is using a dark theme.

    Detection strategies (tried in order):

    - **Windows** — reads the ``AppsUseLightTheme`` registry value.
    - **macOS** — runs ``defaults read -g AppleInterfaceStyle``.
    - **Linux** — checks ``$GTK_THEME``, ``gsettings`` (GNOME), and
      ``~/.config/kdeglobals`` (KDE).
    - **Fallback** — returns ``True`` (dark) since Khoj itself is dark-themed.
    """
    try:
        if sys.platform == "win32":
            # Windows 10+ stores the theme preference in the registry
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            winreg.CloseKey(key)
            return val == 0  # 0 = dark, 1 = light

        elif sys.platform == "darwin":
            # macOS: "Dark" is returned when dark mode is active
            import subprocess
            r = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True, text=True,
            )
            return "Dark" in r.stdout

        else:
            # ── Linux / other ─────────────────────────────────────────────
            # 1. Check GTK_THEME environment variable
            gtk = os.environ.get("GTK_THEME", "")
            if "dark" in gtk.lower():
                return True

            # 2. Try gsettings (GNOME)
            try:
                import subprocess
                r = subprocess.run(
                    ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                    capture_output=True, text=True, timeout=2,
                )
                return "dark" in r.stdout.lower()
            except Exception:
                pass

            # 3. Try KDE's kdeglobals
            try:
                cfg = os.path.expanduser("~/.config/kdeglobals")
                if os.path.exists(cfg):
                    content = open(cfg).read()
                    if "ColorScheme=Breeze" in content or "Dark" in content:
                        return True
            except Exception:
                pass

            # Default to dark since Khoj is a dark-themed browser
            return True

    except Exception:
        return True  # safe default
