"""Choosing by picture: fields, sprinklers, colours and hotbar slots."""
from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QGridLayout, QHBoxLayout,
                               QWidget)

from .art import Patch, font, hexagon, sprinkler
from .theme import BAD, BODY, HONEY, INK, LINE, MUTED, RAISED, TEXT, WELL


class Tile(QAbstractButton):
    """One picture to pick. Chosen: a honey edge. `draw(painter, area)` makes the picture."""

    def __init__(self, text, draw=None, note="", size=QSize(112, 92), checkable=True):
        super().__init__(checkable=checkable, text=text)
        self.draw, self.note = draw, note
        self.setFixedSize(size)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(f"{text} {note}".strip())
        self.setAttribute(Qt.WA_Hover)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        edge = HONEY if self.isChecked() else TEXT if self.hasFocus() else MUTED if self.underMouse() else None
        p.setPen(QPen(QColor(edge), 2.5) if edge else Qt.NoPen)
        p.setBrush(QColor(RAISED))
        p.drawRoundedRect(area, 11, 11)
        low = 22 if self.text() else 0
        if self.draw:
            p.save()
            if not self.isEnabled():
                p.setOpacity(.35)
            p.setPen(Qt.NoPen)
            self.draw(p, area.adjusted(5, 5, -5, -low - 3 if low else -5))
            p.restore()
        if self.text():
            f = font(12.5, BODY)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(TEXT if self.isEnabled() else MUTED))
            p.drawText(area.adjusted(3, area.height() - low, -3, -2), Qt.AlignCenter, self.text())
        if self.note:
            f = font(11.5, BODY)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(BAD))
            p.drawText(area.adjusted(3, 3, -3, -low), Qt.AlignCenter, self.note)


def patch(key):
    """A drawing of a field for a Tile."""
    def draw(p, area):
        clip = QPainterPath()
        clip.addRoundedRect(area, 7, 7)
        p.setClipPath(clip)
        p.drawPixmap(area.toRect(), Patch.picture(key, area.toRect().size()))
    return draw


def cell(color):
    def draw(p, area):
        p.setBrush(QColor(color))
        r = area.height() * .5
        for dx, dy, k in ((-.8, 0, .92), (.8, 0, .92), (0, 0, 1)):
            p.setOpacity(p.opacity() if k == 1 else .45)
            p.drawPolygon(hexagon(area.center().x() + dx * r * 1.75, area.center().y() + dy, r * .9 * k))
            p.setOpacity(1)
    return draw


def tool(kind):
    return lambda p, area: sprinkler(p, area, kind)


