"""The only module that touches the real Roblox window. Everything else can run without it."""
import re
import threading
import time

import numpy as np

from . import keys, questlog, vision, window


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

    def travel(self, tiles):
        """Wait until the keys being held have carried us this far (a tile is 4 studs).

        Haste can run out half-way, so distance is added up as we go instead of timed.
        """
        left, last = tiles * 4.0, time.perf_counter()
        while left > 0:
            speed = self.speed * (1 + 0.1 * self.haste())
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
            quiet = 0
            for _ in range(30):
                page = self.frame()[top:, :questlog.WIDTH]
                quiet = 0 if log.add(self.reader(page), page.shape[0]) else quiet + 1
                if quiet == 2:
                    log.ended = True
                    break
                if log.found_all(givers):
                    break
                for _ in range(4):
                    self.ctl.wheel(-1)
                    self.wait(0.03)
                self.wait(0.45)
            self.menu("quest", False)
        return log.result(givers)

    def read_speed(self):
        """Move speed from the System Menu, so nobody has to type it in. None if unread."""
        speed = None
        for _ in range(60):  # the stat includes haste, so let it run out first
            if not self.haste():
                break
            self.wait(0.5)
        if self.menu("system", True):
            top = self.offset_y(self.frame()) + 145
            self.scroll_up()
            for _ in range(12):
                for b in questlog.blocks(self.reader(self.frame()[top:, :questlog.WIDTH])):
                    text = b.text.lower()
                    digits = [float(d) for d in re.findall(r"\d+(?:\.\d+)?", text)]
                    if "movespeed" in text.replace(" ", "") and "bee" not in text and digits:
                        # A bee may have given haste while we were scrolling.
                        real = digits[0] / (1 + 0.1 * self.haste())
                        speed = round(real, 1) if 10 <= real <= 80 else None
                if speed:
                    break
                for _ in range(5):
                    self.ctl.wheel(-1)
                    self.wait(0.03)
                self.wait(0.35)
            self.menu("system", False)
        if speed:
            self.speed = speed
        return speed

    def claim_hive(self, skip=()):
        """From spawn, walk to a free hive and claim it. Returns its slot, or None."""
        self.tried, image = None, self.frame()
        if vision.facing_hives(image) < 0.12:  # red things in a field can look like the arrows
            return None
        free = [s for s in vision.free_hives(image) if s not in skip]
        if not free:
            return None
        slot = min(free, key=lambda s: abs(s - 3))  # nearest to spawn, which faces hive 3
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

