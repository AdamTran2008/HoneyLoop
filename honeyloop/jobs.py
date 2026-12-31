"""Everything besides farming: bugs, bosses, dispensers, memory match and planters.

Pure decisions, no screen access. A job is due when it is switched on (or a quest needs it),
your bees can reach it, and its timer has run out. Timers are saved, so a restart doesn't make
HoneyLoop repeat what it did ten minutes ago.
"""
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

from .config import ROOT
from .quests import State, field_work
from .travel import FIELD_BEES, key_of

STATE = ROOT / "state.json"
MIN, HOUR = 60, 3600


@dataclass(frozen=True)
class Job:
    key: str
    label: str
    group: str             # bugs / bosses / collect / memory
    every: int             # seconds until it is ready again
    kind: str              # kill / press / memory / vicious
    stops: tuple           # (route kind, place) pairs, one trip each
    bees: int = 0
    note: str = ""
    limit: int = 60        # seconds to fight at most
    night: bool = False
    first_minutes: int = 0  # only in the first minutes of each hour


def _bug(key, label, every, fields, limit=60):
    return Job(key, label, "bugs", every, "kill", tuple(("gtf", f) for f in fields),
               min(FIELD_BEES[f] for f in fields), limit=limit)


def _event(key, label, every, place, who, gives):
    return Job(key, label, "event", every, "loot", (("gtc", place),),
               note=f"{gives} Only during Beesmas, after {who}'s Beesmas quest.")


JOBS = {j.key: j for j in (
    _bug("ladybug", "Ladybugs", 5 * MIN, ("strawberry", "clover", "mushroom")),
    _bug("rhino", "Rhino Beetles", 5 * MIN, ("blueflower", "clover", "bamboo", "pineapple")),
    _bug("spider", "Spider", 30 * MIN, ("spider",)),
    _bug("mantis", "Mantises", 20 * MIN, ("pineapple", "pinetree")),
    _bug("scorpion", "Scorpions", 20 * MIN, ("rose",)),
    _bug("werewolf", "Werewolf", 60 * MIN, ("pumpkin",), 90),
    Job("vicious", "Vicious Bee", "bosses", 10 * MIN, "vicious",
        tuple(("gtf", f) for f in ("clover", "spider", "cactus", "rose", "mountaintop", "pepper")),
        note="Searches its fields at night, when it is most likely to be out.", limit=300, night=True),
    Job("mondo", "Mondo Chick", "bosses", HOUR, "kill", (("gtf", "mountaintop"),), 25,
        note="Appears at the start of every hour. Can knock you out.", limit=900, first_minutes=12),
    Job("commando", "Commando Chick", "bosses", 30 * MIN, "kill", (("gtm", "commando"),), 0,
        note="The egg chick in the hideout next to Brown Bear.", limit=300),
    Job("tunnelbear", "Tunnel Bear", "bosses", 48 * HOUR, "kill", (("gtm", "tunnelbear"),), 10,
        note="One hit from it is a knock-out. Worth it with strong bees.", limit=240),
    Job("ants", "Ant Challenge", "bosses", 2 * HOUR, "ants", (("gtc", "antpass"),),
        note="New, still learning. Uses one Ant Pass each time and always keeps your old amulet."),
    Job("clock", "Wealth Clock", "collect", HOUR, "press", (("gtc", "clock"),)),
    Job("treat", "Treat Dispenser", "collect", HOUR, "press", (("gtc", "treatdis"),),
        note="Needs the Roblox group."),
    Job("blueberry", "Blueberry Dispenser", "collect", 4 * HOUR, "press", (("gtc", "blueberrydis"),)),
    Job("strawberry", "Strawberry Dispenser", "collect", 4 * HOUR, "press", (("gtc", "strawberrydis"),), 5),
    Job("antpass", "Ant Pass", "collect", 2 * HOUR, "press", (("gtc", "antpass"),)),
    Job("robopass", "Robo Pass", "collect", 22 * HOUR, "press", (("gtc", "robopass"),), 15),
    Job("blueboost", "Blue Field Booster", "collect", 45 * MIN, "press", (("gtb", "blue"),)),
    Job("redboost", "Red Field Booster", "collect", 45 * MIN, "press", (("gtb", "red"),)),
    Job("mm_normal", "Memory Match", "memory", 2 * HOUR, "memory", (("gtc", "normalmm"),),
        note="Costs 25,000 honey."),
    Job("mm_mega", "Mega Memory Match", "memory", 4 * HOUR, "memory", (("gtc", "megamm"),),
        note="Costs 500,000 honey. Needs 15 badges."),
    Job("mm_extreme", "Extreme Memory Match", "memory", 8 * HOUR, "memory", (("gtc", "extrememm"),), 35,
        note="Costs 25 million honey."),
    Job("mm_winter", "Winter Memory Match", "memory", 4 * HOUR, "memory", (("gtc", "wintermm"),), 15,
        note="Only during Beesmas. Costs 100 snowflakes."),
    # The winter event. All free, but each has to be unlocked by a Beesmas quest first.
    _event("stockings", "Stockings", HOUR, "stockings", "Brown Bear", "A beequip and two more items."),
    _event("feast", "Beesmas Feast", 90 * MIN, "feast", "Polar Bear", "Treats, and bond for your bees."),
    _event("gingerbread", "Gingerbread House", 2 * HOUR, "gingerbread", "Mother Bear", "Gingerbread Bears."),
    _event("snowmachine", "Snow Machine", 2 * HOUR, "snowmachine", "Bucko Bee", "A snow storm."),
    _event("candles", "Honeyday Candles", 4 * HOUR, "candles", "Riley Bee", "Three red bees for a while, and wax."),
    _event("samovar", "Samovar", 6 * HOUR, "samovar", "Dapper Bear", "Nectar and items."),
    _event("lidart", "Onett's Lid Art", 8 * HOUR, "lidart", "Onett", "Three bees for a while, and items."),
)}
# What a booster can boost, from Natro Macro (GPL-3.0). It picks one of them itself.
BOOSTS = {"blueboost": ("pinetree", "bamboo", "blueflower", "stump"),
          "redboost": ("rose", "strawberry", "mushroom", "pepper")}
