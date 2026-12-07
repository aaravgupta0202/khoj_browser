"""
Khoj Browser — Theme Engine
===========================

Manages the global stylesheet and UI appearance (dark/light modes,
accent colors, font scaling).
"""

from PyQt5.QtWidgets import QApplication

class ThemeEngine:
    @staticmethod
    def apply_theme(main_window, sm):
        """Generates and applies the global Qt stylesheet."""
        acc = sm.get("appearance", "accent", "#7c6af7")
        fs = sm.get("appearance", "font_size", 13)
        theme = sm.get("appearance", "theme", "Dark") # Light, Dark, System
        
        is_light = theme == "Light"
        
        bg_color = "#f0f0f5" if is_light else "#0f0f1a"
        fg_color = "#111111" if is_light else "#dddddd"
        pane_bg = "#ffffff" if is_light else "#0b0b16"
        scroll_bg = "rgba(0, 0, 0, 0.1)" if is_light else "rgba(15, 15, 20, 0.4)"
        scroll_handle = "rgba(0, 0, 0, 0.25)" if is_light else "rgba(255, 255, 255, 0.15)"
        
        stylesheet = f"""
            * {{ outline: none; }}
            *:focus {{ outline: none; }}
            QWebEngineView:focus, QTabWidget:focus, QTabBar:focus {{ outline: none; border: none; }}
            QMainWindow {{ background: {pane_bg}; }}
            QTabWidget::pane {{ border: none; background: {pane_bg}; }}
            QMainWindow, QWidget {{
                background: {bg_color};
                color: {fg_color};
                font-family: 'Inter', 'Segoe UI', 'SF Pro Text', sans-serif;
                font-size: {fs}px;
            }}
            QScrollBar:vertical {{
                border: none;
                background: {scroll_bg};
                width: 14px;
                margin: 0px 0px 0px 0px;
                border-radius: 7px;
            }}
            QScrollBar::handle:vertical {{
                background: {scroll_handle};
                min-height: 30px;
                border-radius: 7px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
        """
        
        main_window.setStyleSheet(stylesheet)
        
        # Dispatch accent updates to child components
        if hasattr(main_window, "tabs"):
            main_window.tabs.update_accent(acc)
        if hasattr(main_window, "sidebar"):
            main_window.sidebar.update_accent(acc, is_light)
        if hasattr(main_window, "ribbon") and hasattr(main_window.ribbon, "update_accent"):
            main_window.ribbon.update_accent(acc, is_light)
        if hasattr(main_window, "ai_sidebar") and hasattr(main_window.ai_sidebar, "update_accent"):
            main_window.ai_sidebar.update_accent(acc)
