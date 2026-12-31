"""Draws the Khoj logo and writes it wherever it is needed: python tools_logo.py

The mark is a K made of two strokes, a bar and an arrow, in black and white.
The name is written in English letters under a shirorekha, the line that Hindi words hang from.
"""
import io
import re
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
WORD = ("M10,44H465", "M39,4V187", "M119,101L76,144L119,187", "M159,4V187", "M159,132C159,114.9 172.9,101 190,101C207.1,101 221,114.9 221,132V187",
        "M259,144C259,120.3 276,101 297,101C318,101 335,120.3 335,144C335,167.7 318,187 297,187C276,187 259,167.7 259,144Z",
        "M436,101V155C436,172.7 421.7,187 404,187C386.3,187 372,172.7 372,155")
WORD_LINE, WORD_DOT, WORD_BOX = 28, (436, 4, 16), (-6, -14, 487, 217)      # the dot over the j: centre and radius


def svg():
    paths = "".join(f'<path d="{d}"/>' for d in STROKES)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="118" fill="{BLACK}"/>'
            f'<g fill="none" stroke="{WHITE}" stroke-width="{LINE}" stroke-linecap="round" stroke-linejoin="round">{paths}</g></svg>')


def word_svg(colour, k=1):
    """k enlarges the drawing itself: Qt draws small curves with visible corners."""
    big = lambda text: re.sub(r"[\d.]+", lambda m: f"{float(m[0]) * k:g}", text)
    x, y, r = (n * k for n in WORD_DOT)
    paths = "".join(f'<path d="{big(d)}"/>' for d in WORD)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{" ".join(str(n * k) for n in WORD_BOX)}"><g fill="none" stroke="{colour}" stroke-width="{WORD_LINE * k}" '
            f'stroke-linecap="round" stroke-linejoin="round">{paths}</g><circle cx="{x}" cy="{y}" r="{r}" fill="{colour}"/></svg>')


def draw(size, height=None, source=None):
    image = QImage(size, height or size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    q = QPainter(image)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray((source or svg()).encode())).render(q, QRectF(0, 0, size, height or size))
    q.end()
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data())))


def android():
    def vector(body, size=108, high=None):
        return (f'<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="{size}dp" android:height="{high or size}dp" '
                f'android:viewportWidth="{size}" android:viewportHeight="{high or size}">\n{body}\n</vector>\n')

    k = .165        # keeps the drawing inside the circle that every launcher shows
    paths = "".join(f'        <path android:pathData="{d}" android:strokeColor="{WHITE}" android:strokeWidth="{LINE}" android:strokeLineCap="round" android:strokeLineJoin="round"/>\n' for d in STROKES)
    mark = f'    <group android:scaleX="{k}" android:scaleY="{k}" android:translateX="{54 - 256 * k:.2f}" android:translateY="{54 - 256 * k:.2f}">\n{paths}    </group>'
    back = f'    <path android:pathData="M0,0h108v108h-108z" android:fillColor="{BLACK}"/>'
    x, y, r = WORD_DOT
    left, top, wide, high = WORD_BOX
    word = "".join(f'        <path android:pathData="{d}" android:strokeColor="{WHITE}" android:strokeWidth="{WORD_LINE}" android:strokeLineCap="round" android:strokeLineJoin="round"/>\n' for d in WORD)
    word += f'        <path android:pathData="M{x - r},{y}a{r},{r} 0 1 0 {2 * r},0a{r},{r} 0 1 0 -{2 * r},0Z" android:fillColor="{WHITE}"/>\n'
    word = f'    <group android:translateX="{-left}" android:translateY="{-top}">\n{word}    </group>'
    (RES / "drawable/logo_word.xml").write_text(vector(word, wide, high), "utf8", newline="\n")
    (RES / "drawable/logo_back.xml").write_text(vector(back), "utf8", newline="\n")
    (RES / "drawable/logo_front.xml").write_text(vector(mark), "utf8", newline="\n")
    (RES / "drawable/logo_mono.xml").write_text(vector(mark), "utf8", newline="\n")


if __name__ == "__main__":
    app = QGuiApplication([])
    (BRAND / "khoj.svg").write_text(svg(), "utf8", newline="\n")
    draw(512).save(BRAND / "khoj.png", optimize=True)
    (BRAND / "khoj-word.svg").write_text(word_svg(BLACK), "utf8", newline="\n")
    draw(974, 434, word_svg(WHITE, 8)).save(BRAND / "khoj-word.png", optimize=True)
    for name, colour in (("light", BLACK), ("dark", WHITE)):        # for GitHub pages in light and dark mode
        (HERE.parent / f"docs/khoj-{name}.svg").write_text(word_svg(colour), "utf8", newline="\n")
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    images = [draw(s) for s in sizes]
    images[-1].save(BRAND / "khoj.ico", sizes=[(s, s) for s in sizes], append_images=images[:-1])
    android()
