"""What to do about quests. Pure decisions, no screen access.

The rule that prevents "tries to start the same quest forever": failing to read a quest is
NOT the same as having no quest. Only a clear reading may send us to the quest giver.
"""
from collections import Counter
from dataclasses import dataclass
from enum import Enum

from .travel import FIELD_BEES, key_of, reachable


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

    def __init__(self):
        self.streak = {}
        self.blocked = {}
        self.visited = {}

    def should_visit(self, quest, now):
        g, sig = quest.giver, (quest.state, quest.title)
        before = self.visited.pop(g, None)
        if before == sig:
            self.blocked[g] = now + self.COOLDOWN
        last, n = self.streak.get(g, (None, 0))
        self.streak[g] = (sig, n + 1 if last == sig else 1)
        if quest.state not in (State.MISSING, State.COMPLETE):
            return False
        return self.streak[g][1] >= self.CONFIRM and now >= self.blocked.get(g, 0)

    def went(self, quest):
        self.visited[quest.giver] = (quest.state, quest.title)
        self.streak.pop(quest.giver, None)


COLOR_FIELDS = {
    "red": ["pepper", "rose", "strawberry", "mushroom"],
    "blue": ["pinetree", "bamboo", "blueflower"],
    "white": ["coconut", "pumpkin", "pineapple", "spider", "sunflower", "dandelion"],
}


def _serves(target, place):
    t = key_of(target)
    return t == "any" or t == place or place in COLOR_FIELDS.get(t, ())


def field_work(quests, account, blocked=()):
    """Count how many unfinished objectives each reachable field would progress."""
    todo = [o for q in quests if q.state is State.ACTIVE
            for o in q.objectives if o.action == "collect" and not o.done]
    places = [f for f in FIELD_BEES if reachable(f, account) and f not in blocked]
    named = {key_of(o.target) for o in todo}
    work = Counter()
    for o in todo:
        for f in places:
            if _serves(o.target, f):
                work[f] += 1
    # "Any pollen" alone must not make every field look like a quest field.
    if named and named <= {"any"}:
        return Counter()
    return work


def next_field(quests, account, current=None, default="sunflower", blocked=()):
    """Stay until everything this field can progress is done, then take the busiest one."""
    work = field_work(quests, account, blocked)
    if current and work[key_of(current)]:
        return key_of(current)
    if work:
        return max(work, key=lambda f: (work[f], FIELD_BEES[f]))
    default = key_of(default)
    if reachable(default, account) and default not in blocked:
        return default
    return next(f for f in FIELD_BEES if reachable(f, account) and f not in blocked)