HOPS = {"vichop": "vicious", "mondohop": "mondo"}
MONSTERS = {k for k, j in JOBS.items() if j.kind == "kill"}
# How a quest names them -> job
MOBS = {"ladybug": "ladybug", "rhino": "rhino", "spider": "spider", "mantis": "mantis",
        "scorpion": "scorpion", "werewol": "werewolf", "tunnelbear": "tunnelbear",
        "mondo": "mondo", "commando": "commando", "viciousbee": "vicious"}

# Hours to grow fully, without field or nectar bonuses.
PLANTERS = {"Paper": 1, "Ticket": 2, "Sticker": 3, "Festive": 4, "Plastic": 2, "Candy": 4,
            "Red Clay": 6, "Blue Clay": 6, "Tacky": 8, "Pesticide": 10, "Heat-Treated": 12,
            "Hydroponic": 12, "Petal": 14, "Planter Of Plenty": 16}


@dataclass(frozen=True)
class Task:
    """One trip that is ready now."""
    job: Job
    stops: tuple
    slot: dict = None      # planters only


def wanted_kills(quests):
    """Jobs whose monsters an active quest still asks for, most important giver first."""
    out = []
    for q in quests:
        if q.state is State.ACTIVE:
            out += [o.target for o in q.objectives
                    if o.action == "kill" and not o.done and o.target not in out]
    return out


def wanted_jobs(quests):
    """Boosters, clocks and dispensers that an active quest wants used, as in "Use the Wealth
    Clock 5 Times"."""
    out = []
    for q in quests:
        for o in q.objectives if q.state is State.ACTIVE else ():
            text = re.sub(r"[^a-z]", "", o.target.lower())
            if o.action == "other" and not o.done and text.startswith("use"):
                out += [k for k, j in JOBS.items() if j.group in ("collect", "event") and k not in out
                        and re.sub(r"[^a-z]", "", j.label.lower()) in text]
    return out


