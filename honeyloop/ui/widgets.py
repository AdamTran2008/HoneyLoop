"""The look of HoneyLoop: colours, icons and the small parts every page is built from."""
from pathlib import Path

from PySide6.QtCore import (Property, QByteArray, QEasingCurve, QPointF, QPropertyAnimation, QRectF,
                            QSize, Qt, Signal)
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QComboBox, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

BG, RAIL, CARD, RAISED, LINE = "#16171b", "#121317", "#1f2127", "#2b2e37", "#30333d"
TEXT, MUTED, HONEY, GOOD, BAD = "#f1f2f5", "#9aa0ad", "#f7b718", "#45c98a", "#ef5b5b"
HERE = Path(__file__).parent.as_posix()

STYLE = f"""
* {{ font-family: 'Segoe UI'; font-size: 14px; color: {TEXT}; outline: none; }}
QMainWindow, #page, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {BG}; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 6px; }}
#top, #rail, #bar {{ background: {RAIL}; }}
#top {{ border-bottom: 1px solid #23252c; }} #bar {{ border-top: 1px solid #23252c; }}
#brand {{ font-size: 17px; font-weight: 700; }}
#tab {{ border: none; background: transparent; padding: 0 14px; font-size: 14px; font-weight: 600;
    color: {MUTED}; border-bottom: 3px solid transparent; border-top: 3px solid transparent; }}
#tab:hover {{ color: {TEXT}; }}
#tab:checked {{ color: {TEXT}; border-bottom-color: {HONEY}; }}
#tab:focus {{ color: {HONEY}; }}
#railbutton {{ border: none; border-radius: 12px; background: transparent; }}
#railbutton:hover {{ background: {CARD}; }}
#railbutton:checked {{ background: {RAISED}; }}
#railbutton:focus {{ border: 1px solid {HONEY}; }}
#card, #tile {{ background: {CARD}; border: 1px solid #272a32; border-radius: 12px; }}
#hero {{ background: #26221a; border: 1px solid #4a3d1c; border-radius: 14px; }}
#h1 {{ font-size: 22px; font-weight: 700; }}
#h2 {{ font-size: 19px; font-weight: 700; }}
#value {{ font-size: 21px; font-weight: 700; }}
#name {{ font-weight: 600; }}
#muted {{ color: {MUTED}; font-size: 13px; }}
#badge {{ background: {RAISED}; color: {MUTED}; border-radius: 9px; padding: 2px 9px; font-size: 12px; }}
#ready {{ background: #1d3a2c; color: {GOOD}; border-radius: 9px; padding: 2px 9px; font-size: 12px; }}
#locked {{ background: #3a2424; color: #ff9b9b; border-radius: 9px; padding: 2px 9px; font-size: 12px; }}
QLineEdit, QPlainTextEdit {{ background: {RAIL}; border: 1px solid {LINE}; border-radius: 8px;
    padding: 7px 10px; selection-background-color: #6b5312; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {HONEY}; }}
QPlainTextEdit {{ font-family: 'Cascadia Mono', Consolas; font-size: 12px; color: #c9ccd5; }}
QComboBox {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 8px;
    padding: 6px 10px; min-width: 104px; min-height: 20px; }}
QComboBox:hover {{ background: #343843; }}
QComboBox:disabled {{ color: #666b77; background: #23252c; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({HERE}/chevron.svg); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE};
    selection-background-color: #4b4120; padding: 4px; }}
#primary, #ghost, #danger, #small {{ border-radius: 9px; padding: 10px 16px; font-weight: 600; border: 1px solid transparent; }}
#primary {{ background: {HONEY}; color: #1d1400; }} #primary:hover {{ background: #ffc93f; }}
#primary:disabled {{ background: #3a3425; color: #8d7a45; }}
#ghost, #small {{ background: {RAISED}; }} #ghost:hover, #small:hover {{ background: #383c48; }}
#ghost:disabled, #small:disabled {{ color: #5d616c; background: #202228; }}
#small {{ padding: 6px 10px; border-radius: 8px; }}
#danger {{ background: #3a2226; color: #ff9b9b; }} #danger:hover {{ background: #4b292e; }}
#danger:disabled {{ color: #5d616c; background: #202228; }}
#primary:focus, #ghost:focus, #danger:focus, #small:focus {{ border-color: {HONEY}; }}
#step {{ border: none; background: transparent; font-size: 17px; font-weight: 600; color: {MUTED}; }}
#step:hover {{ color: {HONEY}; }} #step:disabled {{ color: #4a4e59; }}
#stepbox {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 8px; }}
#stepbox[locked="true"] {{ background: #23252c; }}
#stepvalue {{ background: transparent; border: none; padding: 0; font-weight: 600; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3a3e49; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #525766; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
"""

