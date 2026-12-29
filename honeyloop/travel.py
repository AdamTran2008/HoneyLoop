"""Turn a recorded route into key presses.

Routes come from Natro Macro (GPL-3.0). Distances are in tiles of 4 studs, so walking time
depends on your move speed. No route may use the red cannon unless the account has it.
"""
import json
from dataclasses import dataclass, replace

from .config import ROOT

DATA = json.loads((ROOT / "honeyloop" / "data" / "natro.json").read_text())
# Bees needed to pass the gate in front of each field.
FIELD_BEES = {"sunflower": 0, "dandelion": 0, "mushroom": 0, "blueflower": 0, "clover": 0,
              "bamboo": 5, "spider": 5, "strawberry": 5, "pineapple": 10, "stump": 10,
              "cactus": 15, "pumpkin": 15, "pinetree": 15, "rose": 15, "mountaintop": 25,
              "pepper": 35, "coconut": 35}
OPS = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b,
       ">=": lambda a, b: a >= b, "=": lambda a, b: a == b}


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
            yield ["walk", 9.2 * account.hive_slot - 4, ["d"]]
        else:
            yield op


def plan(kind, place, account):
    """kind: gtf = to field, wf = field to hive, gtq = to quest giver."""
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


def seconds(tiles, account):
    return tiles * 4 / account.move_speed


def follow(steps, account, io):
    """io needs: down(key), up(key), tap(key), wait(seconds), find_cannon() -> bool."""
    held = set()

    def cover(tiles):
        # The real game measures distance (haste changes your speed); tests just wait.
        if hasattr(io, "travel"):
            io.travel(tiles)
        else:
            io.wait(seconds(tiles, account))
    try:
        for op, *args in steps:
            if op == "walk":
                for k in args[1]:
                    io.down(k)
                    held.add(k)
                cover(args[0])
                for k in args[1]:
                    io.up(k)
                    held.discard(k)
            elif op == "travel":
                cover(args[0])
            elif op == "sleep":
                io.wait(args[0])
            elif op == "down":
                io.down(args[0])
                held.add(args[0])
            elif op == "up":
                io.up(args[0])
                held.discard(args[0])
            elif op == "tap":
                for _ in range(args[1]):
                    io.tap(args[0])
            elif op == "cannon":
                if not io.find_cannon():
                    raise RouteError("never saw the red cannon prompt")
            else:
                raise RouteError(f"unknown step {op}")
    finally:
        for k in held:
            io.up(k)
