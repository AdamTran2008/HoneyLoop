"""Checks what a drawn page wants to change. Anything it may not change, or that makes no sense, is None."""
from ..jobs import PLANTERS
from ..travel import FIELD_BEES, key_of

SPRINKLERS = ("none", "basic", "silver", "golden", "diamond", "supreme")


def number(low, high, whole=True):
    def check(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
            return None
        return int(v) if whole else float(v)
    return check


def one_of(*allowed):
    return lambda v: v if isinstance(v, str) and v in allowed else None


def switch(v):
    return v if isinstance(v, bool) else None


slot = number(1, 7)


def field(v):
    """The name that the settings use, such as "Pine Tree"."""
    from ..app import NAMES
    return NAMES.get(v) if isinstance(v, str) and key_of(v) in FIELD_BEES else None


def fields(v):
    out = [(field(f), number(1, 600)(m)) for f, m in v]
    return [list(o) for o in out] if out and None not in sum(out, ()) else None


def uses(v):
    out = [{"slot": slot(u["slot"]), "minutes": number(1, 600)(u["minutes"])} for u in v]
    return out if all(None not in u.values() for u in out) else None


def planters(v):
    out = [{"slot": slot(p["slot"]), "kind": one_of(*PLANTERS)(p["kind"]),
            "fields": [field(f) for f in p["fields"]][:3]} for p in v]
    good = all(None not in (p["slot"], p["kind"], *p["fields"]) for p in out)
    return out if good and len(out) <= 3 else None


def bees(v):
    return [b[:24] for b in v[:50]] if all(isinstance(b, str) for b in v) else None


ALLOWED = {
    ("plan", "fields"): fields, ("plan", "max_backpack"): number(20, 100),
    ("sprinkler", "kind"): one_of(*SPRINKLERS), ("sprinkler", "slot"): slot, ("hotbar", "uses"): uses,
    ("jobs", "respawn_bonus"): number(0, 50), ("jobs", "boost_for_quests"): switch,
    ("planters", "on"): switch, ("planters", "interrupt"): switch, ("planters", "slots"): planters,
    ("hive", "color"): one_of("red", "blue", "white"), ("hive", "hatch"): switch,
    ("hive", "jelly"): number(1, 50), ("hive", "every_minutes"): number(10, 600),
    ("hive", "share"): number(.1, 1, whole=False), ("hive", "bees"): bees,
    ("hive", "min_rarity"): one_of("rare", "epic", "legendary"),
    ("quests", "kill"): switch, ("quests", "jobs"): switch, ("quests", "event"): switch,
    ("quests", "smart"): switch,
    ("quests", "goo"): number(0, 7), ("quests", "gumdrops"): number(0, 5000), ("quests", "ants"): switch,
    ("quests", "tickets"): number(0, 1000), ("quests", "check_minutes"): number(1, 60)}


def checked(section, key, value):
    check = ALLOWED.get((section, key))
    try:
        return check(value) if check else None
    except (TypeError, ValueError, KeyError, AttributeError):
        return None
