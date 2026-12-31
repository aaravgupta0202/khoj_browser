"""The tab strip: one custom-painted widget that lays out vertically or horizontally."""
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout, QWidget

from . import motion, theme

GROUP_COLORS = ["#7c6af7", "#2f9ec4", "#4f9d5d", "#d99a2b", "#e0524d", "#c25bb0", "#7d8ba1"]


class HoverCard(QFrame):
    """Title, address and a thumbnail of the tab under the pointer."""
    def __init__(self, parent):
        super().__init__(parent, objectName="popup")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        box = QVBoxLayout(self)
        box.setContentsMargins(10, 8, 10, 10)
        box.setSpacing(3)
        self.title, self.sub, self.shot = QLabel(), QLabel(objectName="muted"), QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)       # both come from the page
        self.sub.setTextFormat(Qt.TextFormat.PlainText)
        for w in (self.title, self.sub, self.shot):
            box.addWidget(w)
        self.hide()

    def show_tab(self, tab, anchor, vertical, status):
        fm = QFontMetrics(self.title.font())
        self.title.setText(fm.elidedText(tab.title, Qt.TextElideMode.ElideRight, 240))
        self.sub.setText(fm.elidedText(status, Qt.TextElideMode.ElideMiddle, 240))
        self.shot.setVisible(tab.thumb is not None)
        if tab.thumb is not None:
            self.shot.setPixmap(tab.thumb)
        self.adjustSize()
        area = self.parentWidget().rect().adjusted(8, 8, -8, -8)
        x = min(anchor.x(), area.right() - self.width())
        y = min(anchor.y(), area.bottom() - self.height())
        self.move(max(area.left(), x), max(area.top(), y))
        self.show()
        self.raise_()


