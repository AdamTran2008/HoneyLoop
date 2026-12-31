"""Reconnecting, hopping, hatching and Discord control, without Roblox or Discord."""
import json
import threading

import pytest

from honeyloop import discord, hive, remote, server, stats
from honeyloop.jobs import JOBS
from honeyloop.server import Lost
from tests.test_engine import FakeGame, engine

HOOK = "https://discord.com/api/webhooks/123/abc"
TOKEN = "x" * 24 + "." + "y" * 6 + "." + "z" * 30


# --- servers -------------------------------------------------------------------------
def test_links():
    code = "ab" * 16
    assert server.link() == "roblox://placeID=1537690962"
    assert server.link(f"https://www.roblox.com/games/1537690962/x?privateServerLinkCode={code}").endswith(f"&linkcode={code}")
    assert server.link(f"https://www.roblox.com/share?code={code}&type=Server") == \
        f"roblox://navigation/share_links?code={code}&type=Server"
    assert server.link("nonsense & calc.exe") == server.link()
    assert server.link(server="id-1").endswith("&gameInstanceId=id-1")


def test_only_new_servers_with_room():
    data = {"data": [{"id": "a", "playing": 6, "maxPlayers": 6}, {"id": "b", "playing": 2, "maxPlayers": 6},
                     {"id": "c", "playing": 1, "maxPlayers": 6}]}
    assert server.others({"b"}, lambda: data) == ["c"]

    def offline():
        raise OSError
    assert server.others((), offline) == [] and server.others((), lambda: {"errors": []}) == []


def test_join_tries_again_and_falls_back_to_a_public_server(monkeypatch):
    urls, results = [], [None] * 6 + [77]
    monkeypatch.setattr(server, "open_link", urls.append)
    monkeypatch.setattr(server, "wait_until_in", lambda *a: results.pop(0))
    monkeypatch.setattr(server, "stuck", lambda g: False)
    monkeypatch.setattr(server, "in_game", lambda g: False)
    monkeypatch.setattr(server.window, "find", lambda: None)

    class Never(threading.Event):
        def wait(self, _=None): return False
    private = "https://www.roblox.com/share?code=" + "a" * 32 + "&type=Server"
    assert server.join(None, Never(), private, log=lambda *_: None) == 77
    assert "share_links" in urls[0] and urls[-1] == server.link()


def test_the_old_server_is_not_taken_for_the_new_one(monkeypatch):
    screens = [22] * 6 + [None] * 3 + [22] * 4 + ["too late"]
    monkeypatch.setattr(server.window, "find", lambda: 5)
    monkeypatch.setattr(server, "kicked", lambda im: False)
    monkeypatch.setattr(server.vision, "ui_offset", lambda im: screens.pop(0))

    class Never(threading.Event):
        def wait(self, _=None): return False
    grabber = type("G", (), {"grab": lambda self, h: 1})()
    assert server.wait_until_in(grabber, Never(), leaving=True) == 5 and screens == ["too late"]


class Stopped(Exception):
    pass


def lost_game(times, rejoins=True):
    g = FakeGame(lambda _: [])
    g.present, g.joined = (lambda: True), []

    def rejoin(private="", instance=None, log=None):
        g.joined.append(instance or private)
        g.home = True
        return rejoins
    g.rejoin, frame, left = rejoin, g.frame, [times]

    def broken():
        if g.time > 60 * (len(g.joined) + 1) and left[0]:
            left[0] -= 1
            raise Lost("Disconnected")
        if g.time > 4000:
            raise Stopped
        return frame()
    g.frame = broken
    return g


def test_goes_on_after_disconnects():
    g = lost_game(2)
    e, said = engine(g), []
    e.notify = lambda *a: said.append(a[1])
    e.cfg["server"]["private"] = "mine"
    with pytest.raises(Stopped):
        e.run()
    assert g.joined == ["mine", "mine"] and said.count("Back in the game") == 2


