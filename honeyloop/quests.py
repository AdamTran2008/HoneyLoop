"""What to do about quests. Pure decisions, no screen access.

The rule that prevents "tries to start the same quest forever": failing to read a quest is
NOT the same as having no quest. Only a clear reading may send us to the quest giver.
"""
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from enum import Enum

from .travel import FIELD_BEES, key_of, reachable


# name -> (label, colour, what to expect)
GIVERS = {
    "black": ("Black Bear", "#4b4e57", "Pollen quests. Good from the very start."),
    "mother": ("Mother Bear", "#b9855a", "Treats and bee levels. Feeding bees is up to you."),
    "brown": ("Brown Bear", "#8a5a36", "Pollen from one to four fields. Repeats forever."),
    "panda": ("Panda Bear", "#e8e8ea", "Bug kills, then ants. HoneyLoop does the bugs."),
    "science": ("Science Bear", "#6fb7d9", "Pollen and tokens. Needs 10 bees."),
    "polar": ("Polar Bear", "#a9d8f5", "Pollen and bug kills. Repeats forever."),
    "spirit": ("Spirit Bear", "#7b7c78", "Big pollen quests. Needs 35 bees. Goo and donations are up to you."),
    "bucko": ("Bucko Bee", "#4c8dff", "Blue fields and bugs. Needs his translator."),
    "riley": ("Riley Bee", "#e5484d", "Red fields and bugs. Needs his translator."),
}


class State(Enum):
    ACTIVE = "active"          # accepted; some objectives may already be done
    COMPLETE = "complete"      # every objective done, hand it in
    MISSING = "missing"        # whole log scrolled, not there
    UNREADABLE = "unreadable"  # something is there but we could not read it


@dataclass(frozen=True)
class Objective:
    action: str    # collect / kill / get / feed
    target: str
    done: bool = False
    have: int = field(default=0, compare=False)
    need: int = field(default=0, compare=False)
    what: str = field(default="", compare=False)  # when several goals share one target


@dataclass(frozen=True)
class Quest:
    giver: str
    state: State
    title: str = ""
    objectives: tuple = ()


class GiverPolicy:
    """Decides when a trip to a quest giver is justified."""
    CONFIRM = 2        # clear readings in a row before we believe MISSING or COMPLETE
    COOLDOWN = 600.0   # seconds to leave a giver alone after a trip that changed nothing
    NOTHING = 3600.0   # the same when we did talk, so there was no quest to get

    def __init__(self):
        self.streak = {}
        self.blocked = {}
        self.visited = {}
        self.talked = set()  # givers who answered on the last trip

    def saw(self, quest, now):
        """Call once for every reading of the quest log."""
        g, sig = quest.giver, (quest.state, quest.title)
        before = self.visited.pop(g, None)
        if before == sig:
            self.blocked[g] = now + (self.NOTHING if g in self.talked else self.COOLDOWN)
        last, n = self.streak.get(g, (None, 0))
        self.streak[g] = (sig, n + 1 if last == sig else 1)

    def wants(self, quest, now):
        """Worth a trip, if this reading is right."""
        return quest.state in (State.MISSING, State.COMPLETE) and now >= self.blocked.get(quest.giver, 0)

    def should_visit(self, quest, now):
        sig, n = self.streak.get(quest.giver, (None, 0))
        return self.wants(quest, now) and sig == (quest.state, quest.title) and n >= self.CONFIRM

    def went(self, quest, talked=False):
        (self.talked.add if talked else self.talked.discard)(quest.giver)
        self.visited[quest.giver] = (quest.state, quest.title)
        self.streak.pop(quest.giver, None)


def short(n):
    """31900000 -> "31.9M"."""
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if n >= size:
            return f"{n / size:.1f}".removesuffix(".0") + unit
    return f"{n:g}"


def reason(quests, place):
    """In plain words, who needs this field: "Brown Bear needs 31.9M more pollen here." """
    for q in quests:
        if q.state is State.ACTIVE:
            for o in sorted(q.objectives, key=lambda o: o.target == "any"):  # name the field first
                if o.action in FARMED and not o.done and _serves(o.target, place):
                    kind = f"{o.target} " if o.target in COLOR_FIELDS else ""
                    left = f"{short(o.need - o.have)} more " if o.need > o.have else ""
                    return f"{GIVERS[q.giver][0]} needs {left}{kind}{'goo' if o.action == 'goo' else 'pollen'} from here."
    return "No quest needs a field right now, so this is the next one on your list."


