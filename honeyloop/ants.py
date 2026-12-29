"""The Ant Challenge: three lanes, and a lawn mower that drives through one of them.

A door in the side wall turns red about two seconds before the mower comes out of it. So we
watch the doors, leave that lane, and otherwise keep moving to fresh flowers and tokens: a new
round starts when enough pollen is collected, not after a time.

Places are in tiles. row: 1 is the front row of flowers, 12 the back one. col: 0 is the middle.
The numbers were measured on the flower rows of a live round (window 1920 x 1009).
"""
import re
import time
from dataclasses import dataclass

import cv2
import numpy as np

LANES = (1.6, 5.3, 9.6)     # where to stand in each lane
DOORS = (0.1, 4.6, 9.3)     # the row at which the foot of each door is seen
ROWS, SIDE = (1.0, 11.0), 9.0
HORIZON, NEAR, STEP, FEET = 0.1992, 2.4111, 0.18075, 1.87  # the camera, see row_at
WIDE = 0.139                # width of a tile, per pixel below the horizon


def row_at(y, height):
    """How many rows behind (+) or in front (-) of us a point on the ground is."""
    y = y / height - HORIZON
    return (1 / y - NEAR) / STEP - FEET if y > 0.02 else 99.0


def spot(x, y, width, height):
    """(cols, rows) from us to a point on the ground."""
    return (x - width / 2) / (max(y - HORIZON * height, 1) * WIDE), row_at(y, height)


