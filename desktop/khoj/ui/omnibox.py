"""Address bar, suggestion list and the command palette."""
import ast
import operator
import re

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QFrame, QLineEdit, QVBoxLayout, QWidget

from ..core import services
from ..core.guard import honest
from ..core.settings import as_url
from ..core.store import host_of
from ..core.tasks import run
from . import motion, theme
from .commands import COMMANDS, shortcut
from .tabstrip import tint

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Mod: operator.mod, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def calculate(text):
    """Evaluate plain arithmetic, or return None."""
    if len(text) > 60 or not re.fullmatch(r"[\d\s.+\-*/%^()]+", text) or not re.search(r"\d\s*[+\-*/%^]\s*[\d(.-]", text):
        return None

    def ev(n):
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.UnaryOp):
            return _OPS[type(n.op)](ev(n.operand))
        a, b = ev(n.left), ev(n.right)
        if isinstance(n.op, ast.Pow) and (abs(b) > 64 or abs(a) > 1e6):
            raise ValueError
        return _OPS[type(n.op)](a, b)
    try:
        value = ev(ast.parse(text.replace("^", "**").strip(), mode="eval").body)
        return f"{value:,.10g}" if isinstance(value, float) else f"{value:,}"
    except (SyntaxError, ValueError, KeyError, AttributeError, TypeError, ArithmeticError):
        return None


def local_suggestions(window, text, commands=False):
    app, out, low = window.app, [], text.lower().strip()
    if not low:
        if commands:
            tabs = sorted((t for t in window.tabs if t is not window.current), key=lambda t: -t.last_active)[:5]
            out += [tab_row(window, t) for t in tabs]
            out += [command_row(window, c) for c in COMMANDS if c[0] in
                    ("new_tab", "split", "assistant", "reader", "bookmarks", "history", "settings", "toggle_layout")]
        return out
    answer = calculate(text)
    if answer:
        out.append({"icon": "zap", "title": f"= {answer}", "sub": "Copy result", "copy": answer.replace(",", "")})
    hit = app.settings.shortcut(text)
    if hit:
        out.append({"icon": "search", "title": hit[1], "sub": f"Search {hit[0]['name']}", "url": app.settings.resolve(text), "typed": True})
    elif as_url(text):
        out.append({"icon": "globe", "title": text, "sub": "Open address", "url": as_url(text), "typed": True})
    else:
        engine = app.settings.engine()
        out.append({"icon": "search", "title": text, "sub": f"Search {engine['name'] if engine else 'the web'}",
                    "url": app.settings.resolve(text), "typed": True})
    words = low.split()
    match = lambda s: all(w in s.lower() for w in words)
    out += [tab_row(window, t) for t in window.tabs if t is not window.current and match(t.title + " " + t.url)][:4]
    if commands:
        found = [c for c in COMMANDS if match(c[1])]
        found.sort(key=lambda c: not c[1].lower().startswith(low))
        out += [command_row(window, c) for c in found[:6]]
    seen = {r.get("url") for r in out}
    for r in app.store.suggest(text, 7):
        if r["url"] not in seen:
            out.append({"icon": "star" if r["kind"] == "bookmark" else "history", "title": r["title"] or r["url"],
                        "sub": pretty(r["url"]), "url": r["url"], "pix": app.icon_cache.get(host_of(r["url"])), "typed": True})
    return out


def tab_row(window, t):
    return {"icon": "globe", "pix": t.icon, "title": t.title, "sub": "Switch to tab", "tab": t}


def command_row(window, c):
    return {"icon": c[3], "title": c[1], "sub": "", "hint": shortcut(window.app.settings, c[0]), "command": c[0]}


def pretty(url):
    url = honest(url)
    if url in ("khoj://newtab", "khoj://newtab/"):
        return ""
    if url.startswith("khoj://"):
        return url.rstrip("/")
    return re.sub(r"^https?://(www\.)?", "", url).rstrip("/") if url.startswith("https://") else url.rstrip("/")


