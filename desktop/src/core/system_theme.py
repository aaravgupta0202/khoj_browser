"""Detect OS dark/light mode preference."""
import sys, os

def is_system_dark() -> bool:
    """Return True if the OS is in dark mode."""
    try:
        if sys.platform == "win32":
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            winreg.CloseKey(key)
            return val == 0   # 0 = dark, 1 = light

        elif sys.platform == "darwin":
            import subprocess
            r = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True, text=True)
            return "Dark" in r.stdout

        else:  # Linux / other
            # Try XDG / GTK approach
            gtk = os.environ.get("GTK_THEME", "")
            if "dark" in gtk.lower():
                return True
            # Try gsettings (GNOME)
            try:
                import subprocess
                r = subprocess.run(
                    ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                    capture_output=True, text=True, timeout=2)
                return "dark" in r.stdout.lower()
            except Exception:
                pass
            # Try KDE
            try:
                cfg = os.path.expanduser("~/.config/kdeglobals")
                if os.path.exists(cfg):
                    content = open(cfg).read()
                    if "ColorScheme=Breeze" in content or "Dark" in content:
                        return True
            except Exception:
                pass
            return True  # default to dark for Arc

    except Exception:
        return True  # safe default