FARMED = ("collect", "goo")  # goo comes with the pollen of flowers that gumdrops fell on
COLOR_FIELDS = {
    "red": ["pepper", "rose", "strawberry", "mushroom"],
    "blue": ["pinetree", "bamboo", "blueflower"],
    "white": ["coconut", "pumpkin", "pineapple", "spider", "sunflower", "dandelion"],
}


def _serves(target, place):
    t = key_of(target)
    return t == "any" or t == place or place in COLOR_FIELDS.get(t, ())


def with_forgotten(now, before):
    """A quest looks complete when the line of its last open goal wasn't read. Goals that were
    still open the last time can't just disappear, so put them back."""
    same = before and re.sub(r"\W", "", now.title.lower()) == re.sub(r"\W", "", before.title.lower())
    # A pollen goal of which only the words were read counts as "other".
    vague = any(o.action == "other" and "pollen" in o.target.lower().replace(" ", "") for o in now.objectives)
    if now.state is not State.COMPLETE and not (now.state is State.ACTIVE and vague) or not same:
        return now
    seen = {(o.action, o.target) for o in now.objectives}
    gone = tuple(o for o in before.objectives if not o.done and o.action in (*FARMED, "kill")
                 and (o.action, o.target) not in seen)
    return replace(now, state=State.ACTIVE, objectives=now.objectives + gone) if gone else now


def needs_goo(quests, place):
    return any(o.action == "goo" and not o.done and _serves(o.target, place)
               for q in quests if q.state is State.ACTIVE for o in q.objectives)


def field_work(quests, account, blocked=()):
    """Count how many unfinished objectives each reachable field would progress."""
    todo = [o for q in quests if q.state is State.ACTIVE
            for o in q.objectives if o.action in FARMED and not o.done]
    places = [f for f in FIELD_BEES if reachable(f, account) and f not in blocked]
    work = Counter()
    # "Any pollen" comes in wherever we are, so it mustn't make every field look like a quest field.
    for o in todo:
        for f in places:
            if key_of(o.target) != "any" and _serves(o.target, f):
                work[f] += 1
    return work


QUICK, HOPELESS = 15, 240  # minutes


def minutes(goal, field, pace):
    """How long this goal would still take there. `pace` is pollen a minute per field, as measured;
    a field without a measurement is taken to be like the middle one. None if we can't tell."""
    if not pace or goal.action != "collect" or goal.need <= goal.have or not _serves(goal.target, field):
        return None
    known = sorted(pace.values())
    return (goal.need - goal.have) / max(pace.get(field, known[len(known) // 2]), 1)


def worth_it(quests, account, blocked, pace):
    """The same quests without the goals that would take hours, as long as other goals are left."""
    places = [f for f in FIELD_BEES if reachable(f, account) and f not in blocked]

    def hopeless(o):
        times = [m for f in places if (m := minutes(o, f, pace)) is not None]
        return key_of(o.target) != "any" and bool(times) and min(times) > HOPELESS
    fewer = [replace(q, objectives=tuple(o for o in q.objectives if o.done or not hopeless(o)))
             if q.state is State.ACTIVE else q for q in quests]
    return fewer if field_work(fewer, account, blocked) else quests


def next_field(quests, account, current=None, default="sunflower", blocked=(), order=(), pace=None):
    """Stay until everything this field can progress is done. Then the most important giver
    (first in `order`) picks, and takes the field that helps the most quests at once.
    With `pace`, goals that are nearly done go first and those that take hours go last."""
    quests = worth_it(quests, account, blocked, pace) if pace else quests
    work = field_work(quests, account, blocked)
    current = current and key_of(current)
    quick = {}
    for f in work if pace else ():
        times = [m for q in quests if q.state is State.ACTIVE for o in q.objectives
                 if not o.done and key_of(o.target) != "any" and (m := minutes(o, f, pace)) is not None]
        if times and min(times) <= QUICK:
            quick[f] = min(times)
    if quick:
        return current if current in quick else min(quick, key=quick.get)
    if work[current]:
        return current
    for giver in order:
        mine = field_work([q for q in quests if q.giver == giver], account, blocked)
        if mine:
            return max(mine, key=lambda f: (work[f], mine[f], FIELD_BEES[f]))
    if work:
        return max(work, key=lambda f: (work[f], FIELD_BEES[f]))
    default = key_of(default)
    if reachable(default, account) and default not in blocked:
        return default
    return next(f for f in FIELD_BEES if reachable(f, account) and f not in blocked)