class Board:
    """The timers, and what is due."""
    RETRY = 10 * MIN

    def __init__(self, cfg, file=STATE, now=time.time):
        self.cfg, self.file, self.now = cfg, Path(file) if file else None, now
        self.done, self.planted, self.searched = {}, {}, []
        self.earned = {}       # field -> [honey, seconds] measured there
        self.gathered = {}     # the same for pollen, as counted by quests
        self.misses = {}       # failures in a row this session
        try:
            saved = json.loads(self.file.read_text("utf-8")) if self.file else {}
            self.done = {k: float(v) for k, v in saved.get("done", {}).items()}
            self.planted = dict(saved.get("planted", {}))
            self.earned = {k: [float(h), float(s)] for k, (h, s) in saved.get("earned", {}).items()}
            self.gathered = {k: [float(h), float(s)] for k, (h, s) in saved.get("gathered", {}).items()}
            self.searched = [str(s) for s in saved.get("searched", [])]
        except (OSError, ValueError, AttributeError):
            pass

    def save(self):
        if self.file:
            temp = self.file.with_suffix(".tmp")
            temp.write_text(json.dumps({"done": self.done, "planted": self.planted, "earned": self.earned,
                                        "gathered": self.gathered,
                                        "searched": self.searched}, indent=1), "utf-8")
            temp.replace(self.file)

    # --- what each field makes ----------------------------------------------------------
    KEEP = 3 * HOUR  # of measuring; older trips count for less, because your hive improves

    def earn(self, field, honey, seconds):
        self._add(self.earned, field, honey, seconds)

    def gather(self, field, pollen, seconds):
        self._add(self.gathered, field, pollen, seconds)

    def _add(self, book, field, amount, seconds):
        h, s = book.get(field, (0.0, 0.0))
        share = min(1.0, max(0.0, self.KEEP - seconds) / s) if s else 0.0
        book[field] = [h * share + amount, s * share + seconds]
        self.save()

    def pace(self):
        """Pollen a minute per field. Honey is close to it where no quest has counted pollen yet."""
        return {f: a / s * 60 for book in (self.earned, self.gathered)
                for f, (a, s) in book.items() if s >= 120}

    def rate(self, field):
        """Honey a minute there, or None before two minutes were measured."""
        h, s = self.earned.get(field, (0.0, 0.0))
        return h / s * 60 if s >= 120 else None

    # --- timers -----------------------------------------------------------------------
    def every(self, job):
        bonus = self.cfg["jobs"]["respawn_bonus"] if job.key in MONSTERS and job.key != "mondo" else 0
        return job.every * (1 - bonus / 100)

    def ready_in(self, job, place=None):
        """Seconds until it can be done again; 0 = now. Bugs have one timer for each field."""
        last = self.done.get(f"{job.key}:{place}" if place else job.key)
        return max(0.0, last + self.every(job) - self.now()) if last is not None else 0.0

    def stamp(self, job, place=None, ok=True):
        """ok=False: it wasn't there or couldn't be reached, so look again a bit later."""
        key = (job.key, place)
        self.misses[key] = 0 if ok else self.misses.get(key, 0) + 1
        # After three failures in a row, stop spending trips on it until its normal time.
        wait = 0 if ok or self.misses[key] >= 3 else self.every(job) - min(self.every(job), self.RETRY)
        self.done[f"{job.key}:{place}" if place else job.key] = self.now() - wait
        self.save()

    def ready_at(self, job, seconds):
        """The game itself told us how long it still takes."""
        self.done[job.key] = self.now() - self.every(job) + seconds
        self.misses.pop((job.key, None), None)
        self.save()

    # --- what to do -------------------------------------------------------------------
    def due(self, account, quests=(), night=None, interrupting=False):
        """Ready tasks: what may interrupt first (it can't wait), then quest kills, then the rest.
        interrupting: only what may stop gathering."""
        cfg, out = self.cfg["jobs"], []
        kills = [k for k in wanted_kills(quests)
                 if self.cfg["quests"]["ants" if k == "ants" else "kill"]]
        asked = wanted_jobs(quests) if self.cfg["quests"]["jobs"] else []
        first = kills + asked
        keys = first + [k for k in JOBS if k in cfg["on"] and k not in first]
        for key in sorted(keys, key=lambda k: k not in cfg["interrupt"] or k not in cfg["on"]):
            job = JOBS.get(key)
            if job is None or account.bees < job.bees:
                continue
            if key in BOOSTS and key not in asked and cfg["boost_for_quests"] and not any(
                    field_work(quests, account)[f] for f in BOOSTS[key]):
                continue  # nobody needs a field that it can boost
            if interrupting and (key not in cfg["interrupt"] or key not in cfg["on"]):
                continue
            if job.night and not night:
                continue
            if job.first_minutes and self.now() % HOUR > job.first_minutes * MIN:
                continue
            each = job.group == "bugs"
            stops = tuple(s for s in job.stops if account.bees >= FIELD_BEES.get(s[1], 0)
                          and self.ready_in(job, s[1] if each else None) == 0)
            if stops:
                out.append(Task(job, stops))
        return out + self.planters(account, interrupting)

    # --- planters ---------------------------------------------------------------------
    def planters(self, account, interrupting=False):
        p, out = self.cfg["planters"], []
        if not p["on"] or interrupting and not p["interrupt"]:
            return out
        for s in p["slots"]:
            fields = [key_of(f) for f in s["fields"]
                      if account.bees >= FIELD_BEES.get(key_of(f), 999)]
            grown = self.planted.get(str(s["slot"]))
            if grown:
                if self.now() >= grown["ready"]:
                    out.append(Task(HARVEST, (("gtp", grown["field"]),), s))
            elif interrupting:  # placing one can wait for the next trip home
                continue
            elif fields and self.now() >= self.done.get(f"plant:{s['slot']}", 0):
                used = {g["field"] for g in self.planted.values()}
                free = [f for f in fields if f not in used]
                if free:
                    turn = int(self.done.get(f"turn:{s['slot']}", 0))
                    out.append(Task(PLANT, (("gtp", free[turn % len(free)]),), s))
        return out

    def placed(self, slot, field):
        hours = PLANTERS.get(slot["kind"], 4)
        self.planted[str(slot["slot"])] = {"field": field, "kind": slot["kind"],
                                           "ready": self.now() + hours * HOUR}
        self.done[f"turn:{slot['slot']}"] = self.done.get(f"turn:{slot['slot']}", 0) + 1
        self.save()

    def found(self, slot, field, seconds):
        """One that somebody placed by hand stands in this field, ready in so many seconds."""
        self.planted[str(slot["slot"])] = {"field": key_of(field), "kind": slot["kind"],
                                           "ready": self.now() + seconds}
        self.save()

    def forget(self, slot):
        """It isn't standing anywhere after all."""
        self.planted.pop(str(slot["slot"]), None)
        self.save()

    def search(self, slot, needed):
        """Its hotbar slot is empty: remember whether its fields still have to be looked through."""
        key = str(slot["slot"])
        if needed == (key in self.searched):
            self.searched = [s for s in self.searched if s != key] + ([] if needed else [key])
            self.save()

    def harvested(self, slot):
        self.planted.pop(str(slot["slot"]), None)
        self.save()

    def later(self, slot, seconds):
        """Not grown yet, or no planter to place: come back in a while."""
        key = str(slot["slot"])
        if key in self.planted:
            self.planted[key]["ready"] = self.now() + seconds
        else:
            self.done[f"plant:{key}"] = self.now() + seconds
        self.save()


PLANT = Job("plant", "Place planter", "planters", 0, "plant", ())
HARVEST = Job("harvest", "Harvest planter", "planters", 0, "harvest", ())
