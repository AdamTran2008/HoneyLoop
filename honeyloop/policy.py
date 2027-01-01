"""Decide where to walk. Pure logic: no screen, no keyboard, so it is easy to test.

Screen convention: +x is right, +y is down. 'w' walks up the screen.
"""
import math
from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Detection:
    name: str
    conf: float
    x: float  # box centre, pixels
    y: float


OCTANTS = [("d",), ("d", "s"), ("s",), ("a", "s"),
           ("a",), ("a", "w"), ("w",), ("d", "w")]
OPPOSITE = {"w": "s", "s": "w", "a": "d", "d": "a"}
VECTOR = {"w": (0, -1), "s": (0, 1), "a": (-1, 0), "d": (1, 0)}


def keys_for(dx, dy):
    return OCTANTS[round(math.atan2(dy, dx) / (math.pi / 4)) % 8]


def along(way, looks):
    """The keys to a field we see beside us, after so many looks (5 a second) outside of it. If
    walking straight doesn't get us there, a fence is in between: walking slantwise we slide along
    it to its end, first towards the camera, then away from it."""
    if looks <= 20:
        return keys_for(*way)
    dx, dy = way
    first = looks <= 50
    if abs(dx) >= abs(dy):
        return ("s" if first else "w", "d" if dx > 0 else "a")
    return ("s" if dy > 0 else "w", "a" if first else "d")


def direction(keys):
    x = sum(VECTOR[k][0] for k in keys)
    y = sum(VECTOR[k][1] for k in keys)
    n = math.hypot(x, y) or 1.0
    return x / n, y / n


class Stuck:
    """Are we walking against something? Then the picture stays the same, apart from the bees.
    Standing still gives a difference of 0 to 2 (of 255), walking nearly always more than 15."""
    AFTER, TRY, SAME = 3.0, 1.2, 2.5  # seconds walking on the spot, seconds for each way out

    def __init__(self):
        self.before = None
        self.walked = self.still = 0.0  # seconds walked since the picture changed; seen to be in vain
        self.way, self.keep = None, 0.0  # the keys that got us away, and how long to hold them on

    def look(self, image):
        small = cv2.resize(image, (64, 36), interpolation=cv2.INTER_AREA)[7:]  # without the numbers on top
        small = small.astype(np.float32).mean(axis=2)
        # The median, because bees and numbers cover less than half of the picture.
        if self.before is None or np.median(np.abs(small - self.before)) > self.SAME:
            if self.still >= self.AFTER and self.way:
                self.keep = self.TRY  # else we'd walk straight back to where we were stuck
            self.before, self.walked, self.still = small, 0.0, 0.0
        else:
            self.still = self.walked

    def moved(self, dt):
        self.walked += dt
        self.keep = max(0.0, self.keep - dt)

    def way_out(self, inwards):
        """Other keys to try, or None while nothing is wrong. First along one side of what is in
        front of us, then the other ways; backwards last, as there can be a ledge."""
        if self.keep:
            return self.way
        if self.still < self.AFTER:
            return None
        side = "a" if "a" in inwards else "d"
        other = OPPOSITE[side]
        ways = [(side,), (other,), ("w", side), ("w", other), ("s", side), ("s", other), ("s",), ("w",)]
        self.way = ways[int((self.still - self.AFTER) / self.TRY) % len(ways)]
        return self.way


