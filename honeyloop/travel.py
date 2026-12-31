"""Turn a recorded route into key presses.

Routes come from Natro Macro (GPL-3.0). Distances are in tiles of 4 studs, so walking time
depends on your move speed. No route may use the red cannon unless the account has it.
"""
import json
import time
from dataclasses import dataclass, replace

from .config import ROOT

DATA = json.loads((ROOT / "honeyloop" / "data" / "natro.json").read_text())
# Bees needed to pass the gate in front of each field.
FIELD_BEES = {"sunflower": 0, "dandelion": 0, "mushroom": 0, "blueflower": 0, "clover": 0,
              "bamboo": 5, "spider": 5, "strawberry": 5, "pineapple": 10, "stump": 10,
              "cactus": 15, "pumpkin": 15, "pinetree": 15, "rose": 15, "mountaintop": 25,
              "pepper": 35, "coconut": 35}
CANNON_TYPES = 25  # different bees ever discovered before the red cannon can be used
OPS = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b,
       ">=": lambda a, b: a >= b, "=": lambda a, b: a == b}

GIVER_BEES = {"spirit": 35}  # quest givers behind a gate
# Natro has no route to these quest givers. Ours start at the end of the route to a field (or
# something else) near them, and use walls to line up again on the way.
VIA = {
    "mother": ("sunflower", [["walk", 16, ["d"]], ["tap", "rotright", 2], ["walk", 12, ["d"]],
                             ["walk", 4, ["w"]]]),
    "panda": ("bamboo", [["walk", 18, ["w"]], ["walk", 20, ["d"]], ["tap", "rotright", 4],
                         ["walk", 26, ["w"]]]),  # up the ladder on the end of the hill
    "science": ("stump", [["tap", "rotright", 4], ["walk", 22, ["w"]], ["tap", "rotleft", 2],
                          ["walk", 20, ["w"]], ["walk", 10.5, ["s"]], ["walk", 5, ["d"]],
                          ["walk", 38, ["w"]], ["walk", 1, ["s"]], ["walk", 7, ["d"]],
                          ["walk", 4, ["w"]], ["walk", 4, ["d"]], ["walk", 2, ["w"]]]),
    "spirit": ("extrememm", [["walk", 6, ["s"]], ["walk", 3.5, ["a"]]]),  # round to her front
}


class RouteError(Exception):
    pass


@dataclass(frozen=True)
class Account:
    bees: int
    hive_slot: int
    move_speed: float
    red_cannon: bool


def key_of(name):
    return name.lower().replace(" ", "")


TITLES = {"blueflower": "Blue Flower", "pinetree": "Pine Tree", "mountaintop": "Mountain Top"}


def title(place):
    return TITLES.get(key_of(place), key_of(place).title())


def reachable(field, account):
    return account.bees >= FIELD_BEES.get(key_of(field), 999)


def _flatten(ops, account):
    known = {"bees": account.bees, "method": "cannon" if account.red_cannon else "walk"}
    for op in ops:
        if op[0] == "if":
            ok = any(OPS[c](known[var], value) for var, c, value in op[1])
            yield from _flatten(op[2] if ok else op[3], account)
        elif op[0] == "hive":
            yield from _flatten(op[1].get(str(account.hive_slot), op[1]["default"]), account)
        elif op[0] == "ramp":  # from the hive pad to the ramp, further for higher slots
            yield ["walk", 5, ["w"]]
            yield ["ramp", 9.2 * account.hive_slot - 4]  # its side is a wall
        else:
            yield op


def _plan(kind, place, account):
    """kind: gtf = to field, wf = field to hive, gtq = to quest giver."""
    if kind == "gtq" and place in VIA:
        near, rest = VIA[place]
        if account.bees < GIVER_BEES.get(place, 0):
            raise RouteError(f"{place} needs {GIVER_BEES[place]} bees")
        # Always on foot: the cannon lands somewhere else in the field.
        return plan("gtf" if near in FIELD_BEES else "gtc", near, replace(account, red_cannon=False)) + rest
    route = DATA["routes"].get(kind, {}).get(key_of(place))
    if route is None:
        raise RouteError(f"no {kind} route for {place}")
    steps = list(_flatten(route, account))
    if any(s[0] == "unsupported" for s in steps):  # fall back to plain walking
        steps = list(_flatten(route, replace(account, red_cannon=False, bees=min(account.bees, 24))))
    if any(s[0] == "unsupported" for s in steps):
        raise RouteError(f"{place}: part of this route was not understood")
    if not account.red_cannon and ["cannon"] in steps:
        raise RouteError(f"{place} needs the red cannon")
    return steps


# Changes to Natro's routes: (kind, place) -> {number of the step: the step instead}.
# Rose: 9 tiles to the left ended in the fence of Sunflower Field, where we got stuck every time.
# The opening is right before it, beside the big gift. That can hold us up, so walk on to the hives.
CHANGED = {("wf", "rose"): {6: ["walk", 6.7, ["a"]], 10: ["walk", 22, ["w"]]}}

