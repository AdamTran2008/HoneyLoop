"""HoneyLoop's own drawings: the honeycomb, flower patches, faces and job badges."""
import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QToolTip, QWidget

from ..hive import BEES
from .theme import DISPLAY, HONEY, INK, MUTED, RAISED, WELL

RED, BLUE, WHITE = "#f0625a", "#4fa8f6", "#f7f2e4"
# grass and flowers of each field
FIELDS = {
    "sunflower": ("#5f9e3e", ("#ffc629", "#ffc629", WHITE)), "dandelion": ("#6cab49", (WHITE, WHITE, "#ffe27a")),
    "mushroom": ("#5b8f43", (RED, RED, WHITE)), "blueflower": ("#4f9358", (BLUE, BLUE, "#8cc9ff")),
    "clover": ("#4b9a4c", ("#8fd36c", RED, BLUE, WHITE)), "bamboo": ("#3f8a5d", (BLUE, "#9be08a", BLUE)),
    "spider": ("#7b8a6a", (WHITE, WHITE, "#d8d8d8")), "strawberry": ("#569544", (RED, RED, "#ff9b93")),
    "pineapple": ("#7ba03e", ("#ffd84d", WHITE)), "stump": ("#4a8560", (BLUE, "#b98a5c")),
    "cactus": ("#8c9a4b", (RED, BLUE, "#6fbf5a")), "pumpkin": ("#7a913b", ("#ff9a3d", "#ff9a3d", WHITE)),
    "pinetree": ("#2f7358", (BLUE, "#7fc4ff")), "rose": ("#4d7f45", (RED, "#ff8f9c")),
    "mountaintop": ("#7d8f9b", (RED, BLUE, WHITE)), "pepper": ("#6d7f3b", (RED, "#ff8a3d")),
    "coconut": ("#c9ab6c", (WHITE, "#f1dfb5")),
}
RARITY = {"mythic": "#bda4ff", "event": "#93d66f"}


def _painter(widget):
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    return p


def font(size, family=DISPLAY):
    f = QFont(family)
    f.setPixelSize(max(7, round(size)))
    return f


def hexagon(x, y, r):
    """Flat on top, like the cells in the game."""
    return QPolygonF([QPointF(x + r * math.cos(a * math.pi / 3), y + r * math.sin(a * math.pi / 3) * .92)
                      for a in range(6)])


class Comb(QWidget):
    """The hive: five columns of cells, filled from the bottom left like in the game.

    With `fill`, honey rises through it: that is the backpack. With bees, each cell shows one.
    """
    ROWS = 10

    def __init__(self, width=250, names=False):
        super().__init__()
        self.r = width / 8.1
        self.names, self.bees, self.count, self.level = names, [], 50, None
        self.setFixedSize(width, round(self.r * 1.84 * .92 * (self.ROWS + .72)))
        self.setMouseTracking(names)

    def show_bees(self, bees, count=None):
        self.bees, self.count = list(bees), count or max(len(bees), 1)
        self.update()

    def set(self, value):
        value = max(0.0, min(1.0, value))
        if self.level is None or abs(value - self.level) > .002:
            self.level = value
            self.update()

    def middle(self, i):
        line, col = divmod(i, 5)
        step = self.r * 1.84 * .92
        return (self.r * 1.02 + col * self.r * 1.52,
                self.height() - step * (line + .55) - (step / 2 if col % 2 else 0))

    def paintEvent(self, _):
        p = _painter(self)
        cells = [hexagon(*self.middle(i), self.r * .9) for i in range(50)]
        comb = QPainterPath()
        for i, cell in enumerate(cells):
            p.setBrush(QColor(WELL if i < self.count else "#1d2936"))
            p.drawPolygon(cell)
            comb.addPolygon(cell)
            comb.closeSubpath()
        if self.level:
            top = self.height() * (1 - self.level)
            wave = QPainterPath(QPointF(0, self.height()))
            wave.lineTo(0, top)
            wave.cubicTo(self.width() * .3, top - 9, self.width() * .6, top + 9, self.width(), top)
            wave.lineTo(self.width(), self.height())
            wave.closeSubpath()
            p.setBrush(QColor(HONEY))
            p.drawPath(comb.intersected(wave))
        for i, bee in enumerate(self.bees[:50]):
            x, y = self.middle(i)
            rarity, color = BEES.get(bee.name, ("", None))
            shade = QColor(RARITY.get(rarity) or {"red": RED, "blue": BLUE, "white": WHITE}.get(color, "#5b6b7d"))
            if bee.gifted:
                p.setBrush(QColor(HONEY))
                p.drawPolygon(hexagon(x, y, self.r * 1.0))
            p.setBrush(shade)
            p.drawPolygon(hexagon(x, y, self.r * (.8 if bee.gifted else .9)))
            p.setPen(QColor(INK))
            p.setFont(font(min(self.r * .42, self.r * 2.45 / max(len(bee.name), 1))))
            p.drawText(QRectF(x - self.r, y - self.r, 2 * self.r, 2 * self.r), Qt.AlignCenter, bee.name)
            p.setPen(Qt.NoPen)

    def mouseMoveEvent(self, event):
        at = event.position()
        for i, bee in enumerate(self.bees[:50]):
            x, y = self.middle(i)
            if math.hypot(at.x() - x, at.y() - y) < self.r * .8:
                rarity = BEES.get(bee.name, ("not recognised", None))[0]
                return QToolTip.showText(event.globalPosition().toPoint(),
                                         f"{'Gifted ' if bee.gifted else ''}{bee.name} Bee, {rarity}")
        QToolTip.hideText()