def test_reconnecting_can_be_off_or_fail():
    g = lost_game(1)
    e = engine(g)
    e.cfg["server"]["reconnect"] = False
    with pytest.raises(RuntimeError, match="switched off"):
        e.run()
    assert not g.joined and not g.held
    with pytest.raises(RuntimeError, match="didn't work"):
        engine(lost_game(1, rejoins=False)).run()


def test_opens_the_game_when_it_is_closed():
    g = lost_game(0)
    g.present = lambda: False
    with pytest.raises(Stopped):
        engine(g).run()
    assert len(g.joined) == 1


def test_vic_hop_only_searches_where_it_is_night(monkeypatch):
    monkeypatch.setattr("honeyloop.engine.others", lambda seen: [s for s in "abcd" if s not in seen])
    g = lost_game(0)
    e = engine(g, bees=41)
    e.cfg["mode"].update(kind="vichop", servers=3)
    nights, tasks = iter([False, True, None]), []
    g.night_at_spawn = lambda: next(nights)
    e.do = tasks.append
    assert e.hop_due() is JOBS["vicious"]
    e.hop(e.hop_due())
    assert g.joined == ["d", "c", "b"] and len(tasks) == 1 and len(tasks[0].stops) == 6
    assert e.hop_due() is None  # farm for a while first
    monkeypatch.setattr("honeyloop.engine.others", lambda seen: [])  # the list was refused
    g.night_at_spawn = lambda: False
    e.hop(JOBS["vicious"])
    assert len(g.joined) == 6 and len(tasks) == 1
    e.cfg["mode"]["kind"] = "farm"
    e.hop_at = float("-inf")
    assert e.hop_due() is None


def test_alt_follows_the_main_account():
    e = engine(FakeGame(lambda _: []), bees=5)
    e.cfg["mode"].update(kind="alt", fallback="Clover")
    assert e.alt_field() == "clover"
    e.leader = lambda: "Mushroom"
    assert e.alt_field() == "mushroom"
    e.leader = lambda: "Pepper"  # needs 35 bees
    assert e.alt_field() == "clover"


# --- hatching ------------------------------------------------------------------------
def hatchery(bees, results):
    g = FakeGame(lambda _: [])
    g.used = []

    def reroll(i, old):
        assert old == e.bees_list[i]
        g.used.append(i)
        return results.pop(0)
    g.read_hive, g.reroll = (lambda n: list(bees)), reroll
    e = engine(g)
    e.cfg["hive"].update(hatch=True, color="blue", share=1.0, min_rarity="epic", jelly=3)
    return e, g


def test_hatching_is_off_at_first():
    e, g = hatchery([hive.Bee("Rad")], [])
    e.cfg["hive"]["hatch"] = engine(g).cfg["hive"]["hatch"]
    e.hatch()
    assert not g.used


def test_hatches_the_worst_bee_until_it_fits_and_keeps_to_the_limit():
    bees = [hive.Bee("Diamond"), hive.Bee("Rad"), hive.Bee("Shy", True), hive.Bee("Vector"), hive.Bee("?")]
    e, g = hatchery(bees, [hive.Bee("Rage"), hive.Bee("Bubble")])
    e.hatch()
    assert g.used == [1, 1] and not e.hatching  # done: what is left is protected
    e, g = hatchery(bees, [hive.Bee("Rage")] * 9)
    e.hatch()
    assert len(g.used) == 3 and e.hatching


def test_hatching_stops_at_the_first_surprise():
    for surprise in ("expected Rad but saw Shy", hive.Bee("?")):
        e, g = hatchery([hive.Bee("Rad"), hive.Bee("Fire")], [surprise])
        e.hatch()
        e.hive_at = None
        e.hatch()
        assert g.used == [0]


