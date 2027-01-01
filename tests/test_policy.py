import ctypes

import cv2
import numpy as np
import pytest

from honeyloop import keys
from honeyloop.config import load, save
from honeyloop.policy import Detection, Gatherer, direction, keys_for
from training import label, train

W, H = 1000, 1000
CFG = dict(player_x=0.5, player_y=0.5, reach=0.04, leash_studs=40, give_up=3.0, roam_step=0.5)
PRI = {"token": 1.0, "token_link": 3.0, "sprinkler": 0.0}


def tok(x, y, name="token", conf=0.9):
    return Detection(name, conf, x, y)


@pytest.mark.parametrize("dx,dy,want", [
    (1, 0, {"d"}), (-1, 0, {"a"}), (0, -1, {"w"}), (0, 1, {"s"}),
    (1, 1, {"d", "s"}), (-1, -1, {"a", "w"}), (-1, -0.01, {"a"}), (1, -1, {"d", "w"})])
def test_directions(dx, dy, want):
    assert set(keys_for(dx, dy)) == want


def test_nearest_wins_and_priority_beats_distance():
    g = Gatherer(CFG, PRI)
    g.step([tok(700, 500), tok(100, 500)], W, H)
    assert g.target.x == 700
    g = Gatherer(CFG, PRI)
    g.step([tok(700, 500), tok(250, 500, "token_link")], W, H)
    assert g.target.name == "token_link"


def test_ignores_zero_priority_and_collected():
    g = Gatherer(CFG, PRI)
    g.step([tok(700, 500, "sprinkler"), tok(510, 500)], W, H)
    assert g.target is None


def test_sticks_to_target():
    g = Gatherer(CFG, PRI)
    g.step([tok(700, 500)], W, H)
    g.step([tok(705, 500), tok(310, 500)], W, H)
    assert g.target.x == 705


def test_leash_blocks_outward_and_allows_return():
    g = Gatherer(CFG, PRI)
    g.moved(("d",), 2.5, 20)
    assert g.step([tok(800, 500)], W, H) == ("a",)
    assert g.target is None
    g.step([tok(200, 500)], W, H)
    assert g.target.x == 200


def test_haste_counts_towards_the_leash():
    g = Gatherer(CFG, PRI)
    g.moved(("d",), 1.3, 20)
    g.step([tok(800, 500)], W, H)
    assert g.target.x == 800
    g.moved(("d",), 1.0, 32)  # x6 haste
    assert g.step([tok(800, 500)], W, H) == ("a",)


def test_gives_up_on_a_token_it_never_reaches():
    g = Gatherer(CFG, PRI)
    seen = []
    for i in range(50):  # pushing against a wall: the token never comes closer
        keys = g.step([tok(560, 500)], W, H)
        seen.append(g.target is not None)
        g.moved(keys, 0.1, 5)
    assert seen[0] and False in seen and True in seen[seen.index(False):]


def test_retraces_its_path_when_it_left_the_field():
    g = Gatherer(CFG, PRI)
    for keys in [("d",)] * 5 + [("d", "s")] * 4 + [("s",)] * 6:
        g.moved(keys, 0.1, 30)
    g.returning = True
    seen = []
    for _ in range(40):
        if not g.path:
            break
        keys = g.step([tok(700, 700)], W, H)  # tokens are ignored on the way back
        seen.append(keys)
        g.moved(keys, 0.1, 30)
    assert seen[0] == ("w",) and seen[-1] == ("a",) and ("a", "w") in seen
    assert abs(g.pos[0]) < 3.1 and abs(g.pos[1]) < 3.1


def test_sendinput_struct_size():
    assert ctypes.sizeof(keys.Input) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)


def test_label_round_trip(tmp_path):
    f = tmp_path / "a.txt"
    label.write(f, [(2, 10, 20, 50, 80)], 200, 100)
    assert label.read(f, 200, 100)[0] == pytest.approx((2, 10, 20, 50, 80), abs=1e-3)