# Drawn for HoneyLoop: 24 x 24, one line weight.
ICONS = {
    "flower": '<circle cx="12" cy="12" r="2.6"/><path d="M12 9.4c-3-2.2-3-6.4 0-6.4s3 4.2 0 6.4m0 5.2c-3 2.2-3 6.4 0 6.4s3-4.2 0-6.4M9.4 12C7.2 9 3 9 3 12s4.2 3 6.4 0m5.2 0c2.2-3 6.4-3 6.4 0s-4.2 3-6.4 0"/>',
    "bag": '<path d="M5 9h14l1 11H4zM9 9V7a3 3 0 0 1 6 0v2M9 13.5h6"/>',
    "drop": '<path d="M12 3.5c3.6 4.3 6 7.2 6 10.3a6 6 0 0 1-12 0c0-3.100 2.400-6 6-10.300zM9.500 14.500a2.700 2.700 0 0 0 2.500 2.500"/>',
    "keys": '<rect x="3" y="7" width="18" height="10" rx="2"/><path d="M7 11h.01M11 11h.01M15 11h.01M8 14h8"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11M4.500 6h.01M4.500 12h.01M4.500 18h.01"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.100 2.100M16.300 16.300l2.100 2.100M5.600 18.400l2.100-2.100M16.300 7.700l2.100-2.100"/>',
    "bug": '<ellipse cx="12" cy="13.500" rx="4.500" ry="6"/><path d="M9.500 8.500a2.500 2.500 0 0 1 5 0M7.500 13.500H3.500M20.500 13.500h-4M8.500 10 5 7M15.500 10 19 7M8.500 17.500 5.500 20M15.500 17.500l3 2.500M12 10v9"/>',
    "crown": '<path d="M4 18h16M4 15 3 7l5 4 4-6 4 6 5-4-1 8z"/>',
    "clock": '<circle cx="12" cy="12" r="8.500"/><path d="M12 7v5l3.500 2"/>',
    "cards": '<rect x="4" y="4" width="10" height="13" rx="2"/><path d="M17 7.500 20 8l-2 12-9-1.500M9 8.500v4M7 10.500h4"/>',
    "pot": '<path d="M6 12h12l-1.500 9h-9zM12 12V8M12 8c0-3 2-4.500 5-4.500C17 6.500 15 8 12 8zM12 9.500c0-2-1.500-3.500-4.500-3.500 0 2.500 1.500 3.500 4.500 3.500z"/>',
    "hive": '<path d="M12 3l4 2.300v4.600L12 12.200 8 9.900V5.300zM7.500 11.500l4 2.300v4.600l-4 2.300-4-2.300v-4.600zM16.500 11.500l4 2.300v4.600l-4 2.300-4-2.300v-4.600z"/>',
    "gauge": '<path d="M4.500 18a9 9 0 1 1 15 0M12 13l4-4.500M12 13h.01"/>',
    "save": '<path d="M6 3.500h12v17l-6-4.500-6 4.500z"/>',
    "home": '<path d="M4 11 12 4l8 7v9h-5.500v-6h-5v6H4z"/>',
    "repeat": '<path d="M4.500 12a7.500 7.500 0 0 1 13-5.100L20 9.500M20 4.500v5h-5M19.500 12a7.500 7.500 0 0 1-13 5.100L4 14.500M4 19.500v-5h5"/>',
    "chat": '<path d="M4 5h16v11h-9l-4.500 4v-4H4z"/><path d="M8.500 10.500h.01M12 10.500h.01M15.500 10.500h.01"/>',
    "info": '<circle cx="12" cy="12" r="8.500"/><path d="M12 11v5M12 8h.01"/>',
    "play": '<path d="M7 5l12 7-12 7z" fill="COLOR"/>',
    "pause": '<path d="M8 5v14M16 5v14" stroke-width="3"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.500" fill="COLOR"/>',
}


def icon(name, color=MUTED, size=24):
    body = ICONS[name].replace("COLOR", color)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="none" stroke="{color}" '
           f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</g></svg>')
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pix.setDevicePixelRatio(2)
    return pix


