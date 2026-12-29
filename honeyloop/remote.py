"""Commands from Discord, through a bot of your own. It only listens to the bot's owner, in the
one channel that the reports go to. Also how an alt hears which field the main account is in.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.request

API = "https://discord.com/api/v10"
TOKEN = re.compile(r"[\w-]{20,}\.[\w-]{5,}\.[\w-]{20,}")
HELP = ("`!status` what it is doing\n`!picture` a picture of the game\n`!start`  `!stop`  "
        "`!pause`  `!resume`\n`!help` this list")
COMMANDS = ("status", "picture", "start", "stop", "pause", "resume", "help")


class Refused(Exception):
    """A setting on Discord's side is wrong. The text says which, and never holds the token."""


def call(path, token=None, url=None):
    """GET something from Discord. None when it can't be reached right now."""
    headers = {"User-Agent": "DiscordBot (https://discord.com, 1.0)"}
    if token:
        headers["Authorization"] = f"Bot {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url or API + path, headers=headers),
                                    timeout=15) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise Refused("Discord doesn't accept this bot token") from None
        if e.code in (403, 404):
            raise Refused("The bot can't read the channel. Invite it to your server and let it "
                          "see the channel and its message history") from None
        return None
    except (OSError, ValueError):
        return None


def sent_at(message):
    return ((int(message["id"]) >> 22) + 1420070400000) / 1000


def leader_field(messages, now, fresh=45 * 60):
    """The newest "Field: ..." that a main account's HoneyLoop reported, if it isn't old."""
    for m in sorted(messages, key=lambda m: int(m["id"]), reverse=True):
        for e in m.get("embeds", ()) if m.get("webhook_id") else ():
            title = e.get("title") or ""
            if title.startswith("Field: ") and now - sent_at(m) < fresh:
                return title[7:].strip()
    return None


class Remote:
    EVERY = 4

    def __init__(self, webhook, token, act, changed=lambda ok, text: None, get=call, now=time.time):
        """act(command) runs one of COMMANDS. webhook and token are functions, so a new link
        or token counts at once. Both callbacks come from this thread."""
        self.webhook, self.token, self.act, self.changed = webhook, token, act, changed
        self.get, self.now = get, now
        self.closed = threading.Event()
        self.using = self.owner = self.channel = self.last = None
        self.heard = []

    def start(self):
        threading.Thread(target=self._work, daemon=True).start()
        return self

    def _work(self):
        said = None
        while not self.closed.wait(self.EVERY):
            try:
                self.look()
                said = None
            except Refused as e:
                if str(e) != said:
                    self.changed(False, str(e))
                said = str(e)
                self.using = None
                self.closed.wait(60)
            except Exception as e:  # a strange answer must not end the remote control
                if type(e).__name__ != said:
                    self.changed(False, f"Discord control: {type(e).__name__}")
                said = type(e).__name__

    def connect(self, link, token):
        """Who owns the bot, and which channel do the reports go to?"""
        app = self.get("/oauth2/applications/@me", token)
        hook = self.get("", url=link)
        if not app or not hook:
            return False
        team = app.get("team") or {}
        self.owner = team.get("owner_user_id") or app["owner"]["id"]
        self.channel = hook["channel_id"]
        old = self.get(f"/channels/{self.channel}/messages?limit=50", token)
        if old is None:
            return False
        # What was asked before now is not carried out.
        self.last = max((int(m["id"]) for m in old), default=0)
        self.heard = [m for m in old if m.get("webhook_id")]
        self.using = (link, token)
        self.changed(True, "Discord control is on. Type !help in the channel")
        return True

    def look(self):
        link, token = self.webhook(), self.token()
        if not link or not token:
            self.using = None
            return
        if self.using != (link, token) and not self.connect(link, token):
            return
        new = self.get(f"/channels/{self.channel}/messages?limit=50&after={self.last}", token) or []
        for m in sorted(new, key=lambda m: int(m["id"])):
            self.last = max(self.last, int(m["id"]))
            if m.get("webhook_id"):
                self.heard = self.heard[-49:] + [m]
            elif m["author"]["id"] == self.owner:
                self.command(m)

    def command(self, message):
        text = message.get("content", "").strip().lower()
        if not text and not message.get("attachments") and not message.get("embeds"):
            raise Refused("The bot sees your messages but not their text. Switch on Message Content "
                          "Intent for it, on the Bot page of Discord's developer site")
        if text.startswith("!") and text[1:].strip() in COMMANDS and self.now() - sent_at(message) < 300:
            self.act(text[1:].strip())

    def leader(self):
        return leader_field(self.heard, self.now())