def test_split_never_shares_a_session(tmp_path):
    for s in "abc":
        (tmp_path / s).mkdir()
        for i in range(4):
            (tmp_path / s / f"{i}.jpg").touch()
            (tmp_path / s / f"{i}.txt").touch()
    (tmp_path / "a" / "unlabelled.jpg").touch()
    tr, va = train.split(tmp_path)
    assert len(tr) == 8 and len(va) == 4
    assert not {p.parent for p in tr} & {p.parent for p in va}


def test_settings_override_defaults(tmp_path):
    f = tmp_path / "settings.json"
    cfg = load(settings=None)
    from honeyloop.kinds import GROUPS
    assert set(cfg["priority"]) == set(cfg["classes"]) | set(GROUPS)
    cfg["account"]["bees"] = 27
    save(cfg, settings=f)
    assert load(settings=f)["account"]["bees"] == 27


def test_every_quest_giver_has_a_route():
    from honeyloop import travel
    from honeyloop.quests import GIVERS
    for cannon in (False, True):
        account = travel.Account(41, 2, 28.0, cannon)
        for giver in GIVERS:
            if giver in ("bucko", "riley") and not cannon:
                continue
            assert travel.plan("gtq", giver, account), giver
    # Our own routes never use the cannon, whatever the setting says.
    assert ["cannon"] not in travel.plan("gtq", "science", travel.Account(41, 2, 28.0, True))


def test_rare_drops_then_links_then_the_rest():
    pri = load(settings=None)["priority"]
    order = [tok(800, 500, "rare"), tok(290, 500, "link"), tok(500, 340, "boost"), tok(500, 650, "common")]
    seen = []
    while order:
        g = Gatherer(CFG, pri)
        g.step(order, W, H)
        seen.append(g.target.name)
        order.remove(g.target)
    assert seen == ["rare", "link", "boost", "common"]


def test_a_heap_of_tokens_beats_a_single_one():
    g = Gatherer(CFG, PRI)
    g.step([tok(690, 500), tok(300, 500), tok(290, 530), tok(270, 480)], W, H)
    assert g.target.x < 500


def test_a_changing_answer_does_not_make_it_turn_around():
    g = Gatherer(CFG, load(settings=None)["priority"])
    g.step([tok(700, 500, "common"), tok(290, 500, "common")], W, H)
    first = g.target.x
    g.step([tok(700, 500, "token"), tok(290, 500, "ability")], W, H)
    assert g.target.x == first


def test_cut_stays_square_at_the_edge():
    import numpy as np
    from honeyloop.kinds import SIZE, cut
    img = np.zeros((300, 400, 3), np.uint8)
    for box in ((-5, -5, 40, 60), (380, 280, 420, 320), (100, 100, 160, 150)):
        assert cut(img, box).shape == (SIZE, SIZE, 3)


def test_keys_go_up_when_a_decision_takes_too_long(monkeypatch):
    import time
    from honeyloop.keys import Controller
    c, sent = Controller(), []
    monkeypatch.setattr(c, "_key", lambda name, up: sent.append((name, up)))
    c.let_go_after(0.15)
    c.hold({"w"})
    time.sleep(0.05)
    c.hold({"w"})
    assert c.held == {"w"}
    time.sleep(0.4)
    assert not c.held and sent == [("w", False), ("w", True)]
    c.let_go_after(None)
    c.hold({"w"})
    time.sleep(0.3)
    assert c.held == {"w"}


def test_the_sorter_always_gets_batches_of_one_size():
    from honeyloop.kinds import GROUPS, SIZE, Sorter
    import numpy as np
    import torch
    s, sizes = Sorter.__new__(Sorter), []

    def net(x):
        sizes.append(len(x))
        return torch.zeros(len(x), len(GROUPS))
    s.net, s.device = net, "cpu"
    for n in (1, 7, 16, 17, 40):
        assert len(s.scores([np.zeros((SIZE, SIZE, 3), np.uint8)] * n)) == n
    assert set(sizes) == {Sorter.BATCH}


