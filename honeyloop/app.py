"""The HoneyLoop window. Tabs on top, sections on the left, controls always at the bottom."""
import sys
import threading
import time

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPalette, QPen
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox,
                               QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import hive, keys
from .config import load, save
from .travel import FIELD_BEES, key_of

FIELDS = ["Sunflower", "Dandelion", "Mushroom", "Blue Flower", "Clover", "Bamboo", "Spider",
          "Strawberry", "Pineapple", "Stump", "Cactus", "Pumpkin", "Pine Tree", "Rose",
          "Mountain Top", "Pepper", "Coconut"]
FIELD_COLOR = {"Mushroom": "#e5484d", "Strawberry": "#e5484d", "Rose": "#e5484d",
               "Pepper": "#e5484d", "Blue Flower": "#4c8dff", "Bamboo": "#4c8dff",
               "Pine Tree": "#4c8dff", "Stump": "#4c8dff"}
HONEY = "#f5b301"
STYLE = """
* { font-family: 'Segoe UI'; font-size: 14px; color: #ececec; }
QMainWindow, #page, QScrollArea, QScrollArea > QWidget > QWidget { background: #1e1f22; }
#tabs { background: #17181a; }
#tabs QPushButton { border: none; padding: 14px 20px; font-size: 15px; color: #a9abb0; }
#tabs QPushButton:hover { color: white; }
#tabs QPushButton:checked { color: white; background: #1e1f22; border-top: 2px solid #f5b301; }
#rail { background: #1a1b1e; }
#rail QPushButton { border-radius: 26px; min-width: 52px; max-width: 52px; min-height: 52px;
    max-height: 52px; background: #26272b; font-size: 20px; }
#rail QPushButton:hover { background: #34363b; }
#rail QPushButton:checked { background: #4a4d54; border: 1px solid #6a6d75; }
#card { background: #26272b; border-radius: 10px; }
#muted { color: #9a9ca3; } #title { font-size: 18px; font-weight: 600; }
#bar { background: #17181a; } #cell { background: #26272b; border-radius: 6px; }
QLineEdit, QPlainTextEdit { background: #17181a; border: 1px solid #3a3c42;
    border-radius: 6px; padding: 6px; }
QComboBox, QSpinBox, QDoubleSpinBox { min-height: 30px; min-width: 84px; }
QComboBox QAbstractItemView { background: #17181a; selection-background-color: #4a4d54; }
#primary, #ghost { border-radius: 6px; padding: 10px 16px; font-weight: 600; border: none; }
#primary { background: #f5b301; color: #1b1300; } #primary:hover { background: #ffc527; }
#primary:disabled { background: #3a3425; color: #8d7a45; }
#ghost { background: #34363b; } #ghost:hover { background: #42454b; }
#ghost:disabled { color: #6d6f75; background: #26272b; }
QSlider::groove:horizontal { height: 8px; background: #17181a; border-radius: 4px; }
QSlider::sub-page:horizontal { background: #f5b301; border-radius: 4px; }
QSlider::handle:horizontal { width: 16px; margin: -5px 0; border-radius: 8px; background: white; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #4a4d54; border-radius: 4px; }
"""


def label(text, name=None, wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text, slot, name="ghost"):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda: slot())
    return b


def row(*widgets, stretch=None):
    box = QHBoxLayout()
    box.setSpacing(12)
    for i, w in enumerate(widgets):
        box.addWidget(w, 1 if i == stretch else 0)
    return box


def card(*items):
    f = QFrame(objectName="card")
    box = QVBoxLayout(f)
    box.setContentsMargins(18, 14, 18, 14)
    box.setSpacing(10)
    for i in items:
        box.addWidget(i) if isinstance(i, QWidget) else box.addLayout(i)
    return f


def setting(title, help_text, widget):
    text = QVBoxLayout()
    text.setSpacing(1)
    text.addWidget(label(title))
    if help_text:
        text.addWidget(label(help_text, "muted", wrap=True))
    box = QHBoxLayout()
    box.addLayout(text, 1)
    box.addWidget(widget)
    return box


