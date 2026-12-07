from PyQt5.QtWidgets import QApplication, QTabBar
import sys

app = QApplication(sys.argv)
t = QTabBar()
t.addTab("Test Tab")

style = f'''
QTabBar::tab {{
    background: #141422;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    border: none;
    border-right: 1px solid red;
    padding: 10px;
}}
QTabBar::tab:selected {{
    background: #1e1e2d;
    border-top: 2px solid blue;
}}
'''
t.setStyleSheet(style)
t.show()
sys.exit(app.exec_())