def field_picture(dx=0, dy=0, picked=False):
    """A field with red and white flowers on a white path, seen from (dx, dy) pixels off its middle."""
    import numpy as np
    p = np.full((1008, 1920, 3), 225, np.uint8)
    x0, x1, y0, y1 = 560 - dx, 1360 - dx, 380 - dy, 800 - dy
    p[max(0, y0):y1, max(0, x0):x1] = (60, 150, 60)
    for x in range(max(0, x0), x1 - 20, 48):
        for y in range(max(0, y0), y1 - 20, 40):
            p[y:y + 14, x:x + 14] = (40, 40, 220) if (x + y) // 8 % 2 else (240, 240, 240)
    if picked:
        p[480 - dy:700 - dy, 800 - dx:1120 - dx] = 225
    return p


def test_sees_where_the_field_is():
    from honeyloop.ground import Ground
    g = Ground(field_picture())
    assert g.here and g.way_back() is None and g.on_field(960, 560) and not g.on_field(300, 560)
    x, y = g.look(field_picture(150, 60), (0, 0))
    assert 8 < x < 16 and 3 < y < 11  # studs to the right and towards the camera
    g.look(field_picture(picked=True), (0, 0))  # picked flowers are white like the path
    assert g.here and g.on_field(960, 560)
    for _ in range(2):
        g.look(field_picture(620), (0, 0))
    assert not g.here and g.way_back()[0] < 0  # we walked off to the right: go left


def test_ignores_tokens_beside_the_field():
    from honeyloop.ground import Ground
    g = Gatherer(CFG, {"rare": 6, "token": 1})
    g.ground = Ground(field_picture())
    assert g.step([Detection("rare", .9, 300, 560)], 1920, 1008) and g.target is None
    g.step([Detection("rare", .9, 300, 560), Detection("token", .9, 1100, 560)], 1920, 1008)
    assert g.target.name == "token"


def test_stands_still_in_fog():
    import numpy as np
    from honeyloop.ground import Ground
    g = Gatherer(CFG, {"rare": 6})
    g.ground = Ground(field_picture())
    assert g.step([], 1920, 1008)
    fog = np.full((1008, 1920, 3), 128, np.uint8)
    for _ in range(2):
        g.look(fog)
    assert g.step([Detection("rare", .9, 1100, 560)], 1920, 1008) == ()
    g.look(field_picture())
    assert g.step([], 1920, 1008)  # and on again once it can see


def test_never_steps_over_the_edge_of_the_field():
    from honeyloop.ground import Ground
    g = Gatherer(CFG, {"token": 1})
    g.ground = Ground(field_picture())
    assert g.ground.fence(("w", "a")) == ("w", "a") and g.ground.fence(("s", "d")) == ("s", "d")
    g.look(field_picture(0, 225))  # at the near edge
    assert g.ground.here and g.ground.fence(("s", "d")) == ("d",) and g.ground.fence(("w",)) == ("w",)
    g.look(field_picture(330, 0))  # at the right edge
    assert g.ground.here and g.ground.fence(("s", "d")) == ("s",)


def test_goes_back_when_too_far_from_the_middle():
    g = Gatherer(CFG, {"token": 1, "rare": 6})
    beside = [Detection("token", .9, 1300, 560)]
    assert g.step(beside, 1920, 1008) == ("d",)
    g.pos = (0.0, CFG["leash_studs"] * 1.5)
    assert g.step(beside, 1920, 1008) == ("w",)
    g.pos = (0.0, CFG["leash_studs"] * 0.8)
    assert g.step(beside, 1920, 1008) == ("w",)  # keeps going, no dithering
    assert g.step([Detection("rare", .9, 1300, 560)], 1920, 1008) == ("d",)
    g.pos = (0.0, 0.0)
    assert g.step(beside, 1920, 1008) == ("d",)


def test_a_neighbour_across_the_path_never_becomes_part_of_the_field():
    import cv2
    import numpy as np
    from honeyloop.ground import Ground

    def view(near_edge=900):
        image = np.full((900, 1600, 3), 235, np.uint8)  # snow
        for polygon in ([(0, 380), (180, 380), (60, 640), (0, 640)],  # the neighbour, just as green
                        [(620, 330), (1000, 330), (1330, near_edge), (330, near_edge)]):
            cv2.fillPoly(image, [np.array(polygon)], (60, 150, 40))
        return image
    g = Ground(view())
    row = g.field[9]
    assert row[14:18].all() and not row[:4].any()
    g.look(view(near_edge=560), (0.0, 0.0))  # at the front, where only a small part of it is left
    assert g.here and not g.field[:, :4].any()
    assert g.fence(("s", "a")) == ("a",)