def test_bee_names_are_checked_against_their_rarity():
    assert hive.parse(["X", "Carpenter Bee (Lvl 9", "Legendary"], False) == hive.Bee("Carpenter")
    assert hive.parse(["Bucko Bee (Lvl 9)", "X", "BlueEpic"], True) == hive.Bee("Bucko", True)
    assert hive.parse(["Shy Bee (Lvl 9)", "Rare"], False).name == "?"
    assert hive.parse([], False).name == "?" and hive.protected(hive.Bee("?"))


# --- graphics ------------------------------------------------------------------------
def test_graphics(tmp_path):
    f = tmp_path / "s.xml"
    for text, level in (('<token name="SavedQualityLevel">10</token>', 10),
                        ('<token name="SavedQualityLevel">0</token>', 0), ("", None)):
        f.write_text(text)
        assert stats.graphics(f) == level and stats.graphics_note(level)
    assert stats.graphics(tmp_path / "none") is None


# --- control from Discord ------------------------------------------------------------
NOW = 1_800_000_000


def message(n, text="", author="1", age=0, **more):
    snowflake = (int((NOW - age) * 1000) - 1420070400000 << 22) + n
    return {"id": str(snowflake), "content": text, "author": {"id": author}, **more}


def control(old, new):
    pages, done, heard = [old, new], [], []

    def get(path, token=None, url=None):
        if url:
            return {"channel_id": "9"}
        if "applications" in path:
            return {"owner": {"id": "1"}, "team": None}
        return pages.pop(0) if pages else []
    r = remote.Remote(lambda: HOOK, lambda: TOKEN, done.append, lambda *a: heard.append(a), get, lambda: NOW)
    return r, done, heard


def test_only_the_owner_and_only_new_commands():
    r, done, heard = control([message(1, "!stop", age=50)], [
        message(5, "!status"), message(4, "!stop", author="2"), message(6, "!Pause "),
        message(7, "hello"), message(8, "!format c:"), message(9, "!stop", webhook_id="3")])
    r.look()
    assert done == ["status", "pause"] and heard[0][0]
    r.look()
    assert len(done) == 2


def test_missing_text_permission_is_explained():
    r, done, _ = control([], [message(5, "")])
    with pytest.raises(remote.Refused, match="Message Content"):
        r.look()


def test_main_accounts_field():
    def field(n, name, age, **more):
        return message(n, embeds=[{"title": f"Field: {name}"}], age=age, **more)
    msgs = [field(1, "clover", 600, webhook_id="3"), field(2, "rose", 60, webhook_id="3"), field(3, "pepper", 5)]
    assert remote.leader_field(msgs, NOW) == "rose"  # the last one was typed by a person
    assert remote.leader_field(msgs[:1], NOW + 9999) is None


def test_token_is_kept_beside_the_link(tmp_path):
    f = tmp_path / "discord.json"
    d = discord.Discord({}, file=f)
    d.link = HOOK
    assert not d.use_bot("hello") and d.use_bot(f" {TOKEN} ")
    assert json.loads(f.read_text()) == {"webhook": HOOK, "token": TOKEN}
    assert discord.Discord({}, file=f).token == TOKEN
    d.disconnect()
    assert not f.exists()


def test_signed_out_ends_it_with_a_clear_message(monkeypatch):
    import cv2
    from pathlib import Path
    here = Path(__file__).parent
    assert server.signed_out(cv2.imread(str(here / "signed_out.png")))
    assert not server.signed_out(cv2.imread(str(here / "hive_view.jpg")))
    g = lost_game(1)

    def rejoin(*a, **k):
        raise server.SignedOut
    g.rejoin = rejoin
    with pytest.raises(RuntimeError, match="Sign in to Roblox"):
        engine(g).run()


def test_disconnected_needs_the_words_as_well(monkeypatch):
    monkeypatch.setattr(server.vision, "disconnected", lambda im: True)
    monkeypatch.setattr(server, "middle_text", lambda im: ["736936/4105664"])
    assert not server.kicked(None)
    monkeypatch.setattr(server, "middle_text", lambda im: ["Disconnected", "(Error Code: 277)", "Reconnect"])
    assert server.kicked(None)