class Gatherer:
    def __init__(self, cfg, priority):
        self.cfg, self.priority = cfg, priority
        self.pos = (0.0, 0.0)   # estimated offset from where we started, in studs
        self.target = None
        self.clock = 0.0
        self.chasing = 0.0      # seconds spent walking to the current target
        self.rest_until = 0.0   # ignore tokens until then
        self.path = []          # [keys, studs] walked lately, newest last
        self.returning = False  # we left the field: retrace the path backwards
        self.homing = False     # we went too far from the middle
        self.stuck = Stuck()
        self.ground = None      # a ground.Ground, once we stand in the middle of a field

    def look(self, image):
        """Correct our position with what the picture shows. Half of the way at a time, because
        bees and bubbles hide parts of the field."""
        self.stuck.look(image)
        if self.ground:
            seen = self.ground.look(image, self.pos)
            self.pos = tuple((a + b) / 2 for a, b in zip(self.pos, seen))

    def moved(self, keys, dt, speed):
        """speed is in studs per second and must include haste, or we drift out of the field."""
        if not keys:  # standing still: only time goes by
            self.clock += dt
            self.chasing += dt
            return
        self.stuck.moved(dt)
        x, y = direction(keys)
        self.pos = (self.pos[0] + x * dt * speed, self.pos[1] + y * dt * speed)
        self.clock += dt
        self.chasing += dt
        studs = dt * speed
        if self.returning:
            while self.path and studs > 0:
                step = min(studs, self.path[-1][1])
                self.path[-1][1] -= step
                studs -= step
                if self.path[-1][1] <= 1e-6:
                    self.path.pop()
        elif self.path and self.path[-1][0] == keys:
            self.path[-1][1] += studs
        else:
            self.path = self.path[-150:] + [[keys, studs]]

    def came_back(self, keys):
        """We stepped back over the edge of our field with these keys, so we are just inside it."""
        x, y = direction(keys)
        self.pos, self.path, self.target = (-14.0 * x, -14.0 * y), [], None
        self.returning, self.homing = False, True
        if self.ground and self.ground.mix is not None:  # it may have got used to the other field
            self.ground.mix = self.ground.first

    def _leaves_leash(self, dx, dy):
        x, y = self.pos
        outward = x * dx + y * dy > 0
        return outward and math.hypot(x, y) >= self.cfg["leash_studs"]

    def peek(self, looks):
        """What to do after so many looks (5 a second) without seeing the field. Often a bee is in
        front of the camera, so wait. But a tree or a giant dandelion stays there until we move:
        then go to the middle, and there a few steps to each side and back."""
        if looks < 15:
            return ()
        x, y = self.pos
        if math.hypot(x, y) > 10:
            return keys_for(-x, -y)
        n = (looks - 15) % 20
        return ("wdsa"[n // 5],) if n % 5 < 2 else ()

    def step(self, detections, width, height):
        """Return the keys to hold right now. Off the field any way back is fine, but on it we
        never step over the edge: some fields end at a ledge that is too high to climb again."""
        keys = self._step(detections, width, height)
        inwards = self.ground.inwards() if self.ground and self.ground.middle is not None else ()
        if keys and (out := self.stuck.way_out(inwards)):
            self.target = None
            return out
        if not keys or not self.ground or self.returning:
            return keys
        # At the edge every step but one can be closed. Standing there until the token is gone
        # takes minutes, so go to the middle instead; and forwards is never closed.
        return self.ground.fence(keys) or self.ground.fence(self.ground.inwards()) or ("w",)

    def _step(self, detections, width, height):
        back = self.ground and self.ground.way_back()
        # Going there for 16 seconds (5 looks each) didn't bring us into it, so it is something else,
        # such as the green shop. Then our own steps are the better guide.
        wrong = self.returning and self.path and self.ground and self.ground.outside > 80
        if back and not wrong:
            self.target = None
            return along(back, self.ground.outside)
        if self.returning and self.path:
            self.target = None
            return tuple(OPPOSITE[k] for k in self.path[-1][0])
        if self.ground and self.ground.blind and not self.returning:
            self.target = None  # walking on by guesswork took us out of the field
            return self.peek(self.ground.outside)
        far = math.hypot(*self.pos)
        self.homing = far > self.cfg["leash_studs"] * (0.6 if self.homing else 1.4)
        px, py = width * self.cfg["player_x"], height * self.cfg["player_y"]
        if self.target and self.chasing > self.cfg["give_up"]:
            # Still not there: it is behind a wall, or not a token at all.
            self.rest_until, self.target = self.clock + 1.5, None
        best, best_score, same = None, 0.0, False
        worth = [self.priority.get(d.name, 0.0) for d in detections]
        for i, d in enumerate(detections if self.clock >= self.rest_until else ()):
            dx, dy = d.x - px, d.y - py
            dist = math.hypot(dx, dy) / height
            if dist < self.cfg["reach"] or self._leaves_leash(dx, dy):
                continue
            if self.homing and d.name != "rare":  # too far from the sprinklers: first go back
                continue
            if not worth[i] or self.ground and not self.ground.on_field(d.x, d.y):
                continue
            # Others right next to it are collected in the same walk.
            near = sum(w for j, (o, w) in enumerate(zip(detections, worth)) if j != i and math.hypot(
                o.x - d.x, o.y - d.y) < 0.1 * height)
            score = (worth[i] + 0.3 * near) * d.conf / (dist + 0.15)
            # Prefer the current target, so we don't dither between two equal tokens.
            current = bool(self.target) and math.hypot(
                d.x - self.target.x, d.y - self.target.y) < 0.08 * height
            if current:
                score *= 1.4
            if score > best_score:
                best, best_score, same = d, score, current
        self.target = best
        if not same:
            self.chasing = 0.0
        if best:
            return keys_for(best.x - px, best.y - py)
        if far > self.cfg["leash_studs"] / 2:
            return keys_for(-self.pos[0], -self.pos[1])
        return ("w", "d", "s", "a")[int(self.clock / self.cfg["roam_step"]) % 4],
