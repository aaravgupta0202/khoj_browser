"""Turns the Lucide icons of the desktop app into Android drawables: python tools/icons.py"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SRC, OUT = HERE.parent / "desktop/khoj/assets/icons", HERE / "app/src/main/res/drawable"
NAMES = """arrow-left arrow-right bookmark bookmark-plus check chevron-down chevron-up chevron-right copy download ellipsis-vertical external-link folder
 folder-plus globe group history house info key-round layers lock lock-open menu moon palette pencil plus puzzle refresh-cw search send settings share-2 shield
 shield-check shield-alert sparkles square star sun trash-2 upload x hat-glasses book-open-text type monitor wifi-off file languages layout-grid pause mic circle-stop""".split()


def num(e, k):
    return float(e.get(k, 0))


def path(e):
    tag = e.tag.split("}")[-1]
    if tag == "path":
        return e.get("d")
    if tag == "line":
        return f"M{num(e,'x1')},{num(e,'y1')}L{num(e,'x2')},{num(e,'y2')}"
    if tag in ("polyline", "polygon"):
        p = re.findall(r"[-\d.]+", e.get("points"))
        return "M" + "L".join(f"{p[i]},{p[i+1]}" for i in range(0, len(p), 2)) + ("Z" if tag == "polygon" else "")
    if tag == "circle" or tag == "ellipse":
        x, y, a, b = num(e, "cx"), num(e, "cy"), num(e, "r") or num(e, "rx"), num(e, "r") or num(e, "ry")
        return f"M{x-a},{y}a{a},{b} 0 1,0 {2*a},0a{a},{b} 0 1,0 {-2*a},0"
    if tag == "rect":
        x, y, w, h, r = num(e, "x"), num(e, "y"), num(e, "width"), num(e, "height"), num(e, "rx") or num(e, "ry")
        return f"M{x+r},{y}h{w-2*r}a{r},{r} 0 0 1 {r},{r}v{h-2*r}a{r},{r} 0 0 1 {-r},{r}h{-(w-2*r)}a{r},{r} 0 0 1 {-r},{-r}v{-(h-2*r)}a{r},{r} 0 0 1 {r},{-r}z"
    return None


missing = []
for name in NAMES:
    f = SRC / f"{name}.svg"
    if not f.exists():
        missing.append(name)
        continue
    parts = "\n".join(f'    <path android:pathData="{d}" android:strokeColor="#FF000000" android:strokeWidth="2" android:strokeLineCap="round" android:strokeLineJoin="round"/>'
                      for d in map(path, ET.parse(f).getroot()) if d)
    (OUT / f"ic_{name.replace('-', '_')}.xml").write_text(
        f'<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="24dp" android:height="24dp" android:viewportWidth="24" android:viewportHeight="24">\n{parts}\n</vector>\n')
print("missing:", missing)
