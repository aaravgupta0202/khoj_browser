from PyQt5.QtWidgets import QApplication, QTabBar
import sys
from pathlib import Path

app = QApplication(sys.argv)
t = QTabBar()
t.addTab("Test Tab")
path = (Path(r"c:\Users\aarav\Desktop\Work\khoj\desktop\src\assets\icons\close.png")).as_posix()

style = f'''
QTabBar::tab {{
    background: red;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    border-bottom-left-radius: 0px;
    border-bottom-right-radius: 0px;
    padding: 10px;
}}
QTabBar::close-button {{
    image: url("file:///{path}");
    background: yellow;
}}
'''
print(style)
t.setStyleSheet(style)
print("Style set successfully!")