def label(text, name=None, wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    if name in ("badge", "ready", "locked"):  # a pill, not as tall as its row
        w.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    if wrap:  # otherwise a wrapped line claims too little height in a row
        w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    return w


def button(text, slot, name="ghost", image=None, tip=None):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if image:
        b.setIcon(QIcon(icon(image, "#1d1400" if name == "primary" else TEXT, 18)))
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    b.clicked.connect(lambda: slot())
    return b


def row(*widgets, stretch=None, spacing=12):
    box = QHBoxLayout()
    box.setSpacing(spacing)
    box.setContentsMargins(0, 0, 0, 0)
    for i, w in enumerate(widgets):
        grow = 1 if i == stretch else 0
        box.addWidget(w, grow) if isinstance(w, QWidget) else box.addLayout(w, grow)
    return box


def column(*items, spacing=2):
    box = QVBoxLayout()
    box.setSpacing(spacing)
    box.setContentsMargins(0, 0, 0, 0)
    for i in items:
        box.addWidget(i) if isinstance(i, QWidget) else box.addLayout(i)
    return box


def card(*items, name="card"):
    f = QFrame(objectName=name)
    box = QVBoxLayout(f)
    box.setContentsMargins(18, 14, 18, 14)
    box.setSpacing(14)
    for i in items:
        box.addWidget(i) if isinstance(i, QWidget) else box.addLayout(i)
    return f


def setting(title, help_text, *widgets):
    text = [label(title, "name")] + ([label(help_text, "muted", wrap=True)] if help_text else [])
    return row(column(*text), *widgets, stretch=0)


def combo(items, value, changed):
    c = Combo()
    c.addItems(items)
    c.setCurrentText(value)
    c.currentTextChanged.connect(changed)
    return c


class Combo(QComboBox):
    """Scrolling the page must not change a setting under the cursor."""

    def wheelEvent(self, event):
        event.ignore()


class Toggle(QAbstractButton):
    def __init__(self, on=False, changed=None, name=""):
        super().__init__(checkable=True, checked=on)
        self.setFixedSize(44, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)
        self._at = 1.0 if on else 0.0
        self.move_ = QPropertyAnimation(self, b"at", self, duration=130)
        self.move_.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self.slide)
        if changed:
            self.toggled.connect(changed)

    def slide(self, on):
        self.move_.stop()
        self.move_.setEndValue(1.0 if on else 0.0)
        self.move_.start()

    def get(self):
        return self._at

    def put(self, v):
        self._at = v
        self.update()
    at = Property(float, get, put)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        off, on = QColor("#3a3e49"), QColor(HONEY)
        t = self._at
        c = QColor(*(int(a + (b - a) * t) for a, b in zip(off.getRgb()[:3], on.getRgb()[:3])))
        if not self.isEnabled():
            c = QColor("#2a2d35")
        p.setPen(QPen(QColor(TEXT), 1.5) if self.hasFocus() else Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(1, 1, 42, 22), 11, 11)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff" if self.isEnabled() else "#555a66"))
        p.drawEllipse(QPointF(12 + 20 * t, 12), 8, 8)


