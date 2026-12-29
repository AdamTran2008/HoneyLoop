"""HoneyLoop's own drawings: the honeycomb, flower patches, faces and job badges."""
import math
import random

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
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
        self.goal, self.time, self.next, self.smooth = None, 0.0, None, False
        self.setFixedSize(width, round(self.r * 1.84 * .92 * (self.ROWS + .72)))
        self.setMouseTracking(names)

    def show_bees(self, bees, count=None, following=None):
        """following: the bee to replace next, drawn with an edge."""
        self.bees, self.count, self.next = list(bees), count or max(len(bees), 1), following
        self.update()

    def set(self, value):
        value = max(0.0, min(1.0, value))
        if self.level is None:
            self.level = value
        if value != self.goal:
            self.goal = value
            if not self.smooth:
                self.level = value
            self.update()

    def flow(self, seconds, moving):
        """Let the honey rise to its new height, and ripple while the macro is gathering."""
        if self.goal is None:
            return
        gap = self.goal - self.level
        if abs(gap) > .001:
            self.level += gap * min(1, seconds * 4)
        elif not moving:
            return
        self.time += seconds if moving else 0
        self.update()

    def middle(self, i):
        line, col = divmod(i, 5)
        step = self.r * 1.84 * .92
        return (self.r * 1.02 + col * self.r * 1.52,
                self.height() - step * (line + .55) - (step / 2 if col % 2 else 0))

    def paintEvent(self, _):
        p = _painter(self)
        cells = [hexagon(*self.middle(i), self.r * .9) for i in range(50)]
        for i, cell in enumerate(cells):
            p.setBrush(QColor(WELL if i < self.count else "#1d2936"))
            p.drawPolygon(cell)
        if self.level:
            top, tilt = self.height() * (1 - self.level), 9 * math.cos(self.time * 1.6)
            wave = QPainterPath(QPointF(0, self.height()))
            wave.lineTo(0, top)
            wave.cubicTo(self.width() * .3, top - tilt, self.width() * .6, top + tilt, self.width(), top)
            wave.lineTo(self.width(), self.height())
            wave.closeSubpath()
            p.setBrush(QColor(HONEY))
            p.setClipPath(wave)
            for cell in cells:
                p.drawPolygon(cell)
            p.setClipping(False)
        for i, bee in enumerate(self.bees[:50]):
            x, y = self.middle(i)
            rarity, color = BEES.get(bee.name, ("", None))
            shade = QColor(RARITY.get(rarity) or {"red": RED, "blue": BLUE, "white": WHITE}.get(color, "#5b6b7d"))
            if bee.gifted:
                p.setBrush(QColor(HONEY))
                p.drawPolygon(hexagon(x, y, self.r * 1.0))
            p.setBrush(shade)
            p.drawPolygon(hexagon(x, y, self.r * (.8 if bee.gifted else .9)))
            if i == self.next:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#ffffff"), 3.5))
                p.drawPolygon(hexagon(x, y, self.r * .93))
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
    """A piece of a flower field, with bees over it when there is room. They fly while gathering."""

    def __init__(self, field, height=48, radius=10, bees=3):
        super().__init__()
        self.field, self.radius, self.bees, self.time = field, radius, bees, 0.0
        self.setFixedHeight(height)

    def show_field(self, field):
        if field != self.field:
            self.field = field
            self.update()

    def flow(self, seconds, moving):
        if moving:
            self.time += seconds
            self.update()

    @staticmethod
    @lru_cache(maxsize=80)
    def picture(field, size):
        """Drawn once at double size: the flowers are too many to draw for every frame."""
        pix = QPixmap(size * 2)
        pix.setDevicePixelRatio(2)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        if field in FIELDS:
            _flowers(p, field, size.width(), size.height())
        else:
            p.fillRect(0, 0, size.width(), size.height(), QColor(RAISED))
        p.end()
        return pix

    def paintEvent(self, _):
        p = _painter(self)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), self.radius, self.radius)
        p.setClipPath(shape)
        p.drawPixmap(self.rect(), self.picture(self.field, self.size()))
        for i in range(self.bees if self.field in FIELDS else 0):
            t, w, h = self.time * .5 + i * 2.3, self.width(), self.height()
            x = w * (.5 + .36 * math.sin(t * (.6 + i * .17) + i))
            y = h * (.5 + .22 * math.sin(t * (1.5 + i * .3)))
            left = math.cos(t * (.6 + i * .17) + i) < 0
            fly = abs(math.sin(self.time * 22 + i)) if self.time else .8
            _bee(p, x, y, (HONEY, BLUE, RED)[i % 3], left, fly)


def _flowers(p, field, width, height):
    grass, colors = FIELDS[field]
    p.fillRect(0, 0, width, height, QColor(grass))
    dice, gap = random.Random(field), 15
    for n, y in enumerate(range(5, height + gap, gap)):
        for x in range(4 + (n % 2) * gap // 2, width + gap, gap):
            c, r = QColor(dice.choice(colors)), 2.1 + dice.random() * .5
            p.setBrush(c)
            for k in range(5):
                a = k * 2 * math.pi / 5 + dice.random()
                p.drawEllipse(QPointF(x + r * 1.25 * math.cos(a), y + r * 1.25 * math.sin(a)), r, r)
            p.setBrush(QColor("#ffe27a" if c.name() != "#ffc629" else "#8a5a1c"))
            p.drawEllipse(QPointF(x, y), r * .7, r * .7)


def _bee(p, x, y, color, left, wing):
    """A square bee from the side, like the ones in the game."""
    p.save()
    p.translate(x, y)
    p.scale(-1 if left else 1, 1)
    p.setBrush(QColor(0, 0, 0, 55))
    p.drawEllipse(QPointF(0, 17), 11, 3)
    p.setBrush(QColor(255, 255, 255, 190))
    p.drawEllipse(QPointF(-3, -12), 6, 3 + 6 * wing)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(-13, -9, 26, 19), 5, 5)
    p.setBrush(QColor(INK))
    p.drawRect(QRectF(-8, -9, 5, 19))
    p.drawRect(QRectF(1, -9, 4, 19))
    p.drawEllipse(QPointF(9.5, -2), 1.7, 2.3)
    p.restore()


SPRINKLER = {"basic": ("#aab6c1", 1), "silver": ("#e3ebf2", 2), "golden": (HONEY, 3),
             "diamond": ("#8fe3f5", 4), "supreme": ("#bda4ff", 1)}


def sprinkler(p, area, kind):
    """A sprinkler head with water: as many as the game lets you place."""
    x, y = area.center().x(), area.bottom()
    if kind not in SPRINKLER:
        p.setPen(QPen(QColor(MUTED), 3, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(x, area.center().y()), 13, 13)
        p.drawLine(QPointF(x - 9, area.center().y() + 9), QPointF(x + 9, area.center().y() - 9))
        return
    color, many = SPRINKLER[kind]
    big = {1: 1.7, 2: 1.6}.get(many, 1.4) * (1.2 if kind == "supreme" else 1)
    for i in range(many):
        at = x + (i - (many - 1) / 2) * 26 * big
        p.setBrush(QColor(BLUE))
        for k in (-2, -1, 0, 1, 2):
            p.drawEllipse(QPointF(at + k * 4.6 * big, y - (29 - abs(k) * abs(k) * 2.6) * big), 1.7 * big, 2.1 * big)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(at - 2.5 * big, y - 16 * big, 5 * big, 16 * big), 2, 2)
        p.drawRoundedRect(QRectF(at - 7 * big, y - 20 * big, 14 * big, 7 * big), 3, 3)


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
