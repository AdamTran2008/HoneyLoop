"""The safety checks before a bee may be replaced, with pictures instead of the game."""
import numpy as np

from honeyloop import vision
from honeyloop.game import Game


def game(frames):
    g = Game.__new__(Game)
    left = list(frames)
    g.frame = lambda: left.pop(0) if len(left) > 1 else left[0]
    g.wait = lambda s: None
    return g


def pictures(monkeypatch, glows):
    """One picture for each set of glowing cells. The last one stays."""
    out = []
    for n, cells in enumerate(glows):
        image = np.zeros((1009, 1920, 3), np.uint8)
        image[400:600] = 100 + 9 * (n % 9)
        image[0, 0, 0] = n
        out.append(image)
    monkeypatch.setattr(vision, "gifted", lambda im, i: i in glows[im[0, 0, 0]] if i != 4 else None)
    return game([out[0]] + out)


def test_one_glimpse_of_a_glow_protects_the_bee(monkeypatch):
    g = pictures(monkeypatch, [{0}, {1}, set(), set()])
    assert g.normal_bees(5) == [False, False, True, True, False]  # 4 is always unsure


def test_nothing_is_normal_while_the_picture_keeps_changing(monkeypatch):
    g = pictures(monkeypatch, [set()] * 60)
    assert g.normal_bees(3) == [False] * 3