class Patch(QWidget):
    """A piece of a flower field. `set` shows how much of its time is over."""

    def __init__(self, field, width=84, height=48, radius=10, flowers=None):
        super().__init__()
        self.field, self.radius, self.value = field, radius, 0.0
        self.flowers = flowers
        if width:
            self.setFixedWidth(width)
        self.setFixedHeight(height)

    def show_field(self, field):
        self.field = field
        self.update()

    def set(self, value):
        value = max(0.0, min(1.0, value))
        if abs(value - self.value) > .002:
            self.value = value
            self.update()

    def paintEvent(self, _):
        p = _painter(self)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), self.radius, self.radius)
        p.setClipPath(shape)
        if self.field not in FIELDS:
            p.fillRect(self.rect(), QColor(RAISED))
            return
        grass, colors = FIELDS[self.field]
        p.fillRect(self.rect(), QColor(grass))
        dice, gap = random.Random(self.field), 15
        for n, y in enumerate(range(5, self.height() + gap, gap)):
            for x in range(4 + (n % 2) * gap // 2, self.width() + gap, gap):
                c, r = QColor(dice.choice(colors)), 2.1 + dice.random() * .5
                p.setBrush(c)
                for k in range(5):
                    a = k * 2 * math.pi / 5 + dice.random()
                    p.drawEllipse(QPointF(x + r * 1.25 * math.cos(a), y + r * 1.25 * math.sin(a)), r, r)
                p.setBrush(QColor("#ffe27a" if c.name() != "#ffc629" else "#8a5a1c"))
                p.drawEllipse(QPointF(x, y), r * .7, r * .7)
        if self.value:
            p.fillRect(QRectF(0, self.height() - 6, self.width(), 6), QColor(0, 0, 0, 120))
            p.fillRect(QRectF(0, self.height() - 6, self.width() * self.value, 6), QColor(HONEY))


class Face(QWidget):
    """A bear, or a square bee, in the colour of the quest giver."""

    def __init__(self, giver, color, on=True, size=46):
        super().__init__()
        self.setFixedSize(size, size)
        self.giver, self.color, self.on = giver, QColor(color), on

    def paintEvent(self, _):
        p = _painter(self)
        p.scale(self.width() / 46, self.height() / 46)
        p.setOpacity(1 if self.on else .38)
        fur, dark = self.color, QColor(INK)
        if self.giver in ("bucko", "riley"):
            p.setBrush(QColor(255, 255, 255, 150))
            p.drawEllipse(QPointF(7, 16), 7, 5)
            p.drawEllipse(QPointF(39, 16), 7, 5)
            p.setBrush(fur)
            p.drawRoundedRect(QRectF(9, 10, 28, 28), 6, 6)
            p.setBrush(dark)
            p.drawRect(QRectF(9, 30, 28, 4))
        else:
            ears = QColor("#2b2d33") if self.giver == "panda" else fur
            p.setBrush(ears)
            p.drawEllipse(QPointF(11, 12), 7, 7)
            p.drawEllipse(QPointF(35, 12), 7, 7)
            p.setBrush(fur)
            p.drawEllipse(QPointF(23, 25), 18, 17)
            if self.giver == "panda":
                p.setBrush(ears)
                p.drawEllipse(QPointF(16, 22), 5, 6)
                p.drawEllipse(QPointF(30, 22), 5, 6)
            p.setBrush(fur.lighter(150) if fur.lightness() < 170 else QColor("#ffffff"))
            p.drawEllipse(QPointF(23, 31), 8, 6)
            p.setBrush(dark)
            p.drawEllipse(QPointF(23, 28.5), 3, 2.2)
        light = self.giver in ("panda", "black")
        p.setBrush(QColor("#ffffff") if light else dark)
        p.drawEllipse(QPointF(16, 22), 2.3, 2.8)
        p.drawEllipse(QPointF(30, 22), 2.3, 2.8)
        if self.giver == "science":  # his glasses
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(dark, 1.8))
            p.drawEllipse(QPointF(16, 22), 5.5, 5.5)
            p.drawEllipse(QPointF(30, 22), 5.5, 5.5)
            p.drawLine(QPointF(21.5, 22), QPointF(24.5, 22))


class Badge(QWidget):
    """A coloured cell with a line drawing: what a job is about."""

    def __init__(self, image, color, on=True, size=44):
        super().__init__()
        from .widgets import icon
        self.setFixedSize(size, size)
        self.color, self.on, self.image = QColor(color), on, image
        self.dark, self.dim = icon(image, INK, 24), icon(image, MUTED, 24)

    def light(self, on):
        self.on = on
        self.update()

    def paintEvent(self, _):
        p = _painter(self)
        c = self.width() / 2
        p.setBrush(self.color if self.on else QColor(RAISED))
        p.setPen(QPen(p.brush().color(), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolygon(hexagon(c, c, c - 3))
        p.drawPixmap(round(c - 12), round(c - 12), self.dark if self.on else self.dim)
