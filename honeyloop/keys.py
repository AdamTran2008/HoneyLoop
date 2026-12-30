"""Keyboard and mouse output through the normal Windows SendInput API."""
import ctypes
import threading
import time
from ctypes import wintypes as w

user32 = ctypes.WinDLL("user32", use_last_error=True)
ULONG_PTR = ctypes.c_size_t
SCAN = {"w": 0x11, "a": 0x1E, "s": 0x1F, "d": 0x20, "e": 0x12, "r": 0x13,
        "esc": 0x01, "enter": 0x1C, "space": 0x39,
        "rotleft": 0x33, "rotright": 0x34, "zoomout": 0x18,  # comma, period, O
        **{str(n): n + 1 for n in range(1, 8)}}  # the hotbar
F1, F2, F3 = 0x70, 0x71, 0x72


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD),
                ("flags", w.DWORD), ("time", w.DWORD), ("extra", ULONG_PTR)]


class _Key(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", ULONG_PTR)]


class _Union(ctypes.Union):
    _fields_ = [("mi", _Mouse), ("ki", _Key)]


class Input(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _Union)]


def _send(event):
    if user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(Input)) != 1:
        raise ctypes.WinError(ctypes.get_last_error())


def pressed(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


class Controller:
    def __init__(self):
        self.held, self.mouse = set(), False
        self.lock, self.held_at, self.limit, self.watcher = threading.RLock(), 0.0, None, None

    def let_go_after(self, seconds):
        """While farming, every decision holds its keys again. If one takes longer than this, the
        keys go up, or a slow moment would walk us out of the field. None switches it off."""
        self.limit, self.held_at = seconds, time.perf_counter()
        if seconds and not self.watcher:
            self.watcher = threading.Thread(target=self._watch, daemon=True)
            self.watcher.start()

    def _watch(self):
        while True:
            time.sleep(0.05)
            with self.lock:
                if self.limit and self.held and time.perf_counter() - self.held_at > self.limit:
                    self.hold(())

    def _key(self, name, up):
        event = Input(type=1)
        event.u.ki = _Key(0, SCAN[name], 0x0008 | (0x0002 if up else 0), 0, 0)
        _send(event)

    def hold(self, names):
        """Hold exactly these keys, changing only what differs."""
        names = set(names)
        with self.lock:
            for k in self.held - names:
                self._key(k, True)
            for k in names - self.held:
                self._key(k, False)
            self.held = names
            self.held_at = time.perf_counter()

    def repeat(self):
        """Press the held walking keys again, as a real keyboard does. The game can miss a
        press when it stutters, and then a whole leg of the route would go the wrong way."""
        for k in self.held & {"w", "a", "s", "d"}:
            self._key(k, False)

    def swing(self, down):
        if down != self.mouse:
            event = Input(type=0)
            event.u.mi = _Mouse(0, 0, 0, 0x0002 if down else 0x0004, 0, 0)
            _send(event)
            self.mouse = down

    def _mouse(self, flags, x=0, y=0, data=0):
        event = Input(type=0)
        event.u.mi = _Mouse(x, y, data & 0xFFFFFFFF, flags, 0, 0)
        _send(event)

    def move(self, x, y):
        """Glide there. Roblox ignores clicks after the cursor simply teleports."""
        p = w.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        steps = 10
        for i in range(1, steps + 1):
            cx, cy = p.x + (x - p.x) * i / steps, p.y + (y - p.y) * i / steps
            self._mouse(0x8001, round(cx * 65535 / (width - 1)), round(cy * 65535 / (height - 1)))
            time.sleep(0.012)

    def click(self):
        self._mouse(0x0002)
        time.sleep(0.06)  # Roblox misses a press and release within one frame
        self._mouse(0x0004)

    def wheel(self, notches):
        self._mouse(0x0800, data=notches * 120)

    def release(self):
        self.hold(())
        self.swing(False)
