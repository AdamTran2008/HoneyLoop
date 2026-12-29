"""The only module that touches the real Roblox window. Everything else can run without it."""
import re
import threading
import time

import cv2
import numpy as np

from . import keys, questlog, stats, vision, window
from .memory import Memory


class Stop(Exception):
    pass


class Game:
    def __init__(self, speed=20.0):
        self.speed, self._reader = speed, None
        self._digits = None
        self.ctl, self.grabber = keys.Controller(), window.Grabber()
        self.hwnd = window.find()
        if not self.hwnd:
            raise Stop("Roblox isn't open")
        self.stopped, self.paused = threading.Event(), threading.Event()
        self.offset = self.tried = None
        self._news, self._news_text, self._news_at = None, "", 0.0

    def focus(self):
        window.user32.SetForegroundWindow(self.hwnd)
        time.sleep(0.3)

    # --- safety: called before every action -------------------------------------------
    def check(self):
        if self.stopped.is_set():
            raise Stop("Stopped")
        if self.paused.is_set():
            keep = set(self.ctl.held)
            self.ctl.release()
            while self.paused.is_set() and not self.stopped.is_set():
                time.sleep(0.05)
            self.check()  # stop requested, or focus moved while paused?
            self.ctl.hold(keep)
        if not window.focused(self.hwnd):
            raise Stop("Roblox lost focus, so I stopped instead of typing into another app")

    def wait(self, seconds):
        end = time.perf_counter() + seconds
        while (left := end - time.perf_counter()) > 0:
            before = time.perf_counter()
            self.check()
            if (lost := time.perf_counter() - before) > 0.04:  # we were paused
                end += lost
            time.sleep(min(0.01, left))

    # --- input ------------------------------------------------------------------------
    def hold(self, names):
        self.check()
        self.ctl.hold(names)

    def down(self, key):
        self.hold(self.ctl.held | {key})

    def up(self, key):
        self.ctl.hold(self.ctl.held - {key})

    def tap(self, key):
        self.down(key)
        time.sleep(0.05)
        self.up(key)
        self.wait(0.12)

    def swing(self, on):
        self.check()
        self.ctl.swing(on)

    def release(self):
        self.ctl.release()

    def mouse(self, x, y, click=False, wheel=0):
        self.check()
        left, top = window.origin(self.hwnd)
        self.ctl.move(left + x, top + y)
        time.sleep(0.12)
        if click:  # the game can miss where the cursor stopped, so nudge it and let it settle
            for dx in (3, -3, 0):
                self.ctl.move(left + x + dx, top + y)
                time.sleep(0.05)
            time.sleep(0.1)
            self.ctl.click()
        if wheel:
            self.ctl.wheel(wheel)

    # --- reading ----------------------------------------------------------------------
    def frame(self):
        self.check()
        image = self.grabber.grab(self.hwnd)
        if image is None:
            raise Stop("Roblox is minimised or closed")
        return image

    def offset_y(self, image):
        if self.offset is None:
            self.offset = vision.ui_offset(image)
        return self.offset or 0

    def haste(self):
        image = self.frame()
        return vision.haste(image, self.offset_y(image))

    def pace(self):
        """Studs a second right now: the move speed plus every boost that is running."""
        image = self.frame()
        y = self.offset_y(image)
        add, times = vision.boosts(image, y)
        return (self.speed + add) * times * (1 + 0.1 * vision.haste(image, y))

    def unboosted(self, shown):
        """The move speed without boosts, from the number the game shows with them."""
        image = self.frame()
        y = self.offset_y(image)
        add, times = vision.boosts(image, y)
        return shown / (times * (1 + 0.1 * vision.haste(image, y))) - add

    def travel(self, tiles):
        """Wait until the keys being held have carried us this far (a tile is 4 studs).

        Haste can run out half-way, so distance is added up as we go instead of timed.
        """
        left = tiles * 4.0
        last = pressed = time.perf_counter()
        while left > 0:
            if last - pressed > 0.1:
                pressed = last
                self.ctl.repeat()
            speed = self.pace()
            time.sleep(min(0.03, left / speed))
            now = time.perf_counter()
            if self.paused.is_set():
                self.check()  # blocks until resumed; time spent paused isn't walking
                last = time.perf_counter()
                continue
            left -= speed * (now - last)
            last = now

    def backpack(self):
        image = self.frame()
        return vision.backpack(image, vision.ui_offset(image))

    def pollen_changed(self):
        """Has the pollen number changed since the last call? Finer than the percentage."""
        image = self.frame()
        now, before = vision.pollen_digits(image, self.offset_y(image)), self._digits
        self._digits = now
        return before is None or before.shape != now.shape or int((before ^ now).sum()) > 6

    def prompt(self, name):
        """Is this 'press E' prompt showing at the top of the screen?"""
        image = self.frame()
        y, mid = self.offset_y(image), image.shape[1] // 2
        return vision.find(image[y:y + 125, max(0, mid - 200):mid + 200], name, 2) is not None

    def at_hive(self):
        return self.prompt("bm_makehoney") or self.bag_done()

    def bag_done(self):
        """The game says there is nothing left to convert. The pollen bar can't tell: it shows
        0 for a moment while the bees are still carrying the pollen."""
        image = self.frame()
        y, mid = self.offset_y(image), image.shape[1] // 2
        return vision.empty_prompt(image[y:y + 125, max(0, mid - 200):mid + 200])

    # --- game actions -----------------------------------------------------------------
    def scroll_up(self):
        self.mouse(150, 500)
        for _ in range(60):
            self.ctl.wheel(1)
            self.wait(0.015)
        self.wait(0.5)

    def menu(self, name, want_open):
        """Open or close a left-hand menu. Another open menu has to be closed first."""
        for _ in range(8):
            image = self.frame()
            y = self.offset_y(image)
            current = vision.open_menu(image, y)
            if current == (name if want_open else None):  # closing means nothing covers the view
                return True
            self.mouse(vision.MENU_X[current or name], y + 108, click=True)
            self.wait(0.3)  # leave too soon and the click lands on the next button along
            self.mouse(420, y + 160)
            self.wait(0.6)
        return False

    @property
    def reader(self):
        if self._reader is None:
            self._reader = questlog.Reader()
        return self._reader

    def read_quests(self, givers):
        """Scroll through the whole quest log, reading it as text."""
        log = questlog.Log()
        if self.menu("quest", True):
            top = self.offset_y(self.frame()) + 145
            self.scroll_up()
            quiet, waiting = 0, []
            for _ in range(30):
                page = self.frame()[top:, :questlog.WIDTH].copy()
                waiting.append((self.reader.later(page), page.shape[0]))
                for _ in range(6):  # 600 of about 840 pixels, so every box is seen whole once
                    self.ctl.wheel(-1)
                    self.wait(0.03)
                self.wait(0.35)
                while waiting and (waiting[0][0].done() or len(waiting) > self.reader.WORKERS):
                    lines, height = waiting.pop(0)
                    quiet = 0 if log.add(lines.result(), height) else quiet + 1
                if quiet >= 2:
                    log.ended = True
                    break
                if log.found_all(givers):
                    break
            self.menu("quest", False)
        return log.result(givers)

    def read_stats(self, everything=False):
        """Your stats from the System menu, as two separate readings: [{name: value}, ...].

        The move speed is what we steer by, so its page is read twice, a moment apart.
        """
        for _ in range(60):  # the stat includes haste, so let it run out first
            if not self.haste():
                break
            self.wait(0.5)
        seen, speeds = {}, []
        if self.menu("system", True):
            top = self.offset_y(self.frame()) + 145
            self.scroll_up()
            if not everything:  # the speed is far down: skip most of the way
                self.scroll_down(18)
            for _ in range(14):
                page = self.read_page(top)
                seen = {**page, **seen}
                if "move_speed" in page:
                    for _ in range(4):
                        # A bee may have given haste while we were scrolling.
                        real = self.unboosted(page.get("move_speed", 0))
                        if real >= 10:
                            speeds.append(round(real, 1))
                        if len(speeds) == 2:
                            break
                        self.wait(0.4)
                        page = self.read_page(top)
                    if not everything or "attack" in seen:
                        break
                self.scroll_down(5)
            self.menu("system", False)
        seen.pop("move_speed", None)
        return [{**seen, "move_speed": v} for v in speeds] or [seen]

    def read_page(self, top):
        page = self.frame()[top:, :questlog.WIDTH]
        return stats.parse(b.text for b in questlog.blocks(self.reader(page)))

    def scroll_down(self, notches):
        for _ in range(notches):
            self.ctl.wheel(-1)
            self.wait(0.03)
        self.wait(0.35)

    def read_bees(self):
        """How many bees you have, read twice from the Bee menu."""
        out = []
        if self.menu("bees", True):
            top = self.offset_y(self.frame()) + 145
            self.scroll_up()
            for _ in range(2):
                out.append({k: v for k, v in self.read_page(top).items() if k == "bees"})
                self.wait(0.3)
            self.menu("bees", False)
        return out

    # --- fighting, dispensers, hotbar -------------------------------------------------
    def monsters(self, image):
        return vision.health_bars(image)

    def boss(self, image):
        return vision.boss_bar(image)

    def night(self, image):
        return vision.night(image)

    def banner(self, image):
        """The text of the prompt at the top, such as "Use the Wealth Clock (22:41)"."""
        y, mid = self.offset_y(image), image.shape[1] // 2
        found, _ = self.reader.ocr(image[y + 30:y + 130, max(0, mid - 330):mid + 330])
        return " ".join(t for _, t, _ in found or [])

    def news(self, image):
        """What the messages at the bottom right say was defeated, such as "ladybug", and
        "youdied" when we were. Read in the background, so it is about half a second old."""
        now = time.perf_counter()
        if now - self._news_at > 3:  # what is left from an earlier fight says nothing about this one
            self._news, self._news_text = None, ""
        self._news_at = now
        if self._news is None or self._news.done():
            if self._news is not None:
                text = " ".join(l.text for l in self._news.result()).lower().replace(" ", "")
                self._news_text = " ".join(re.findall(r"(?<=defeated)\w+|youdied", text))
            h, w = image.shape[:2]
            self._news = self.reader.later(image[int(h * .8):h, int(w * .78):w].copy())
        return self._news_text

    def press_e(self):
        """Use the thing in front of us. True, False if there is no prompt, or the seconds left
        when it says it isn't ready yet."""
        for _ in range(8):
            image = self.frame()
            if (left := stats.countdown(self.banner(image))) is not None:
                return left
            if vision.find(image[:image.shape[0] // 2], "e_button", 30) is not None:
                self.tap("e")
                self.wait(1.2)
                return True
            self.wait(0.25)
        return False

    def slot_count(self, slot):
        """The little "x3" on a hotbar slot, or None if it can't be read."""
        image = self.frame()
        x, y, size = vision.hotbar_slot(image, slot)
        crop = image[y - size // 2:y + size // 2 + 6, x - size // 2:x + size // 2]
        crop = cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        for line in self.reader(crop):
            if m := re.search(r"[xX×]\s*([\dOo]+)", line.text):
                return questlog.number(m[1])
        return None

    def answer(self, word):
        """Click a button such as "Yes" or "No" in a question box. Returns the question's text,
        or None when no such box is open."""
        image = self.frame()
        h, w = image.shape[:2]
        x1, y1 = w // 2 - 260, h // 2 - 160
        found, _ = self.reader.ocr(image[y1:y1 + 330, x1:x1 + 520])
        for box, text, _ in found or []:
            if re.sub(r"\W", "", text).lower() == word.lower():
                self.mouse(x1 + int((box[0][0] + box[2][0]) / 2),
                           y1 + int((box[0][1] + box[2][1]) / 2), click=True)
                self.wait(0.5)
                return " ".join(t for _, t, _ in found)
        return None

    def sprinkle(self, kind, slot):
        """Place your sprinklers around where we stand. They must be 8 flowers apart."""
        path = {"silver": ["w"], "golden": ["w", "a"], "diamond": ["w", "a", "s"]}.get(kind, [])
        back = {"w": "s", "a": "d", "s": "w", "d": "a"}
        self.jump_and_use(slot)
        for key in path:
            self.hold({key})
            self.travel(4.6)
            self.hold(())
            self.jump_and_use(slot)
        for key in reversed(path):
            self.hold({back[key]})
            self.travel(4.6)
            self.hold(())

    def jump_and_use(self, slot):
        self.down("space")
        self.wait(0.2)
        self.tap(str(slot))
        self.up("space")
        self.wait(1.0)

    def play_memory(self, tiles):
        """Play one game of memory match. Returns the number of pairs found."""
        self.wait(1.5)
        image, memory = self.frame(), Memory(tiles)
        spots = vision.board(image, tiles)

        def card(i):
            self.mouse(image.shape[1] // 2, image.shape[0] // 2 + 230)  # off the cards
            x, y = spots[i]
            return self.frame()[y - 28:y + 28, x - 28:x + 28].copy()
        closed = [image[y - 28:y + 28, x - 28:x + 28].copy() for x, y in spots]
        while (i := memory.choose()) is not None and memory.turns < 24:
            self.mouse(*spots[i], click=True)
            self.wait(0.7)
            shown = card(i)
            if np.abs(shown.astype(int) - closed[i]).mean() < 6:  # didn't turn: the game is over
                break
            if memory.show(i, shown) == "second":
                self.wait(1.2)
        self.wait(1.5)
        return memory.pairs

    def claim_hive(self, skip=()):
        """From spawn, walk to a free hive and claim it. Returns its slot, or None."""
        self.tried, image = None, self.frame()
        if vision.facing_hives(image) < 0.12:  # red things in a field can look like the arrows
            return None
        slot = vision.pick_hive(vision.free_hives(image), skip)
        if slot is None:
            return None
        self.tried = slot
        if slot != 3:
            self.hold({"d"} if slot < 3 else {"a"})
            self.travel(9.8 * abs(slot - 3))  # tiles between two hives
            self.hold(())
        self.hold({"w"})
        end = time.perf_counter() + 24 * 4 / self.speed
        while time.perf_counter() < end and not self.prompt("bm_claimhive"):
            self.check()
        self.hold(())
        self.wait(0.4)
        for _ in range(4):  # we may have slid past the pad
            if self.prompt("bm_claimhive"):
                self.tap("e")
                self.wait(2)
                return slot if self.at_hive() else None
            self.hold({"s"})
            self.wait(0.12)
            self.hold(())
            self.wait(0.3)
        return None

    def measure_slot(self):
        """Walk from our hive to the red cannon and work out our slot from the distance."""
        self.hold({"w"})
        self.travel(2.5)  # closer to the wall, we would get stuck on the neighbours' hives
        self.hold({"d"})
        gone, last = 0.0, time.perf_counter()
        hop = last
        try:
            while gone < 62:
                speed = self.pace()
                now = time.perf_counter()
                gone += speed * (now - last) / 4
                last = now
                if self.prompt("bm_redcannon"):
                    return vision.slot_from_tiles(gone)
                if now - hop > 0.55:
                    hop = now
                    self.hold({"d", "space"})
                    time.sleep(0.05)
                    self.hold({"d"})
        finally:
            self.release()
        return None

    def find_cannon(self):
        """Walk along the ramp until the red cannon prompt appears."""
        self.down("d")
        self.tap("space")
        self.down("w")
        self.wait(0.3)
        self.up("w")
        try:
            end = time.perf_counter() + 15
            while time.perf_counter() < end:
                if self.prompt("bm_redcannon"):
                    return True
        finally:
            self.up("d")
        return False

    def find_hive(self):
        """After walking home we are right of our pad: go left until its prompt appears."""
        if self.at_hive():
            return True
        self.down("a")
        try:
            end = time.perf_counter() + 12
            while time.perf_counter() < end:
                if self.at_hive():
                    return True
        finally:
            self.up("a")
        return False

    def respawn(self):
        """Loses unconverted pollen. The engine only calls this when it is lost."""
        self.release()
        for key in ("esc", "r", "enter"):
            self.tap(key)
            self.wait(0.3)
        self.wait(8)
        return self.face_hives() and self.at_hive()

    def face_hives(self):
        """The game leaves the camera at any quarter turn after a reset. Routes need the hives."""
        scores = []
        for _ in range(4):
            scores.append(vision.facing_hives(self.frame()))
            for _ in range(2):
                self.tap("rotright")
            self.wait(0.35)
        best = int(np.argmax(scores))
        if scores[best] < 0.12:
            return False
        for _ in range(best * 2):
            self.tap("rotright")
        for _ in range(5):
            self.tap("zoomout")
        self.wait(0.35)
        return True

    def talk(self):
        """Press E at a quest giver and click through the dialogue."""
        image = self.frame()
        if vision.find(image[:image.shape[0] // 2], "e_button", 30) is None:
            return False
        self.tap("e")
        self.wait(2)
        for _ in range(200):
            image = self.frame()
            h, w = image.shape[:2]
            p = vision.find(image[2 * h // 3:, w // 2 - 50:w // 2 + 50], "bm_dialog", 10)
            if p is None:
                return True
            self.mouse(w // 2, 2 * h // 3 + p[1] + 75, click=True)  # the text itself
            self.wait(0.15)
        return False

