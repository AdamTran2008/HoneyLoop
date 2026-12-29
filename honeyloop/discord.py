"""Reports to a Discord channel through a webhook. Sends only, and never holds up the macro.

Whoever has the webhook link can post in the channel, so it stays out of the settings, the
saved setups, the log and every error message.
"""
import json
import queue
import re
import threading
import time
import urllib.error
import urllib.request
import uuid

from . import config, remote

FILE = config.ROOT / "discord.json"
LINK = re.compile(r"https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/(\d+)/([\w-]+)/?")
COLORS = {"info": 0xF5B82E, "jobs": 0x4C8DFF, "quests": 0x3FBF7F, "trouble": 0xE5484D,
          "field": 0x8A8F9C}


class Gone(Exception):
    """Discord doesn't know this link (any more)."""


def clean(link):
    """The link in its normal form, or None if it isn't a Discord webhook."""
    m = LINK.fullmatch(link.strip())
    return f"https://discord.com/api/webhooks/{m[1]}/{m[2]}" if m else None


def body(kind, title, text, picture=None):
    """(content type, bytes) of one message."""
    embed = {"title": title[:250], "description": text[:4000], "color": COLORS[kind]}
    if picture:
        embed["image"] = {"url": "attachment://game.jpg"}
    # Nothing read from the screen may ever ping people.
    data = json.dumps({"username": "HoneyLoop", "embeds": [embed],
                       "allowed_mentions": {"parse": []}}).encode()
    if not picture:
        return "application/json", data
    mark = uuid.uuid4().hex
    head = f'--{mark}\r\nContent-Disposition: form-data; name='
    return f"multipart/form-data; boundary={mark}", b"".join((
        f'{head}"payload_json"\r\nContent-Type: application/json\r\n\r\n'.encode(), data, b"\r\n",
        f'{head}"files[0]"; filename="game.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode(),
        picture, f"\r\n--{mark}--\r\n".encode()))


def post(link, kind, title, text, picture=None):
    """Returns the seconds to wait before trying again, 0 if it was sent."""
    content_type, data = body(kind, title, text, picture)
    request = urllib.request.Request(link, data, {
        "Content-Type": content_type, "User-Agent": "webhook-client/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=15):
            return 0
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            raise Gone from None
        if e.code == 429:
            try:
                return min(max(float(e.headers.get("Retry-After") or 5), 1), 60)
            except ValueError:
                return 5
        if e.code < 500:
            raise ValueError(f"Discord refused the message ({e.code})") from None
    except OSError:  # no internet, or too slow
        pass
    return 10


def take_picture():
    """The game as JPEG. None unless Roblox is in front: another window may be private."""
    import cv2

    from . import vision, window
    hwnd = window.find()
    if not window.focused(hwnd):
        return None
    grabber = window.Grabber()
    try:
        image = grabber.grab(hwnd)
    finally:
        grabber.sct.close()
    if image is None or not window.focused(hwnd) or vision.ui_offset(image) is None:
        return None  # not in the game: Roblox's home page shows your friends' names
    if image.shape[1] > 1280:
        image = cv2.resize(image, (1280, image.shape[0] * 1280 // image.shape[1]),
                           interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return data.tobytes() if ok else None


class Discord:
    TRIES = 4

    def __init__(self, cfg, changed=lambda ok, text: None, file=None, send=None,
                 picture=None, sleep=time.sleep):
        """`changed` hears about the connection. It is called from the sending thread."""
        self.cfg, self.changed, self.file = cfg, changed, file or FILE
        self.send, self.picture, self.sleep = send or post, picture or take_picture, sleep
        saved = config._read(self.file)
        self.link, self.token = clean(str(saved.get("webhook", ""))), str(saved.get("token", "")) or None
        self.waiting = queue.Queue(maxsize=50)
        self.thread = None

    def connect(self, link):
        """Sends a test message, and remembers the link only if that arrives."""
        link = clean(link)
        if link is None:
            return False
        self._add((link, "info", "HoneyLoop is connected",
                   "Reports will appear in this channel.", False, True))
        return True

    def disconnect(self):
        self.link = self.token = None
        self.file.unlink(missing_ok=True)

    def use_bot(self, token):
        """Remember the bot that commands come through. False if this isn't a bot token."""
        token = token.strip()
        if not remote.TOKEN.fullmatch(token):
            return False
        self.token = token
        self._save(self.link)
        return True

    def _save(self, link):
        config._write(self.file, {k: v for k, v in (("webhook", link), ("token", self.token)) if v})

    def say(self, kind, title, text="", picture=False):
        """kind: info, jobs, quests or trouble. All but info can be switched off."""
        choices = self.cfg["discord"]
        if self.link and choices.get(kind, True):
            self._add((self.link, kind, title, text, picture and choices["pictures"], False))

    def _add(self, item):
        try:
            self.waiting.put_nowait(item)
        except queue.Full:  # offline for a long time: old news can go
            return
        if self.thread is None:
            self.thread = threading.Thread(target=self._work, daemon=True)
            self.thread.start()

    def _work(self):
        while True:
            item = self.waiting.get()
            try:
                self._deliver(*item)
            except Exception as e:  # reports must never stop the macro, or show the link
                self.changed(False, f"Discord: couldn't send a message ({type(e).__name__})")
            finally:
                self.waiting.task_done()

    def _deliver(self, link, kind, title, text, picture, connecting):
        if not connecting and link != self.link:
            return  # disconnected in the meantime
        image = None
        if picture:
            try:
                image = self.picture()
            except Exception:  # the words matter more than the picture
                pass
        try:
            for i in range(self.TRIES):
                wait = self.send(link, kind, title, text, image)
                if not wait:
                    break
                if i < self.TRIES - 1:
                    self.sleep(wait)
            else:
                return self.changed(False, "Discord can't be reached, a message was skipped")
        except Gone:
            if link == self.link:
                self.link = None
            return self.changed(False, "Discord doesn't know this link. Make a new webhook and paste it.")
        except ValueError as e:
            return self.changed(False, str(e))
        if connecting:
            self._save(link)
            self.link = link
            self.changed(True, "Connected to Discord")

    def finish(self, seconds=3):
        """Give the last messages a moment to leave when the app closes."""
        end = time.monotonic() + seconds
        while self.waiting.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.05)
