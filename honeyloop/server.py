"""Join a Bee Swarm server: again after a disconnect, a private one, or another public one."""
import json
import random
import re
import subprocess
import time
import urllib.request

from . import vision, window

PLACE = 1537690962
LIST = f"https://games.roblox.com/v1/games/{PLACE}/servers/Public?limit=100&excludeFullGames=true"
SHARE = re.compile(r"[?&]code=([0-9a-f]{32})", re.I)
CODE = re.compile(r"privateServerLinkCode=([\w-]{8,64})", re.I)


class SignedOut(RuntimeError):
    """Only the player can fix this, so it ends the run instead of starting Roblox again and again."""

    def __init__(self):
        super().__init__("Roblox is signed out. Sign in to Roblox, then press Start again")


class Lost(Exception):
    """We are no longer in the game: disconnected, crashed or back on Roblox's home page."""


def link(private="", server=None):
    """What to hand to Roblox. private: the link you copy from a private server."""
    if server:
        return f"roblox://placeID={PLACE}&gameInstanceId={server}"
    if m := CODE.search(private):
        return f"roblox://placeID={PLACE}&linkcode={m[1]}"
    if m := SHARE.search(private):
        return f"roblox://navigation/share_links?code={m[1]}&type=Server"
    return f"roblox://placeID={PLACE}"


def program():
    """Roblox itself. Opening the link instead would let Windows ask which app to use, and
    that question would stay open all night."""
    import winreg
    command = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, r"roblox\shell\open\command")
    return re.match(r'"([^"]+)"|(\S+)', command).group(1) or command.split()[0]


def open_link(url):
    subprocess.Popen([program(), url])


def others(seen=(), fetch=None):
    """Public servers with a free place that we haven't visited, in random order."""
    if fetch is None:
        def fetch():
            request = urllib.request.Request(LIST, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=15) as r:
                return json.load(r)
    try:
        found = [s["id"] for s in fetch().get("data", [])
                 if s["id"] not in seen and s.get("playing", 0) < s.get("maxPlayers", 0)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    random.shuffle(found)
    return found


def middle_text(image):
    """The lines of text in the middle of the window."""
    global _reader
    if _reader is None:
        from .questlog import Reader
        _reader = Reader()
    h, w = image.shape[:2]
    return [line.text for line in _reader(image[h // 5:4 * h // 5, w // 4:3 * w // 4].copy() if h > 300 else image)]


def kicked(image):
    """The "Disconnected" box. Something in the game can look like its title, and leaving a good
    server costs a minute, so its words have to be there as well."""
    return vision.disconnected(image) and bool(re.search(
        "disconnect|reconnect|errorcode|connectionlost", re.sub(r"[^a-z]", "", " ".join(middle_text(image)).lower())))


def signed_out(image, words=None):
    """Roblox's first screen, with Create Account and Sign In in the middle."""
    if words is None:
        words = middle_text(image)
    words = {re.sub(r"\W", "", t).lower() for t in words}
    return "createaccount" in words and bool(words & {"signin", "login"})


_reader = None


def wait_until_in(grabber, stopped, seconds=240, leaving=False):
    """The window handle once the game has loaded, or None. leaving: we are still in another
    server, so its screen has to disappear before what we see can be the new one."""
    end, good, gone_by = time.time() + seconds, 0, time.time() + 40
    look = time.time() + 8
    while time.time() < end and not stopped.wait(0.5):
        hwnd = window.find()
        image = grabber.grab(hwnd) if hwnd else None
        if image is None:
            if hwnd:
                window.show(hwnd)
            good = 0
            continue
        if kicked(image):
            return None
        inside = vision.ui_offset(image) is not None
        if leaving:
            leaving = inside
            if inside and time.time() > gone_by:
                return None  # Roblox didn't react to the link
            continue
        if not inside and time.time() > look:  # reading takes a moment, so not every time
            look = time.time() + 10
            if signed_out(image):
                raise SignedOut
        good = good + 1 if inside else 0
        if good >= 4:
            return hwnd
    return None


def join(grabber, stopped, private="", server=None, tries=8, log=print):
    """Keep trying until we are in. Returns the window handle, or None."""
    for i in range(tries):
        if i and (i % 2 or stuck(grabber)):
            window.close(window.find())
            if stopped.wait(4):
                return None
        # A private server can be gone: use a public one for the last tries.
        url = link(private if i < tries - 3 else "", server if i == 0 else None)
        leaving = in_game(grabber)
        try:
            open_link(url)
        except OSError as e:
            log(f"Couldn't start Roblox ({type(e).__name__})")
        hwnd = wait_until_in(grabber, stopped, 60 if server and i == 0 else 240, leaving)
        if hwnd or stopped.is_set():
            return hwnd
        log(f"Not in the game yet, trying again ({i + 2} of {tries})" if i < tries - 1 else
            "Couldn't get back into the game")
        if stopped.wait(min(5 * 2 ** i, 120)):  # Roblox may be down for a while
            return None
    return None


def in_game(grabber):
    hwnd = window.find()
    image = grabber.grab(hwnd) if hwnd else None
    return image is not None and vision.ui_offset(image) is not None


def stuck(grabber):
    hwnd = window.find()
    image = grabber.grab(hwnd) if hwnd else None
    return image is not None and kicked(image)
