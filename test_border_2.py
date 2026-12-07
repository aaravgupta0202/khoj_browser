from PyQt5.QtWidgets import QApplication, QTabBar
from PyQt5.QtGui import QPainter, QColor
from PyQt5.QtCore import Qt
import sys

app = QApplication(sys.argv)

class MyTabBar(QTabBar):
    def __init__(self):
        super().__init__()
        # self.setDocumentMode(True) # Document mode breaks border radius
    
t = MyTabBar()
t.addTab("Test Tab 1")
t.addTab("Test Tab 2")
t.setCurrentIndex(0)

style = '''
QTabBar::tab {
    background: #141422;
    color: #888;
    border: none;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    border-bottom-left-radius: 0px;
    border-bottom-right-radius: 0px;
    padding: 10px 18px;
}
QTabBar::tab:selected {
    background: #1e1e2d;
    color: #fff;
    border-top: 2px solid #7c6af7;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
}
QTabBar::close-button {
    background: red;
}
'''
t.setStyleSheet(style)
t.show()
sys.exit(app.exec_())