def red_doors(image):
    """Rows, seen from us, of the foot of every red door."""
    h, w = image.shape[:2]
    top, bottom = int(h * .2), int(h * .85)
    hsv = cv2.cvtColor(image[top:bottom], cv2.COLOR_BGR2HSV)
    red = (((hsv[..., 0] < 6) | (hsv[..., 0] > 172)) & (hsv[..., 1] > 140) & (hsv[..., 2] > 140))
    red = red.astype(np.uint8)
    red[:, int(w * .36):int(w * .64)] = 0  # the hill has a red bar too
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    n, marks, boxes, _ = cv2.connectedComponentsWithStats(red)
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = boxes[i]
        if area > .0038 * h * w and bh > .13 * h:  # burning ants and the mower itself are smaller
            foot = np.nonzero(marks[:, x + bw // 2] == i)[0]
            if len(foot):
                out.append(row_at(foot.max() + top, h))
    return out


def find_ants(image):
    """(cols, rows) from us to the feet of every ant, from the health bar over it."""
    h, w = image.shape[:2]
    bars = np.zeros((h, w), np.uint8)
    for (b, g, r), close in (((68, 231, 31), 16), ((26, 19, 107), 22)):
        low, high = [max(0, v - close) for v in (b, g, r)], [min(255, v + close) for v in (b, g, r)]
        bars |= cv2.inRange(image, np.array(low, np.uint8), np.array(high, np.uint8))
    bars[:int(h * .15)] = bars[int(h * .72):] = 0
    bars = cv2.morphologyEx(bars, cv2.MORPH_CLOSE, np.ones((3, int(w * .022)), np.uint8))  # over the text
    n, _, boxes, _ = cv2.connectedComponentsWithStats(bars)
    out = []
    for x, y, bw, bh, area in boxes[1:n]:
        if .03 * w < bw < .1 * w and .008 * h < bh < .03 * h and area > .5 * bw * bh:
            out.append(spot(x + bw / 2, y + bh / 2 + .7 * bw, w, h))
    return out


def health(image):
    """Your own health, 0 to 1, from the bar at the top right. It is hidden when it is full."""
    h, w = image.shape[:2]
    line = image[int(h * .0198), int(w * .9245):int(w * .9905)].astype(int)
    grey = (line.max(axis=1) - line.min(axis=1) < 45)
    full = line.max(axis=1) - line.min(axis=1) > 120
    return float(full.mean()) if full.any() and (full | grey).mean() > .9 else 1.0


def own_row(image):
    """The row we are on, from the bright green edge in front of the arena. None when it is out
    of view, which it is from the back lane."""
    h, w = image.shape[:2]
    seen = []
    for x in (.14, .2, .26, .7, .76, .8):
        strip = image[int(h * .56):int(h * .88), int(w * x)].astype(int)
        green = (strip[:, 1] > 205) & (strip[:, 0] < 60) & (strip[:, 2] < 60)
        run = np.convolve(green, np.ones(12), "valid") >= 12
        if run.any():
            seen.append(int(run.argmax()) + int(h * .56))
    if len(seen) < 3:
        return None
    y = float(np.median(seen))
    if np.sum(np.abs(np.array(seen) - y) < 5) < 3:
        return None
    return .1 - row_at(y, h)


def board(texts):
    """The numbers on the ant hill: {round, score, pollen, goal, left} as far as readable."""
    out = {}
    for t in texts:
        t = t.replace(" ", "")
        for key, pattern in (("round", r"^Round:?(\d+)$"), ("score", r"^Score:?(\d+)$")):
            if m := re.match(pattern, t):
                out[key] = int(m[1])
        if m := re.match(r"^Time:?(\d):(\d\d)$", t):
            out["left"] = int(m[1]) * 60 + int(m[2])
        if m := re.match(r"^([\d,]+)/([\d,]+000)$", t):
            out["pollen"], out["goal"] = (int(n.replace(",", "")) for n in m.groups())
    return out


@dataclass
class Arena:
    """Decides where to walk. Pure logic."""
    priority: dict
    row: float = LANES[0]
    col: float = 0.0
    way: int = 1
    STAY = 5.0      # seconds a lane is dangerous after its door was last red
    PAUSE = 0.7     # seconds at a spot before going to fresh flowers
    HOP = 4.0       # tiles between those spots
    CLOSE = 3.2     # tiles to stay away from ants

    def __post_init__(self):
        self.danger, self.goal, self.rest = {}, (self.row, self.col), 0.0
        self.dodges = 0

    def moved(self, keys, tiles):
        dx, dy = ("d" in keys) - ("a" in keys), ("w" in keys) - ("s" in keys)
        n = (dx * dx + dy * dy) ** .5 or 1
        self.col = max(-13, min(13, self.col + dx / n * tiles))
        self.row = max(0, min(12, self.row + dy / n * tiles))

    @staticmethod
    def lane(row):
        return min(range(3), key=lambda i: abs(LANES[i] - row))

    def red(self, rows, now):
        for r in rows:
            lane = min(range(3), key=lambda i: abs(DOORS[i] - (self.row + r)))
            if abs(DOORS[lane] - (self.row + r)) < 2.2:
                self.danger[lane] = now + self.STAY

    def safe(self, lane, now):
        return now >= self.danger.get(lane, 0)

    def step(self, tokens, now, ants=(), health=1.0):
        """tokens: (name, conf, cols, rows) from us, ants: (cols, rows). Returns the keys to hold."""
        near = self.CLOSE * (1.7 if health < .5 else 1)
        tokens = [t for t in tokens if all((t[2] - c) ** 2 + (t[3] - r) ** 2 > 6 for c, r in ants)]
        keys = self.wish(tokens if health > .3 else (), now)
        if not self.safe(self.lane(self.row), now):
            return keys  # a mower is worse than an ant
        ants = [a for a in ants if a[0] ** 2 + a[1] ** 2 < (near + 1.5) ** 2]
        return self.around(keys, ants, near, now) if ants else keys

    def around(self, wish, ants, near, now):
        """The direction closest to what we wanted that keeps us away from the ants."""
        best, least = (), None
        for keys in ((), ("w",), ("s",), ("a",), ("d",), ("w", "a"), ("w", "d"), ("s", "a"), ("s", "d")):
            n = 1.5 / max(1, len(keys)) ** .5
            dx, dy = n * (("d" in keys) - ("a" in keys)), n * (("w" in keys) - ("s" in keys))
            row, col = self.row + dy, self.col + dx
            cost = sum(max(0, near - ((c - dx) ** 2 + (r - dy) ** 2) ** .5) ** 2 for c, r in ants)
            cost += 60 * (not self.safe(self.lane(row), now))
            cost += 8 * (max(0, abs(col) - SIDE - 1) + max(0, ROWS[0] - .3 - row) + max(0, row - ROWS[1]))
            cost += .5 * len(set(keys) ^ set(wish))
            if least is None or cost < least - 1e-9:
                best, least = keys, cost
        return best

    def wish(self, tokens, now):
        """Where we would go if there were no ants."""
        here = self.lane(self.row)
        good = [i for i in range(3) if self.safe(i, now)]
        if here not in good and good:  # out of the mower's way before anything else
            to = min(good, key=lambda i: (abs(i - here), -i))
            if self.lane(self.goal[0]) != to:
                self.dodges += 1
            self.goal, self.rest = (LANES[to], self.col), 0.0
            return ("w",) if LANES[to] > self.row else ("s",)
        best, top = None, 0.0
        for name, conf, dc, dr in tokens:
            row, col = self.row + dr, self.col + dc
            far = (dc * dc + dr * dr) ** .5
            if not (ROWS[0] - .5 <= row <= ROWS[1] and abs(col) <= SIDE + 1) or far < .8 or far > 8:
                continue
            a, b = sorted((here, self.lane(row)))
            if all(self.safe(i, now) for i in range(a, b + 1)):
                score = self.priority.get(name, 0) * conf / (far + 2)
                if score > top:
                    best, top = (row, col), score
        if best:
            return self.toward(best)
        if self.lane(self.goal[0]) not in good and good:
            self.goal = (LANES[here], self.col)
        if keys := self.toward(self.goal):
            self.rest = now + self.PAUSE
            return keys
        if now < self.rest:
            return ()
        col = self.col + self.way * self.HOP
        lane = here
        if abs(col) > SIDE:  # at the side: turn round, in another lane when it is safe
            self.way = -self.way
            col = self.col
            lane = next((i for i in (here + 1, here - 1) if i in good), here)
        self.goal = (LANES[lane], col)
        return self.toward(self.goal)

    def toward(self, place):
        dr, dc = place[0] - self.row, place[1] - self.col
        keys = ()
        if abs(dc) > .5:
            keys += ("d",) if dc > 0 else ("a",)
        if abs(dr) > .5:
            keys += ("w",) if dr > 0 else ("s",)
        return keys


def enter(game):
    """From the round pad in front of the arena, on its prompt."""
    for _ in range(6):  # it gives seconds while the dispenser's "not ready" is still on screen
        if game.press_e() is True:
            break
        game.wait(1)
    else:
        return False
    game.wait(.6)
    game.hold({"s"})  # from the middle to the front lane
    game.travel(6)
    game.release()
    return True


def keep_old(game):
    """Close the amulet window without giving up the amulet you wear."""
    for _ in range(4):
        found, _ = game.reader.ocr(game.frame())
        at = {t.lower().replace(" ", ""): b for b, t, _ in found or []}
        if "keepold" not in at:
            return True
        b = at["keepold"]
        game.mouse(int((b[0][0] + b[2][0]) / 2), int((b[0][1] + b[2][1]) / 2), click=True)
        game.wait(1.2)
    return False


def play(game, detector, priority, log=print, limit=320, watch=None):
    """One challenge. Returns {round, score, pollen, seconds, died}."""
    from . import vision
    if not enter(game):
        return None
    arena, start = Arena(priority), time.perf_counter()
    last, held, pending, asked, over = start, (), None, 0.0, 0
    best, done, now_goal, alive, worst = {}, 0, None, start, 1.0
    game.mouse(350, 300)  # away from where the amulet window opens: its buttons must not be hit
    try:
        while time.perf_counter() - start < limit:
            image, now = game.frame(), time.perf_counter()
            if held:
                arena.moved(held, game.pace() * (now - last) / 4)
            last = now
            row = own_row(image)
            if row is not None:
                arena.row = row
            arena.red(red_doors(image), now)
            h, w = image.shape[:2]
            tokens = [(d.name, d.conf, *spot(d.x, d.y, w, h)) for d in (detector(image) if detector else [])]
            hurt = health(image)
            worst = min(worst, hurt)
            held = arena.step(tokens, now, find_ants(image), hurt)
            home = now - start > 10 and (now - alive > 12 or
                                         vision.find(image[:h // 4], "e_button", 30) is not None)
            over = over + 1 if home else 0
            if over >= 3:
                break
            if home:
                held = ()  # stand still to be sure
            game.swing(True)
            game.hold(set(held))
            if watch:
                watch(image, arena, held)
            if pending and pending.done():
                seen, pending = board([l.text for l in pending.result()]), None
                if "left" in seen:
                    alive = now
                if "goal" in seen and "round" in seen:
                    if now_goal and seen["round"] > now_goal[0]:
                        done += now_goal[1]
                    now_goal = seen["round"], seen["goal"]
                best = {**best, **{k: v for k, v in seen.items()
                                   if k in ("left", "pollen", "goal") or v >= best.get(k, 0)}}
            if pending is None and now - asked > 1.5:
                asked, pending = now, game.reader.later(
                    image[int(h * .2):int(h * .42), int(w * .38):int(w * .68)].copy())
    finally:
        game.release()
    keep_old(game)
    return {"round": best.get("round", 0), "score": best.get("score", 0),
            "pollen": done + best.get("pollen", 0), "seconds": round(time.perf_counter() - start),
            "dodges": arena.dodges, "health": round(worst, 2), "died": best.get("left", 0) > 5}
