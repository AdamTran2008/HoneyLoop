"""Find the Roblox window and grab its pixels. Never touches the game process."""
import ctypes
from ctypes import wintypes as w

import mss
import numpy as np

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.SetProcessDPIAware()  # otherwise coordinates are wrong when Windows scaling != 100%

ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
user32.EnumWindows.argtypes = [ENUM, w.LPARAM]
user32.IsWindowVisible.argtypes = [w.HWND]
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
user32.ClientToScreen.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
user32.SetForegroundWindow.argtypes = [w.HWND]
user32.GetForegroundWindow.restype = w.HWND
kernel32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
kernel32.OpenProcess.restype = w.HANDLE
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]


def _exe(hwnd):
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)  # query name only
    if not handle:
        return ""
    buf, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
    ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
    kernel32.CloseHandle(handle)
    return buf.value.rsplit("\\", 1)[-1].lower() if ok else ""


_mutex = None


def already_open(title):
    """True if this app is open already; its window then comes to the front."""
    global _mutex
    _mutex = kernel32.CreateMutexW(None, False, f"Local\\{title}")
    if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
        return False

    @ENUM
    def visit(hwnd, _):
        text = ctypes.create_unicode_buffer(100)
        user32.GetWindowTextW(w.HWND(hwnd), text, 100)
        if text.value == title and user32.IsWindowVisible(hwnd) and _exe(hwnd).startswith("python"):
            if user32.IsIconic(w.HWND(hwnd)):
                user32.ShowWindow(w.HWND(hwnd), 9)  # SW_RESTORE
            user32.SetForegroundWindow(w.HWND(hwnd))
            return False
        return True
    user32.EnumWindows(visit, 0)
    return True


def find():
    found = []

    @ENUM
    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and _exe(hwnd) == "robloxplayerbeta.exe":
            found.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else None


def focused(hwnd):
    return hwnd is not None and user32.GetForegroundWindow() == hwnd


def show(hwnd):
    """Bring it back if it is minimised, and to the front."""
    if user32.IsIconic(w.HWND(hwnd)):
        user32.ShowWindow(w.HWND(hwnd), 9)
    user32.SetForegroundWindow(hwnd)


def close(hwnd):
    if hwnd:
        user32.PostMessageW(w.HWND(hwnd), 0x0010, 0, 0)  # the same as clicking the X


class Grabber:
    def __init__(self):
        self.sct = mss.mss()

    def grab(self, hwnd):
        """BGR image of the window's client area, or None if minimised/closed."""
        rect, origin = w.RECT(), w.POINT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        if rect.right < 100 or rect.bottom < 100:
            return None
        user32.ClientToScreen(hwnd, ctypes.byref(origin))
        shot = self.sct.grab({"left": origin.x, "top": origin.y,
                              "width": rect.right, "height": rect.bottom})
        return np.ascontiguousarray(np.asarray(shot)[:, :, :3])


def origin(hwnd):
    p = w.POINT()
    user32.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x, p.y
