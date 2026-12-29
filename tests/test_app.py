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
