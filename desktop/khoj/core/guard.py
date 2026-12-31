"""Checks on things a hostile page controls: names it shows, places it reaches, programs it wants to start."""
import html
import ipaddress

from PySide6.QtCore import QUrl

# Handlers with a record of running commands or leaking logins when a page opens them. Never started from the web.
UNSAFE_SCHEMES = {"ms-msdt", "search-ms", "search", "ms-officecmd", "ms-cxh", "ms-cxh-full", "shell", "file", "ms-appinstaller", "ms-search",
                  "vbscript", "javascript", "data", "jar", "res", "mk", "hcp", "ldap", "telnet", "wscript", "ms-windows-search",
                  "ms-word", "ms-excel", "ms-powerpoint", "ms-access", "ms-visio", "ms-project", "ms-publisher", "ms-infopath", "ms-spd"}
OURS = {"http", "https", "ws", "wss", "khoj", "khojstub", "about", "blob", "data", "view-source", "chrome", "chrome-extension", "file",
        "filesystem", "javascript", "devtools", "qrc", ""}
RISKY = {".exe", ".msi", ".msix", ".appx", ".appinstaller", ".bat", ".cmd", ".com", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh",
         ".jar", ".scr", ".pif", ".cpl", ".lnk", ".url", ".reg", ".hta", ".msc", ".gadget", ".application", ".iso", ".img", ".vhd", ".vhdx",
         ".library-ms", ".search-ms", ".scf", ".chm", ".xll", ".dll", ".sys", ".dmg", ".pkg", ".deb", ".rpm", ".sh", ".command"}


def ascii_host(url):
    """The host as DNS sees it. Look-alike letters show up as xn--, so apple.com spelled in Cyrillic cannot pass for the real one."""
    host = (url if isinstance(url, QUrl) else QUrl(url)).host()
    return host if host.isascii() else bytes(QUrl.toAce(host)).decode() or host


def short(text, n):
    """At most n characters, with an ellipsis if some are missing."""
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def plain(text):
    """For tooltips, which would otherwise run a page's title as HTML and could fetch files from a stranger's server."""
    return f"<span>{html.escape(text)}</span>"


def honest(url):
    """An address as it should be shown: no user:password@ in front, which makes evil.example look like another site,
    and no look-alike letters in the host."""
    q = QUrl(url)
    if q.userInfo() or not q.host().isascii():
        shown = f"{q.scheme()}://{ascii_host(q)}{f':{q.port()}' if q.port() != -1 else ''}"
        return shown + url.split("://", 1)[-1].partition("/")[1] + url.split("://", 1)[-1].partition("/")[2]
    return url


def is_home(host):
    """True for this computer and the local network."""
    host = host.strip("[]").rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".lan", ".internal", ".home.arpa")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host and ":" not in host and bool(host)
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified


def reaches_home(page_host, host):
    """A public website asking for something on this computer or the home network, such as a router's settings page."""
    return bool(page_host) and is_home(host) and not is_home(page_host)
