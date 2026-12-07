import json
from pathlib import Path
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtCore import QUrl, pyqtSignal, QObject, pyqtSlot
from PyQt5.QtGui import QColor

DIR = Path(__file__).parent.parent

class SettingsBridge(QObject):
    save_requested = pyqtSignal(str, str, str)
    delete_password_requested = pyqtSignal(str)
    action_requested = pyqtSignal(str)

    @pyqtSlot(str, str, str)
    def save(self, section: str, key: str, json_val: str):
        self.save_requested.emit(section, key, json_val)

    @pyqtSlot(str)
    def delete_password(self, host: str):
        self.delete_password_requested.emit(host)

    @pyqtSlot(str)
    def action(self, act: str):
        self.action_requested.emit(act)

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

window.khojSave = function(section, key, val) {
  var encoded = JSON.stringify(val);
  function _do() { window._khoj.save(section, key, encoded); }
  if (window._khoj) { try { _do(); } catch(e) {} }
  else { window._khojQ.push(_do); }
};

window.khojDeletePassword = function(host) {
  function _do() { window._khoj.delete_password(host); }
  if (window._khoj) { try { _do(); } catch(e) {} }
  else { window._khojQ.push(_do); }
};

window.khojAct = function(act) {
  function _do() { window._khoj.action(act); }
  if (window._khoj) { try { _do(); } catch(e) {} }
  else { window._khojQ.push(_do); }
};
</script>
"""

class SettingsPage(QWebEngineView):
    settings_changed = pyqtSignal()

    def __init__(self, settings_manager, password_manager, parent=None):
        super().__init__(parent)
        self.sm = settings_manager
        self.pwm = password_manager
        
        self.page().setBackgroundColor(QColor("#0b0b16"))
        
        self._bridge = SettingsBridge(self)
        self._bridge.save_requested.connect(self._on_save)
        self._bridge.delete_password_requested.connect(self._on_delete_password)
        self._bridge.action_requested.connect(self._on_action)

        self._channel = QWebChannel(self.page())
        self._channel.registerObject("_khoj", self._bridge)
        self.page().setWebChannel(self._channel)

        self._load()

    def _load(self):
        p = DIR / "assets" / "html" / "settings.html"
        html = p.read_text(encoding="utf-8")
        # Inject bridge
        if "<head>" in html:
            html = html.replace("<head>", "<head>\n" + BRIDGE_JS, 1)
        else:
            html = BRIDGE_JS + html
            
        # Also pass the initial settings data
        data_js = f"<script>window.KHOJ_DATA = {json.dumps(self.sm._data)}; window.KHOJ_PASSWORDS = {json.dumps(self.pwm.get_all_passwords())};</script>"
        if "</head>" in html:
            html = html.replace("</head>", data_js + "\n</head>", 1)
            
        self.setHtml(html, QUrl("khoj://settings"))

    def _on_save(self, section: str, key: str, json_val: str):
        try:
            val = json.loads(json_val)
            self.sm.set(section, key, val)
            self.settings_changed.emit()
        except Exception as e:
            print("[settings] Save error:", e)

    def _on_delete_password(self, host: str):
        self.pwm.delete_password(host)

    def _on_action(self, act: str):
        if act == "upload_bg":
            from PyQt5.QtWidgets import QFileDialog
            import shutil
            path, _ = QFileDialog.getOpenFileName(self, "Select Background Image", "", "Images (*.png *.jpg *.jpeg *.webp)")
            if path:
                # Copy to local config dir to persist
                import os
                os.makedirs(str(DIR / "../../config"), exist_ok=True)
                dest = str((DIR / "../../config/custom_bg.jpg").resolve())
                try:
                    shutil.copy2(path, dest)
                    # Convert dest to absolute QUrl or just file path
                    dest_url = QUrl.fromLocalFile(dest).toString()
                    self.sm.set("home", "bg_img", dest_url)
                    self.settings_changed.emit()
                    # Reload page to show new image (or just let the user know, we can do full refresh or js update)
                    js = f"document.getElementById('bg_img_input').value = '{dest_url}';"
                    self.page().runJavaScript(js)
                except Exception as e:
                    print("Error copying bg image:", e)
