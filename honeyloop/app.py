"""The HoneyLoop window. Tabs on top, sections on the left, controls always at the bottom."""
import ctypes
import html
import sys
import threading
import time

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout,
                               QInputDialog, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
                               QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout,
                               QWidget)

from . import config, discord, hive, keys, remote, server, stats, window
from .jobs import HOUR, JOBS, PLANTERS, Board
from .quests import GIVERS, State, reason, short
from .travel import CANNON_TYPES, FIELD_BEES, key_of, title
from .shortcut import ICON
from .ui import choices, world
from .ui.art import BLUE, RARITY, RED, WHITE, Badge, Comb, Face, Patch
from .ui.creatures import Creature, picture
from .ui.pickers import Choice, FieldPicker, Hotbar, Tally, cell, tool
from .ui.theme import BAD,  BG, FONT, GOOD, HONEY, INK, MUTED, RAISED, TEXT, WELL
from .ui.widgets import (STYLE, Hexagon, Page, Stepper, Toggle, button,
                         card, column, combo, icon, label, row, setting)

FIELDS = ["Sunflower", "Dandelion", "Mushroom", "Blue Flower", "Clover", "Bamboo", "Spider",
          "Strawberry", "Pineapple", "Stump", "Cactus", "Pumpkin", "Pine Tree", "Rose",
          "Mountain Top", "Pepper", "Coconut"]
NAMES = {key_of(f): f for f in FIELDS}
SPRINKLERS = {"none": "I don't have one", "basic": "Basic Sprinkler", "silver": "Silver Soakers",
              "golden": "Golden Gushers", "diamond": "Diamond Drenchers",
              "supreme": "Supreme Saturator"}


BEES_NEEDED = {key_of(f): FIELD_BEES[key_of(f)] for f in FIELDS}
PLANTER_COLOR = {"Paper": "#f7f2e4", "Ticket": "#ff9a3d", "Plastic": "#7fc4ff", "Candy": "#ff8fc0",
                 "Red Clay": "#f0625a", "Blue Clay": "#4fa8f6", "Tacky": "#d8b26a", "Pesticide": "#8fd36c"}
TROUBLE = ("couldn't", "lost", "knocked", "not in the game", "error", "failed", "not_a_field")
GOOD_NEWS = ("claimed", "killed", "complete", "handed in", "harvested", "back in the game", "collected")


def tone(text):
    """How a line of the log looks: b = trouble, g = good news."""
    low = text.lower()
    return "b" if any(w in low for w in TROUBLE) else "g" if any(w in low for w in GOOD_NEWS) else ""


def animations():
    """Windows' own switch for animations (Settings > Accessibility > Visual effects)."""
    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


