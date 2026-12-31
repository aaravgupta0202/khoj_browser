"""Draws the Khoj logo and writes it wherever it is needed: python tools_logo.py

A K made of two strokes, a bar and an arrow, in black and white.
"""
import io
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

HERE = Path(__file__).resolve().parent
BRAND = HERE / "khoj/assets/brand"
RES = HERE.parent / "android/app/src/main/res"
BLACK, WHITE = "#0b0b0c", "#ffffff"


STROKES = ("M160,150V362", "M352,150L246,256L352,362")
LINE = 60


def svg():
    paths = "".join(f'<path d="{d}"/>' for d in STROKES)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="118" fill="{BLACK}"/>'
            f'<g fill="none" stroke="{WHITE}" stroke-width="{LINE}" stroke-linecap="round" stroke-linejoin="round">{paths}</g></svg>')


def draw(size):
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    q = QPainter(image)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg().encode())).render(q, QRectF(0, 0, size, size))
    q.end()
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data())))


def android():
    def vector(body, size=108):
        return (f'<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="{size}dp" android:height="{size}dp" '
                f'android:viewportWidth="{size}" android:viewportHeight="{size}">\n{body}\n</vector>\n')

    k = .165        # keeps the drawing inside the circle that every launcher shows
    paths = "".join(f'        <path android:pathData="{d}" android:strokeColor="{WHITE}" android:strokeWidth="{LINE}" android:strokeLineCap="round" android:strokeLineJoin="round"/>\n' for d in STROKES)
    mark = f'    <group android:scaleX="{k}" android:scaleY="{k}" android:translateX="{54 - 256 * k:.2f}" android:translateY="{54 - 256 * k:.2f}">\n{paths}    </group>'
    back = f'    <path android:pathData="M0,0h108v108h-108z" android:fillColor="{BLACK}"/>'
    (RES / "drawable/logo_back.xml").write_text(vector(back), "utf8", newline="\n")
    (RES / "drawable/logo_front.xml").write_text(vector(mark), "utf8", newline="\n")
    (RES / "drawable/logo_mono.xml").write_text(vector(mark), "utf8", newline="\n")


if __name__ == "__main__":
    app = QGuiApplication([])
    (BRAND / "khoj.svg").write_text(svg(), "utf8", newline="\n")
    draw(512).save(BRAND / "khoj.png", optimize=True)
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    images = [draw(s) for s in sizes]
    images[-1].save(BRAND / "khoj.ico", sizes=[(s, s) for s in sizes], append_images=images[:-1])
    android()
