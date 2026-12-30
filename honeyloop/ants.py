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

LANES = (1.6, 6.0, 11.0)    # where to stand in each lane
DOORS = (2.5, 7.6, 11.0)    # the row where each door ends, on the side of the hill
WHEELS = (-0.2, 4.2, 8.6)   # the row of the near wheels of a mower in each lane
ROWS, SIDE = (1.0, 11.6), 6.5  # new ants drop in at the sides
HORIZON, NEAR, STEP, FEET = 0.1992, 2.4111, 0.18075, 1.87  # the camera, see row_at
PRICE = 10                  # tickets for a pass
MOWERS = 8                  # round; the first one was seen in round 9
GOALS = (4, 6, 8, 12, 16, 20, 24, 28, 32, 38, 42)  # thousand pollen for each round, from 1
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
    small = cv2.resize(image[top:bottom], None, fx=.5, fy=.5, interpolation=cv2.INTER_NEAREST)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    red = (((hsv[..., 0] < 6) | (hsv[..., 0] > 172)) & (hsv[..., 1] > 95) & (hsv[..., 2] > 140))
    red = red.astype(np.uint8)
    red[:, int(w * .18):int(w * .32)] = 0  # the hill has a red bar too
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, marks, boxes, _ = cv2.connectedComponentsWithStats(red)
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = boxes[i]
        # Burning ants and the mower itself are smaller or lower, red lights reach the top.
        if area > max(.0006 * h * w, .5 * bw * bh) and bh > .05 * h and 0 < y < .09 * h:
            foot = np.nonzero(marks[:, x + 4 if x > w // 4 else x + bw - 5] == i)[0]
            if len(foot):
                out.append(row_at(2 * foot.max() + 1 + top, h))
    return out


def find_mowers(image):
    """(cols, rows) from us to the near wheels of a mower: red, wide and flat, with a black box
    behind it. Needed because a door can be out of view when it turns red."""
    h, w = image.shape[:2]
    top = int(h * .38)
    part = image[top:int(h * .85):2, ::2].astype(np.int16)
    b, g, r = part[..., 0], part[..., 1], part[..., 2]
    red = ((r - np.maximum(g, b) > 80) & (np.abs(g - b) < 45) & (g < 130)).astype(np.uint8)
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, np.ones((5, 9), np.uint8))
    n, _, boxes, _ = cv2.connectedComponentsWithStats(red)
    out = []
    for x, y, bw, bh, _ in boxes[1:n]:
        if bw < .035 * w or bw < 1.3 * bh:
            continue
        near = part[max(0, y - bw // 2):y + bh, max(0, x - bw // 2):x + bw + bw // 2]
        light = near.max(axis=2)
        if ((light < 95) & (light - near.min(axis=2) < 35)).mean() > .15:
            out.append(spot(2 * x + bw, 2 * (y + bh) + top + .01 * h, w, h))
    return out


def find_ants(image):
    """(cols, rows, giant) from us to the feet of every ant, from the health bar over it."""
    image = image[::2, ::2]  # half the size is enough, and four times faster
    h, w = image.shape[:2]
    bars = np.zeros((h, w), np.uint8)
    for (b, g, r), close in (((68, 231, 31), 16), ((26, 19, 107), 22)):
        low, high = [max(0, v - close) for v in (b, g, r)], [min(255, v + close) for v in (b, g, r)]
        bars |= cv2.inRange(image, np.array(low, np.uint8), np.array(high, np.uint8))
    bars[:int(h * .15)] = bars[int(h * .8):] = 0
    bars = cv2.morphologyEx(bars, cv2.MORPH_CLOSE, np.ones((3, int(w * .022)), np.uint8))  # over the text
    n, _, boxes, _ = cv2.connectedComponentsWithStats(bars)
    out = []
    for x, y, bw, bh, area in boxes[1:n]:
        if not (.03 * w < bw < .4 * w and .008 * h < bh < .12 * h and area > .45 * bw * bh):
            continue
        # Bars of ants close together melt into one. One bar is about 5.5 times as wide as high.
        down = max(1, round(5.5 * bh / bw)) if bw < .1 * w else 1
        across = max(1, round(bw / (5.5 * bh)))
        bw, bh = bw // across, bh // down
        for k in range(down * across):
            left, top = x + k % across * bw, y + k // across * bh
            body = image[top + bh:top + bh + 2 * bw, max(0, left - bw // 2):left + bw + bw // 2]
            if not body.size:
                continue
            light = body.max(axis=2)
            giant = float(((light < 95) & (light - body.min(axis=2) < 28)).mean()) > .125
            out.append((*spot(left + bw / 2, top + bh / 2 + (1.3 if giant else .7) * bw, w, h), giant))
    return out


def health(image):
    """Your own health, 0 to 1, from the bar at the top right. It is hidden when it is full."""
    h, w = image.shape[:2]
    line = image[int(h * .0198), int(w * .9302):int(w * .9905)].astype(int)
    grey = (line.max(axis=1) - line.min(axis=1) < 45)
    full = line.max(axis=1) - line.min(axis=1) > 120
    blue, green, red = np.median(line, axis=0)
    if not full.any() and grey.mean() > .9 and 60 < green < 110 and blue >= green > red:
        return .01  # the bar is there, but nothing is left in it
    left = int(full.argmin()) if not full.all() else len(full)  # it is filled from the left
    return left / len(full) if left and full.sum() <= left + 2 and (full | grey).mean() > .9 else 1.0


def own_place(image):
    """(row, col) we are at, each None when it can't be seen. The row comes from the bright green
    edge in front of the flowers, or the one behind them; the col from the brown hill, which is
    in the middle. Half a tile off at most times, also in fog."""
    h, w = image.shape[:2]
    row, seen, first = None, [], int(h * .56)
    for x in (.14, .2, .26, .34, .42, .5, .58, .66, .7, .76, .8):
        strip = image[first:int(h * .9), int(w * x)].astype(int)
        green = (strip[:, 1] - np.maximum(strip[:, 0], strip[:, 2]) > 120) & (strip[:, 1] > 200)
        run = np.convolve(green, np.ones(12), "valid") >= 12
        if run.any() and run.argmax() > 0:
            seen.append(int(run.argmax()) + first)
    if len(seen) > 3:
        y = float(np.median(seen))
        if np.sum(np.abs(np.array(seen) - y) < 5) > 3:
            row = .1 - row_at(y, h)
    if row is None:
        top = int(h * .33)
        part = image[top:int(h * .53), int(w * .3):int(w * .7)].astype(int)
        green = (part[..., 1] - np.maximum(part[..., 0], part[..., 2]) > 90) & (part[..., 1] > 190)
        lines = np.convolve(green.mean(axis=1), np.ones(5) / 5, "same")
        if lines.max() > .3:
            row = 13.4 - row_at(int(lines.argmax()) + top, h)
    left = int(w * .2)
    part = image[int(h * .2):int(h * .375), left:int(w * .8)].astype(int)
    brown = ((part[..., 2] - part[..., 1] > 18) & (part[..., 2] - part[..., 0] > 30)).mean(axis=0)
    brown[brown < .25] = 0
    if brown.sum() < 15:
        return row, None
    middle = (brown * np.arange(len(brown))).sum() / brown.sum() + left
    return row, float(-84 * (middle / w - .5) - .7)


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
            if out["pollen"] > 1.5 * out["goal"]:
                del out["pollen"], out["goal"]
    number = out.get("round", 0)  # "Round: 3" is sometimes read as 73, but its goal gives it away
    if number and ("goal" not in out or number > 40 or
                   number <= len(GOALS) and GOALS[number - 1] * 1000 != out["goal"] or
                   number > len(GOALS) and out["goal"] <= GOALS[-1] * 1000):
        del out["round"]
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
    HOP = 3.0       # tiles between those spots
    CLOSE = 3.8     # tiles to stay away from ants

    def __post_init__(self):
        self.danger, self.goal, self.rest = {}, (self.row, self.col), 0.0
        self.dodges, self.side = 0, SIDE
        self.seen, self.seen_at = [], 0.0

    def track(self, ants, now):
        """Ants from find_ants, plus where each will be in half a second."""
        here = [(self.col + a[0], self.row + a[1], *a[2:]) for a in ants]
        dt, out = now - self.seen_at, list(ants)
        if .02 < dt < .5:
            for a, (col, row, *more) in zip(ants, here):
                old = min(self.seen, key=lambda o: (o[0] - col) ** 2 + (o[1] - row) ** 2, default=None)
                if old and (old[0] - col) ** 2 + (old[1] - row) ** 2 < 2:
                    ahead = [max(-4, min(4, (new - was) / dt * .5)) for new, was in ((col, old[0]), (row, old[1]))]
                    out.append((a[0] + ahead[0], a[1] + ahead[1], *more))
        self.seen, self.seen_at = here, now
        return out

    def moved(self, keys, tiles):
        dx, dy = ("d" in keys) - ("a" in keys), ("w" in keys) - ("s" in keys)
        n = (dx * dx + dy * dy) ** .5 or 1
        self.col = max(-13, min(13, self.col + dx / n * tiles))
        self.row = max(0, min(12, self.row + dy / n * tiles))

    def found(self, row, col):
        """Where the picture says we are: better than adding up our own steps."""
        if row is not None and -2 < row < 14:
            self.row = max(0, min(12, row))
        if col is not None and abs(col) < 17:
            self.col += .5 * (max(-14, min(14, col)) - self.col)

    def mowers(self):
        """From now on mowers come. The doors of the front lane are out of view from most places,
        so stay out of it, and near the middle, where the other doors can be seen."""
        self.danger[0], self.side = float("inf"), 4.0

    @staticmethod
    def lane(row):
        return min(range(3), key=lambda i: abs(LANES[i] - row))

    def red(self, rows, now):
        for r in rows:
            lane = min(range(3), key=lambda i: abs(DOORS[i] - (self.row + r)))
            if abs(DOORS[lane] - (self.row + r)) < 1.7:
                self.danger[lane] = max(now + self.STAY, self.danger.get(lane, 0))

    def seen_mowers(self, places, now):
        for _, r in places:
            lane = min(range(3), key=lambda i: abs(WHEELS[i] - (self.row + r)))
            if abs(WHEELS[lane] - (self.row + r)) < 1.6:
                self.danger[lane] = max(now + 1.5, self.danger.get(lane, 0))

    def safe(self, lane, now):
        return now >= self.danger.get(lane, 0)

    def clear(self, row, now):
        """Would a mower that is coming miss us here? It fills its whole lane."""
        misses = (row > 5, row < 3 or row > 10, row < 7.4)
        return all(self.safe(i, now) or misses[i] for i in range(3))

    def step(self, tokens, now, ants=()):
        """tokens: (name, conf, cols, rows) from us, ants: (cols, rows). Returns the keys to hold."""
        near = self.CLOSE  # more than this when hurt only drives us into corners
        tokens = [t for t in tokens if all((t[2] - c) ** 2 + (t[3] - r) ** 2 > 6 for c, r, *_ in ants)]
        keys = self.wish(tokens, now)
        if not self.clear(self.row, now):
            return keys  # a mower is worse than an ant
        ants = [(a[0], a[1], near * (1.7 if any(a[2:]) else 1)) for a in ants]
        ants = [a for a in ants if a[0] ** 2 + a[1] ** 2 < (a[2] + 4) ** 2]
        return self.around(keys, ants, now) if ants else keys

    def around(self, wish, ants, now):
        """The direction closest to what we wanted that keeps us away from the ants."""
        best, least = (), None
        for keys in ((), ("w",), ("s",), ("a",), ("d",), ("w", "a"), ("w", "d"), ("s", "a"), ("s", "d")):
            cost = 0
            for far, weight in (1.5, 1), (3, .6), (5, .05):  # there may be an ant behind the ant
                n = far / max(1, len(keys)) ** .5
                dx, dy = n * (("d" in keys) - ("a" in keys)), n * (("w" in keys) - ("s" in keys))
                row, col = min(max(self.row + dy, .5), 11.5), self.col + dx
                dy = row - self.row
                cost += weight * sum(max(0, near - ((c - dx) ** 2 + (r - dy) ** 2) ** .5) ** 2 for c, r, near in ants)
                cost += (60 if far < 2 else 4) * (not self.clear(row, now)) + 2 * max(0, abs(col) - self.side) ** 2
            cost += .5 * len(set(keys) ^ set(wish))
            if least is None or cost < least - 1e-9:
                best, least = keys, cost
        return best

    def wish(self, tokens, now):
        """Where we would go if there were no ants."""
        here = self.lane(self.row)
        good = [i for i in range(3) if self.safe(i, now)]
        if not (here in good and self.clear(self.row, now)) and good:  # out of the mower's way before anything else
            to = min(good, key=lambda i: (abs(i - here), -i))
            if self.lane(self.goal[0]) != to:
                self.dodges += 1
            self.goal, self.rest = (LANES[to], self.col), 0.0
            if abs(LANES[to] - self.row) > .4:
                return ("w",) if LANES[to] > self.row else ("s",)
        best, top = None, 0.0
        for name, conf, dc, dr in tokens:
            row, col = self.row + dr, self.col + dc
            far = (dc * dc + dr * dr) ** .5
            if not (ROWS[0] - .5 <= row <= ROWS[1] and abs(col) <= self.side + 1) or far < .8 or far > 8:
                continue
            a, b = sorted((here, self.lane(row)))
            if all(self.safe(i, now) for i in range(a, b + 1)) and self.clear(row, now):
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
        if abs(col) > self.side:  # at the side: turn round, in another lane when it is safe
            self.way = -1 if self.col > 0 else 1
            col = max(-self.side, min(self.side, self.col))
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
        if game.press_e("challenge", "ant", seek=False) is True:
            break
        game.wait(1)
    else:
        return False
    game.wait(.6)
    game.hold({"s"})  # from the middle to the front lane
    game.travel(6)
    game.release()
    return True


def walk(game, *steps):
    for keys, tiles in steps:
        game.hold(set(keys))
        game.travel(tiles)
        game.release()
    game.wait(.6)


def buy(game, most=10):
    """From the entrance to the pad that sells Ant Passes for tickets, and back. Returns the
    tickets paid, or 0. Nothing is bought unless the price is read and at most `most`."""
    walk(game, ("a", 6), ("as", 10))
    text = game.banner(game.frame())
    price = re.search(r"(\d+)\s*Ticket", text, re.I)
    paid = int(price[1]) if price and "pass" in text.lower() and int(price[1]) <= most else 0
    if paid and game.press_e("pass", "ticket", seek=False) is not True:
        paid = 0
    walk(game, ("wd", 10), ("d", 6))
    return paid


def keep_old(game):
    """Close the amulet window without giving up the amulet you wear. It opens a few seconds
    after the end. True when it was closed, or never came."""
    clicks = 0
    for _ in range(10):
        found, _ = game.reader.ocr(game.frame())
        at = {t.lower().replace(" ", ""): b for b, t, _ in found or []}
        if "keepold" in at:
            b = at["keepold"]
            game.mouse(int((b[0][0] + b[2][0]) / 2), int((b[0][1] + b[2][1]) / 2), click=True)
            clicks += 1
        elif clicks:
            return True
        game.wait(1.2)
    return not clicks


def play(game, detector, priority, log=print, limit=320, watch=None):
    """One challenge. Returns {round, score, pollen, seconds, died}."""
    from . import vision
    if not enter(game):
        return None
    arena, start = Arena(priority), time.perf_counter()
    last, held, pending, asked, over = start, (), None, 0.0, 0
    paced, pace, prompt, prompted = 0.0, 28.0, False, 0.0
    best, done, alive, worst = {}, 0, start, 1.0
    game.mouse(350, 300)  # away from where the amulet window opens: its buttons must not be hit
    try:
        while time.perf_counter() - start < limit:
            image, now = game.frame(), time.perf_counter()
            if now - paced > .5:
                paced, pace = now, game.pace()
            if held:
                arena.moved(held, pace * (now - last) / 4)
            last = now
            arena.found(*own_place(image))
            arena.red(red_doors(image), now)
            arena.seen_mowers(find_mowers(image), now)
            h, w = image.shape[:2]
            tokens = [(d.name, d.conf, *spot(d.x, d.y, w, h)) for d in (detector(image) if detector else [])]
            hurt = health(image)
            worst = min(worst, hurt)
            held = arena.step(tokens, now, arena.track(find_ants(image), now))
            if now - start > 10 and (prompt or now - prompted > 1):  # slow, so not every time
                prompted = now
                prompt = vision.find(image[:h // 4], "e_button", 30) is not None
            home = prompt or now - alive > 25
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
                texts, pending = [l.text for l in pending.result()], None
                if any("Reward" in t or "Amulet" in t for t in texts):
                    break
                seen = board(texts)
                if seen:
                    alive = now
                if seen.get("round", 0) >= MOWERS:
                    arena.mowers()
                if "goal" in seen and "round" in seen:
                    done = 1000 * sum(GOALS[:seen["round"] - 1])
                best = {**best, **{k: v for k, v in seen.items()
                                   if k in ("left", "pollen", "goal") or 0 <= v - best.get(k, 0) < 40}}
            if pending is None and now - asked > 1.5:
                asked, pending = now, game.reader.later(
                    image[int(h * .2):int(h * .42), int(w * .38):int(w * .68)].copy())
    finally:
        game.release()
    keep_old(game)
    return {"round": best.get("round", 0), "score": best.get("score", 0),
            "pollen": done + best.get("pollen", 0), "seconds": round(time.perf_counter() - start),
            "dodges": arena.dodges, "health": round(worst, 2), "died": best.get("left", 0) > 5}