class Stepper(QFrame):
    """A number with - and + that can also be typed."""
    changed = Signal(float)

    def __init__(self, value, low, high, step=1, suffix="", decimals=0, changed=None, name=""):
        super().__init__(objectName="stepbox")
        self.low, self.high, self.step, self.suffix, self.decimals = low, high, step, suffix, decimals
        self.setFixedSize(136, 34)
        box = QHBoxLayout(self)
        box.setContentsMargins(2, 0, 2, 0)
        box.setSpacing(0)
        self.less = QPushButton("−", objectName="step")
        self.more = QPushButton("+", objectName="step")
        self.edit = QLineEdit(objectName="stepvalue")
        self.edit.setAlignment(Qt.AlignCenter)
        self.edit.setAccessibleName(name)
        for b, d in ((self.less, -1), (self.more, 1)):
            b.setFixedSize(30, 30)
            b.setAutoRepeat(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setAccessibleName(f"{name} {'less' if d < 0 else 'more'}")
            b.clicked.connect(lambda _=0, d=d: self.set(self.value + d * self.step))
        self.edit.editingFinished.connect(self.typed)
        box.addWidget(self.less)
        box.addWidget(self.edit, 1)
        box.addWidget(self.more)
        self.value = None
        self.set(value, quiet=True)
        if changed:
            self.changed.connect(changed)

    def typed(self):
        text = "".join(c for c in self.edit.text().replace(",", ".") if c.isdigit() or c == ".")
        try:
            self.set(float(text))
        except ValueError:
            self.set(self.value)

    def set(self, value, quiet=False):
        value = round(max(self.low, min(self.high, float(value))), self.decimals)
        new, self.value = value != self.value, value
        self.edit.setText(f"{value:g}{self.suffix}")
        self.less.setEnabled(value > self.low)
        self.more.setEnabled(value < self.high)
        if new and not quiet:
            self.changed.emit(value)

    def lock(self, locked):
        """Locked: the value comes from the game and is only shown."""
        for w in (self.less, self.more):
            w.setVisible(not locked)
        self.edit.setReadOnly(locked)
        self.edit.setFocusPolicy(Qt.NoFocus if locked else Qt.StrongFocus)
        self.setProperty("locked", locked)
        self.style().unpolish(self)
        self.style().polish(self)


class Ring(QWidget):
    def __init__(self, size=44, width=5, text=False):
        super().__init__()
        self.setFixedSize(size, size)
        self.value, self.width_, self.text = 0.0, width, text

    def set(self, value):
        value = max(0.0, min(1.0, value))
        if abs(value - self.value) > 0.002:
            self.value = value
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        m = self.width_ / 2 + 1
        area = QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)
        p.setPen(QPen(QColor("#383c47"), self.width_))
        p.drawEllipse(area)
        if self.value > 0:
            p.setPen(QPen(QColor(HONEY), self.width_, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(area, 90 * 16, int(-360 * 16 * self.value))
        if self.text:
            p.setPen(QColor(TEXT))
            p.setFont(QFont("Segoe UI", 15, QFont.Bold))
            p.drawText(self.rect(), Qt.AlignCenter, f"{self.value:.0%}")


class Hexagon(QWidget):
    """A coloured hexagon with a letter: the avatar of a quest giver, and the logo."""

    def __init__(self, color, text="", size=38):
        super().__init__()
        self.setFixedSize(size, size)
        self.color, self.text = QColor(color), text

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        points = [(.5, .02), (.93, .26), (.93, .74), (.5, .98), (.07, .74), (.07, .26)]
        p.setBrush(self.color)
        p.setPen(QPen(self.color, s * .08, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolygon(QPolygonF([QPointF(s * (.5 + (x - .5) * .86), s * (.5 + (y - .5) * .86))
                                 for x, y in points]))
        p.setPen(QColor("#15161a" if self.color.lightness() > 130 else "#ffffff"))
        p.setFont(QFont("Segoe UI", max(8, int(s * .34)), QFont.Bold))
        p.drawText(self.rect(), Qt.AlignCenter, self.text)


class Page(QWidget):
    """A tab: round section buttons on the left, that section's cards on the right."""

    def __init__(self):
        super().__init__()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.side = QFrame(objectName="rail")
        self.side.setFixedWidth(72)
        self.rail = QVBoxLayout(self.side)
        self.rail.setContentsMargins(12, 16, 12, 16)
        self.rail.setSpacing(8)
        self.rail.addStretch()
        self.group, self.stack = QButtonGroup(self), QStackedWidget()
        box.addWidget(self.side)
        box.addWidget(self.stack, 1)

    def section(self, image, title, about, *items):
        inner = QWidget(objectName="page")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(26, 20, 26, 22)
        lay.setSpacing(10)
        lay.addWidget(label(title, "h2"))
        if about:
            lay.addWidget(label(about, "muted", wrap=True))
            lay.addSpacing(4)
        for i in items:
            lay.addWidget(i) if isinstance(i, QWidget) else lay.addLayout(i)
        lay.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        index = self.stack.addWidget(scroll)
        b = QPushButton(objectName="railbutton", checkable=True, toolTip=title)
        b.setFixedSize(48, 48)
        b.setIconSize(QSize(24, 24))
        images = QIcon()
        images.addPixmap(icon(image, MUTED), QIcon.Normal, QIcon.Off)
        images.addPixmap(icon(image, HONEY), QIcon.Normal, QIcon.On)
        b.setIcon(images)
        b.setAccessibleName(title)
        b.setCursor(Qt.PointingHandCursor)
        b.setChecked(index == 0)
        b.clicked.connect(lambda: self.stack.setCurrentIndex(index))
        self.group.addButton(b)
        self.rail.insertWidget(index, b)
        self.side.setVisible(index > 0)  # one section needs no buttons
        return lay
