"""Draws the Khoj logo and writes it wherever it is needed: python tools_logo.py

A globe with a K cut out of it, in black and white.
"""
import io
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPainterPath, QPainterPathStroker
from PySide6.QtSvg import QSvgRenderer

HERE = Path(__file__).resolve().parent
BRAND = HERE / "khoj/assets/brand"
RES = HERE.parent / "android/app/src/main/res"
BLACK, WHITE = "#0b0b0c", "#ffffff"


def globe(gap=38, r=178):
    """The mark as one path, so that the cuts are real holes and it works in a single colour."""
    disc = QPainterPath()
    disc.addEllipse(QPointF(256, 256), r, r)
    pen = QPainterPathStroker()
    pen.setWidth(gap)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    pen.setMiterLimit(10)
    for points in (((205, 60), (205, 452)), ((432, 80), (236, 256), (432, 432))):
        line = QPainterPath(QPointF(*points[0]))
        for p in points[1:]:
            line.lineTo(*p)
        disc = disc.subtracted(pen.createStroke(line))
    out, k = [], 0
    while k < disc.elementCount():
        e = disc.elementAt(k)
        if e.isCurveTo():
            a, b = disc.elementAt(k + 1), disc.elementAt(k + 2)
            out.append(f"C{e.x:.1f},{e.y:.1f} {a.x:.1f},{a.y:.1f} {b.x:.1f},{b.y:.1f}")
            k += 2
        else:
            out.append(f"{'M' if e.isMoveTo() else 'L'}{e.x:.1f},{e.y:.1f}")
        k += 1
    return "".join(out) + "Z"


def svg(gap=38):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="118" fill="{BLACK}"/>'
            f'<path fill="{WHITE}" fill-rule="evenodd" d="{globe(gap)}"/></svg>')


def draw(size):
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    q = QPainter(image)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg(48 if size <= 24 else 38).encode())).render(q, QRectF(0, 0, size, size))
    q.end()
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data())))


def android():
    def vector(body, size=108):
        return (f'<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="{size}dp" android:height="{size}dp" '
                f'android:viewportWidth="{size}" android:viewportHeight="{size}">\n{body}\n</vector>\n')

    k = .182        # keeps the drawing inside the circle that every launcher shows
    mark = (f'    <group android:scaleX="{k}" android:scaleY="{k}" android:translateX="{54 - 256 * k:.2f}" android:translateY="{54 - 256 * k:.2f}">\n'
            f'        <path android:pathData="{globe()}" android:fillColor="{WHITE}" android:fillType="evenOdd"/>\n    </group>')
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
