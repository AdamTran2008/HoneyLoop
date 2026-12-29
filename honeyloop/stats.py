"""Your stats, read from the game's own menus. Nothing is used until it was read twice."""
import re

# What the System menu calls it -> our name. Order matters: "Convert Rate At Hive" before
# "Convert Rate", "Bee Movespeed" before "Movespeed".
NAMES = (("beemovespeed", "bee_speed"), ("movespeed", "move_speed"),
         ("convertrateathive", "convert_hive"), ("convertrate", "convert"),
         ("beeattack", "attack"), ("beeabilityrate", "ability_rate"),
         ("instantconversion", "instant"), ("whitepollen", "white_pollen"),
         ("redpollen", "red_pollen"), ("bluepollen", "blue_pollen"),
         ("criticalchance", "crit"), ("lootluck", "luck"), ("defense", "defense"),
         ("honeyfromtokens", "token_honey"), ("jumppower", "jump"))
LIMITS = {"move_speed": (10, 80), "bees": (0, 50)}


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
        for words, name in NAMES:
            if plain == words or plain == "effective" + words:
                if len(numbers) == 1 and name not in out:
                    out[name] = float(numbers[0].replace(",", ""))
                break
    return {k: v for k, v in out.items()
            if LIMITS.get(k, (0, 1e9))[0] <= v <= LIMITS.get(k, (0, 1e9))[1]}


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