class Choice(QWidget):
    """A few pictures, one of them chosen. options: (value, text, drawing)."""

    def __init__(self, options, value, changed, size=QSize(112, 92), name="", across=0):
        super().__init__()
        self.setAccessibleName(name)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        self.group = QButtonGroup(self)
        for i, (v, text, draw) in enumerate(options):
            t = Tile(text, draw, size=size)
            t.setAccessibleName(f"{name}: {text}")
            t.setChecked(v == value)
            t.clicked.connect(lambda _=0, v=v: changed(v))
            self.group.addButton(t)
            grid.addWidget(t, i // (across or 99), i % (across or 99))
        grid.setColumnStretch(98, 1)


class FieldPicker(QAbstractButton):
    """Shows a field; a click opens all of them as pictures."""

    def __init__(self, fields, value, changed, needs=None, bees=50, none="", size=QSize(190, 56), name=""):
        """fields: key -> name. needs: key -> bees. none: the text for 'no field', if allowed."""
        super().__init__()
        self.fields, self.value, self.changed = fields, value, changed
        self.needs, self.bees, self.none, self.over = needs or {}, bees, none, 0.0
        self.setFixedSize(size)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setAccessibleName(f"{name}: {fields.get(value, none)}")
        self.setToolTip("Choose another field")
        self.clicked.connect(self.open)

    def set(self, over):
        """How much of its time is over, 0 to 1."""
        over = max(0.0, min(1.0, over))
        if abs(over - self.over) > .002 or (over == 0) != (self.over == 0):
            self.over = over
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        shape = QPainterPath()
        shape.addRoundedRect(area, 11, 11)
        p.save()
        p.setClipPath(shape)
        text, h = self.fields.get(self.value, self.none), area.height()
        if self.value in self.fields:
            p.drawPixmap(self.rect(), Patch.picture(self.value, self.size()))
        else:
            p.fillRect(self.rect(), QColor(RAISED))
        p.setPen(Qt.NoPen)
        f = font(15)
        p.setFont(f)
        wide = p.fontMetrics().horizontalAdvance(text) + 38
        sign = QRectF(8, h / 2 - 13, min(wide, area.width() - 14), 28)  # a sign, so the name is readable
        if self.value in self.fields:
            p.setBrush(QColor(20, 30, 41, 225))
            p.drawRoundedRect(sign, 8, 8)
        p.setPen(QColor(TEXT if self.value in self.fields else MUTED))
        p.drawText(sign.adjusted(10, 0, -20, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
        x, y = sign.right() - 13, sign.center().y()
        p.setPen(QPen(QColor(MUTED), 1.8, Qt.SolidLine, Qt.RoundCap))
        p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])
        if self.over:
            p.fillRect(QRectF(0, self.height() - 6, self.width(), 6), QColor(0, 0, 0, 130))
            p.fillRect(QRectF(0, self.height() - 6, self.width() * self.over, 6), QColor(HONEY))
        p.restore()
        if self.hasFocus() or self.underMouse():
            p.setPen(QPen(QColor(HONEY if self.underMouse() else TEXT), 2))
            p.drawPath(shape)

    def open(self):
        self.popup = box = QFrame(self, Qt.Popup)
        box.setAttribute(Qt.WA_DeleteOnClose)
        box.setObjectName("popup")
        grid = QGridLayout(box)
        grid.setContentsMargins(12, 12, 12, 12)
        grid.setSpacing(8)
        choices = list(self.fields.items()) + ([("", self.none)] if self.none else [])
        for i, (key, text) in enumerate(choices):
            need = self.needs.get(key, 0)
            t = Tile(text, patch(key) if key else None, f"{need} bees" if need > self.bees else "",
                     QSize(108, 74))
            t.setChecked(key == self.value)
            t.setEnabled(need <= self.bees or key == self.value)
            t.clicked.connect(lambda _=0, k=key: self.pick(k))
            grid.addWidget(t, i // 5, i % 5)
        box.adjustSize()
        at, screen = self.mapToGlobal(QPoint(0, self.height() + 6)), self.screen().availableGeometry()
        at.setX(max(screen.left(), min(at.x(), screen.right() - box.width())))
        if at.y() + box.height() > screen.bottom():
            at.setY(max(screen.top(), self.mapToGlobal(QPoint(0, -6)).y() - box.height()))
        box.move(at)
        box.show()

    def pick(self, key):
        self.popup.close()
        if key != self.value:
            self.value = key
            self.update()
            self.changed(key)


class Hotbar(QWidget):
    """The seven hotbar slots of the game, one of them chosen."""

    def __init__(self, value, changed, name=""):
        super().__init__()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        self.group = QButtonGroup(self)
        for n in range(1, 8):
            b = Slot(n)
            b.setAccessibleName(f"{name} {n}")
            b.setChecked(n == value)
            b.clicked.connect(lambda _=0, n=n: changed(n))
            self.group.addButton(b)
            box.addWidget(b)


class Slot(QAbstractButton):
    def __init__(self, n):
        super().__init__(checkable=True)
        self.n = n
        self.setFixedSize(32, 34)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        edge = TEXT if self.hasFocus() else MUTED if self.underMouse() else LINE
        p.setPen(Qt.NoPen if on and not self.hasFocus() else QPen(QColor(edge), 1.5))
        p.setBrush(QColor(HONEY if on else WELL))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        p.setPen(QColor(INK if on else MUTED))
        p.setFont(font(15))
        p.drawText(self.rect(), Qt.AlignCenter, str(self.n))


class Tally(QWidget):
    """How the hive is made up: one bar per kind of bee."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self.setMinimumWidth(190)

    def show_rows(self, rows):
        """rows: (name, colour, number)."""
        self.rows = rows
        self.setFixedHeight(max(1, len(rows)) * 44)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        most = max([n for *_, n in self.rows] + [1])
        for i, (name, color, n) in enumerate(self.rows):
            y, w = i * 44, self.width()
            p.setPen(QColor(TEXT))
            p.setFont(font(14, BODY))
            p.drawText(QRectF(0, y, w, 22), Qt.AlignVCenter | Qt.AlignLeft, name)
            p.setFont(font(16))
            p.drawText(QRectF(0, y, w, 22), Qt.AlignVCenter | Qt.AlignRight, str(n))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(WELL))
            p.drawRoundedRect(QRectF(0, y + 26, w, 8), 4, 4)
            if n:
                p.setBrush(QColor(color))
                p.drawRoundedRect(QRectF(0, y + 26, max(8, w * n / most), 8), 4, 4)