class RowList(QWidget):
    chosen = Signal(dict, object)       # row, keyboard modifiers
    filled = Signal()                   # the number of rows may have changed, so popups must refit

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows, self.index, self.p, self.top, self.max_rows = [], 0, None, 0, 9
        self.setMouseTracking(True)

    def set_rows(self, rows, keep=False):
        old = self.rows[self.index].get("title") if keep and self.index < len(self.rows) else None
        self.rows = rows
        self.index = next((i for i, r in enumerate(rows) if r["title"] == old), 0) if old else 0
        self.top = 0
        self.setFixedHeight(min(len(rows), self.max_rows) * self.row_height)
        self.update()
        self.filled.emit()

    row_height = 40

    def move_by(self, d):
        if self.rows:
            self.index = (self.index + d) % len(self.rows)
            if self.index < self.top:
                self.top = self.index
            elif self.index >= self.top + self.max_rows:
                self.top = self.index - self.max_rows + 1
            self.update()

    def current(self):
        return self.rows[self.index] if self.index < len(self.rows) else None

    def _at(self, e):
        i = self.top + int(e.position().y() // self.row_height)
        return i if 0 <= i < len(self.rows) else None

    def mouseMoveEvent(self, e):
        i = self._at(e)
        if i is not None and i != self.index:
            self.index = i
            self.update()

    def mousePressEvent(self, e):
        i = self._at(e)
        if i is not None:
            self.chosen.emit(self.rows[i], e.modifiers())

    def wheelEvent(self, e):
        self.top = max(0, min(len(self.rows) - self.max_rows, self.top - (1 if e.angleDelta().y() > 0 else -1)))
        self.update()

    def paintEvent(self, e):
        p, q, h = self.p, QPainter(self), self.row_height
        q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        fm = QFontMetrics(self.font())
        for n, r in enumerate(self.rows[self.top:self.top + self.max_rows]):
            box = QRectF(0, n * h, self.width(), h).adjusted(4, 1, -4, -1)
            if n + self.top == self.index:
                q.setPen(Qt.PenStyle.NoPen)
                q.setBrush(tint(p["accent"], 70 if p["dark"] else 40))
                q.drawRoundedRect(box, 8, 8)
            pix = r.get("pix")
            pm = (pix.pixmap(QSize(16, 16), self.devicePixelRatioF()) if pix and not pix.isNull()
                  else theme.pixmap(r["icon"], p["muted"].name(), 16, self.devicePixelRatioF()))
            q.drawPixmap(QPointF(box.left() + 12, box.center().y() - 8), pm)
            right = r.get("hint") or r["sub"]
            rw = min(fm.horizontalAdvance(right), int(box.width() * 0.42))
            title = fm.elidedText(r["title"], Qt.TextElideMode.ElideRight, int(box.width() - 64 - rw))
            q.setPen(p["text"])
            q.drawText(box.adjusted(40, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, title)
            q.setPen(p["muted"])
            q.drawText(box.adjusted(0, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       fm.elidedText(right, Qt.TextElideMode.ElideRight, rw + 4))


class SuggestInput(QLineEdit):
    """A line edit that feeds a RowList."""
    escaped = Signal()

    def __init__(self, window, rows, commands):
        super().__init__()
        self.win, self.rows, self.commands, self._gen = window, rows, commands, 0
        self._navigated = False
        self._later = QTimer(self, singleShot=True, interval=130)
        self._later.timeout.connect(self._remote)
        self.textEdited.connect(lambda _: self.refresh())

    def refresh(self):
        self._gen += 1
        self._navigated = False
        self.rows.set_rows(local_suggestions(self.win, self.text(), self.commands))
        if self.win.app.settings["search.suggest"] and not self.win.private and len(self.text().strip()) > 1:
            self._later.start()

    def _remote(self):
        text, gen = self.text().strip(), self._gen
        if as_url(text) or "://" in text or not text:
            return      # never send addresses to the suggestion service

        def got(words, error):
            if error or gen != self._gen or self._navigated or not self.rows.isVisible():
                return
            have = {r["title"].lower() for r in self.rows.rows}
            extra = [{"icon": "search", "title": w, "sub": "", "url": self.win.app.settings.search_url(w), "typed": True}
                     for w in words if w.lower() not in have]
            self.rows.set_rows(self.rows.rows + extra[:5], keep=True)
        run(lambda: services.suggest(text), got)

    def keyPressEvent(self, e):
        K = Qt.Key
        if e.key() in (K.Key_Down, K.Key_Up):
            self._navigated = True
            self.rows.move_by(1 if e.key() == K.Key_Down else -1)
        elif e.key() in (K.Key_Return, K.Key_Enter):
            row = self.rows.current() if self.rows.isVisible() else None
            if e.modifiers() & Qt.KeyboardModifier.ControlModifier and re.fullmatch(r"[\w-]+", self.text()):
                row = {"url": f"https://www.{self.text()}.com", "typed": True}
            elif not row and self.text().strip():
                row = {"url": self.win.app.settings.resolve(self.text()), "typed": True}
            if row:
                self.rows.chosen.emit(row, e.modifiers())
        elif e.key() == K.Key_Escape:
            self.escaped.emit()
        else:
            super().keyPressEvent(e)


class AddressBar(SuggestInput):
    def __init__(self, window):
        self.popup = QFrame(window, objectName="popup")
        rows = RowList(self.popup)
        super().__init__(window, rows, commands=False)
        self.setPlaceholderText("Search or enter address")
        self.setAccessibleName("Address bar")
        box = QVBoxLayout(self.popup)
        box.setContentsMargins(2, 6, 2, 6)
        box.addWidget(rows)
        self.popup.hide()
        self._url = ""
        rows.chosen.connect(self._chosen)
        rows.filled.connect(self._place)
        self.escaped.connect(self._escape)

    def set_url(self, url):
        self._url = url
        if not self.hasFocus():
            self.setText(pretty(url))
            self.setCursorPosition(0)

    def _place(self):
        if not self.rows.rows or not self.hasFocus():
            self.popup.hide()
            return
        at = self.mapTo(self.window(), QPoint(0, self.height() + 6))
        self.popup.setFixedSize(self.width(), self.rows.height() + 14)
        fresh = not self.popup.isVisible()
        self.popup.move(at)
        self.popup.show()
        self.popup.raise_()
        if fresh:
            motion.appear(self.popup, -6, motion.FAST)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.setText("" if not pretty(self._url) else honest(self._url))
        QTimer.singleShot(0, self.selectAll)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.popup.hide()
        self.set_url(self._url)

    def _escape(self):
        if self.popup.isVisible():
            self.popup.hide()
            self.setText(self._url)
            self.selectAll()
        else:
            self.win.focus_page()

    def _chosen(self, row, modifiers):
        self.popup.hide()
        self.win.focus_page()
        self.win.open_row(row, modifiers)

    def keyPressEvent(self, e):
        super().keyPressEvent(e)
        if self.rows.isVisible():
            self._place()


class Palette(QWidget):
    """Ctrl+K: tabs, pages, history and every command."""
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.card = QFrame(self, objectName="popup")
        self.rows = RowList(self.card)
        self.input = SuggestInput(window, self.rows, commands=True)
        self.input.setPlaceholderText("Search tabs, history, commands or the web")
        self.input.setMinimumHeight(44)
        box = QVBoxLayout(self.card)
        box.setContentsMargins(8, 8, 8, 8)
        box.addWidget(self.input)
        box.addWidget(self.rows)
        self.rows.chosen.connect(self._chosen)
        self.input.escaped.connect(self.close_)
        self.rows.filled.connect(self._fit)
        self.fresh = False
        self.hide()

    def open_(self, fresh=False):
        """fresh=True means the choice opens in a new tab."""
        self.fresh = fresh
        self.setGeometry(self.parentWidget().rect())
        self.input.clear()
        self.show()
        self.raise_()
        self.input.refresh()
        self._fit()
        self.shade = 0.0
        motion.run(self, self._shade, ms=motion.FAST)
        motion.appear(self.card, -14)
        self.input.setFocus()

    def _fit(self):
        w = min(640, self.width() - 40)
        self.card.setFixedWidth(w)
        self.card.layout().activate()
        self.card.setFixedHeight(self.card.layout().sizeHint().height())
        motion._stop(self.card)         # typing right after opening: settle at once
        self.card.setGraphicsEffect(None)
        self.card.move((self.width() - w) // 2, max(40, self.height() // 6))

    shade = 1.0

    def _shade(self, v):
        self.shade = v
        self.update()

    def close_(self):
        self.hide()
        self.win.focus_page()

    def mousePressEvent(self, e):
        self.close_()

    def paintEvent(self, e):
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, int(110 * self.shade)))

    def _chosen(self, row, modifiers):
        self.close_()
        if self.fresh and row.get("url"):
            modifiers = Qt.KeyboardModifier.AltModifier
        self.win.open_row(row, modifiers)
