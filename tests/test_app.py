"""The window, without showing it or touching Roblox."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from honeyloop import app, config, discord  # noqa: E402
from honeyloop.jobs import Board  # noqa: E402
from honeyloop.ui.widgets import Toggle  # noqa: E402


@pytest.fixture(scope="module")
def qt():
    return app.make_app()


@pytest.fixture
def window(qt, monkeypatch, tmp_path):
    cfg, saved = config.load(settings=None), []
    monkeypatch.setattr(config, "save", lambda c, *a: saved.append({k: dict(v) for k, v in c.items()
                                                                    if isinstance(v, dict)}))
    monkeypatch.setattr(config, "SETUPS", tmp_path)
    monkeypatch.setattr(discord, "FILE", tmp_path / "discord.json")
    w = app.Window(cfg, Board(cfg, file=None))
    w.timer.stop()  # it listens to the real F1, F2 and F3 keys
    w.saved = saved
    yield w
    w.close()


def toggle(window, name):
    return next(t for t in window.findChildren(Toggle) if t.accessibleName() == name)


def test_choices_are_saved_at_once(window):
    toggle(window, "Wealth Clock").click()
    assert "clock" in window.saved[-1]["jobs"]["on"]
    toggle(window, "Wealth Clock: interrupt gathering").click()
    assert "clock" in window.saved[-1]["jobs"]["interrupt"]
    toggle(window, "Science Bear").click()
    assert window.saved[-1]["quests"]["givers"][-1] == "science"


def test_quest_order(window):
    window.cfg["quests"]["givers"] = ["black", "brown", "science"]
    window.move_giver(2, -1)
    assert window.saved[-1]["quests"]["givers"] == ["black", "science", "brown"]


def test_detected_numbers_are_shown_and_kept_unless_manual(window):
    window.show_stats({"move_speed": 28.0, "bees": 41, "hive_slot": 2})
    assert window.cfg["account"]["move_speed"] == 28.0
    assert window.speed_boxes["bees"].value == 41
    toggle(window, "Move speed: automatic").click()
    window.speed_boxes["move_speed"].set(33)
    window.show_stats({"move_speed": 28.0})
    assert window.cfg["account"]["move_speed"] == 33


def test_fields_planters_and_items_can_be_added_and_removed(window):
    n = len(window.cfg["plan"]["fields"])
    window.add_field()
    window.remove_field(0)
    assert len(window.cfg["plan"]["fields"]) == n
    for button in window.findChildren(app.QPushButton):
        if button.text() in ("+  Add a planter", "+  Add an item"):
            button.click()
    assert len(window.cfg["planters"]["slots"]) == len(window.cfg["hotbar"]["uses"]) == 1


def test_setups_replace_choices_in_place(window):
    jobs = window.cfg["jobs"]  # the running macro holds on to this same dictionary
    window.cfg["jobs"]["on"] = ["clock"]
    window.save_setup("Day")
    window.cfg["jobs"]["on"] = ["vicious"]
    window.load_setup("Day")
    assert window.cfg["jobs"] is jobs and jobs["on"] == ["clock"]


def test_every_page_draws(window):
    for i in range(window.pages.count()):
        page = window.pages.widget(i)
        for j in range(page.stack.count()):
            page.stack.setCurrentIndex(j)
            assert not page.grab().isNull()


def test_discord_report_says_what_was_done_and_what_is_left(window):
    from types import SimpleNamespace as NS

    from honeyloop.quests import Objective, Quest, State
    said = []
    window.discord.say = lambda *a, **k: said.append(a)
    quest = Quest("black", State.ACTIVE, "Sunny", (Objective("collect", "Sunflower", False),))
    window.engine = NS(done={"Ladybugs": 3}, quests=[quest])
    window.started = app.time.time() - 120
    window.set_status("Gathering", "sunflower")
    window.report()
    assert "Ladybugs x3" in said[0][2] and "collect Sunflower left" in said[0][2]
    window.report()
    assert "Ladybugs" not in said[1][2]  # only what is new
    window.ended("Roblox lost focus")
    assert said[2][0] == "trouble"


def test_wrong_discord_link_is_refused(window):
    window.webhook.setText("https://example.com/api/webhooks/1/abc")
    window.connect_discord()
    assert "isn't a webhook link" in window.discord_note.text() and window.discord.thread is None


def test_commands_from_discord(window):
    said = []
    window.discord.say = lambda *a, **k: said.append(a)
    window.command("stop")
    window.command("status")
    window.command("help")
    assert [s[1] for s in said] == ["It isn't running", "Ready", "Commands"]


def test_hive_is_filled_in(window):
    from honeyloop.hive import Bee
    window.show_hive([Bee("Rad"), Bee("Shy", True)])
    assert window.cfg["hive"]["bees"] == ["Rad", "Shy*"] and "Rad" in window.advice.text()


def test_a_field_is_picked_from_pictures(window):
    from honeyloop.ui.pickers import FieldPicker, Tile
    window.cfg["account"]["bees"] = 5
    window.draw_fields()
    picker = window.rings[0]
    assert isinstance(picker, FieldPicker)
    picker.open()
    tiles = {t.text(): t for t in picker.popup.findChildren(Tile)}
    assert len(tiles) == len(app.FIELDS) and not tiles["Coconut"].isEnabled()
    tiles["Clover"].click()
    assert window.saved[-1]["plan"]["fields"][0][0] == "Clover"


def test_planter_fields_and_slot(window):
    window.cfg["planters"]["slots"] = [{"slot": 5, "kind": "Candy", "fields": ["Clover", "Bamboo"]}]
    window.draw_planters()
    boxes = window.planter_cards[0].findChildren(app.FieldPicker)
    boxes[0].changed("")  # no field: the others close up
    assert window.cfg["planters"]["slots"][0]["fields"] == ["Bamboo"]
    next(b for b in window.planter_cards[0].findChildren(app.QPushButton.__mro__[1])
         if b.accessibleName() == "Planter slot 7").click()
    assert window.cfg["planters"]["slots"][0]["slot"] == 7


def test_sprinkler_and_colour_choices(window):
    from honeyloop.ui.pickers import Tile
    tiles = {t.accessibleName(): t for t in window.findChildren(Tile)}
    tiles["Sprinkler: Golden Gushers"].click()
    tiles["Hive colour: Red"].click()
    assert window.cfg["sprinkler"]["kind"] == "golden" and window.cfg["hive"]["color"] == "red"


def test_log_shows_text_as_it_is(window):
    window.add_log("Couldn't read <b>this</b>")
    assert window.log_box.toPlainText().endswith("Couldn't read <b>this</b>")


def test_honey_rises_and_settles(qt):
    from honeyloop.ui.art import Comb
    comb = Comb(188)
    comb.smooth = True
    comb.set(0.2)
    comb.set(0.8)
    assert comb.level == 0.2
    for _ in range(60):
        comb.flow(.05, False)
    assert abs(comb.level - 0.8) < 0.01


def test_every_job_has_its_own_drawing(qt):
    from honeyloop.jobs import JOBS
    from honeyloop.ui.creatures import DRAWINGS, picture
    assert set(JOBS) == set(DRAWINGS)
    images = [picture(k, 58).toImage() for k in JOBS]
    assert all(a != b for i, a in enumerate(images) for b in images[:i])


class FakeWorld:
    def __init__(self): self.state, self.cheers = {}, []
    def show_state(self, state): self.state = state
    def cheer(self, what): self.cheers.append(what)


def test_the_drawn_pages_get_the_plan_and_send_choices_back(window):
    import json
    w = window.world = FakeWorld()
    try:
        window.show_scene({"title": "Farming Clover", "kind": "field", "place": "clover", "why": "x",
                           "next": [("job", "spider", "Spider", "y")], "cheer": {"giver": "black", "title": "Q"}})
        assert w.cheers and w.state["title"] == "Farming Clover" and w.state["next"][0]["art"] == "spider"
        json.dumps(w.state)  # it travels as text
        window.world_said(["wish", "rose"])
        assert window.wish == "rose"
        window.show_scene({"title": "Farming Rose", "place": "rose"})
        assert window.wish is None
        window.world_said(["line", ["polar", "black"]])
        assert window.saved[-1]["quests"]["givers"] == ["polar", "black"]
        window.world_said(["option", "tickets", 20])
        assert window.saved[-1]["quests"]["tickets"] == 20
        window.world_said(["option", "givers", "nonsense"])
        window.world_said(["set", "account", "bees", 50])  # not one of its choices
        window.world_said(["set", "hive", "jelly", 5000])
        assert window.cfg["account"]["bees"] != 50 and window.cfg["hive"]["jelly"] != 5000
        window.world_said(["set", "planters", "slots", [{"slot": 5, "kind": "Candy", "fields": ["pinetree"]}]])
        assert window.saved[-1]["planters"]["slots"] == [{"slot": 5, "kind": "Candy", "fields": ["Pine Tree"]}]
        window.world_said(["placed", 5, "clover"])
        assert w.state["planters"]["slots"][0]["field"] == "clover"
        window.world_said(["job", "on", "clock", True])
        assert next(j for j in w.state["jobs"] if j["key"] == "clock")["on"]
        assert window.cfg["quests"]["givers"] == ["polar", "black"]
    finally:
        window.world = None


def test_the_page_is_complete_and_needs_no_internet():
    from honeyloop.ui import world
    page = world.page()
    assert "__" not in page.replace("__proto__", "") and len(page) < 1_900_000  # Edge takes 2 MB
    assert "https://" not in page and "http://" not in page


def test_log_is_kept_in_a_file(window, tmp_path):
    window.log_file = tmp_path / "today.log"
    window.add_log("Claimed hive 3")
    assert window.log_file.read_text("utf-8").endswith("  Claimed hive 3\n")


def test_red_cannon_can_be_automatic_or_yours(window):
    window.set_cannon("Use it")
    assert window.cfg["account"]["red_cannon"] and not window.cfg["auto"]["red_cannon"]
    window.set_cannon("Automatic")
    assert window.cfg["auto"]["red_cannon"]


def test_telling_it_where_a_planter_stands(window):
    slot = {"slot": 5, "kind": "Candy", "fields": ["Clover"]}
    window.place_planter(slot, "rose")
    assert window.board.planted["5"]["field"] == "rose"
    window.place_planter(slot, "")
    assert not window.board.planted


@pytest.mark.parametrize("section,key,value,want", [
    ("plan", "fields", [["pinetree", 10], ["clover", 5]], [["Pine Tree", 10], ["Clover", 5]]),
    ("plan", "fields", [], None), ("plan", "fields", [["nowhere", 5]], None), ("plan", "fields", 3, None),
    ("sprinkler", "slot", 8, None), ("sprinkler", "kind", "golden", "golden"),
    ("hotbar", "uses", [{"slot": 2, "minutes": 10}], [{"slot": 2, "minutes": 10}]),
    ("hotbar", "uses", [{"slot": 2}], None), ("hive", "share", .6, .6), ("hive", "hatch", 1, None),
    ("planters", "slots", [{"slot": 4, "kind": "Gold", "fields": []}], None),
    ("server", "private", "x", None)])
def test_drawn_pages_can_only_change_sensible_things(section, key, value, want):
    from honeyloop.ui import choices
    assert choices.checked(section, key, value) == want
