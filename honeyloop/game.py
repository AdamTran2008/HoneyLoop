"""The only module that touches the real Roblox window. Everything else can run without it."""
import re
import threading
import time

import cv2
import numpy as np

from . import hive, keys, questlog, server, stats, vision, window
from .memory import Memory


class Stop(Exception):
    pass


class Game:
    def __init__(self, speed=20.0):
        self.speed, self._reader = speed, None
        self._digits = None
        self.ctl, self.grabber = keys.Controller(), window.Grabber()
        self.hwnd = window.find()
        self.stopped, self.paused = threading.Event(), threading.Event()
        self.offset = self.tried = None
        self._news, self._news_text, self._news_at = None, "", 0.0
        self._field_read, self._field_at = None, 0.0
        self.event_quests = []  # as last read
        self.died = False
        self._looked = self._seen_ui = time.perf_counter()

    def focus(self):
        if self.hwnd:
            window.show(self.hwnd)
            time.sleep(0.3)

    def present(self):
        """Are we in Bee Swarm now, and not only in Roblox?"""
        for _ in range(6):
            image = self.grabber.grab(self.hwnd) if self.hwnd else None
            if image is None or server.kicked(image):
                return False
            if vision.ui_offset(image) is not None:
                return True
            time.sleep(0.5)
        return False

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
            if window.find() != self.hwnd:
                raise server.Lost("Roblox closed")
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

    def let_go_after(self, seconds):
        self.ctl.let_go_after(seconds)

    def jump(self, times):
        """Opens or closes the glider. At cannon speed, 0.17 s between two presses instead of
        0.01 s made us fly over Polar Bear, so there is no time for the usual tap."""
        self.check()
        keys = set(self.ctl.held)
        for i in range(2 * times):
            if i:
                time.sleep(0.005 if times > 1 else 0.04)  # a single press must be long enough to be seen
            self.ctl.hold(keys - {"space"} if i % 2 else keys | {"space"})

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
            if window.find() != self.hwnd:
                raise server.Lost("Roblox closed")
            raise Stop("Roblox is minimised")
        now = time.perf_counter()
        if now - self._looked > 3:
            if now - self._looked > 15 or vision.ui_offset(image) is not None:
                self._seen_ui = now  # (after a pause, start counting again)
            self._looked = now
            if server.kicked(image):
                raise server.Lost("Disconnected")
            if now - self._seen_ui > 40:
                raise server.Lost("Not in the game any more")
        return image

    def rejoin(self, private="", instance=None, log=print):
        """Back into the game, or into another server. False if that didn't work."""
        self.release()
        hwnd = server.join(self.grabber, self.stopped, private, instance, log=log)
        if self.stopped.is_set():
            raise Stop("Stopped")
        if not hwnd:
            return False
        self.hwnd, self.offset, self._digits = hwnd, None, None
        window.show(hwnd)
        self._looked = self._seen_ui = time.perf_counter()
        self.wait(3)
        return True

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

    def honey(self):
        """How much honey you have, or None if it can't be read."""
        image = self.frame()
        y, mid = self.offset_y(image), image.shape[1] // 2
        crop = image[max(0, y - 14):y + 36, max(0, mid - 300):mid - 5]
        crop = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        return questlog.honey([l.text for l in self.reader(crop)])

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
        self.event_quests = log.events()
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
        """How many bees you have and how many types you discovered, read twice from the Bee menu."""
        out = []
        if self.menu("bees", True):
            top = self.offset_y(self.frame()) + 145
            self.scroll_up()
            for _ in range(2):
                out.append({k: v for k, v in self.read_page(top).items() if k in ("bees", "types")})
                self.wait(0.3)
            self.menu("bees", False)
        return out

    # --- the hive ---------------------------------------------------------------------
    def view_hive(self, on):
        """The game's own "View Hive", which shows every cell straight from the front."""
        for _ in range(4):
            image = self.frame()
            y, mid = self.offset_y(image), image.shape[1] // 2
            found, _ = self.reader.ocr(image[y + 30:y + 100, mid + 180:mid + 410])
            text = "".join(t for _, t, _ in found or []).lower().replace(" ", "")
            if "hiveview" in text or "exithive" in text:
                if on:
                    return True
            elif not on:
                return True
            elif "viewhive" not in text:
                return False  # not standing at our hive
            self.tap("r")
            self.wait(1.2)
        return False

    def bee_window(self, i):
        """Click cell i and return the picture of the window that opens."""
        image = self.frame()
        self.close_bee()
        self.mouse(*vision.hive_cell(i, image.shape), click=True)
        self.wait(0.4)
        return self.frame()

    def bee_spot(self, dx, dy):
        h, w = self.frame().shape[:2]
        return w // 2 + dx, int(h * .4) + dy

    def close_bee(self):
        """Only when a window is open: otherwise the click would open the bee behind it."""
        for _ in range(3):
            x, y = self.bee_spot(-145, -147)
            b, g, r = self.frame()[y - 1:y + 2, x - 1:x + 2].reshape(-1, 3).mean(0)
            if not (r > 180 and g < 110 and b < 110):
                return
            self.mouse(*self.bee_spot(-132, -135), click=True)
            self.wait(0.3)

    def normal_bees(self, count):
        """For each cell: are we sure the bee is NOT gifted? The light changes for some seconds
        after the view opens and can hide the glow, so every picture has to agree, up to and
        including four in a row in which nothing moves."""
        sure, still, before = [True] * count, 0, None
        w = self.frame().shape[1]
        for _ in range(40):
            image = self.frame()
            sure = [s and vision.gifted(image, i) is False for i, s in enumerate(sure)]
            now = image[150:900, w // 2 - 260:w // 2 + 260].astype(np.int16)
            still = still + 1 if before is not None and np.abs(now - before).mean() < 0.1 else 0
            before = now
            if still >= 4:
                return sure
            self.wait(0.4)
        return [False] * count

    def bee_text(self, image):
        """The part of a bee's window with its name and rarity."""
        h, w = image.shape[:2]
        y = int(h * .4)
        return image[y - 173:y + 27, w // 2 - 160:w // 2 + 160].copy()

    def read_hive(self, count):
        """Every bee, in hive order. A bee that can't be read has the name "?", which is never
        rerolled. None if the hive couldn't be opened."""
        self.menu("eggs", False)
        if not self.view_hive(True):
            return None
        try:
            self.close_bee()
            normal = self.normal_bees(count)
            pages = [self.reader.later(self.bee_text(self.bee_window(i))) for i in range(count)]
            self.close_bee()
            return [hive.parse([l.text for l in p.result()], not sure)
                    for p, sure in zip(pages, normal)]
        finally:
            self.view_hive(False)

    def reroll(self, i, expected):
        """Use one Royal Jelly on cell i, if the bee there is still `expected` (a hive.Bee that
        isn't gifted). Returns the new bee, or a text saying why nothing was done."""
        if not self.view_hive(True):
            return "couldn't open the hive view"
        try:
            self.close_bee()
            if not self.normal_bees(i + 1)[i]:
                return "it may be gifted, or it's too dark to tell"
            now = hive.parse([l.text for l in self.reader(self.bee_text(self.bee_window(i)))], False)
            if now != expected or hive.protected(now):
                return f"expected {expected.name} but saw {now.name}"
            self.mouse(*self.bee_spot(76, 241), click=True)  # Use Item
            self.wait(0.6)
            spot = vision.royal_jelly(self.frame())
            if spot is None:
                return "didn't find a Royal Jelly"
            self.mouse(*spot, click=True)
            self.wait(0.8)
            self.answer("Yes")
            self.wait(3)
            # The result covers the hive. Leaving the view and coming back closes it.
            self.view_hive(False)
            self.view_hive(True)
            self.close_bee()
            normal = self.normal_bees(i + 1)[i]
            return hive.parse([l.text for l in self.reader(self.bee_text(self.bee_window(i)))], not normal)
        finally:
            self.close_bee()
            self.view_hive(False)

    # --- fighting, dispensers, hotbar -------------------------------------------------
    def monsters(self, image):
        return vision.health_bars(image)

    def boss(self, image):
        return vision.boss_bar(image)

    def night(self, image):
        return vision.night(image)

    def night_at_spawn(self):
        self.face_hives()
        return vision.night_at_spawn(self.frame())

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
                self._news_text = " ".join(re.findall(r"(?<=eated)\w+|youdied", text))
            h, w = image.shape[:2]
            self._news = self.reader.later(image[int(h * .8):h, int(w * .78):w].copy())
        return self._news_text

    def field_messages(self, image):
        """What the messages at the bottom right say about fields, as [(message, field)]. Read in
        the background: this returns the reading that was started by the call before."""
        self.died = False  # the same messages tell that as well
        out, waiting, now = [], self._field_read, time.perf_counter()
        if waiting is not None and now - self._field_at < 15:  # else it is about an earlier place
            if not waiting.done():
                return out
            lines = [l.text for l in waiting.result()]
            out = questlog.fields_in(lines)
            self.died = "youdied" in re.sub(r"\W", "", "".join(lines)).lower()
        h, w = image.shape[:2]
        self._field_at = now
        self._field_read = self.reader.later(image[int(h * .8):h, int(w * .78):w].copy())
        return out

    def has_prompt(self):
        """Is any "press E" box showing?"""
        image = self.frame()
        y, mid = self.offset_y(image), image.shape[1] // 2
        return vision.find(image[y:y + 125, max(0, mid - 400):mid + 400], "e_button", 30) is not None

    def planter_here(self):
        """The kind of our own planter that we could harvest right here ("candy"), or None."""
        if not self.has_prompt():
            return None
        m = re.search(r"harvest\s*the\s*(\w+?)\s*planter", self.prompt_text())
        return m and m[1]

    def prompt_text(self):
        """What the "press E" box says, in small letters."""
        image = self.frame()
        y, mid = self.offset_y(image), image.shape[1] // 2
        return " ".join(l.text for l in self.reader(image[y:y + 125, mid - 300:mid + 300].copy())).lower()

    def prompts(self, *words):
        """Is there a "press E" box with one of these words in it? Always look before pressing:
        standing beside another player, E sends them a trade request."""
        if not self.has_prompt():
            return False
        text = re.sub(r"[^a-z]", "", self.prompt_text())
        return not re.search("trad|robux", text) and any(w in text for w in words)

    def locked(self):
        """Do we stand before an event machine that isn't unlocked? It says so at the top."""
        text = re.sub(r"[^a-z]", "", self.banner(self.frame()).lower())
        return any(w in text for w in ("sobarren", "emptyplate", "farfromcomplete", "integralparts",
                                       "troublelighting", "rusty", "missingsomething"))

    def other_prompt(self):
        """What a prompt that we didn't press says, or None. It may hold another player's name."""
        text = self.prompt_text() if self.has_prompt() else ""
        return None if not text or re.search("trad", text) else text[-60:]

    def leave_trade(self):
        """Someone may ask us to trade. Never do that by ourselves: press Cancel."""
        image = self.frame()
        h, w = image.shape[:2]
        x1, y1 = w // 2 - 280, h // 2 - 320
        found = [(re.sub(r"\W", "", t).lower(), b) for b, t, _ in
                 self.reader.ocr(image[y1:y1 + 380, x1:x1 + 700].copy())[0] or []]
        if not any("trad" in t for t, _ in found):
            return False
        for text, box in found:
            if text in ("cancel", "decline", "ok"):
                self.mouse(x1 + int((box[0][0] + box[2][0]) / 2),
                           y1 + int((box[0][1] + box[2][1]) / 2), click=True)
                self.wait(1)
                return True
        return False

    def seek(self, *words):
        """A route can end a few steps beside the thing. Feel around for its prompt: forwards (also
        up a ladder) at some places to the left, then to the right. Spirit Bear is behind us when a
        speed boost took us too far, so there backwards first."""
        moved = [0, 0]
        steps = [k for side in "aaadddddd" for k in (side, "w", "w")]
        if "spirit" in words:
            steps = [*"ssassassdddwwdww", *steps]
        for key in steps:
            self.down(key)
            try:
                self.travel(1)
            finally:
                self.up(key)
            moved[0 if key in "ws" else 1] += 1 if key in "wd" else -1
            if self.prompts(*words):
                self.wait(0.2)
                self.sought = (f"{abs(moved[0])} {'back' if moved[0] < 0 else 'forwards'}, "
                               f"{abs(moved[1])} {'left' if moved[1] < 0 else 'right'}")
                return True
        self.sought = "nothing"
        return False

    def press_e(self, *words, seek=True):
        """Use the thing in front of us, if its prompt has one of these words. True, False if there
        is no prompt, the seconds left when it says it isn't ready yet, or "enough" when it gives
        nothing because we have so many ("You Already Have 10 or More Ant Passes")."""
        for _ in range(8):
            image = self.frame()
            said = self.banner(image)
            if (left := stats.countdown(said)) is not None:
                return left
            if re.search(r"already *have.*more", said, re.I):
                return "enough"
            if self.prompts(*words):
                self.tap("e")
                self.wait(1.2)
                return True
            self.wait(0.25)
        return seek and self.seek(*words) and self.press_e(*words, seek=False)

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
        """Place your sprinklers evenly around where we stand, and come back to the middle.
        They must be 8 flowers apart."""
        path = {"silver": ["w"], "golden": ["w", "a"], "diamond": ["w", "a", "s"]}.get(kind, [])
        back = {"w": "s", "a": "d", "s": "w", "d": "a"}
        # The first one goes off to the side, so that the middle of all of them is where we stand.
        aside = {"silver": [("s", 2.3)], "golden": [("s", 3.07), ("d", 1.53)],
                 "diamond": [("s", 2.3), ("d", 2.3)]}.get(kind, [])
        for key, tiles in aside:
            self.hold({key})
            self.travel(tiles)
            self.hold(())
        self.jump_and_use(slot)
        for key in path:
            self.hold({key})
            self.travel(4.6)
            self.hold(())
            self.jump_and_use(slot)
        for key, tiles in [(k, 4.6) for k in reversed(path)] + aside[::-1]:
            self.hold({back[key]})
            self.travel(tiles)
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
        self.menu("quest", False)  # an open menu hides the hives on the left
        self.tried, image = None, self.frame()
        if vision.facing_hives(image) < 0.12:  # red things in a field can look like the arrows
            if not self.face_hives():
                return None
            image = self.frame()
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

    def boosted(self, names):
        """Which of these fields the message at the bottom right says was boosted, or None."""
        for _ in range(5):
            image = self.frame()
            h, w = image.shape[:2]
            text = re.sub(r"\W", "", " ".join(
                l.text for l in self.reader(image[int(h * .7):h, int(w * .7):w].copy())).lower())
            found = [n for n in names if n in text]
            if "boost" in text and len(found) == 1:
                return found[0]
            self.wait(0.4)
        return None

    def to_ramp(self):
        """With "d" held: go on until the side of the ramp stops us, which is when the picture
        stands still. Every route then starts at the same place, whatever our hive and boosts.
        Returns the tiles walked, or None if we never clearly stopped."""
        gone, still, before = 0.0, None, None
        last = pressed = time.perf_counter()
        while gone < 60:  # even from hive 6 we are there by now
            speed, picture = self.pace(), vision.small(self.frame())
            now = time.perf_counter()
            if self.paused.is_set():
                self.check()
                last, before = time.perf_counter(), None
                continue
            gone += speed * (now - last) / 4
            last = now
            if now - pressed > 0.1:
                pressed = now
                self.ctl.repeat()
            if before is not None and vision.stands_still(before, picture):
                still = still or (gone, now)
                if now - still[1] > 0.3:
                    if vision.slot_from_tiles(still[0]):
                        return still[0]
                    self.tap("space")  # stuck on something else on the way
                    still = None
            else:
                still = None
            before = picture
        return None

    def measure_slot(self):
        """Work out our slot from the distance between our hive and the ramp."""
        self.hold({"w"})
        self.travel(5)
        self.hold({"d"})
        try:
            gone = self.to_ramp()
            self.hold({"s"})  # back to the line of the pads, to find ours again
            self.travel(4)
        finally:
            self.release()
        return gone and vision.slot_from_tiles(gone)

    def at_last_hive(self):
        return vision.last_hive(self.frame())

    def find_cannon(self):
        """Walk along the ramp until the red cannon prompt appears. With a speed boost we can be
        past it before a look is done; then we stand at the wall behind it and step back."""
        self.down("d")
        self.tap("space")
        self.down("w")
        self.wait(0.3)
        self.up("w")
        try:
            end = time.perf_counter() + 6
            while time.perf_counter() < end:
                if self.prompt("bm_redcannon"):
                    return True
        finally:
            self.up("d")
        for _ in range(16):
            self.down("a")
            self.wait(0.12)
            self.up("a")
            self.wait(0.2)
            if self.prompt("bm_redcannon"):
                return True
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
                    break
            else:
                return False
        finally:
            self.up("a")
        return self.on_pad()

    def on_pad(self):
        """With a speed boost we slide on after letting go, past the pad: step back to it."""
        for _ in range(12):
            self.wait(0.3)
            if self.at_hive():
                return True
            self.down("d")
            self.wait(0.1)
            self.up("d")
        return False

    def respawn(self):
        """Loses unconverted pollen. The engine only calls this when it is lost."""
        self.release()
        self.end_talk()
        self.close_bee()  # a click near a hive can have opened a bee's card
        self.menu("quest", False)
        for key in ("esc", "r", "enter"):
            self.tap(key)
            self.wait(0.3)
        self.wait(8)
        return self.face_hives() and self.at_hive()

    def face_hives(self):
        """The game leaves the camera at any quarter turn after a reset. Routes need the hives."""
        scores = []
        score, least = (vision.facing_own_hive, 0.16) if self.at_hive() else (vision.facing_hives, 0.12)
        for _ in range(4):
            scores.append(score(self.frame()))
            for _ in range(2):
                self.tap("rotright")
            self.wait(0.35)
        best = int(np.argmax(scores))
        if scores[best] < least:
            return False
        for _ in range(best * 2):
            self.tap("rotright")
        for _ in range(5):
            self.tap("zoomout")
        self.wait(0.35)
        return True

    def talk(self, name):
        """Press E at this quest giver and click through the dialogue. Beside Spirit Bear, any
        other prompt could cost 25 million honey."""
        if not self.prompts(name) and not self.seek(name):
            return False
        for _ in range(3):  # the game can miss the key, so make sure that a conversation opens
            self.tap("e")
            for _ in range(6):
                self.wait(0.5)
                if self.talking():
                    return self.end_talk()
            if not self.prompts(name):
                return False
        return False

    def talking(self):
        image = self.frame()
        h, w = image.shape[:2]
        return vision.find(image[2 * h // 3:, w // 2 - 50:w // 2 + 50], "bm_dialog", 10) is not None

    def end_talk(self):
        """Click through an open conversation. We can't walk or respawn while one is open."""
        for _ in range(200):
            image = self.frame()
            h, w = image.shape[:2]
            p = vision.find(image[2 * h // 3:, w // 2 - 50:w // 2 + 50], "bm_dialog", 10)
            if p is None:
                return True
            self.mouse(w // 2, 2 * h // 3 + p[1] + 75, click=True)  # the text itself
            self.wait(0.15)
        return False