class Ring(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(48, 48)
        self.value = 0.0

    def set(self, value):
        self.value = max(0.0, min(1.0, value))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        area = QRectF(5, 5, 38, 38)
        p.setPen(QPen(QColor("#3f4147"), 7))
        p.drawEllipse(area)
        p.setPen(QPen(QColor(HONEY), 7, Qt.SolidLine, Qt.FlatCap))
        p.drawArc(area, 90 * 16, int(-360 * 16 * self.value))


class Page(QWidget):
    """A tab: round section buttons on the left, that section's cards on the right."""

    def __init__(self):
        super().__init__()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        rail = QFrame(objectName="rail")
        rail.setFixedWidth(80)
        self.rail = QVBoxLayout(rail)
        self.rail.setContentsMargins(14, 16, 14, 16)
        self.rail.setSpacing(12)
        self.rail.addStretch()
        self.group, self.stack = QButtonGroup(self), QStackedWidget()
        box.addWidget(rail)
        box.addWidget(self.stack, 1)

    def section(self, icon, tip, *items):
        inner = QWidget(objectName="page")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(label(tip, "title"))
        for i in items:
            lay.addWidget(i)
        lay.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(inner)
        index = self.stack.addWidget(scroll)
        b = QPushButton(icon, checkable=True, toolTip=tip)
        b.setAccessibleName(tip)
        b.setChecked(index == 0)
        b.clicked.connect(lambda: self.stack.setCurrentIndex(index))
        self.group.addButton(b)
        self.rail.insertWidget(index, b)
        return lay


class Bridge(QObject):
    """Carries messages from the macro thread to the window safely."""
    log = Signal(str)
    status = Signal(str, str)
    ended = Signal(str)
    claimed = Signal(int)


class Window(QMainWindow):
    def __init__(self, cfg=None):
        super().__init__()
        self.cfg, self.game, self.thread = cfg or load(), None, None
        self.gathering, self.was = None, {}
        self.bridge = Bridge()
        self.bridge.log.connect(self.add_log)
        self.bridge.status.connect(self.set_status)
        self.bridge.ended.connect(self.ended)
        self.bridge.claimed.connect(lambda n: self.slot.setValue(n))
        self.setWindowTitle("HoneyLoop")
        self.resize(940, 680)
        root = QWidget(objectName="page")
        self.setCentralWidget(root)
        box = QVBoxLayout(root)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        tabs = QFrame(objectName="tabs")
        self.tabs = QHBoxLayout(tabs)
        self.tabs.setContentsMargins(0, 0, 0, 0)
        self.tabs.setSpacing(0)
        self.tab_group, self.pages = QButtonGroup(self), QStackedWidget()
        for name, make in (("Gather", self.gather_page), ("Quests", self.quest_page),
                           ("Hive", self.hive_page),
                           ("Status", self.status_page), ("Settings", self.settings_page)):
            i = self.pages.addWidget(make())
            b = QPushButton(name, checkable=True, checked=i == 0)
            b.clicked.connect(lambda _=0, i=i: self.pages.setCurrentIndex(i))
            self.tab_group.addButton(b)
            self.tabs.addWidget(b)
        self.tabs.addStretch()
        box.addWidget(tabs)
        box.addWidget(self.pages, 1)
        box.addWidget(self.bottom_bar())
        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def set(self, section, key, value):
        self.cfg[section][key] = value
        save(self.cfg)

    # --- pages ------------------------------------------------------------------------
    def gather_page(self):
        page = Page()
        self.field_list = page.section("✿", "Fields to farm")
        self.field_list.insertWidget(1, label(
            "Farmed in this order when no quest needs a field. Quests always come first.",
            "muted", wrap=True))
        self.field_cards = []
        self.draw_fields()
        slider = QSlider(Qt.Horizontal, minimum=20, maximum=100)
        slider.setValue(self.cfg["plan"]["max_backpack"])
        text = label(f"{slider.value()}%")
        slider.valueChanged.connect(lambda v: (text.setText(f"{v}%"),
                                               self.set("plan", "max_backpack", v)))
        page.section("▲", "Backpack", card(
            row(label("Walk home when the backpack is"), text, stretch=0), slider,
            label("HoneyLoop walks home. It only respawns when it is lost, because respawning "
                  "throws away pollen.", "muted", wrap=True)))
        return page

    def draw_fields(self):
        for w in self.field_cards:
            w.deleteLater()
        self.field_cards, self.rings = [], []
        plan = self.cfg["plan"]["fields"]
        for i, (name, minutes) in enumerate(plan):
            ring = Ring()
            field = QComboBox()
            field.addItems(FIELDS)
            field.setCurrentText(name)
            field.currentTextChanged.connect(lambda v, i=i: self.edit_field(i, 0, v))
            mins = QSpinBox(minimum=1, maximum=600, value=minutes, suffix=" min")
            mins.valueChanged.connect(lambda v, i=i: self.edit_field(i, 1, v))
            dot = label("●")
            dot.setStyleSheet(f"color: {FIELD_COLOR.get(name, '#f2f2f2')}; font-size: 20px;")
            need = FIELD_BEES[key_of(name)]
            locked = need > self.cfg["account"]["bees"]
            note = label(f"locked: needs {need} bees" if locked else "", "muted")
            up = button("↑", lambda i=i: self.move_field(i))
            up.setEnabled(i > 0)
            remove = button("✕", lambda i=i: self.remove_field(i))
            remove.setEnabled(len(plan) > 1)
            c = card(row(ring, dot, field, mins, note, up, remove, stretch=4))
            self.field_list.insertWidget(2 + i, c)
            self.field_cards.append(c)
            self.rings.append(ring)
        add = button("+  Add field", self.add_field)
        self.field_list.insertWidget(2 + len(plan), add)
        self.field_cards.append(add)

    def edit_field(self, i, part, value):
        self.cfg["plan"]["fields"][i][part] = value
        save(self.cfg)
        if part == 0:
            self.draw_fields()

    def add_field(self):
        self.cfg["plan"]["fields"].append(["Clover", 15])
        save(self.cfg)
        self.draw_fields()

    def remove_field(self, i):
        self.cfg["plan"]["fields"].pop(i)
        save(self.cfg)
        self.draw_fields()

    def move_field(self, i):
        f = self.cfg["plan"]["fields"]
        f[i - 1], f[i] = f[i], f[i - 1]
        save(self.cfg)
        self.draw_fields()

    def quest_page(self):
        page, items = Page(), []
        for giver, note in (("brown", "Pollen from one to four fields."),
                            ("black", "Good from the very start."),
                            ("bucko", "Blue quests."), ("riley", "Red quests."),
                            ("polar", "Includes monster kills, which HoneyLoop can't do yet.")):
            box = QCheckBox()
            box.setAccessibleName(giver)
            box.setChecked(giver in self.cfg["quests"]["givers"])
            box.toggled.connect(lambda on, g=giver: self.toggle_giver(g, on))
            name = {"brown": "Brown Bear", "black": "Black Bear", "polar": "Polar Bear", "bucko": "Bucko Bee",
                    "riley": "Riley Bee"}[giver]
            items.append(card(setting(name, note, box)))
        mins = QSpinBox(minimum=1, maximum=60, suffix=" min")
        mins.setValue(self.cfg["quests"]["check_minutes"])
        mins.valueChanged.connect(lambda v: self.set("quests", "check_minutes", v))
        page.section("✓", "Quests to do", *items)
        page.section("⚙", "How quests work", card(
            setting("Check progress every", "Opens the quest log to see what is left.", mins)), card(
            label("Quests you started yourself are picked up where you left off. If the log "
                  "can't be read, HoneyLoop keeps farming instead of asking for the quest "
                  "again.", "muted", wrap=True)))
        return page

    def toggle_giver(self, giver, on):
        now = [g for g in self.cfg["quests"]["givers"] if g != giver]
        self.set("quests", "givers", now + [giver] if on else now)

    def hive_page(self):
        page, h = Page(), self.cfg["hive"]
        color = QComboBox()
        color.addItems(["blue", "red", "white"])
        color.setCurrentText(h["color"])
        color.currentTextChanged.connect(lambda v: (self.set("hive", "color", v), self.advise()))
        share = QSpinBox(minimum=10, maximum=100, suffix=" %")
        share.setValue(round(h["share"] * 100))
        share.valueChanged.connect(lambda v: (self.set("hive", "share", v / 100), self.advise()))
        rarity = QComboBox()
        rarity.addItems(["rare", "epic", "legendary"])
        rarity.setCurrentText(h["min_rarity"])
        rarity.currentTextChanged.connect(lambda v: (self.set("hive", "min_rarity", v), self.advise()))
        self.bees = QLineEdit(", ".join(h["bees"]))
        self.bees.setPlaceholderText("Basic, Bumble, Bubble*, Rad      (* = gifted)")
        self.bees.textChanged.connect(lambda t: (self.set("hive", "bees", [
            b.strip() for b in t.split(",") if b.strip()]), self.advise()))
        self.advice = label("", wrap=True)
        page.section("⬡", "Hive colour", card(
            setting("Build a", "", color), setting("Until this much of the hive matches", "", share),
            setting("Lowest rarity to accept", "", rarity)), card(
            label("Your bees, in hive order"), self.bees, self.advice), card(
            label("This is a planner for now: it tells you which bee to reroll. Automatic "
                  "rerolling comes later, because used Royal Jelly can't be undone. Gifted, "
                  "mythic and event bees are never suggested.", "muted", wrap=True)))
        self.advise()
        return page

    def advise(self):
        h = self.cfg["hive"]
        bees = [hive.Bee(b.rstrip("*").strip().title(), b.endswith("*")) for b in h["bees"]]
        if not bees:
            return self.advice.setText("Type your bees to get a suggestion.")
        goal = hive.Goal(h["color"], h["share"], h["min_rarity"])
        unknown = [b.name for b in bees if b.name not in hive.BEES]
        i = hive.next_slot(bees, goal, 1)
        text = f"{hive.share(bees, goal):.0%} of these bees are {goal.color}. "
        text += (f"Reroll next: bee {i + 1}, {bees[i].name}." if i is not None
                 else "Nothing left that is worth or safe to reroll.")
        if unknown:
            text += f"\nNot recognised, so protected: {', '.join(unknown)}"
        self.advice.setText(text)

    def status_page(self):
        page = Page()
        self.log_box = QPlainTextEdit(readOnly=True, maximumBlockCount=1000)
        self.log_box.setMinimumHeight(380)
        page.section("≡", "Activity", self.log_box)
        return page

    def settings_page(self):
        page, a = Page(), self.cfg["account"]
        slot = self.slot = QSpinBox(minimum=1, maximum=6, value=a["hive_slot"])
        slot.valueChanged.connect(lambda v: self.set("account", "hive_slot", v))
        bees = QSpinBox(minimum=0, maximum=50, value=a["bees"])
        bees.valueChanged.connect(lambda v: (self.set("account", "bees", v), self.draw_fields()))
        speed = QDoubleSpinBox(minimum=10, maximum=60, decimals=1, value=a["move_speed"])
        speed.valueChanged.connect(lambda v: self.set("account", "move_speed", v))
        cannon = QCheckBox()
        cannon.setChecked(a["red_cannon"])
        cannon.toggled.connect(lambda v: self.set("account", "red_cannon", v))
        page.section("☺", "Your account", card(
            setting("Hive slot", "Filled in when HoneyLoop claims a hive for you. 1 is nearest the red cannon.", slot),
            setting("Bees", "Fields you haven't unlocked are never visited.", bees),
            setting("Move speed", "From your in-game stats. Wrong values make it miss fields.", speed),
            setting("I can use the red cannon", "Leave off on newer accounts: every field is then "
                    "reached on foot.", cannon)))
        return page

    def bottom_bar(self):
        bar = QFrame(objectName="bar")
        box = QHBoxLayout(bar)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(10)
        self.start_b = button("▶  Start   F1", self.start, "primary")
        self.pause_b = button("❚❚  Pause   F2", self.pause)
        self.stop_b = button("■  Stop   F3", self.stop)
        cell = QFrame(objectName="cell")
        self.status_text = label("Ready")
        self.status_text.setAlignment(Qt.AlignRight)
        inner = QHBoxLayout(cell)
        inner.addWidget(label("Status", "muted"))
        inner.addWidget(self.status_text, 1)
        for w in (self.start_b, self.pause_b, self.stop_b):
            box.addWidget(w)
        box.addWidget(cell, 1)
        self.refresh()
        return bar

    # --- running ----------------------------------------------------------------------
    def running(self):
        return self.thread is not None

    def refresh(self):
        on = self.running()
        self.start_b.setEnabled(not on)
        self.pause_b.setEnabled(on)
        self.stop_b.setEnabled(on)
        paused = on and self.game and self.game.paused.is_set()
        self.pause_b.setText("▶  Resume   F2" if paused else "❚❚  Pause   F2")

    def start(self):
        if self.running():
            return
        from .bot import load_detector
        from .engine import Engine
        from .game import Game, Stop
        try:
            self.game = Game(self.cfg["account"]["move_speed"])
        except Stop as e:
            return self.set_status(str(e), "")
        self.game.focus()
        cfg, game, b = load(), self.game, self.bridge

        def work():
            message = "Stopped"
            try:
                b.status.emit("Loading", "")
                Engine(game, cfg, load_detector(cfg), log=b.log.emit, status=b.status.emit,
                       claimed=b.claimed.emit).run()
            except Exception as e:  # shown to the user; keys are released in Engine.run
                message = str(e) or type(e).__name__
            game.release()
            b.ended.emit(message)
        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()
        self.refresh()

    def pause(self):
        if self.running():
            p = self.game.paused
            if p.is_set():
                self.game.focus()
                p.clear()
            else:
                p.set()
            self.refresh()

    def stop(self):
        if self.running():
            self.game.stopped.set()

    def ended(self, message):
        self.thread = self.game = None
        self.set_status(message, "")
        self.add_log(message)
        self.refresh()

    def set_status(self, state, detail):
        self.status_text.setText(f"{state}: {detail}" if detail else state)
        self.gathering = (key_of(detail), time.time()) if state == "Gathering" else None

    def add_log(self, text):
        self.log_box.appendPlainText(time.strftime("%H:%M:%S  ") + text)

    def tick(self):
        for vk, action in ((keys.F1, self.start), (keys.F2, self.pause), (keys.F3, self.stop)):
            now = keys.pressed(vk)
            if now and not self.was.get(vk):
                action()
            self.was[vk] = now
        for ring, (name, minutes) in zip(self.rings, self.cfg["plan"]["fields"]):
            active = self.gathering and self.gathering[0] == key_of(name)
            ring.set((time.time() - self.gathering[1]) / (minutes * 60) if active else 0)

    def closeEvent(self, event):
        self.stop()
        if self.thread:
            self.thread.join(2)
        event.accept()


def make_app():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")  # draws its own arrows and boxes from this dark palette
    p = QPalette()
    for role, color in ((QPalette.Window, "#26272b"), (QPalette.Base, "#17181a"),
                        (QPalette.Button, "#34363b"), (QPalette.ButtonText, "#ececec"),
                        (QPalette.Text, "#ececec"), (QPalette.WindowText, "#ececec"),
                        (QPalette.Highlight, HONEY), (QPalette.HighlightedText, "#1b1300")):
        p.setColor(role, QColor(color))
    app.setPalette(p)
    app.setStyleSheet(STYLE)
    app.setFont(QFont("Segoe UI", 10))
    return app


def main():
    app = make_app()
    w = Window()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
