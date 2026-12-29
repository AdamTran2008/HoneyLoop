"""Built on crops of the live game."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from honeyloop import vision

REAL = cv2.imread(str(Path(__file__).parent / "pollen_bar.png"))  # cropped from the live game


def hud(percent=None, y=0):
    """The real bar placed in an otherwise plain 1920 wide screen, optionally refilled."""
    img = np.full((300, 1920, 3), 120, np.uint8)
    bar = REAL.copy()
    if percent is not None:
        left = 960 + vision.BAR_X - 955
        end = left + round(vision.BAR_W * percent / 100)
        color = (0x37, 0x49, 0xC4) if percent > 80 else (0x6D, 0xC7, 0x69)
        bar[25:54, left:left + vision.BAR_W] = 110
        bar[25:54, left:end] = color
    img[y:y + bar.shape[0], 955:955 + bar.shape[1]] = bar
    return img


def test_real_screenshot():
    img = hud()
    assert vision.ui_offset(img) == 22
    assert vision.backpack(img, 22) == pytest.approx(21222 / 4105664 * 100, abs=1)


@pytest.mark.parametrize("percent", [0, 1, 10, 50, 90, 95, 100])
def test_backpack(percent):
    img = hud(percent, y=8)
    assert vision.backpack(img, vision.ui_offset(img)) == pytest.approx(percent, abs=0.5)


def test_hidden_bar_is_unknown_not_empty():
    for shade in (0, 110, 255):
        img = np.full((300, 1920, 3), shade, np.uint8)
        assert vision.ui_offset(img) is None
        assert vision.backpack(img, vision.ui_offset(img)) is None


def test_free_hives_from_spawn():
    assert vision.free_hives(cv2.imread(str(Path(__file__).parent / "spawn_row.png"))) == [3, 5]
    # A claimed pad with red paint and red bees on it, seen in the live game.
    assert vision.free_hives(cv2.imread(str(Path(__file__).parent / "spawn_painted.png"))) == [4, 5]
    assert vision.free_hives(np.full((1009, 1920, 3), 120, np.uint8)) == []


def test_reader_gives_the_same_text_every_way():
    import numpy as np
    from honeyloop.questlog import Reader
    page = np.full((120, 420, 3), 255, np.uint8)
    cv2.putText(page, "Talk to Science Bear", (10, 60), 0, 1.0, (0, 0, 0), 2)
    r = Reader()
    assert "Science" in r(page)[0].text
    assert "Science" in r.later(page).result()[0].text
    assert "Science" in r.ocr(page)[0][0][1]


def test_picks_any_free_hive():
    assert vision.pick_hive([1, 4]) == 4 and vision.pick_hive([1, 4], {4}) == 1
    assert vision.pick_hive([]) == 6  # can't be seen from spawn, so just try it
    assert vision.pick_hive([5], {5, 6}) is None


def test_speed_boosts_add_up():
    from honeyloop.game import Game
    image = np.zeros((900, 1600, 3), np.uint8)
    assert vision.boosts(image, 0) == (0, 1.0)
    for name, x in (("bear_science", 200), ("oil", 300), ("smoothie", 400)):
        icon = cv2.imread(str(vision.IMG / f"boost_{name}.png"))
        image[73, x:x + icon.shape[1]] = icon[0]
    assert vision.boosts(image, 0) == (4, 1.5)
    image[73:75, 500:530] = (0x4c, 0xdb, 0xed)  # Haste+
    assert vision.boosts(image, 0) == (4, 3.0)
    g = Game.__new__(Game)
    g.speed, g.frame, g.offset_y = 28.0, lambda: image, lambda _: 0
    assert g.pace() == 96.0
    assert g.unboosted(96.0) == 28.0


def test_haste_up_to_ten():
    sheet = cv2.imread(str(vision.IMG / "haste_digits.png"))
    for n in range(2, 11):
        image = np.zeros((900, 1600, 3), np.uint8)
        image[36:74, 153:191] = 240
        image[57:72, 172:176] = 0  # stands for the x in front of the digit
        i = (n - 2) * 12
        image[57:72, 176:188] = sheet[:, i:i + 12]
        assert vision.haste(image, 0) == n


def test_boss_bar_near_and_far():
    here = Path(__file__).parent
    for name, left in (("boss_bar", 0.71), ("boss_bar_far", 0.65)):
        assert abs(vision.boss_bar(cv2.imread(str(here / f"{name}.png")))[2] - left) < 0.03
    assert vision.boss_bar(hud(50)) is None