def test_takes_a_few_steps_when_something_keeps_blocking_the_view():
    g = Gatherer({**CFG, "leash_studs": 20.0}, {}) if "CFG" in globals() else Gatherer({"leash_studs": 20.0}, {})
    assert g.peek(3) == g.peek(14) == ()  # a bee flying by
    around = [g.peek(n) for n in range(15, 35)]
    assert [around.count((k,)) for k in "wdsa"] == [2, 2, 2, 2]  # and ends where it began
    g.pos = (0.0, -30.0)
    assert g.peek(20) == ("s",)


def test_the_sides_of_the_field_tell_how_far_we_moved_sideways():
    import cv2
    import numpy as np
    from honeyloop.ground import STUD, Ground

    def view(moved=0, hidden=False):  # studs to the right, so the field moves to the left
        image = np.full((900, 1600, 3), 235, np.uint8)
        points = []
        for y, half in ((330, 200), (900, 540)):
            scale = half / 325  # 325 is half of the field where we stand
            middle = 800 - moved * STUD[0] * 900 * scale
            points += [(middle - half, y), (middle + half, y)]
        a, b, c, d = points
        cv2.fillPoly(image, [np.array([a, b, d, c], np.int32)], (60, 150, 40))
        if hidden:
            image[330:900, 800:1600] = 235  # a cloud
        return image
    g = Ground(view())
    x, _ = g.look(view(moved=10), (10.0, 0.0))
    assert 7 < x < 13
    assert g.look(view(hidden=True), (4.0, 0.0))[0] == 4.0  # half of it hidden says nothing
    assert g.look(view(moved=0), (40.0, 0.0))[0] == 40.0  # nobody jumps that far: maybe a neighbour


def test_a_narrow_path_in_front_ends_the_field():
    import cv2
    import numpy as np
    from honeyloop.ground import Ground
    image = np.full((900, 1600, 3), 235, np.uint8)  # snow
    grass = (60, 150, 40)
    cv2.rectangle(image, (300, 330), (1300, 560), grass, -1)  # our field
    cv2.rectangle(image, (300, 600), (1300, 899), grass, -1)  # another one, across a narrow path
    g = Ground(image)
    assert g.here and g.field[7:10, 10:22].all() and not g.field[13:].any()
    assert g.fence(("s", "a")) == ("a",)
    image[560:600, 300:900] = grass  # now it is only half a path, such as picked flowers
    assert Ground(image).field[13:].any()


def test_a_path_above_all_of_the_field_is_no_reason_to_stop():
    import cv2
    import numpy as np
    from honeyloop.ground import Ground
    image = np.full((900, 1600, 3), 235, np.uint8)
    cv2.rectangle(image, (300, 330), (1300, 899), (60, 150, 40), -1)
    g = Ground(image)
    for top in range(430, 640, 10):  # we walk on until the path is behind us
        moved = np.full((900, 1600, 3), 235, np.uint8)
        cv2.rectangle(moved, (300, top), (1300, 899), (60, 150, 40), -1)
        cv2.rectangle(moved, (300, top + 25), (1300, top + 60), (235, 235, 235), -1)
        x, y = g.look(moved, (0.0, 0.0))
        assert np.isfinite(x) and np.isfinite(y)


def test_never_stands_still_at_the_edge_because_of_the_fence():
    import cv2
    import numpy as np
    from honeyloop.ground import Ground
    image = np.full((900, 1600, 3), 235, np.uint8)
    cv2.rectangle(image, (300, 330), (1300, 470), (60, 150, 40), -1)  # we stand right in front of it
    g = Gatherer({"leash_studs": 20.0}, {})
    g.ground = Ground(np.full((900, 1600, 3), (60, 150, 40), np.uint8))
    for _ in range(3):
        g.ground.look(image, (0.0, 0.0))
    g.ground.here, g.ground.outside = True, 0
    for keys in (("a",), ("d",), ("s",), ("s", "d")):
        g._step = lambda *a, keys=keys: keys
        assert "w" in g.step([], 1600, 900)
    before = g.clock
    g.moved((), 0.5, 0)
    assert g.clock == before + 0.5 and g.pos == (0.0, 0.0)  # time goes by, so it gives up on a token


