"""Playing memory match: remember every card, take known pairs, otherwise look at new ones."""
import numpy as np


def alike(a, b):
    """Two pictures of cards show the same item. The game draws them pixel for pixel alike."""
    return a.shape == b.shape and float(np.abs(a.astype(int) - b.astype(int)).mean()) < 8


class Memory:
    def __init__(self, tiles):
        self.tiles, self.seen, self.gone = tiles, {}, set()
        self.first = None
        self.turns = self.pairs = 0

    def _partner(self, i):
        return next((j for j, card in self.seen.items()
                     if j != i and j not in self.gone and alike(card, self.seen[i])), None)

    def choose(self):
        """The card to turn next, or None when every pair is taken."""
        left = [i for i in range(self.tiles) if i not in self.gone]
        if not left:
            return None
        if self.first is not None:
            twin = self._partner(self.first)
            if twin is not None:
                return twin
        else:
            known = next((i for i in left if i in self.seen and self._partner(i) is not None), None)
            if known is not None:
                return known
        fresh = [i for i in left if i not in self.seen]
        return fresh[0] if fresh else next((i for i in left if i != self.first), None)

    def show(self, i, picture):
        """Tell it what the turned card shows. Returns "first" or "second" of the turn."""
        self.seen[i] = picture
        if self.first is None:
            self.first = i
            return "first"
        if self._partner(i) == self.first:
            self.gone |= {i, self.first}
            self.pairs += 1
        self.first, self.turns = None, self.turns + 1
        return "second"
