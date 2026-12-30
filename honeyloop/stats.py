"""Your stats, read from the game's own menus. Nothing is used until it was read twice."""
import os
import re
from pathlib import Path

# What the System menu calls it -> our name. Order matters: "Convert Rate At Hive" before
# "Convert Rate", "Bee Movespeed" before "Movespeed".
NAMES = (("beemovespeed", "bee_speed"), ("movespeed", "move_speed"),
         ("convertrateathive", "convert_hive"), ("convertrate", "convert"),
         ("beeattack", "attack"), ("beeabilityrate", "ability_rate"),
         ("instantconversion", "instant"), ("whitepollen", "white_pollen"),
         ("redpollen", "red_pollen"), ("bluepollen", "blue_pollen"),
         ("criticalchance", "crit"), ("lootluck", "luck"), ("defense", "defense"),
         ("honeyfromtokens", "token_honey"), ("jumppower", "jump"))
ROBLOX = Path(os.environ.get("LOCALAPPDATA", "")) / "Roblox" / "GlobalBasicSettings_13.xml"
LIMITS = {"move_speed": (10, 80), "bees": (0, 50), "types": (1, 80)}


def parse(texts):
    """{"move_speed": 28.0, ...} from lines such as "Movespeed: 28" or "291% Convert Rate:"."""
    out = {}
    for text in texts:
        plain = re.sub(r"[^a-z]", "", text.lower())
        numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", text)
        if m := re.search(r"youhave.*?bees", plain):
            if m.start() == 0 and numbers:
                out["bees"] = float(numbers[0].replace(",", ""))
            continue
        if re.search("discovered.*types", plain) and numbers:
            out["types"] = float(numbers[0].replace(",", ""))
            continue
        for words, name in NAMES:
            if plain == words or plain == "effective" + words:
                if len(numbers) == 1 and name not in out:
                    out[name] = float(numbers[0].replace(",", ""))
                break
    return {k: v for k, v in out.items()
            if LIMITS.get(k, (0, 1e9))[0] <= v <= LIMITS.get(k, (0, 1e9))[1]}


def graphics(file=None):
    """Roblox's graphics quality, 1-10, 0 for automatic, or None. Only read, never changed."""
    try:
        text = Path(file or ROBLOX).read_text("utf-8", "ignore")
    except OSError:
        return None
    m = re.search(r'name="SavedQualityLevel">(\d+)<', text)
    return int(m[1]) if m and int(m[1]) <= 10 else None


def graphics_note(level):
    if level is None:
        return "Couldn't read it."
    if level == 0:
        return "Automatic, so it can change while running. Set it to Manual, 10, in Roblox's settings."
    if level == 10:
        return "Level 10 of 10, the level HoneyLoop was trained and tested on."
    return (f"Level {level} of 10. HoneyLoop was trained and tested on 10, so it may miss tokens "
            "here. Higher is safer if your computer can take it.")


def countdown(text):
    """Seconds in a timer such as "(22:41)" or "(1:05:09)", or None if there isn't one."""
    m = re.search(r"\(?\b(?:(\d{1,3})[:;.])?(\d{1,2})[:;.](\d{2})\b\)?", text)
    if not m:
        return None
    return int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3])


class Watch:
    """Holds the values in use. A new value must be read twice in a row before it counts, so
    one misread digit can never send the character off course."""

    def __init__(self, **values):
        self.values, self.waiting = dict(values), {}

    def see(self, name, value, close=0.35):
        """Returns "same", "again" (please read it once more) or "changed"."""
        now = self.values.get(name)
        if now is not None and abs(now - value) <= close:
            self.waiting.pop(name, None)
            return "same"
        before = self.waiting.get(name)
        if before is not None and abs(before - value) <= close:
            self.values[name] = value
            del self.waiting[name]
            return "changed"
        self.waiting[name] = value
        return "again"
