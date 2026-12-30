import ctypes

import pytest

from honeyloop import keys
from honeyloop.config import load, save
from honeyloop.policy import Detection, Gatherer, keys_for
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
