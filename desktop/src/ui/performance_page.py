import json
import psutil
import os
import sys
import platform
import time
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, pyqtSignal, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class PerformanceBridge(QObject):
    update_requested = pyqtSignal()

    @pyqtSlot()
    def request_update(self):
        self.update_requested.emit()

BRIDGE_JS = r"""
<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
'use strict';
window._khoj = null;
window._khojQ = [];

function _flush() {
  var pending = window._khojQ.splice(0);
  for (var i = 0; i < pending.length; i++) {
    try { pending[i](); } catch(e) {}
  }
}

new QWebChannel(qt.webChannelTransport, function(ch) {
  window._khoj = ch.objects._khoj;
  _flush();
});
</script>
"""

class PerformancePage(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        
        self.page().setBackgroundColor(QColor("#0b0b16"))
        
        self._bridge = PerformanceBridge(self)
        self._bridge.update_requested.connect(self._send_update)

        self._channel = QWebChannel(self.page())
        self._channel.registerObject("_khoj", self._bridge)
        self.page().setWebChannel(self._channel)

        self._process = psutil.Process(os.getpid())
        self._boot_time = psutil.boot_time()

        self._load()

    def _get_metrics(self):
        try:
            mem_info = self._process.memory_info()
            cpu_percent = self._process.cpu_percent(interval=0.1)
            total_ram = psutil.virtual_memory().total / (1024**3)
            disk_usage = psutil.disk_usage('/').percent
            
            uptime_seconds = int(time.time() - self._boot_time)
            hours, remainder = divmod(uptime_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            uptime_str = f"{hours}h {minutes}m"
            
            return {
                "memory_mb": round(mem_info.rss / (1024 * 1024), 1),
                "cpu_percent": round(cpu_percent, 1),
                "total_ram_gb": round(total_ram, 1),
                "os_name": platform.system() + " " + platform.release(),
                "python_version": sys.version.split(' ')[0],
                "cpu_count": psutil.cpu_count(logical=True),
                "uptime": uptime_str,
                "disk_percent": disk_usage
            }
        except Exception as e:
            print("[performance] Error getting metrics:", e)
            return {}

    def _load(self):
        p = DIR / "assets" / "html" / "performance.html"
        html = p.read_text(encoding="utf-8")
        
        if "<head>" in html:
            html = html.replace("<head>", "<head>\n" + BRIDGE_JS, 1)
        else:
            html = BRIDGE_JS + html
            
        metrics = self._get_metrics()
        data_js = f"<script>window.onload = () => {{ if (window.refreshData) window.refreshData('{json.dumps(metrics)}'); }};</script>"
        
        if "</head>" in html:
            html = html.replace("</head>", data_js + "\n</head>", 1)
            
        self.setHtml(html, QUrl("khoj://performance"))

    def _send_update(self):
        metrics = self._get_metrics()
        js = f"if (window.refreshData) window.refreshData('{json.dumps(metrics)}');"
        self.page().runJavaScript(js)
