"""Built on crops of the live game."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from honeyloop import vision

HERE = Path(__file__).parent
REAL = cv2.imread(str(HERE / "pollen_bar.png"))  # cropped from the live game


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


def test_gifted_bees_are_never_taken_for_normal():
    part = cv2.imread(str(HERE / "hive_view.jpg"))
    image = np.zeros((1009, 1920, 3), np.uint8)
    image[125:995, 685:1236] = part
    gifted = {0, 2, 3, 4, 7, 9, 11, 12, 13, 14, 18, 20, 22, 25}  # looked up by hand
    found = {i for i in range(41) if vision.gifted(image, i) is not False}  # unsure = protected
    assert gifted <= found and found - gifted == {5, 36}  # in shadow, and a yellow face
    assert vision.gifted((image * .6).astype(np.uint8), 0) is None  # too dark to be sure


def test_royal_jelly_icon():
    image = np.zeros((1009, 1920, 3), np.uint8)
    image[240:665, 800:1120] = cv2.imread(str(HERE / "bee_window.png"))
    x, y = vision.royal_jelly(image)
    assert abs(x - 1033) < 6 and abs(y - 539) < 6  # not the Star Jelly beside it
    image[520:566, 1010:1056] = 0
    assert vision.royal_jelly(image) is None


def test_disconnected_box():
    image = np.full((1009, 1920, 3), 90, np.uint8)
    assert not vision.disconnected(image)
    t = vision.template("bm_disconnected")[0]
    image[440:440 + t.shape[0], 910:910 + t.shape[1]] = t
    assert vision.disconnected(image)


def test_faces_the_last_hive_which_has_no_wall_on_its_left():
    strips = cv2.imread(str(HERE / "hive6_turns.png")).reshape(4, 90, 480, 3)
    scores, last = [], []
    for s in strips:
        image = np.zeros((1009, 1920, 3), np.uint8)
        image[100:460] = cv2.resize(s, (1920, 360))
        scores.append(vision.facing_own_hive(image))
        last.append(vision.last_hive(image))
    assert np.argmax(scores) == 0 and scores[0] > 0.16 > max(scores[1:])
    assert last == [True, False, False, False]


def test_a_health_bar_with_its_number_inside():
    image = np.zeros((900, 1600, 3), np.uint8)
    image[400:440, 700:970] = (68, 231, 31)
    cv2.putText(image, "HP: 115", (775, 431), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 5)
    (x, y, left), = vision.health_bars(image)
    assert abs(x - 835) < 3 and abs(y - 420) < 3 and left > 0.95
    leaves = np.zeros((900, 1600, 3), np.uint8)  # a loose heap of the same colour isn't a bar
    leaves[400:440:2, 700:970] = leaves[400:440, 700:970:4] = (68, 231, 31)
    assert not vision.health_bars(leaves)
