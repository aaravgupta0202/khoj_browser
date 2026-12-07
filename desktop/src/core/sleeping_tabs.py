from PyQt5.QtCore import QObject, QTimer, pyqtSignal
from PyQt5.QtWebEngineWidgets import QWebEngineView

class SleepingTabsManager(QObject):
    """
    Manages the lifecycle of background tabs.
    Unloads tabs that have been inactive for a certain duration to save memory.
    """
    tab_slept = pyqtSignal(int)
    tab_woken = pyqtSignal(int)

    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser
        self.sm = browser.sm
        
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._check_tabs)
        self.timer.start(60000) # Check every 60 seconds
        
        self.last_accessed = {} # {QWidget id: timestamp}
        
    def touch(self, widget):
        """Mark a widget as recently accessed."""
        import time
        self.last_accessed[id(widget)] = time.time()
        
        # If the widget is sleeping, wake it up
        if getattr(widget, '_is_sleeping', False):
            self.wake_tab(widget)

    def _check_tabs(self):
        """Check all background tabs and put them to sleep if inactive."""
        import time
        now = time.time()
        
        is_enabled = self.sm.get("browser", "memory_saver", False)
        
        if not is_enabled:
            return
            
        timeout_seconds = 5 * 60
        
        current_widget = self.browser.tabs.currentWidget()
        
        for i in range(self.browser.tabs.count()):
            w = self.browser.tabs.widget(i)
            if w is current_widget:
                continue
                
            # Only put KhojWebView to sleep (don't sleep internal pages right now to avoid state loss)
            if w.__class__.__name__ == "KhojWebView":
                wid = id(w)
                last_time = self.last_accessed.get(wid, now)
                
                if now - last_time > timeout_seconds and not getattr(w, '_is_sleeping', False):
                    self.sleep_tab(w, i)

    def sleep_tab(self, widget, index):
        """Unload a tab's contents to save memory."""
        try:
            widget._is_sleeping = True
            widget._sleep_url = widget.url()
            # Replace the page with a dummy blank page
            widget.setHtml(f"""
            <html style="background:#0b0b16; color:#888; font-family:sans-serif; display:flex; align-items:center; justify-content:center; height:100vh;">
                <body><div style="text-align:center;">
                    <h2 style="color:#aaa;">Tab is sleeping to save memory</h2>
                    <p>Click to wake up</p>
                </div></body>
            </html>
            """)
            self.tab_slept.emit(index)
        except Exception as e:
            print("[memory_saver] Error sleeping tab:", e)

    def wake_tab(self, widget):
        """Reload a sleeping tab's original URL."""
        if getattr(widget, '_is_sleeping', False) and hasattr(widget, '_sleep_url'):
            widget._is_sleeping = False
            widget.setUrl(widget._sleep_url)
            self.tab_woken.emit(self.browser.tabs.indexOf(widget))