class TabStrip(QWidget):
    activated = Signal(object)
    close_requested = Signal(object)
    menu_requested = Signal(object, QPoint)
    group_menu_requested = Signal(object, QPoint)
    group_toggled = Signal(object)
    reordered = Signal(object, int)
    new_tab = Signal()
    mute_requested = Signal(object)
    dragged_out = Signal(object, QPoint)       # tab, global position: the drag has left the strip
    dropped_out = Signal(object, QPoint)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.vertical = True
        self.tabs, self.groups, self.current, self.split = [], {}, None, ()
        self.marked = []            # tabs picked with Ctrl or Shift for an action on all of them
        self.p = None
        self._pos, self._items = {}, []     # key -> animated QRectF ; [(kind, obj, target rect)]
        self._scroll = self._max_scroll = 0
        self._goal_scroll = 0.0
        self._ghosts, self._glow, self._lamp = [], {}, None    # closing tabs, hover strength, sliding highlight
        self._hover = self._press = self._drag = None
        self._press_pos, self._outside = QPointF(), False
        self._drag_offset = QPointF()
        self._spin, self._drawn = 0, {}
        self.setMouseTracking(True)
        self.setAccessibleName("Tabs")
        self._anim = QTimer(self, interval=15)
        self._anim.timeout.connect(self._step)
        self._spinner = QTimer(self, interval=50)
        self._spinner.timeout.connect(self._tick)
        self._dwell = QTimer(self, singleShot=True, interval=550)
        self._dwell.timeout.connect(self._show_card)
        self.card = None

    # model -----------------------------------------------------------------------
    def set_vertical(self, on):
        self.vertical = on
        policy = QSizePolicy.Policy
        self.setSizePolicy(policy.Expanding, policy.Expanding if on else policy.Fixed)
        self._pos.clear()
        self.relayout()

    def set_state(self, tabs, groups, current, split=()):
        self.tabs, self.groups, self.current, self.split = tabs, groups, current, split
        self.marked = [t for t in self.marked if t in tabs]
        self.relayout()
        if current is not None:
            self._reveal(current)

    def set_theme(self, p):
        self.p = p
        self.relayout()

    def sizeHint(self):
        return QSize(200, (self.p["row"] + 4) if self.p and not self.vertical else 200)

    minimumSizeHint = lambda self: QSize(60, self.sizeHint().height() if not self.vertical else 60)

    def relayout(self):
        if not self.p:
            return
        self._items = self._layout_vertical() if self.vertical else self._layout_horizontal()
        live = set()
        for kind, obj, rect in self._items:
            key = (kind, id(obj))
            live.add(key)
            if key not in self._pos or not motion.allowed or not self.isVisible():
                start = QRectF(rect)
                if self._pos and motion.allowed and self.isVisible() and kind != "new":     # grow into place
                    start.setHeight(0) if self.vertical else start.setWidth(0)
                self._pos[key] = start
        for key in set(self._pos) - live:
            rect = self._pos.pop(key)
            if motion.allowed and self.isVisible() and key in self._drawn and key[0] != "new" and len(self._ghosts) < 12:
                self._ghosts.append([key[0], self._drawn[key], rect, 1.0])
        self._drawn = {(kind, id(obj)): obj for kind, obj, _ in self._items}
        self._anim.start()
        if any(t.loading for t in self.tabs):
            self._spinner.start()
        self.updateGeometry()
        self.update()

    def _ordered(self):
        """Pinned tabs, then the rest with group headers inserted."""
        out, seen = [], set()
        for t in self.tabs:
            if t.pinned:
                continue
            g = self.groups.get(t.group)
            if g:
                if t.group not in seen:
                    seen.add(t.group)
                    out.append(("group", g))
                if g.get("collapsed") and t is not self.current:
                    continue
            out.append(("tab", t))
        return out

    def _layout_vertical(self):
        row, gap, w = self.p["row"], 3, self.width()
        items, y = [], 0
        pinned = [t for t in self.tabs if t.pinned]
        if pinned:
            cols = max(1, min(4, w // 48, max(len(pinned), 2)))
            cw = (w - gap * (cols - 1)) / cols
            for i, t in enumerate(pinned):
                items.append(("pin", t, QRectF((i % cols) * (cw + gap), (i // cols) * (row + 6 + gap), cw, row + 6)))
            y = ((len(pinned) - 1) // cols + 1) * (row + 6 + gap) + 8
        for kind, obj in self._ordered():
            indent = 8 if kind == "tab" and obj.group in self.groups else 0
            items.append((kind, obj, QRectF(indent, y, w - indent, row if kind == "tab" else row - 6)))
            y += (row if kind == "tab" else row - 6) + gap
        items.append(("new", self, QRectF(0, y, w, row)))
        y += row
        self._max_scroll = max(0, y - self.height())
        self._scroll = min(self._scroll, self._max_scroll)
        return items

    def _layout_horizontal(self):
        h, gap, x, items = self.p["row"], 4, 0, []
        top = (self.height() - h) / 2
        fm = QFontMetrics(self.font())
        order = self._ordered()
        pinned = [t for t in self.tabs if t.pinned]
        fixed = len(pinned) * (40 + gap) + 36
        fixed += sum(fm.horizontalAdvance(o["name"]) + 24 + gap for k, o in order if k == "group")
        n = max(1, sum(k == "tab" for k, _ in order))
        width = max(64, min(210, (self.width() - fixed) / n - gap))
        for t in pinned:
            items.append(("pin", t, QRectF(x, top, 40, h)))
            x += 40 + gap
        for kind, obj in order:
            w = width if kind == "tab" else fm.horizontalAdvance(obj["name"]) + 24
            items.append((kind, obj, QRectF(x, top, w, h)))
            x += w + gap
        items.append(("new", self, QRectF(x, top, 32, h)))
        x += 32
        self._max_scroll = max(0, x - self.width())
        self._scroll = min(self._scroll, self._max_scroll)
        return items

    def _plus(self):
        """Where the new tab button stays, in widget coordinates, once there are more tabs than fit. None while it follows the last tab."""
        if self._max_scroll <= 0 or not self._items:
            return None
        r = self._items[-1][2]
        return QRectF(0, self.height() - r.height(), r.width(), r.height()) if self.vertical else QRectF(self.width() - r.width(), r.top(), r.width(), r.height())

    def _reveal(self, tab):
        plus = self._plus()
        for _, obj, r in self._items:
            if obj is tab:
                lo, hi, size = ((r.top(), r.bottom(), self.height()) if self.vertical
                                else (r.left(), r.right(), self.width()))
                if plus:
                    size -= (plus.height() if self.vertical else plus.width()) + 3
                if lo < self._scroll:
                    self._goal_scroll = max(0, lo)
                elif hi > self._scroll + size:
                    self._goal_scroll = min(self._max_scroll, hi - size)
                self._anim.start()

    # animation --------------------------------------------------------------------
    def _step(self):
        busy = False
        for kind, obj, target in self._items:
            cur = self._pos.get((kind, id(obj)))
            if cur is None or obj is self._drag:
                continue
            moved = []
            for a, b in ((cur.x(), target.x()), (cur.y(), target.y()),
                         (cur.width(), target.width()), (cur.height(), target.height())):
                n = b if abs(b - a) < 0.5 or not motion.allowed else a + (b - a) * 0.3
                busy |= n != b
                moved.append(n)
            self._pos[(kind, id(obj))] = QRectF(*moved)
        rate = 0.28 if motion.allowed else 1.0
        # highlight of the current tab
        spot = next((self._pos.get((k, id(o)), r) for k, o, r in self._items if o is self.current and k in ("tab", "pin")), None)
        if spot is None:
            self._lamp = None
        elif self._lamp is None:
            self._lamp = QRectF(spot)
        else:
            parts = [(getattr(self._lamp, n)(), getattr(spot, n)()) for n in ("x", "y", "width", "height")]
            new = [b if abs(b - a) < 0.5 else a + (b - a) * rate for a, b in parts]
            busy |= any(n != b for n, (_, b) in zip(new, parts))
            self._lamp = QRectF(*new)
        # hover
        over = id(self._hover[1]) if self._hover else None
        if over is not None:
            self._glow.setdefault(over, 0.0)
        for key, v in list(self._glow.items()):
            goal = 1.0 if key == over else 0.0
            v = goal if abs(goal - v) < 0.04 else v + (goal - v) * rate
            busy |= v != goal
            if v or key == over:
                self._glow[key] = v
            else:
                del self._glow[key]
        # tabs on their way out
        for g in self._ghosts:
            g[3] -= 0.14
            g[2].setHeight(g[2].height() * 0.72) if self.vertical else g[2].setWidth(g[2].width() * 0.72)
        self._ghosts = [g for g in self._ghosts if g[3] > 0]
        busy |= bool(self._ghosts)
        # scrolling
        self._goal_scroll = max(0.0, min(float(self._max_scroll), self._goal_scroll))
        if self._scroll != self._goal_scroll:
            left = self._goal_scroll - self._scroll
            self._scroll = self._goal_scroll if abs(left) < 0.6 else self._scroll + left * rate
            busy = True
        if not busy:
            self._anim.stop()
        self.update()

    def _tick(self):
        self._spin = (self._spin + 24) % 360
        if not any(t.loading for t in self.tabs):
            self._spinner.stop()
        self.update()

    def resizeEvent(self, e):
        self.relayout()
        self._pos = {(k, id(o)): QRectF(r) for k, o, r in self._items}
        self._lamp = None

    # painting ---------------------------------------------------------------------
    def paintEvent(self, e):
        if not self.p:
            return
        q = QPainter(self)
        q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        plus = self._plus()
        if plus:
            self._paint(q, "new", self, plus)
            q.setClipRect(QRectF(0, 0, self.width(), plus.top() - 3) if self.vertical else QRectF(0, 0, plus.left() - 3, self.height()))
        q.translate(0, -self._scroll) if self.vertical else q.translate(-self._scroll, 0)
        if self._lamp is not None and self._drag is not self.current:
            p, radius = self.p, min(max(4, self.p["radius"] - 3), self._lamp.height() / 2)
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(tint(p["text"], 38) if p["dark"] else QColor(255, 255, 255, 235))
            q.drawRoundedRect(self._lamp, radius, radius)
        for kind, obj, rect, alpha in self._ghosts:
            q.save()
            q.setOpacity(max(0.0, alpha) * 0.8)
            q.setClipRect(rect, Qt.ClipOperation.IntersectClip)
            self._paint(q, kind, obj, rect)
            q.restore()
        last = None
        for kind, obj, target in self._items:
            rect = self._pos.get((kind, id(obj)), target)
            if kind == "new" and plus:
                continue
            if obj is self._drag:
                last = (kind, obj, rect)
                continue
            part = min(1.0, (rect.height() / max(1, target.height())) if self.vertical else (rect.width() / max(1, target.width())))
            if part < 0.98:         # still growing
                q.save()
                q.setOpacity(part)
                q.setClipRect(rect, Qt.ClipOperation.IntersectClip)
                self._paint(q, kind, obj, rect)
                q.restore()
            else:
                self._paint(q, kind, obj, rect)
        if last:
            q.setOpacity(0.92)
            self._paint(q, *last)

    def _paint(self, q, kind, obj, r):
        p, radius = self.p, min(max(4, self.p["radius"] - 3), r.height() / 2)
        hover = self._hover and self._hover[1] is obj
        q.setPen(Qt.PenStyle.NoPen)
        muted = p["muted"].name()
        if kind == "new":
            if hover:
                q.setBrush(tint(p["text"], 20))
                q.drawRoundedRect(r, radius, radius)
            self._icon(q, "plus", muted, r.left() + (10 if self.vertical else 8), r.center().y())
            if self.vertical:
                q.setPen(p["muted"])
                q.drawText(r.adjusted(36, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, "New tab")
            return
        if kind == "group":
            color = QColor(obj["color"])
            q.setBrush(tint(color, 90 if hover else 60))
            q.drawRoundedRect(r, radius, radius)
            q.setPen(p["text"])
            n = sum(t.group == obj["id"] for t in self.tabs)
            label = f"{obj['name']}  {n}" if obj.get("collapsed") else obj["name"]
            left = 12
            if self.vertical:
                self._icon(q, "chevron-right" if obj.get("collapsed") else "chevron-down", p["text"].name(),
                           r.left() + 8, r.center().y(), 14)
                left = 28
            q.setPen(p["text"])
            q.drawText(r.adjusted(left, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter, label)
            return

        t, active = obj, obj is self.current or obj in self.split
        glow = self._glow.get(id(t), 0.0)
        if active and (t is not self.current or t is self._drag):       # the current tab's highlight glides, see paintEvent
            q.setBrush(tint(p["text"], 38) if p["dark"] else QColor(255, 255, 255, 235))
            q.drawRoundedRect(r, radius, radius)
        elif t in self.marked:
            q.setBrush(tint(p["accent"], 90))
            q.drawRoundedRect(r, radius, radius)
        elif not active and (glow or kind == "pin"):
            q.setBrush(tint(p["text"], int(14 + 10 * glow) if kind == "pin" else int(24 * glow)))
            q.drawRoundedRect(r, radius, radius)
        if obj is self.current and len(self.split) > 1:
            q.setPen(QPen(p["accent"], 1.5))
            q.setBrush(Qt.BrushStyle.NoBrush)
            q.drawRoundedRect(r.adjusted(1, 1, -1, -1), radius, radius)
            q.setPen(Qt.PenStyle.NoPen)
        group = self.groups.get(t.group)
        if group and not t.pinned:
            q.setBrush(QColor(group["color"]))
            bar = (QRectF(r.left() - 6, r.top() + 6, 3, r.height() - 12) if self.vertical
                   else QRectF(r.left() + 8, r.bottom() - 3, r.width() - 16, 2))
            q.drawRoundedRect(bar, 1.5, 1.5)
        size, cy = 16, r.center().y()
        tight = kind == "pin" or r.width() < 72
        x = r.center().x() - size / 2 if tight else r.left() + 10
        q.save()
        if t.asleep:
            q.setOpacity(q.opacity() * 0.5)
        if t.loading:
            q.setPen(QPen(p["accent_text"], 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            q.setBrush(Qt.BrushStyle.NoBrush)
            q.drawArc(QRectF(x + 1, cy - 7, 14, 14), -self._spin * 16, 270 * 16)
        elif not t.icon.isNull():
            q.drawPixmap(QPointF(x, cy - 8), theme.legible(t.icon, p["dark"]).pixmap(QSize(16, 16), self.devicePixelRatioF()))
        else:
            self._icon(q, "globe", muted, x, cy)
        q.restore()
        if tight:
            if kind == "pin" and t.audible:
                self._icon(q, "volume-x" if t.muted else "volume-2", p["accent_text"].name(), r.right() - 15, r.top() + 9, 11)
            return
        right = r.right() - 8
        if hover and not self._drag:
            c = self._close_rect(r)
            if c.contains(self._mouse()):
                q.setPen(Qt.PenStyle.NoPen)
                q.setBrush(tint(p["text"], 40))
                q.drawRoundedRect(c, 5, 5)
            self._icon(q, "x", p["text"].name(), c.center().x() - 7, cy, 14)
            right = c.left() - 4
        if t.audible or t.muted:
            right -= 16
            self._icon(q, "volume-x" if t.muted else "volume-2", p["accent_text"].name(), right, cy, 14)
            t.sound_rect = QRectF(right - 3, cy - 10, 20, 20)
            right -= 4
        q.setPen(p["text"] if active else tint(p["text"], 130 if t.asleep else 205))
        box = QRectF(x + 25, r.top(), max(0, right - x - 25), r.height())
        q.drawText(box, Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(self.font()).elidedText(t.title, Qt.TextElideMode.ElideRight, int(box.width())))

    def _icon(self, q, name, color, x, cy, size=16):
        q.drawPixmap(QPointF(x, cy - size / 2), theme.pixmap(name, color, size, self.devicePixelRatioF()))

    @staticmethod
    def _close_rect(r):
        return QRectF(r.right() - 27, r.center().y() - 11, 22, 22)

    # mouse ------------------------------------------------------------------------
    def _mouse(self):
        return self._map(QPointF(self.mapFromGlobal(self.cursor().pos())))

    def _map(self, pos):
        return pos + (QPointF(0, self._scroll) if self.vertical else QPointF(self._scroll, 0))

    def hit(self, pos):
        plus = self._plus()
        if plus and (pos.y() >= plus.top() - 3 if self.vertical else pos.x() >= plus.left() - 3):
            return ("new", self, plus) if plus.contains(pos) else None
        m = self._map(pos)
        for kind, obj, rect in self._items:
            if rect.contains(m):
                return kind, obj, rect
        return None

    def mousePressEvent(self, e):
        self._hide_card()
        hit = self.hit(e.position())
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if not hit:
            e.ignore()      # the window moves when its empty frame is dragged
            return
        kind, obj, rect = hit
        self._press, self._press_pos = hit, e.position()
        if kind in ("tab", "pin"):
            m = self._map(e.position())
            tight = kind == "pin" or rect.width() < 72
            if not tight and self._close_rect(rect).contains(m):
                return
            if (obj.audible or obj.muted) and not tight and obj.sound_rect.contains(m):
                return
            mods = e.modifiers()
            if mods & Qt.KeyboardModifier.ControlModifier:
                self.marked = [t for t in self.marked if t is not obj] if obj in self.marked else [*(self.marked or [self.current]), obj]
                self._press = None
                self.update()
                return
            if mods & Qt.KeyboardModifier.ShiftModifier and self.current:
                row = [o for k, o, _ in self._items if k in ("tab", "pin")]
                if self.current in row:
                    a, b = sorted((row.index(self.current), row.index(obj)))
                    self.marked = row[a:b + 1]
                    self._press = None
                    self.update()
                    return
            if obj not in self.marked:
                self.marked = []
            self.activated.emit(obj)

    def mouseDoubleClickEvent(self, e):
        e.accept() if self.hit(e.position()) else e.ignore()

    def mouseMoveEvent(self, e):
        if self._press and self._press[0] in ("tab", "pin") and e.buttons() & Qt.MouseButton.LeftButton:
            delta = e.position() - self._press_pos
            if not self._drag and delta.manhattanLength() > 10:
                self._drag = self._press[1]
                self._drag_offset = self._map(self._press_pos) - self._press[2].topLeft()
            if self._drag:
                outside = not self.rect().adjusted(-12, -12, 12, 12).contains(e.position().toPoint())
                if outside or self._outside:
                    self.dragged_out.emit(self._drag, e.globalPosition().toPoint())
                self._outside = outside
                if not outside:
                    self._drag_to(e.position())
            return
        hit = self.hit(e.position())
        if (hit and hit[1]) is not (self._hover and self._hover[1]):
            self._hide_card()
            if hit and hit[0] in ("tab", "pin"):
                self._dwell.start()
        self._hover = hit
        self._anim.start()

    def _drag_to(self, pos):
        kind = "pin" if self._drag.pinned else "tab"
        cur = self._pos[(kind, id(self._drag))]
        m = self._map(pos) - self._drag_offset
        if kind == "pin" and self.vertical:
            cur.moveTopLeft(m)
        elif self.vertical:
            cur.moveTop(m.y())
        else:
            cur.moveLeft(m.x())
        c = cur.center()
        for k, obj, rect in self._items:
            if k == kind and obj is not self._drag and rect.contains(c):
                self.reordered.emit(self._drag, self.tabs.index(obj))
                break
        self.update()

    def mouseReleaseEvent(self, e):
        press, self._press = self._press, None
        if self._drag:
            tab, self._drag = self._drag, None
            self._anim.start()
            if self._outside:
                self._outside = False
                self.dropped_out.emit(tab, e.globalPosition().toPoint())
            return
        hit = self.hit(e.position())
        if not hit:
            return
        kind, obj, rect = hit
        if e.button() == Qt.MouseButton.MiddleButton and kind in ("tab", "pin"):
            self.close_requested.emit(obj)
        elif e.button() == Qt.MouseButton.LeftButton and press and press[1] is obj:
            if kind == "new":
                self.new_tab.emit()
            elif kind == "group":
                self.group_toggled.emit(obj)
            elif kind == "tab" and rect.width() >= 72:
                m = self._map(e.position())
                if self._close_rect(rect).contains(m):
                    self.close_requested.emit(obj)
                elif (obj.audible or obj.muted) and obj.sound_rect.contains(m):
                    self.mute_requested.emit(obj)

    def leaveEvent(self, e):
        self._hover = None
        self._hide_card()
        self._anim.start()

    def contextMenuEvent(self, e):
        self._hide_card()
        hit = self.hit(QPointF(e.pos()))
        if hit and hit[0] in ("tab", "pin"):
            self.menu_requested.emit(hit[1], e.globalPos())
        elif hit and hit[0] == "group":
            self.group_menu_requested.emit(hit[1], e.globalPos())

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        self._goal_scroll = max(0, min(self._max_scroll, self._goal_scroll - d / 2))
        self._anim.start()

    def _hide_card(self):
        self._dwell.stop()
        if self.card:
            self.card.hide()

    def _show_card(self):
        if not self._hover or self._drag or self._hover[0] not in ("tab", "pin") or not self.underMouse():
            return
        if self.card is None:
            self.card = HoverCard(self.window())
        tab, r = self._hover[1], self._hover[2]
        if self.vertical:
            pt = QPoint(self.width() + 10, int(r.top() - self._scroll))
        else:
            pt = QPoint(int(r.left() - self._scroll), self.height() + 6)
        status = tab.host or tab.url
        if tab.asleep:
            idle = int((time.time() - tab.last_active) / 60)
            status += f"  ·  asleep, idle {idle} min" if idle else "  ·  asleep"
        self.card.show_tab(tab, self.mapTo(self.window(), pt), self.vertical, status)


def tint(color, alpha):
    c = QColor(color)
    c.setAlpha(alpha)
    return c