# Whole routes of our own. Dandelion: Natro's follows the fence and got caught on what stands there.
# This is the way from the hive to the field backwards, and on to the wall behind the hives.
OWN = {("wf", "dandelion"): [["tap", "rotright", 2], ["walk", 14, ["d"]], ["walk", 41, ["w", "d"]],
                             ["walk", 12, ["w"]], ["walk", 1.5, ["s"]], ["walk", 35, ["d"]], ["walk", 2.7, ["s"]]]}


def plan(kind, place, account):
    if own := OWN.get((kind, key_of(place))):
        return [list(step) for step in own]
    steps = _plan(kind, place, account)
    for n, step in CHANGED.get((kind, key_of(place)), {}).items():
        steps[n] = step
    return steps


def seconds(tiles, account):
    return tiles * 4 / account.move_speed


def duration(steps, account):
    """About how long a route takes."""
    return sum(seconds(s[1], account) if s[0] in ("walk", "travel", "ramp") else s[1] if s[0] == "sleep"
               else 5 if s[0] == "cannon" else 0.05 for s in steps)


# The short cut over the ramp ended below the Red Booster in 4 of 5 tries, and the glide to the
# Strawberry Dispenser missed 4 of 4.
# When a walk home doesn't end at the hives we are mostly behind the fence of Sunflower Field, where a
# big sunflower blocks the way round it. So take a run-up, jump over the fence and go on to the hives.
OVER_THE_FENCE = [["walk", 2, ["s"]], ["down", "w"], ["travel", 1], ["tap", "space", 1], ["travel", 18],
                  ["up", "w"], ["walk", 1.5, ["s"]], ["walk", 35, ["d"]], ["walk", 2.7, ["s"]]]
# Fields that lie next to each other: (ours, where we are) -> the keys that lead back while farming,
# and how many tiles; None = until the snow path between them lies behind us.
BACK = {("pumpkin", "cactus"): ("w", None), ("cactus", "pumpkin"): ("s", 9), ("dandelion", "mushroom"): ("d", 18),
        ("dandelion", "sunflower"): ("w", 14), ("pinetree", "pumpkin"): ("a", 9), ("pinetree", "cactus"): ("wa", 20),
        ("pumpkin", "pinetree"): ("d", 9)}
SHAKY = {("gtb", "red"), ("gtc", "strawberrydis")}


def best(kind, place, account, avoid=()):
    """The fastest route this account can take. `avoid` holds the (kind, place) whose cannon
    route went wrong; those are walked."""
    return _best(kind, place, account, (kind, key_of(place)) in SHAKY | set(avoid))


def is_short_cut(kind, place, account, steps):
    """Is there a longer but safer way than these steps?"""
    return steps != _best(kind, place, account, True)


def _best(kind, place, account, careful):
    routes, wrong = [], None
    if careful and kind == "gtc":  # with more bees Natro glides over the ramp to a dispenser
        account = replace(account, bees=min(account.bees, 25))
    for cannon in (False, True)[:1 + (account.red_cannon and not careful)]:
        try:
            routes.append(plan(kind, place, replace(account, red_cannon=cannon)))
        except RouteError as e:
            wrong = wrong or e
    if not routes:
        raise wrong
    return min(routes, key=lambda s: duration(s, account))


def follow(steps, account, io):
    """io needs: down(key), up(key), tap(key), wait(seconds), find_cannon() -> bool."""
    held, late = set(), 0  # late: seconds that pressing keys took; a cannon flight can't spare them

    def cover(tiles):
        # The real game measures distance (haste changes your speed); tests just wait.
        if hasattr(io, "travel"):
            io.travel(tiles)
        else:
            io.wait(seconds(tiles, account))
    try:
        for op, *args in steps:
            began = time.perf_counter()
            if op == "walk":
                for k in args[1]:
                    io.down(k)
                    held.add(k)
                cover(args[0])
                for k in args[1]:
                    io.up(k)
                    held.discard(k)
            elif op == "ramp":
                io.down("d")
                held.add("d")
                if hasattr(io, "to_ramp"):
                    io.to_ramp()
                else:
                    cover(args[0])
                io.up("d")
                held.discard("d")
            elif op == "travel":
                cover(args[0])
            elif op == "sleep":
                io.wait(max(0, args[0] - late))
            elif op == "down":
                io.down(args[0])
                held.add(args[0])
            elif op == "up":
                io.up(args[0])
                held.discard(args[0])
            elif op == "tap" and args[0] == "space" and hasattr(io, "jump"):
                io.jump(args[1])
            elif op == "tap":
                for _ in range(args[1]):
                    io.tap(args[0])
            elif op == "cannon":
                if not io.find_cannon():
                    raise RouteError("never saw the red cannon prompt")
            else:
                raise RouteError(f"unknown step {op}")
            late = late + time.perf_counter() - began if op in ("down", "up", "tap") else 0
    finally:
        for k in held:
            io.up(k)
