"""Discord reports, against a small web server on this computer."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from honeyloop import config, discord

LINK = "https://discord.com/api/webhooks/123/secret-Part_1"


@pytest.fixture
def server():
    got, answers = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((self.headers["Content-Type"],
                        self.rfile.read(int(self.headers["Content-Length"]))))
            code = answers.pop(0) if answers else 204
            self.send_response(code)
            if code == 429:
                self.send_header("Retry-After", "2")
            self.end_headers()

        def log_message(self, *_):
            pass
    s = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/hook", got, answers
    s.shutdown()
    s.server_close()


def make(tmp_path, **kw):
    heard = []
    d = discord.Discord(config.load(settings=None), lambda *a: heard.append(a),
                        file=tmp_path / "discord.json", sleep=lambda s: heard.append(s), **kw)
    return d, heard


def test_only_discord_links():
    assert discord.clean(f"  {LINK}/ ") == LINK
    assert discord.clean(LINK.replace("discord.com", "ptb.discord.com")) == LINK
    for bad in ("", "hello", LINK.replace("discord.com", "discord.com.evil.org"),
                LINK.replace("https", "http"), LINK + "?x=1"):
        assert discord.clean(bad) is None


def test_message_and_picture_arrive(server):
    url, got, _ = server
    assert discord.post(url, "jobs", "Hi @everyone", "there") == 0
    sent = json.loads(got[0][1])
    assert sent["embeds"][0]["title"] == "Hi @everyone" and sent["allowed_mentions"] == {"parse": []}
    assert discord.post(url, "info", "Report", "", b"\xff\xd8JPEG") == 0
    kind, data = got[1]
    parts = data.split(b"--" + kind.split("boundary=")[1].encode())
    assert len(parts) == 4 and parts[3] == b"--\r\n"
    assert parts[2].endswith(b"\r\n\r\n\xff\xd8JPEG\r\n")
    assert json.loads(parts[1].split(b"\r\n\r\n", 1)[1])["embeds"][0]["image"]


def test_answers_from_discord(server):
    url, _, answers = server
    answers += [429, 500, 404, 400]
    assert discord.post(url, "info", "a", "") == 2
    assert discord.post(url, "info", "a", "") == 10
    with pytest.raises(discord.Gone):
        discord.post(url, "info", "a", "")
    with pytest.raises(ValueError):
        discord.post(url, "info", "a", "")


def test_link_is_saved_only_after_the_test_message(tmp_path):
    waits = [5, 0]
    d, heard = make(tmp_path, send=lambda *a: waits.pop(0))
    assert d.connect(LINK)
    d.waiting.join()
    assert heard == [5, (True, "Connected to Discord")]
    assert make(tmp_path)[0].link == LINK
    d.disconnect()
    assert make(tmp_path)[0].link is None


def test_a_dead_link_is_reported_without_showing_it(tmp_path):
    def gone(*_):
        raise discord.Gone
    d, heard = make(tmp_path, send=gone)
    d.connect(LINK)
    d.waiting.join()
    assert not d.link and not d.file.exists() and heard[0][0] is False
    assert "secret" not in str(heard)


def test_choices_and_failing_pictures(tmp_path):
    sent = []

    def broken():
        raise OSError
    d, _ = make(tmp_path, send=lambda *a: sent.append(a[1:]) or 0, picture=broken)
    d.say("info", "nobody is connected")
    d.link = LINK
    d.cfg["discord"]["jobs"] = False
    d.say("jobs", "off")
    d.say("trouble", "on", picture=True)
    d.waiting.join()
    assert sent == [("trouble", "on", "", None)]


def test_no_picture_unless_the_game_is_in_front(monkeypatch):
    from honeyloop import window
    monkeypatch.setattr(window, "find", lambda: 1)
    monkeypatch.setattr(window, "focused", lambda hwnd: False)
    monkeypatch.setattr(window, "Grabber", lambda: pytest.fail("took a picture"))
    assert discord.take_picture() is None