def test_retraces_its_steps_when_what_it_sees_is_not_the_field():
    from types import SimpleNamespace
    g = Gatherer({"leash_studs": 20.0}, {})
    g.ground = SimpleNamespace(way_back=lambda: (100.0, 0.0), outside=10, blind=False)
    g.path, g.returning = [[("s",), 20.0]], True
    assert g._step([], 1600, 900) == ("d",)  # towards the field we see
    g.ground.outside = 81
    assert g._step([], 1600, 900) == ("w",)  # that didn't help: back the way we came
    g.returning = False
    assert g._step([], 1600, 900) == ("w", "d")  # still towards it, along a fence perhaps


def test_slides_along_a_fence_between_us_and_the_field():
    from honeyloop.policy import OCTANTS, along
    left = (-300.0, 40.0)
    assert along(left, 10) == ("a",)
    assert along(left, 30) == ("s", "a") and along(left, 60) == ("w", "a")
    assert along((20.0, -200.0), 30) == ("w", "a") and along((20.0, -200.0), 60) == ("w", "d")
    assert all(set(along(w, n)) in [set(o) for o in OCTANTS]
               for w in ((300, 0), (-300, 0), (0, 300), (0, -300)) for n in (5, 30, 60))


def test_finds_the_field_again_after_glowing_things_spoilt_its_colours():
    import cv2
    import numpy as np
    from honeyloop.ground import Ground
    image = np.full((900, 1600, 3), 235, np.uint8)
    cv2.rectangle(image, (300, 330), (1300, 899), (60, 150, 40), -1)
    g = Ground(image)
    g.mix = np.roll(g.mix, 5)  # purple, from a boost that shone on the grass for a while
    g.look(image, (0.0, 0.0))
    assert g.here and not g.blind and np.allclose(g.mix, g.first, atol=0.1)


def test_comes_back_slantwise():
    g = Gatherer({"leash_studs": 20.0}, {})
    g.came_back(("w", "a"))
    assert g.pos[0] > 9 and g.pos[1] > 9 and g.homing  # at the near right corner
    g.came_back(("d",))
    assert g.pos == (-14.0, 0.0)


def scene(x, y):
    """A picture of uneven ground, seen from (x, y)."""
    rng = np.random.default_rng(1)
    world = cv2.resize(rng.integers(0, 255, (60, 60, 3), np.uint8), (1200, 1200))
    return world[300 + int(y):660 + int(y), 200 + int(x):840 + int(x)].copy()


def walk(g, seconds, wall, x=0.0, y=0.0):
    """Lets it walk with a wall all along y = 0 that ends at x = `wall`."""
    used = []
    for n in range(int(seconds * 10)):
        keys = g.step([], W, H)
        dx, dy = direction(keys)
        g.moved(keys, 0.1, 28)
        x += dx * 2.8
        y += dy * 2.8 if y + dy * 2.8 >= 0 or x > wall else -y
        if n % 2:
            image = scene(x, y)
            image[:60] = n % 250  # the numbers on top keep changing
            g.stuck.look(image)
        used.append(keys)
    return x, y, used


def test_walking_against_a_post_it_finds_the_way_round():
    g = Gatherer(CFG, PRI)
    g._step = lambda *a: ("w",)  # as in Blue Flower, where it did this for nine minutes
    x, y, used = walk(g, 12, wall=12)
    assert used[:30] == [("w",)] * 30
    assert ("d",) in used and x > 12 and y < 0


def test_walking_freely_or_standing_still_is_not_being_stuck():
    g = Gatherer(CFG, PRI)
    g._step = lambda *a: ("d",)
    assert set(walk(g, 8, wall=0)[2]) == {("d",)}
    g = Gatherer(CFG, PRI)
    g._step = lambda *a: ()
    assert set(walk(g, 8, wall=0)[2]) == {()}


def test_without_pictures_it_never_says_stuck():
    g = Gatherer(CFG, PRI)
    for _ in range(100):
        g.moved(("w",), 0.1, 28)
    assert g.stuck.way_out(()) is None
