from PyQt5.QtWidgets import QApplication, QLabel
from PyQt5.QtGui import QPixmap
import sys
from pathlib import Path

app = QApplication(sys.argv)
path = (Path(r"c:\Users\aarav\Desktop\Work\khoj\desktop\src\assets\icons\close.png")).as_posix()

l1 = QLabel("Test 1")
l1.setStyleSheet(f'background-image: url("file:///{path}");')
l2 = QLabel("Test 2")
l2.setStyleSheet(f'background-image: url("{path}");')

print(f"Path: {path}")