def ago(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    if seconds < 3600:
        return f"{seconds // 60} min"
    return f"{seconds // 3600} h {seconds % 3600 // 60:02d} min"


DRAWN = {0: "home", 1: "gather", 2: "quests", 3: "jobs", 4: "planters", 5: "hive", 7: "unlocks"}


class Bridge(QObject):
    """Carries messages from the macro thread to the window safely."""
    log = Signal(str)
    status = Signal(str, str)
    stats = Signal(dict)
    ended = Signal(str)
    claimed = Signal(int)
    discord = Signal(bool, str)
    command = Signal(str)
    hived = Signal(list)
    scene = Signal(dict)


class Window(QMainWindow):
    def __init__(self, cfg=None, board=None):
        super().__init__()
        self.cfg, self.game, self.thread = cfg or config.load(), None, None
        self.board = board or Board(self.cfg)
        self.gathering, self.was, self.stats, self.lines = None, {}, {}, []
        self.started, self.trips, self.state = None, 0, ("Ready", "Press Start when you are in the game.")
        self.engine, self.reported, self.counted = None, 0, {}
        self.animated = animations()
        self.scene, self.wish, self.log_file, self.world = {}, None, None, None
        self.web = QApplication.instance().property("web") is True  # else the plain pages
        self.bridge = Bridge()
        self.discord = discord.Discord(self.cfg, self.bridge.discord.emit)
        self.bridge.discord.connect(self.discord_changed)
        self.bridge.command.connect(self.command)
        self.bridge.hived.connect(self.show_hive)
        self.bridge.scene.connect(self.show_scene)
        self.remote = remote.Remote(lambda: self.discord.link, lambda: self.discord.token,
                                    self.bridge.command.emit, self.bridge.discord.emit)
        self.bridge.log.connect(self.add_log)
        self.bridge.status.connect(self.set_status)
        self.bridge.stats.connect(self.show_stats)
        self.bridge.ended.connect(self.ended)
        self.bridge.claimed.connect(self.claimed)
        self.setWindowTitle("HoneyLoop")
        self.setWindowIcon(logo())
        self.setMinimumSize(940, 680)
        self.resize(1000, 720)
        self.build()
        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    def build(self, tab=0):
        """(Re)draw everything from cfg, for example after loading another setup."""
        root = QWidget(objectName="page")
        box = QVBoxLayout(root)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        top = QFrame(objectName="top")
        top.setFixedHeight(60)
        tabs = QHBoxLayout(top)
        tabs.setContentsMargins(16, 0, 16, 0)
        tabs.setSpacing(2)
        tabs.addWidget(Hexagon(HONEY, "", 26))
        tabs.addSpacing(4)
        tabs.addWidget(label("HoneyLoop", "brand"))
        tabs.addSpacing(18)
        self.tab_group, self.pages, self.dues, self.speed_boxes = QButtonGroup(self), QStackedWidget(), {}, {}
        for name, make in (("Home", self.home_page), ("Gather", self.gather_page),
                           ("Quests", self.quest_page), ("Jobs", self.jobs_page),
                           ("Planters", self.planter_page), ("Hive", self.hive_page),
                           ("Settings", self.settings_page), ("Unlocks", Page)):
            i = self.pages.addWidget(make())
            b = QPushButton(name, objectName="tab", checkable=True, checked=i == tab)
            b.setFixedHeight(36)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, i=i: self.open_page(i))
            self.tab_group.addButton(b, i)
            tabs.insertWidget(tabs.count() - (name == "Unlocks"), b)
            b.setVisible(self.web or name != "Unlocks")  # it has no plain page
        tabs.addStretch()
        self.tab = tab
        if self.web:
            if self.world is None:  # one for as long as we run: it can't be closed while it is answering
                self.world = world.World()
                self.world.said.connect(self.world_said)
                self.world.failed.connect(self.no_web)
            self.pages.addWidget(self.world)
        self.open_page(tab)
        box.addWidget(top)
        box.addWidget(self.pages, 1)
        box.addWidget(self.bottom_bar())
        self.setCentralWidget(root)
        self.pages.setFocusPolicy(Qt.ClickFocus)  # so no tab looks selected by the keyboard
        self.pages.setFocus()
        self.show_state()
        self.show_stats({})
        self.show_dues()

    # --- the drawn pages ----------------------------------------------------------------
    def open_page(self, i):
        """All pages but Settings are drawn by the web view, if this computer has one."""
        self.tab = i
        self.tab_group.button(i).setChecked(True)
        drawn = self.world and i in DRAWN
        self.pages.setCurrentWidget(self.world) if drawn else self.pages.setCurrentIndex(i)
        if drawn:
            self.show_world()

    def no_web(self):
        """Edge's engine is missing or broken: use the plain pages."""
        self.web, self.world = False, None
        self.build(self.tab if self.tab < 7 else 0)

    def show_scene(self, new):
        if cheer := new.pop("cheer", None):
            if self.world:
                self.world.cheer(cheer)
        self.scene.update(new)
        if new.get("title", "").startswith("Farming") and new.get("place") == self.wish:
            self.wish = None
        self.show_world()

    def field_note(self, key, quests):
        for p in self.board.planted.values():
            if p["field"] == key:
                left = p["ready"] - self.board.now()
                return f"Your {p['kind']} Planter " + ("is ready to harvest here." if left <= 0
                                                       else f"grows here, {ago(left)} left.")
        note = reason(quests, key)
        note = "No quest needs this field right now." if note.startswith("No quest") else note
        rate = self.board.rate(key)
        return note + (f" You make about {short(rate)} honey a minute here." if rate else "")

    def show_world(self):
        if not self.world:
            return
        s, a = self.scene, self.cfg["account"]
        bees, quests = int(self.stats.get("bees", a["bees"])), self.engine.quests if self.engine else []
        paused = self.running() and self.game and self.game.paused.is_set()
        state = ("pause" if paused else "run") if self.running() else "bad" if self.state[0] == "Stopped by itself" else "off"

        def item(kind, place, title, why):
            return {"kind": kind, "place": place, "title": title, "why": why, "art": self.art_of(title)}
        self.world.show_state({
            **self.settings_state(bees), "page": DRAWN.get(self.tab, "home"), "run": state, "message": self.state[1],
            "title": s.get("title") or self.state[0], "why": s.get("why", ""), "kind": s.get("kind"),
            "place": s.get("place"), "via": s.get("via", ""), "seconds": s.get("seconds", 0),
            "art": self.art_of(s.get("title", "")), "next": [item(*n) for n in s.get("next", [])],
            "quests": s.get("quests", []), "trips": self.trips, "bag": self.stats.get("backpack"),
            "ran": ago(time.time() - self.started) if self.started else "", "bees": bees,
            "hive": self.stats.get("hive_slot", a["hive_slot"]), "night": bool(self.stats.get("night")),
            "cannon": a["types"] >= CANNON_TYPES if self.cfg["auto"]["red_cannon"] else a["red_cannon"],
            "wish": self.wish, "still": not self.animated, "line": [g for g in self.cfg["quests"]["givers"] if g in GIVERS],
            "givers": {k: {"name": n, "note": note} for k, (n, _, note) in GIVERS.items()},
            "options": {k: self.cfg["quests"][k] for k in (
                "kill", "jobs", "smart", "event", "goo", "gumdrops", "ants", "tickets", "check_minutes")},
            "fields": {k: {"locked": bees < BEES_NEEDED[k], "why": self.field_note(k, quests)} for k in NAMES},
            "news": [(t[:5], t[10:], tone(t[10:])) for t in self.lines[-60:]]})

    def settings_state(self, bees):
        """What the drawn setting pages show."""
        c, now, on = self.cfg, self.board.now(), self.cfg["jobs"]
        jobs = []
        for j in JOBS.values():
            left = min(self.board.ready_in(j, s[1] if j.group == "bugs" else None) for s in j.stops)
            jobs.append({"key": j.key, "group": j.group, "label": j.label, "on": j.key in on["on"],
                         "note": j.note, "now": j.key in on["interrupt"], "locked": bees < j.bees,
                         "when": f"needs {j.bees} bees" if bees < j.bees else "ready" if left == 0 else f"in {ago(left)}"})
        slots = []
        for s in c["planters"]["slots"]:
            p = self.board.planted.get(str(s["slot"]))
            left = max(0, p["ready"] - now) if p else 0
            whole = PLANTERS.get(p["kind"] if p else "", 4) * HOUR
            slots.append({"slot": s["slot"], "kind": s["kind"], "fields": [key_of(f) for f in s["fields"]],
                          "field": p["field"] if p else "", "ready": bool(p) and left == 0, "left": ago(left),
                          "grown": round(100 * max(0, 1 - left / whole))})
        h = c["hive"]
        owned = [hive.Bee(b.rstrip("*").strip().title(), b.endswith("*")) for b in h["bees"]]
        kinds = [hive.BEES.get(b.name, (None, None)) for b in owned]
        return {
            "jobs": jobs, "jobset": {k: on[k] for k in ("respawn_bonus", "boost_for_quests")},
            "plan": {"fields": [[key_of(f), m] for f, m in c["plan"]["fields"]], "uses": c["hotbar"]["uses"],
                     "max_backpack": c["plan"]["max_backpack"], "sprinkler": dict(c["sprinkler"])},
            "planters": {"on": c["planters"]["on"], "interrupt": c["planters"]["interrupt"], "slots": slots,
                         "kinds": {k: PLANTER_COLOR.get(k, "#8fd36c") for k in PLANTERS}},
            "hiveset": {**{k: h[k] for k in ("color", "share", "min_rarity", "hatch", "jelly", "every_minutes")},
                        "list": [{"name": b.name, "gifted": b.gifted, "rarity": r, "color": color}
                                 for b, (r, color) in zip(owned, kinds)],
                        "next": hive.next_slot(owned, hive.Goal(h["color"], h["share"], h["min_rarity"]), 1)
                        if owned else None},
            "types": c["account"]["types"]}

    @staticmethod
    def art_of(title):
        """The drawing for a job such as "Spider: Spider" or "Wealth Clock"."""
        name = title.split(":")[0]
        return next((j.key for j in JOBS.values() if j.label == name), "")

    def world_said(self, what):
        """Something was clicked on a drawn page."""
        kind, *rest = what
        if kind == "start":
            self.start()
        elif kind == "wish" and (rest[0] is None or rest[0] in NAMES):
            self.wish = rest[0]
            if self.engine:
                self.engine.wish = self.wish
            self.add_log(f"{title(self.wish)} is farmed next, because you picked it" if self.wish
                         else "Back to choosing the fields by quest")
        elif kind == "line" and set(rest[0]) <= set(GIVERS):
            self.set("quests", "givers", list(rest[0]))
            self.draw_givers()
        elif kind == "job" and rest[0] in ("on", "now") and rest[1] in JOBS:
            self.choose("on" if rest[0] == "on" else "interrupt", rest[1], bool(rest[2]))
        elif kind == "placed":
            slot = next((s for s in self.cfg["planters"]["slots"] if s["slot"] == rest[0]), None)
            if slot and (rest[1] == "" or rest[1] in NAMES):
                self.place_planter(slot, rest[1])
        elif kind in ("set", "option"):
            section, key, value = rest if kind == "set" else ("quests", *rest)
            value = choices.checked(section, key, value)
            if value is not None:
                self.set(section, key, value)
        self.show_world()

    def set(self, section, key, value):
        """Every choice is saved the moment it is made."""
        self.cfg[section][key] = value
        config.save(self.cfg)

    # --- home -------------------------------------------------------------------------
    def home_page(self):
        page = Page()
        self.bag, self.bag_text = Comb(188), label("–", "big")
        self.bag.smooth = self.animated
        self.bag_text.setAlignment(Qt.AlignCenter)
        under = label("backpack", "muted")
        under.setAlignment(Qt.AlignCenter)
        hive_box = card(self.bag, column(self.bag_text, under, spacing=0), name="well")
        hive_box.layout().addStretch()
        self.big_state, self.big_detail = label("", "h1"), label("", "muted", wrap=True)
        self.patch = Patch("", 92, 14)
        self.tiles, facts = {}, QGridLayout()
        facts.setHorizontalSpacing(18)
        facts.setVerticalSpacing(12)
        for i, (key, name) in enumerate((("move_speed", "Move speed"), ("bees", "Bees"),
                                         ("hive_slot", "Hive"), ("time", "Running for"),
                                         ("attack", "Bee attack"), ("convert_hive", "Convert at hive"),
                                         ("luck", "Loot luck"), ("trips", "Trips home"))):
            value = self.tiles[key] = label("–", "value")
            facts.addLayout(column(value, label(name, "muted"), spacing=0), i // 4, i % 4)
            facts.setColumnStretch(i % 4, 1)
        self.next_rows = [(label(""), label("", "name"), label("", "badge")) for _ in range(4)]
        for art, *_ in self.next_rows:
            art.setFixedSize(26, 26)
        self.next_up = label("Nothing planned. Switch on what you want under Jobs.", "muted", wrap=True)
        coming = card(label("Next up", "h3"), self.next_up, *(row(*r, stretch=1, spacing=8) for r in self.next_rows))
        coming.setMinimumWidth(226)
        coming.layout().setSpacing(9)
        coming.layout().addStretch()
        self.log_box = QPlainTextEdit(readOnly=True, maximumBlockCount=1000)
        self.log_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.log_box.setMinimumHeight(110)
        for line in self.lines[-200:]:
            self.write_log(line)
        log = card(label("What happened", "h3"), self.log_box)
        log.layout().setSpacing(8)
        log.layout().setStretch(1, 1)
        right = column(self.patch, column(self.big_state, self.big_detail, spacing=0), card(facts),
                       spacing=12)
        lower = row(coming, log, stretch=1)
        right.addLayout(lower, 1)
        inner = QWidget(objectName="page")
        all_ = QHBoxLayout(inner)
        all_.setContentsMargins(20, 18, 20, 18)
        all_.setSpacing(18)
        all_.addWidget(hive_box)
        all_.addLayout(right, 1)
        page.stack.addWidget(inner)
        page.side.hide()
        return page

    def show_state(self):
        state, detail = self.state
        self.big_state.setText(state)
        if state == "Gathering":
            self.big_state.setText(f"Gathering in {NAMES.get(key_of(detail), detail)}")
            detail = "Just arrived."
        self.big_detail.setText(NAMES.get(key_of(detail), detail) or " ")
        place = key_of(self.state[1])
        if place in NAMES:
            self.patch.show_field(place)
        elif self.patch.field == "":  # before the first trip: the field it will start in
            self.patch.show_field(key_of(self.cfg["plan"]["fields"][0][0]))
        detail = self.state[1]
        self.status_text.setText(f"{state}   {NAMES.get(key_of(detail), detail)}" if self.running() else state)

    def show_stats(self, new):
        self.stats.update(new)
        s, a = self.stats, self.cfg["account"]
        if new.get("types") and int(new["types"]) != a["types"]:
            self.set("account", "types", int(new["types"]))
        speed = s.get("move_speed", a["move_speed"])
        haste = s.get("haste") or 0
        self.tiles["move_speed"].setText(f"{speed:g}" + (f"  +{haste * 10}%" if haste else ""))
        self.tiles["bees"].setText(f"{s.get('bees', a['bees']):g}")
        self.tiles["hive_slot"].setText(f"{s.get('hive_slot', a['hive_slot']):g}")
        for key, unit in (("attack", ""), ("convert_hive", "%"), ("luck", "%")):
            self.tiles[key].setText(f"{s[key]:g}{unit}" if key in s else "–")
        if s.get("backpack") is not None:
            self.bag.set(s["backpack"] / 100)
            self.bag_text.setText(f"{s['backpack']:.0f}%")
        self.bag.show_bees([], int(s.get("bees", a["bees"])))
        for key in ("move_speed", "bees", "hive_slot"):  # keep what was read for next time
            if key in new and self.cfg["auto"][key]:
                value = float(new[key]) if key == "move_speed" else int(new[key])
                if value != a[key]:
                    self.set("account", key, value)
                    if key == "bees":
                        self.draw_fields()
                self.speed_boxes[key].set(value, quiet=True)

    # --- gather -----------------------------------------------------------------------
    def gather_page(self):
        page = Page()
        self.field_list = page.section(
            "flower", "Fields", "Farmed in this order when no quest needs a field. Quests always come first.")
        self.field_cards = []
        self.draw_fields()
        most = self.cfg["plan"]["max_backpack"]
        self.limit = Comb(150)
        self.limit.set(most / 100)
        full = Stepper(most, 20, 100, 5, " %", name="Backpack limit", changed=lambda v: (
            self.set("plan", "max_backpack", int(v)), self.limit.set(v / 100)))
        text = column(label("Go home when it is this full", "h3"),
                      label("Lower is safer if you get lost or knocked out often. Higher means "
                            "fewer walks.", "muted", wrap=True), full, spacing=10)
        text.setAlignment(full, Qt.AlignLeft)
        text.insertStretch(0, 1)
        text.addStretch(1)
        page.section("bag", "Backpack", "HoneyLoop walks home to make honey. It only respawns when it "
                     "is lost, because respawning throws pollen away.",
                     card(row(self.limit, text, stretch=1, spacing=30), name="well"))
        s = self.cfg["sprinkler"]
        kind = Choice([(k, t, tool(k)) for k, t in SPRINKLERS.items()], s["kind"],
                      lambda v: self.set("sprinkler", "kind", v), QSize(200, 112), "Sprinkler", across=3)
        slot = Hotbar(s["slot"], lambda v: self.set("sprinkler", "slot", v), "Sprinkler hotbar slot")
        page.section("drop", "Sprinklers", "Placed once when HoneyLoop arrives in a field, the right "
                     "distance apart.", card(label("Your sprinkler", "h3"), kind,
                                             setting("Hotbar slot", "Where it is on the bar at the "
                                                     "bottom of the game.", slot)))
        self.uses_list = page.section("keys", "Hotbar items", "Items to use again and again while "
                                      "gathering, such as gumdrops or glitter. They are used up, so "
                                      "nothing is on until you add it.")
        self.use_cards = []
        self.draw_uses()
        return page

    def redraw(self, lay, old, new, at=2):
        for w in old:
            w.hide()
            w.deleteLater()
        for i, w in enumerate(new):
            lay.insertWidget(at + 1 + i, w)
        return new

    def draw_fields(self):
        plan, cards, self.rings = self.cfg["plan"]["fields"], [], []
        for i, (name, minutes) in enumerate(plan):
            field = FieldPicker(NAMES, key_of(name), lambda k, i=i: self.edit_field(i, 0, NAMES[k]),
                                BEES_NEEDED, self.cfg["account"]["bees"], name=f"Field {i + 1}",
                                size=QSize(300, 60))
            mins = Stepper(minutes, 1, 600, 5, " min", name="Minutes",
                           changed=lambda v, i=i: self.edit_field(i, 1, int(v)))
            need = FIELD_BEES[key_of(name)]
            locked = need > self.cfg["account"]["bees"]
            note = label(f"needs {need} bees" if locked else "", "locked")
            note.setVisible(locked)
            up = button("↑", lambda i=i: self.move_field(i), "small", tip="Move up")
            up.setEnabled(i > 0)
            remove = button("✕", lambda i=i: self.remove_field(i), "small", tip="Remove")
            remove.setEnabled(len(plan) > 1)
            number = label(str(i + 1), "value")
            number.setFixedWidth(16)
            line = row(number, field, note, mins, up, remove)
            line.insertStretch(3, 1)
            cards.append(card(line))
            self.rings.append(field)
        cards.append(button("+  Add a field", self.add_field, "add"))
        self.field_cards = self.redraw(self.field_list, self.field_cards, cards)

    def edit_field(self, i, part, value):
        self.cfg["plan"]["fields"][i][part] = value
        config.save(self.cfg)
        if part == 0:
            QTimer.singleShot(0, self.draw_fields)  # not while its own list is still open

    def add_field(self):
        used = {f[0] for f in self.cfg["plan"]["fields"]}
        bees = self.cfg["account"]["bees"]
        free = [f for f in FIELDS if f not in used and FIELD_BEES[key_of(f)] <= bees]
        self.cfg["plan"]["fields"].append([(free or ["Clover"])[0], 15])
        config.save(self.cfg)
        self.draw_fields()

    def remove_field(self, i):
        self.cfg["plan"]["fields"].pop(i)
        config.save(self.cfg)
        self.draw_fields()

    def move_field(self, i):
        f = self.cfg["plan"]["fields"]
        f[i - 1], f[i] = f[i], f[i - 1]
        config.save(self.cfg)
        self.draw_fields()

    def draw_uses(self):
        uses, cards = self.cfg["hotbar"]["uses"], []
        for i, use in enumerate(uses):
            def edit(key, i=i):
                return lambda v: (uses[i].update({key: int(v)}), config.save(self.cfg))
            remove = button("✕", lambda i=i: (uses.pop(i), config.save(self.cfg), self.draw_uses()),
                            "small", tip="Remove")
            cards.append(card(setting(
                "Use slot", "", Hotbar(use["slot"], edit("slot"), "Use slot"),
                label("every", "muted"),
                Stepper(use["minutes"], 1, 600, suffix=" min", changed=edit("minutes"), name="Minutes"), remove)))
        cards.append(button("+  Add an item", lambda: (uses.append({"slot": 2, "minutes": 10}),
                                                       config.save(self.cfg), self.draw_uses()), "add"))
        self.use_cards = self.redraw(self.uses_list, self.use_cards, cards)

    # --- quests -----------------------------------------------------------------------
    def quest_page(self):
        page = Page()
        self.giver_list = page.section(
            "list", "Who to help", "Number 1 comes first when two quests need different fields. "
            "Quests you already started are picked up where you left off.")
        self.giver_cards = []
        self.draw_givers()
        q = self.cfg["quests"]
        page.section("gear", "How it works", "", card(
            setting("Fight bugs for quests", "Goes to the right field when a quest asks for "
                    "Ladybugs, Mantises and so on, even if that bug is off under Jobs.",
                    Toggle(q["kill"], lambda on: self.set("quests", "kill", on), "Fight bugs for quests")),
            setting("Use machines for quests", "Boosters, clocks and dispensers, when a quest asks to "
                    "use them, even if they are off under Jobs.",
                    Toggle(q["jobs"], lambda on: self.set("quests", "jobs", on), "Use machines for quests")),
            setting("Nearly done first", "Finishes goals that need under 15 minutes first, and leaves "
                    "those that take more than 4 hours for last. Learns how fast each field is for you.",
                    Toggle(q["smart"], lambda on: self.set("quests", "smart", on), "Nearly done first")),
            setting("Event quests", "Asks everyone in your line once a day for an extra quest, and hands "
                    "them in. During Beesmas these unlock machines.",
                    Toggle(q["event"], lambda on: self.set("quests", "event", on), "Event quests")),
            setting("Gumdrops are in slot", "For goo quests it drops them while farming. 0 leaves goo to you.",
                    Stepper(q["goo"], 0, 7, name="Gumdrops are in slot",
                            changed=lambda v: self.set("quests", "goo", int(v)))),
            setting("Gumdrops to use at most", "Each time you press Start.",
                    Stepper(q["gumdrops"], 0, 5000, 50, name="Gumdrops to use at most",
                            changed=lambda v: self.set("quests", "gumdrops", int(v)))),
            setting("Play the Ant Challenge for quests", "For quests that ask for ants or Ant Field "
                    "pollen. Uses the free pass every 2 hours.",
                    Toggle(q["ants"], lambda on: self.set("quests", "ants", on),
                           "Play the Ant Challenge for quests")),
            setting("Tickets for Ant Passes", "Finishes ant quests in one go by buying passes, 10 tickets "
                    "each. This is the most it may spend each time you press Start; 0 buys nothing.",
                    Stepper(q["tickets"], 0, 1000, 10, name="Tickets for Ant Passes",
                            changed=lambda v: self.set("quests", "tickets", int(v)))),
            setting("Check progress every", "Opens the quest log to see what is left.",
                    Stepper(q["check_minutes"], 1, 60, suffix=" min", name="Check quests every",
                            changed=lambda v: self.set("quests", "check_minutes", int(v))))),
            label("If the quest log can't be read, HoneyLoop keeps farming instead of asking for "
                  "the quest again.", "muted", wrap=True))
        return page

    def draw_givers(self):
        chosen = [g for g in self.cfg["quests"]["givers"] if g in GIVERS]
        cards = []
        for i, giver in enumerate(chosen + [g for g in GIVERS if g not in chosen]):
            name, color, note = GIVERS[giver]
            on = giver in chosen
            up = button("↑", lambda i=i: self.move_giver(i, -1), "small", tip=f"{name}: more important")
            down = button("↓", lambda i=i: self.move_giver(i, 1), "small", tip=f"{name}: less important")
            up.setEnabled(on and i > 0)
            down.setEnabled(on and i < len(chosen) - 1)
            cards.append(card(row(
                label(str(i + 1) if on else "", "value"), Face(giver, color, on),
                column(label(name, "name"), label(note, "muted", wrap=True)), up, down,
                Toggle(on, lambda v, g=giver: self.toggle_giver(g, v), name), stretch=2)))
            cards[-1].layout().itemAt(0).layout().itemAt(0).widget().setFixedWidth(16)
        self.giver_cards = self.redraw(self.giver_list, self.giver_cards, cards)

    def toggle_giver(self, giver, on):
        now = [g for g in self.cfg["quests"]["givers"] if g != giver]
        self.set("quests", "givers", now + [giver] if on else now)
        QTimer.singleShot(150, self.draw_givers)  # let the switch finish moving

    def move_giver(self, i, by):
        g = list(self.cfg["quests"]["givers"])
        g[i], g[i + by] = g[i + by], g[i]
        self.set("quests", "givers", g)
        self.draw_givers()

    # --- jobs -------------------------------------------------------------------------
    def jobs_page(self):
        page = Page()
        about = ("Switch on what your account can do. Interrupt means: stop gathering, walk home "
                 "with the pollen, and do it right away. Otherwise it waits for the next trip home.")
        for image, group, title in (("bug", "bugs", "Bug runs"), ("crown", "bosses", "Bosses and Vicious Bee"),
                                    ("clock", "collect", "Clock, dispensers and boosters"),
                                    ("cards", "memory", "Memory Match"),
                                    ("gift", "event", "Beesmas")):
            short = {"bosses": "Bosses", "collect": "Dispensers"}.get(group)
            cards = [self.two_across([self.job_card(j) for j in JOBS.values() if j.group == group])]
            if group == "bugs":
                cards.append(card(setting(
                    "Faster respawns", "Set this if you have a gifted Vicious Bee (15%) or similar.",
                    Stepper(self.cfg["jobs"]["respawn_bonus"], 0, 50, 5, " %", name="Respawn bonus",
                            changed=lambda v: self.set("jobs", "respawn_bonus", int(v))))))
            page.section(image, title, about, *cards, short=short)
        return page

    def job_card(self, job):
        cfg = self.cfg["jobs"]
        every = f"Every {ago(job.every).replace(' 00 min', '')}." if job.key != "mondo" else ""
        due = self.dues[job.key] = label("", "badge")
        badge = Creature(job.key, job.key in cfg["on"])
        stop = Toggle(job.key in cfg["interrupt"], lambda v: self.choose("interrupt", job.key, v),
                      f"{job.label}: interrupt gathering")
        stop.setEnabled(job.key in cfg["on"])
        run = Toggle(job.key in cfg["on"], lambda v: (self.choose("on", job.key, v), stop.setEnabled(v),
                                                      badge.light(v)), job.label)
        about = label(f"{job.note} {every}".strip(), "muted", wrap=True)
        title = column(label(job.label, "name"), due, spacing=2)
        title.insertStretch(0, 1)
        title.addStretch(1)
        box = card(row(badge, title, run, stretch=1), about,
                   row(label("Interrupt gathering", "muted"), stop, stretch=0))
        box.layout().setSpacing(8)
        box.layout().setStretch(1, 1)
        return box

    def two_across(self, cards):
        grid = QGridLayout()
        grid.setSpacing(12)
        for i, c in enumerate(cards):
            grid.addWidget(c, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        return grid

    def choose(self, key, job, on):
        now = [k for k in self.cfg["jobs"][key] if k != job]
        self.set("jobs", key, now + [job] if on else now)
        self.show_dues()

    def show_dues(self):
        bees, coming = self.cfg["account"]["bees"], []
        for key, badge in self.dues.items():
            job = JOBS[key]
            left = min((self.board.ready_in(job, s[1] if job.group == "bugs" else None)
                        for s in job.stops), default=0)
            if bees < job.bees:
                text, look = f"needs {job.bees} bees", "locked"
            else:
                text, look = ("ready", "ready") if left == 0 else (f"in {ago(left)}", "badge")
                if key in self.cfg["jobs"]["on"]:
                    coming.append((left, job.label, key))
            if badge.text() != text:
                badge.setText(text)
                badge.setObjectName(look)
                badge.style().unpolish(badge)
                badge.style().polish(badge)
        for g in self.board.planted.values():
            coming.append((max(0, g["ready"] - self.board.now()),
                           f"{g['kind']} Planter", ""))
        coming = sorted(coming)[:4]
        self.next_up.setVisible(not coming)
        for i, (art, name, when) in enumerate(self.next_rows):
            left, text, key = coming[i] if i < len(coming) else (None, "", "")
            if art.property("key") != (key or text):
                art.setProperty("key", key or text)
                art.setPixmap(picture(key, 26) if key else icon("pot", GOOD, 26))
            art.setVisible(left is not None)
            name.setText(text)
            when.setText("" if left is None else "ready" if left == 0 else ago(left))
            name.setVisible(left is not None)
            when.setVisible(left is not None)

    # --- planters ---------------------------------------------------------------------
    def planter_page(self):
        page, p = Page(), self.cfg["planters"]
        self.planter_list = page.section(
            "pot", "Planters", "Put your planters on the hotbar and tell HoneyLoop where they are. It "
            "places them, comes back when they are grown, picks up the drops and moves on to the "
            "next field.", card(
                setting("Use planters", "", Toggle(p["on"], lambda v: self.set("planters", "on", v), "Use planters")),
                setting("Interrupt gathering", "Go and harvest as soon as one is grown.",
                        Toggle(p["interrupt"], lambda v: self.set("planters", "interrupt", v),
                               "Planters interrupt gathering"))))
        self.planter_cards = []
        self.draw_planters()
        return page

    def draw_planters(self):
        slots, cards = self.cfg["planters"]["slots"], []
        for i, s in enumerate(slots):
            def edit(i, key, value):
                slots[i][key] = value
                config.save(self.cfg)

            def fields(i, n, value):
                now = (slots[i]["fields"] + [""] * 3)[:3]
                now[n] = NAMES.get(value, "")
                edit(i, "fields", [f for f in now if f])
                QTimer.singleShot(0, self.draw_planters)  # they close up after an empty one
            grown = self.board.planted.get(str(s["slot"]))
            left = grown and grown["ready"] - self.board.now()
            where = label(f"In {NAMES.get(grown['field'], grown['field'])}, " + (
                "ready to harvest" if left <= 0 else f"ready in {ago(left)}") if grown else "", "ready")
            where.setVisible(bool(grown))
            first = row(Badge("pot", PLANTER_COLOR.get(s["kind"], "#8fd36c")), combo(list(PLANTERS), s["kind"], lambda v, i=i: (edit(i, "kind", v), QTimer.singleShot(0, self.draw_planters))), where,
                        label("Hotbar slot", "muted"),
                        Hotbar(s["slot"], lambda v, i=i: edit(i, "slot", v), "Planter slot"),
                        button("✕", lambda i=i: (slots.pop(i), config.save(self.cfg), self.draw_planters()),
                               "small", tip="Remove"))
            first.insertStretch(3, 1)
            boxes = [FieldPicker(NAMES, key_of((s["fields"] + [""] * 3)[n]), lambda k, i=i, n=n: fields(i, n, k),
                                 BEES_NEEDED, self.cfg["account"]["bees"], none="No field",
                                 size=QSize(210, 52), name=f"Planter field {n + 1}") for n in range(3)]
            second = row(label("Fields in turn", "muted"), *boxes, spacing=10)
            second.addStretch(1)
            stands = FieldPicker(NAMES, grown["field"] if grown else "", lambda k, s=s: self.place_planter(s, k),
                                 BEES_NEEDED, self.cfg["account"]["bees"], none="Not placed",
                                 size=QSize(210, 52), name="Planter already placed in")
            third = row(label("Already placed in", "muted"), stands, spacing=10)
            third.addStretch(1)
            cards.append(card(first, second, third))
        if len(slots) < 3:  # the game allows three at once
            free = next(n for n in (4, 5, 6, 7, 1, 2, 3) if n not in [s["slot"] for s in slots])
            cards.append(button("+  Add a planter", lambda: (
                slots.append({"slot": free, "kind": "Plastic", "fields": ["Clover"]}),
                config.save(self.cfg), self.draw_planters()), "add"))
        self.planter_cards = self.redraw(self.planter_list, self.planter_cards, cards, at=3)

    def place_planter(self, slot, field):
        """You know where it stands: the next trip goes there to see whether it is grown."""
        self.board.found(slot, field, 0) if field else self.board.forget(slot)
        QTimer.singleShot(0, self.draw_planters)

    # --- hive -------------------------------------------------------------------------
    def hive_page(self):
        page, h = Page(), self.cfg["hive"]

        def change(key, value):
            self.set("hive", key, value)
            self.advise()
        self.bees = QLineEdit(", ".join(h["bees"]))
        self.bees.setPlaceholderText("Basic, Bumble, Bubble*, Rad      (* = gifted)")
        self.bees.textChanged.connect(lambda t: change("bees", [b.strip() for b in t.split(",") if b.strip()]))
        self.advice = label("", wrap=True)
        self.comb, self.tally = Comb(330, names=True), Tally()
        picture = card(row(self.comb, column(label("What you have", "h3"), self.tally, label(
            "Gold edge: gifted. White edge: the one to replace next.", "muted", wrap=True), spacing=14),
            stretch=1, spacing=30), name="well")
        picture.layout().itemAt(0).layout().itemAt(1).layout().addStretch()
        page.section("hive", "Your bees", "Read from your hive when Royal Jelly is switched on. You can also "
                     "type them, bottom left first, with a * for gifted.", self.bees, self.advice, picture)
        page.section("drop", "Hive colour", "Replaces bees that don't fit your colour, the weakest "
                     "first. Gifted, mythic and event bees are never replaced, and neither is a bee "
                     "it can't read.", card(
            setting("Use my Royal Jelly", "Can't be undone. Off, it only tells you which bee to "
                    "replace next.", Toggle(h["hatch"], lambda v: change("hatch", v), "Use my Royal Jelly")),
            setting("At most this many at a time", "Then it goes back to gathering.", Stepper(
                h["jelly"], 1, 50, name="Jelly at a time", changed=lambda v: change("jelly", int(v)))),
            setting("Look at the hive every", "Reading all bees takes a minute or two.", Stepper(
                h["every_minutes"], 10, 600, 10, " min", name="Hatch every",
                changed=lambda v: change("every_minutes", int(v))))), card(
            setting("Build a hive that is", "", Choice(
                [("blue", "Blue", cell(BLUE)), ("red", "Red", cell(RED)), ("white", "White", cell(WHITE))],
                h["color"], lambda v: change("color", v), QSize(104, 72), "Hive colour")),
            setting("Until this much matches", "", Stepper(
                round(h["share"] * 100), 10, 100, 5, " %", name="Hive share",
                changed=lambda v: change("share", v / 100))),
            setting("Lowest rarity to accept", "", combo(["rare", "epic", "legendary"], h["min_rarity"],
                                                         lambda v: change("min_rarity", v)))),
            )
        self.advise()
        return page

    def show_hive(self, bees):
        self.bees.setText(", ".join(b.name + "*" * b.gifted for b in bees))

    def advise(self):
        h = self.cfg["hive"]
        bees = [hive.Bee(b.rstrip("*").strip().title(), b.endswith("*")) for b in h["bees"]]
        if not bees:
            self.comb.show_bees([], self.cfg["account"]["bees"])
            self.tally.show_rows([])
            return self.advice.setText("Type your bees to see them here and get a suggestion.")
        goal = hive.Goal(h["color"], h["share"], h["min_rarity"])
        unknown = [b.name for b in bees if b.name not in hive.BEES]
        i = hive.next_slot(bees, goal, 1)
        self.comb.show_bees(bees, following=i)
        kinds = [hive.BEES.get(b.name, (None, None)) for b in bees]
        self.tally.show_rows([
            ("Red", RED, sum(c == "red" for _, c in kinds)), ("Blue", BLUE, sum(c == "blue" for _, c in kinds)),
            ("White", WHITE, sum(c == "white" for _, c in kinds)),
            ("Mythic", RARITY["mythic"], sum(r == "mythic" for r, _ in kinds)),
            ("Event", RARITY["event"], sum(r == "event" for r, _ in kinds)),
            ("Gifted", HONEY, sum(b.gifted for b in bees))])
        text = f"{hive.share(bees, goal):.0%} of these bees are {goal.color}. "
        text += (f"Reroll next: bee {i + 1}, {bees[i].name}." if i is not None
                 else "Nothing left that is worth or safe to reroll.")
        if unknown:
            text += f"\nNot recognised, so protected: {', '.join(unknown)}"
        self.advice.setText(text)

    # --- settings ---------------------------------------------------------------------
    def set_cannon(self, choice):
        self.set("auto", "red_cannon", choice == "Automatic")
        if choice != "Automatic":
            self.set("account", "red_cannon", choice == "Use it")

    def settings_page(self):
        page, a, auto = Page(), self.cfg["account"], self.cfg["auto"]

        def stat(key, title, note, box):
            self.speed_boxes[key] = box
            box.lock(auto[key])
            box.changed.connect(lambda v: self.set("account", key, v if key == "move_speed" else int(v)))
            box.changed.connect(lambda v: key == "bees" and self.draw_fields())
            mode = label("Automatic" if auto[key] else "Manual", "muted")

            def switch(on):
                self.set("auto", key, on)
                box.lock(on)
                mode.setText("Automatic" if on else "Manual")
            return setting(title, note, box, column(mode, Toggle(auto[key], switch, f"{title}: automatic"), spacing=3))
        page.section("gauge", "Your stats", "Read from the game's own menus when you press Start and "
                     "again while running. A new value is used only after it was read twice. Switch one "
                     "to manual to type your own number.", card(
            stat("move_speed", "Move speed", "Haste is added live on top of this.",
                 Stepper(a["move_speed"], 10, 80, 1, decimals=1, name="Move speed")),
            stat("bees", "Bees", "Fields you haven't unlocked are never visited.",
                 Stepper(a["bees"], 0, 50, name="Bees")),
            stat("hive_slot", "Hive", "Any free hive is claimed. 1 is nearest the red cannon.",
                 Stepper(a["hive_slot"], 1, 6, name="Hive"))), card(
            setting("Read them again every", "", Stepper(
                auto["check_minutes"], 2, 120, 1, " min", name="Read stats every",
                changed=lambda v: self.set("auto", "check_minutes", int(v)))),
            setting("Red cannon", "Automatic uses it once you have discovered 25 types of bees, wherever "
                    "it is faster than walking.", combo(["Automatic", "Use it", "Always walk"], (
                        "Automatic" if auto["red_cannon"] else "Use it" if a["red_cannon"] else "Always walk"),
                        self.set_cannon)),
            self.graphics_line()))
        self.server_section(page)
        self.setup_list = page.section(
            "save", "Setups", "Every choice is remembered on its own. Save a setup to switch between "
            "whole sets of choices, for example one for quests and one for the night.")
        self.setup_cards = []
        self.draw_setups()
        self.discord_section(page)
        page.section("info", "About", "", card(
            label("HoneyLoop finds tokens with its own AI model and reads the game from the screen, on "
                  "this computer only. Nothing is sent anywhere unless you connect Discord.", wrap=True),
            label("Routes come from Natro Macro (GPL-3.0). HoneyLoop is GPL-3.0 as well. Macros can be "
                  "against a game's rules, so use it at your own risk.", "muted", wrap=True)))
        return page

    def graphics_line(self):
        level = stats.graphics()
        self.graphics = label({None: "?", 0: "Auto"}.get(level, str(level)), "name")
        return setting("Graphics quality", stats.graphics_note(level), self.graphics)

    def server_section(self, page):
        s, m = self.cfg["server"], self.cfg["mode"]
        kinds = {"farm": "Farm", "vichop": "Vic hop", "mondohop": "Mondo hop", "alt": "Alt account"}
        self.private = QLineEdit(s["private"])
        self.private.setEchoMode(QLineEdit.Password)
        self.private.setPlaceholderText("Private server link (optional)")
        self.private.setAccessibleName("Private server link")
        self.private.textChanged.connect(self.set_private)
        self.private_note = label("", "muted", wrap=True)
        page.section("repeat", "Server and mode", "What to do after a disconnect, and what this "
                     "account is for.", card(
            setting("Reconnect by itself", "Joins again after a disconnect, a crash or a game update, "
                    "claims a hive and goes on.", Toggle(s["reconnect"], lambda v: self.set(
                        "server", "reconnect", v), "Reconnect by itself")),
            self.private, self.private_note), card(
            setting("Mode", "Vic hop looks for a Vicious Bee in public servers where it is night. "
                    "Mondo hop does the same for Mondo Chick at the start of the hour. In between "
                    "it farms.", combo(list(kinds.values()), kinds.get(m["kind"], "Farm"),
                                       lambda v: self.set("mode", "kind", next(
                                           k for k, t in kinds.items() if t == v)))),
            setting("Servers per hunt", "", Stepper(m["servers"], 1, 200, 5, name="Servers per hunt",
                                                    changed=lambda v: self.set("mode", "servers", int(v))))), card(
            setting("Tell my alts where I am", "For your main account. Posts the field to your Discord "
                    "channel.", Toggle(m["announce"], lambda v: self.set("mode", "announce", v),
                                       "Tell my alts where I am")),
            setting("Alt: field to start in", "An alt follows the main account's field and does no "
                    "quests. It needs the same Discord channel and a bot, and its own computer.",
                    combo(FIELDS, NAMES.get(key_of(m["fallback"]), "Clover"),
                          lambda v: self.set("mode", "fallback", v)))))
        self.set_private(s["private"])

    def set_private(self, text):
        text = text.strip()
        if text != self.cfg["server"]["private"]:
            self.set("server", "private", text)
        known = server.link(text) != server.link()
        self.private_note.setText("" if not text else "It joins this server, and a public one if that fails."
                                  if known else "This doesn't look like a private server link.")

    # --- discord ----------------------------------------------------------------------
    def discord_section(self, page):
        d = self.cfg["discord"]
        self.webhook = QLineEdit()
        self.webhook.setEchoMode(QLineEdit.Password)
        self.webhook.setPlaceholderText("Paste the webhook link here")
        self.webhook.setAccessibleName("Discord webhook link")
        self.webhook.returnPressed.connect(self.connect_discord)
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setPlaceholderText("Paste the bot token here")
        self.token.setAccessibleName("Discord bot token")
        self.token_b = button("Use this bot", self.use_bot, "small")
        self.connect_b = button("Connect", self.connect_discord, "small")
        self.disconnect_b = button("Disconnect", self.disconnect_discord, "danger")
        self.discord_note = label("", "muted", wrap=True)

        def choice(key, title, note):
            return setting(title, note, Toggle(d[key], lambda v: self.set("discord", key, v), f"Discord: {title}"))
        page.section("chat", "Discord", "Get messages in a channel of your own server. In Discord: Server "
                     "Settings, Integrations, Webhooks, New Webhook, Copy Webhook URL. Keep the link to "
                     "yourself, because anyone who has it can post in that channel.", card(
            row(self.webhook, self.connect_b, self.disconnect_b, stretch=0), self.discord_note), card(
            label("Control it from Discord", "name"),
            label("Needs a bot of your own; the README on GitHub shows how to make one. Only you, its "
                  "owner, can give commands, such as !status, !stop and !picture. Keep the token to "
                  "yourself: it works like a password.", "muted", wrap=True),
            row(self.token, self.token_b, stretch=0)), card(
            setting("Send a report every", "What it did and what is left. 0 means never.", Stepper(
                d["report_minutes"], 0, 600, 10, " min", name="Discord report every",
                changed=lambda v: self.set("discord", "report_minutes", int(v)))),
            choice("pictures", "Add a picture of the game", "Only while Roblox is in front, so your other "
                   "windows are never sent. The game's chat and names can be on it."),
            choice("trouble", "When something goes wrong", "It stopped by itself, or a boss knocked you out."),
            choice("jobs", "Bosses, Memory Match and planters", ""),
            choice("quests", "Quests handed in", "")))
        self.show_discord()

    def show_discord(self, text=None):
        on = bool(self.discord.link)
        self.disconnect_b.setVisible(on)
        self.connect_b.setText("Replace" if on else "Connect")
        self.discord_note.setText(text or ("Connected. The link is saved on this computer only." if on
                                           else "Not connected."))

    def connect_discord(self):
        if self.discord.connect(self.webhook.text()):
            self.show_discord("Sending a test message…")
        else:
            self.show_discord("That isn't a webhook link. It starts with https://discord.com/api/webhooks/")

    def use_bot(self):
        if not self.discord.link:
            return self.show_discord("Connect the webhook first, so the bot knows which channel to use.")
        if not self.discord.use_bot(self.token.text()):
            return self.show_discord("That isn't a bot token.")
        self.token.clear()
        self.show_discord("Connecting the bot…")

    def command(self, what):
        """Something the owner typed in Discord."""
        self.add_log(f"From Discord: {what}")
        on, say = self.running(), lambda t, x="", p=False: self.discord.say("info", t, x, picture=p)
        if what == "help":
            say("Commands", remote.HELP)
        elif what == "status":
            self.report() if on else say(*self.state)
        elif what == "picture":
            say("Now", self.state[0], True)
        elif what == "start":
            say("Already running") if on else self.start()
            if not on and not self.running():
                say(*self.state)
        elif not on:
            say("It isn't running")
        elif what == "stop":
            self.stop()
        elif (what == "pause") != self.game.paused.is_set():
            self.pause()
            say("Paused" if what == "pause" else "Going on")

    def disconnect_discord(self):
        self.discord.disconnect()
        self.show_discord()

    def discord_changed(self, ok, text):
        if ok:
            self.webhook.clear()
        self.show_discord(text)
        self.add_log(text)

    def report(self):
        """The regular message: what it is doing, what it did since the last one, what is left."""
        state, detail = self.state
        if self.game and self.game.paused.is_set():
            state, detail = "Paused", ""
        lines = [f"**Now:** {state} {NAMES.get(key_of(detail), detail)}".rstrip(),
                 f"**Running for:** {ago(time.time() - self.started)}, {self.trips} trips home"]
        if self.stats.get("backpack") is not None:
            lines.append(f"**Backpack:** {self.stats['backpack']:.0f}%")
        done = dict(self.engine.done) if self.engine else {}
        new = {k: n - self.counted.get(k, 0) for k, n in done.items() if n > self.counted.get(k, 0)}
        self.counted = done
        if new:
            lines.append("**Done since the last report:** " + ", ".join(
                k + (f" x{n}" if n > 1 else "") for k, n in new.items()))
        for q in list(self.engine.quests) if self.engine else []:
            if q.state is State.ACTIVE:
                left = [f"{o.action} {o.target}" for o in q.objectives if not o.done]
                lines.append(f"**{q.title}:** " + (", ".join(left) + " left" if left else "ready to hand in"))
        self.discord.say("info", "HoneyLoop report", "\n".join(lines), picture=True)

    def draw_setups(self):
        cards = [card(row(
            label(name, "name"), button("Load", lambda n=name: self.load_setup(n), "small"),
            button("Save over", lambda n=name: self.save_setup(n), "small"),
            button("Delete", lambda n=name: self.delete_setup(n), "danger"), stretch=0))
            for name in config.setups()]
        if not cards:
            cards.append(label("No saved setups yet.", "muted"))
        cards.append(button("+  Save what I have now as a setup", self.new_setup, "add"))
        self.setup_cards = self.redraw(self.setup_list, self.setup_cards, cards)

    def new_setup(self):
        name, ok = QInputDialog.getText(self, "Save setup", "Name this setup:")
        if ok and name.strip():
            if name.strip().lower() in [s.lower() for s in config.setups()] and not self.sure(
                    f"Replace the setup “{name.strip()}”?"):
                return
            self.save_setup(name)

    def save_setup(self, name):
        try:
            self.add_log(f"Saved setup {config.save_setup(self.cfg, name)}")
        except ValueError as e:
            QMessageBox.information(self, "HoneyLoop", str(e))
        self.draw_setups()

    def load_setup(self, name):
        new = config.load_setup(self.cfg, name)
        for section in config.SECTIONS:  # in place: a running macro uses the same dictionaries
            self.cfg[section].clear()
            self.cfg[section].update(new[section])
        config.save(self.cfg)
        self.add_log(f"Loaded setup {name}")
        self.build(tab=self.tab)

    def delete_setup(self, name):
        if self.sure(f"Delete the setup “{name}”?"):
            config.delete_setup(name)
            self.draw_setups()

    def sure(self, question):
        return QMessageBox.question(self, "HoneyLoop", question) == QMessageBox.Yes

    # --- running ----------------------------------------------------------------------
    def bottom_bar(self):
        bar = QFrame(objectName="bar")
        self.start_b = button("  Start   F1", self.start, "primary", "play")
        self.pause_b = button("  Pause   F2", self.pause, "ghost", "pause")
        self.stop_b = button("  Stop   F3", self.stop, "ghost", "stop")
        self.light = Hexagon("#50657a", "", 16)
        self.status_text = label("")
        box = row(self.start_b, self.pause_b, self.stop_b, self.light, self.status_text, spacing=10)
        box.insertStretch(3, 1)
        box.setContentsMargins(16, 12, 18, 12)
        bar.setLayout(box)
        self.refresh()
        return bar

    def running(self):
        return self.thread is not None

    def refresh(self):
        on = self.running()
        self.start_b.setEnabled(not on)
        self.pause_b.setEnabled(on)
        self.stop_b.setEnabled(on)
        paused = on and self.game and self.game.paused.is_set()
        self.pause_b.setText("  Resume   F2" if paused else "  Pause   F2")
        self.light.color = QColor(HONEY if paused else GOOD if on else "#50657a")
        self.light.update()

    def start(self):
        if self.running():
            return
        from .bot import load_detector
        from .engine import Engine
        from .game import Game
        self.game = Game(self.cfg["account"]["move_speed"])
        level = stats.graphics()
        if level != 10:
            self.add_log(f"Graphics quality: {stats.graphics_note(level)}")
        self.game.focus()
        cfg, game, b = self.cfg, self.game, self.bridge

        def work():
            message = "Stopped"
            try:
                b.status.emit("Loading", "")
                self.engine = Engine(game, cfg, load_detector(cfg), log=b.log.emit,
                                     status=b.status.emit, claimed=b.claimed.emit,
                                     stats=lambda v: b.stats.emit(dict(v)), board=self.board,
                                     notify=lambda *a: self.discord.say(*a, picture=a[0] != "field"),
                                     leader=self.remote.leader, hived=b.hived.emit,
                                     scene=lambda v: b.scene.emit(dict(v)))
                self.engine.wish = self.wish
                self.engine.run()
            except Exception as e:  # shown to the user; keys are released in Engine.run
                message = str(e) or type(e).__name__
            game.release()
            b.ended.emit(message)
        self.started, self.trips, self.scene = time.time(), 0, {}
        self.engine, self.reported, self.counted = None, time.time(), {}
        self.discord.say("info", "HoneyLoop started")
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
        ran = f"Ran for {ago(time.time() - self.started)}, {self.trips} trips home." if self.started else ""
        if message == "Stopped":
            self.discord.say("info", "HoneyLoop stopped", ran)
        else:
            self.discord.say("trouble", "HoneyLoop stopped by itself", f"{message}\n{ran}", picture=True)
        self.thread = self.game = self.started = None
        self.set_status("Stopped" if message == "Stopped" else "Stopped by itself",
                        "" if message == "Stopped" else message)
        self.add_log(message)
        self.refresh()

    def claimed(self, slot):
        self.show_stats({"hive_slot": slot})

    def set_status(self, state, detail):
        self.state = (state, detail)
        self.gathering = (key_of(detail), time.time()) if state == "Gathering" else None
        self.trips += state == "Converting"
        self.show_state()

    def add_log(self, text):
        self.lines = self.lines[-999:] + [time.strftime("%H:%M:%S  ") + text]
        self.write_log(self.lines[-1])
        if self.log_file:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(self.lines[-1] + "\n")

    def write_log(self, line):
        """The time quietly, good news green, trouble red."""
        when, text = line.split("  ", 1)
        color = {"b": BAD, "g": GOOD, "": TEXT}[tone(text)]
        self.log_box.appendHtml(f'<span style="color:{MUTED}">{when[:5]}</span>&nbsp;&nbsp;'
                                f'<span style="color:{color}">{html.escape(text)}</span>')

    def tick(self):
        for vk, action in ((keys.F1, self.start), (keys.F2, self.pause), (keys.F3, self.stop)):
            now = keys.pressed(vk)
            if now and not self.was.get(vk):
                action()
            self.was[vk] = now
        moving = bool(self.gathering) and self.running() and not self.game.paused.is_set()
        if self.animated and self.pages.currentIndex() == 0 and self.isVisible() and not self.isMinimized():
            self.patch.flow(.05, moving)
            self.bag.flow(.05, moving)
        for ring, (name, minutes) in zip(self.rings, self.cfg["plan"]["fields"]):
            active = self.gathering and self.gathering[0] == key_of(name)
            ring.set((time.time() - self.gathering[1]) / (minutes * 60) if active else 0)
        if int(time.time()) != self.was.get("second"):  # once a second is enough for these
            self.was["second"] = int(time.time())
            self.tiles["time"].setText(ago(time.time() - self.started) if self.started else "–")
            self.tiles["trips"].setText(str(self.trips) if self.started else "–")
            if self.gathering:
                self.big_detail.setText(f"Here for {ago(time.time() - self.gathering[1])}.")
            self.show_dues()
            if self.tab in DRAWN:
                self.show_world()
            every = self.cfg["discord"]["report_minutes"] * 60
            if self.started and every and time.time() - self.reported >= every:
                self.reported = time.time()
                self.report()

    def closeEvent(self, event):
        self.stop()
        if self.thread:
            self.thread.join(2)
            QApplication.processEvents()  # so ended() can still report it
        self.discord.finish()
        event.accept()


def logo():
    return QIcon(str(ICON))


def make_app():
    web = world.prepare()
    app = QApplication(sys.argv)
    app.setProperty("web", web)
    app.setStyle("Fusion")
    QFontDatabase.addApplicationFont(str(FONT))
    p = QPalette()
    for role, color in ((QPalette.Window, BG), (QPalette.Base, WELL),
                        (QPalette.Button, RAISED), (QPalette.ButtonText, TEXT),
                        (QPalette.Text, TEXT), (QPalette.WindowText, TEXT),
                        (QPalette.PlaceholderText, MUTED),
                        (QPalette.Highlight, HONEY), (QPalette.HighlightedText, INK)):
        p.setColor(role, QColor(color))
    app.setPalette(p)
    app.setStyleSheet(STYLE)
    app.setFont(QFont("Segoe UI", 10))
    return app


def main():
    if window.already_open("HoneyLoop"):  # two of them would both answer to F1
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HoneyLoop")  # else the taskbar shows Python's icon
    app = make_app()
    w = Window()
    (config.ROOT / "logs").mkdir(exist_ok=True)
    w.log_file = config.ROOT / "logs" / time.strftime("%Y-%m-%d.log")
    w.remote.start()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
