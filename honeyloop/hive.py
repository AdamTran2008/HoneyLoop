"""Plan a red, blue or white hive. Pure decisions; using jelly cannot be undone."""
import difflib
import re
from collections import Counter
from dataclasses import dataclass

RARITY = ["common", "rare", "epic", "legendary", "mythic", "event"]
_BEES = {
    "common": {"white": "Basic"},
    "rare": {"white": "Bomber Brave Hasty Looker Stubborn", "blue": "Bumble Cool",
             "red": "Rad Rascal"},
    "epic": {"white": "Commander Demo Exhausted Honey Shocked", "blue": "Bubble Bucko Frosty",
             "red": "Fire Rage Riley"},
    "legendary": {"white": "Baby Carpenter Lion Music", "blue": "Diamond Ninja",
                  "red": "Demon Shy"},
    "mythic": {"white": "Fuzzy Vector", "blue": "Buoyant Tadpole", "red": "Precise Spicy"},
    "event": {"white": "Bear Cobalt Crimson Digital Festive Gummy Photon Puppy Tabby Vicious "
                       "Windy"},
}
BEES = {name: (rarity, color) for rarity, colors in _BEES.items()
        for color, names in colors.items() for name in names.split()}
BEES["Cobalt"] = BEES["Vicious"] = ("event", "blue")
BEES["Crimson"] = BEES["Festive"] = ("event", "red")


@dataclass(frozen=True)
class Goal:
    color: str               # red / blue / white
    share: float = 0.7       # fraction of the hive that should be this colour
    min_rarity: str = "epic"


@dataclass(frozen=True)
class Bee:
    name: str
    gifted: bool = False


def parse(lines, gifted):
    """A Bee from the texts of its window, such as "Shy Bee (Lvl 10)" and "Red Legendary"."""
    text = " ".join(lines)
    m = re.search(r"([A-Z][a-z]+)\s*Bee\b", text)
    name = m[1] if m else "?"
    if name not in BEES:
        close = difflib.get_close_matches(name, BEES, 1, 0.75)
        name = close[0] if close else "?"
    if name != "?":  # the rarity is written there too: if they disagree, one was misread
        rarity, color = BEES[name]
        plain = re.sub(r"[^a-z]", "", text.lower())
        if rarity not in plain:
            name = "?"
    return Bee(name, gifted)


def protected(bee):
    """Never reroll these: gifted, mythic, event, or anything we don't recognise."""
    rarity = BEES.get(bee.name, ("event",))[0]
    return bee.gifted or rarity in ("mythic", "event")


def fits(bee, goal):
    rarity, color = BEES.get(bee.name, ("event", None))
    return color == goal.color and RARITY.index(rarity) >= RARITY.index(goal.min_rarity)


def share(hive, goal):
    return sum(BEES.get(b.name, ("", None))[1] == goal.color for b in hive) / max(1, len(hive))


def next_slot(hive, goal, jelly):
    """Index of the bee to reroll next, or None when done, out of jelly, or nothing is safe."""
    if jelly <= 0:
        return None
    fitting = sum(fits(b, goal) for b in hive)
    if fitting >= goal.share * len(hive):
        return None
    copies = Counter(b.name for b in hive)
    options = [i for i, b in enumerate(hive) if not protected(b) and not fits(b, goal)]
    # Weakest first; among equals, give up duplicates before unique bees.
    return min(options, default=None, key=lambda i: (
        RARITY.index(BEES[hive[i].name][0]), -copies[hive[i].name], i))


def keep(bee, goal):
    """After a reroll: stop on this slot, or roll again?"""
    return protected(bee) or fits(bee, goal)
