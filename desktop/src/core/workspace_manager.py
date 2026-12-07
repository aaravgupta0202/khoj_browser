class WorkspaceManager:
    """Manages multiple workspaces (each containing its own set of tabs)."""
    
    def __init__(self, browser):
        self.browser = browser
        self.workspaces = {
            "default": [],
            "work": [],
            "personal": []
        }
        self.active_workspace_id = "default"
        
    def switch_workspace(self, workspace_id: str):
        if workspace_id not in self.workspaces or workspace_id == self.active_workspace_id:
            return
            
        # 1. Save current tabs state
        current_tabs = []
        for i in range(self.browser.tabs.count()):
            w = self.browser.tabs.widget(i)
            # In a real app we'd save URLs, but for simplicity we'll just transfer widget instances
            # However, QTabWidget deletes widgets if we don't manage them.
            # A better approach is using QStackedWidget to swap QTabWidgets, 
            # or just storing URLs. Let's store URLs.
            if hasattr(w, 'url'):
                current_tabs.append(w.url().toString())
            else:
                current_tabs.append("khoj://newtab")
                
        self.workspaces[self.active_workspace_id] = current_tabs
        
        # 2. Clear current tabs
        for i in range(self.browser.tabs.count() - 1, -1, -1):
            w = self.browser.tabs.widget(i)
            self.browser.tabs.removeTab(i)
            if w:
                w.deleteLater()
            
        # 3. Load new tabs
        self.active_workspace_id = workspace_id
        urls = self.workspaces[workspace_id]
        
        if not urls:
            self.browser.add_landing_tab()
        else:
            for url in urls:
                if url.startswith("khoj://"):
                    if "khoj://newtab" in url:
                        self.browser.add_landing_tab()
                    elif "khoj://bookmarks" in url:
                        self.browser.add_bookmarks_tab()
                    elif "khoj://settings" in url:
                        self.browser.add_settings_tab()
                    elif "khoj://privacy" in url:
                        self.browser.add_privacy_tab()
                    elif "khoj://history" in url:
                        self.browser.add_history_tab()
                    elif "khoj://downloads" in url:
                        self.browser.add_downloads_tab()
                else:
                    self.browser._open_web(url)
