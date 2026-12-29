"""Mouse, keyboard and windows through Win32 (ctypes only).

The SendInput structures, the key table idea and the measured typing gap come
from Freefall (MIT, see NOTICE). There are no global input hooks here: a slow
hook makes the whole PC's mouse lag, so taking over is noticed by comparing
the pointer with where we left it.
"""

from __future__ import annotations

import ctypes
import math
import os
import threading
import time
from collections import deque
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
winmm = ctypes.WinDLL("winmm")

ULONG_PTR = ctypes.c_size_t
TYPE_GAP_S = 0.015  # measured by Freefall: faster bursts lose characters in Notepad


class Stopped(Exception):
    """The user said stop."""


class TookOver(Exception):
    """The user moved the mouse or changed the window while we were acting."""


class StopFlag:
    """One flag every action checks; waiting on it is how actions sleep."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def set(self) -> None:
        self._event.set()

    def clear(self) -> None:
        self._event.clear()

    @property
    def is_set(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise Stopped()

    def sleep(self, seconds: float) -> None:
        if self._event.wait(seconds):
            raise Stopped()


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsHungAppWindow.argtypes = [wintypes.HWND]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetAsyncKeyState.restype = ctypes.c_short
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

VK = {c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}
VK.update({
    "enter": 0x0D, "tab": 0x09, "space": 0x20, "backspace": 0x08, "esc": 0x1B, "delete": 0x2E, "insert": 0x2D,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27,
    "down": 0x28, "capslock": 0x14, "printscreen": 0x2C, "apps": 0x5D, "volumeup": 0xAF, "volumedown": 0xAE,
    "mute": 0xAD, "playpause": 0xB3, "nexttrack": 0xB0, "prevtrack": 0xB1, "ctrl": 0xA2, "right ctrl": 0xA3,
    "shift": 0xA0, "alt": 0xA4, "right alt": 0xA5, "win": 0x5B, "=": 0xBB, "plus": 0xBB, "-": 0xBD, "minus": 0xBD,
    "[": 0xDB, "]": 0xDD, "'": 0xDE, ";": 0xBA, "\\": 0xDC, ",": 0xBC, "/": 0xBF, ".": 0xBE, "`": 0xC0,
})
VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})
_EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B, 0x5D, 0xA3, 0xA5}


_last_key = 0.0


def we_type() -> bool:
    """True right after Spasca Dive itself pressed a key."""
    return time.monotonic() - _last_key < 0.15


def _send(*inputs: INPUT) -> None:
    global _last_key
    if inputs and inputs[0].type == 1:
        _last_key = time.monotonic()
    array = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT)) != len(inputs):
        raise OSError("Windows blocked the input; the window in front may be running as administrator")


def _mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
    inp = INPUT(type=0)
    inp.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
    return inp


def _key(vk: int, up: bool) -> INPUT:
    inp = INPUT(type=1)
    inp.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0) & 0xFF, (2 if up else 0) | (1 if vk in _EXTENDED else 0), 0, 0)
    return inp


def cursor() -> tuple[int, int]:
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def _move_event(x: float, y: float) -> INPUT:
    left, top, w, h = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    # Aim at the pixel's centre, so rounding never lands one pixel short.
    nx = int((x - left + 0.5) * 65536 / w)
    ny = int((y - top + 0.5) * 65536 / h)
    return _mouse(0x0001 | 0x8000 | 0x4000, max(0, min(65535, nx)), max(0, min(65535, ny)))


def ease(t: float) -> float:
    """Minimum-jerk curve: the speed profile of a relaxed human hand."""
    return t * t * t * (10 - 15 * t + 6 * t * t)


def glide_seconds(distance: float) -> float:
    return 0.0 if distance < 2 else min(0.55, 0.13 + 0.075 * math.log2(1 + distance / 40))


def glide(x: int, y: int, stop: StopFlag) -> None:
    """Move the real pointer along a slight arc, slow at both ends."""
    x0, y0 = cursor()
    dist = math.hypot(x - x0, y - y0)
    seconds = glide_seconds(dist)
    if seconds:
        bow = min(28.0, dist * 0.06)
        nx, ny = -(y - y0) / dist, (x - x0) / dist
        if ny > 0:  # always bow upwards
            nx, ny = -nx, -ny
        winmm.timeBeginPeriod(1)
        try:
            start = time.perf_counter()
            # Windows reports a move a moment late, so the pointer may be at any of
            # our last few points. Anywhere else means a hand is on the mouse.
            ours = deque([(x0, y0)], maxlen=6)
            while True:
                t = min(1.0, (time.perf_counter() - start) / seconds)
                cx, cy = cursor()
                if min(math.hypot(cx - px, cy - py) for px, py in ours) > 14:
                    raise TookOver()
                k = ease(t)
                arc = bow * math.sin(math.pi * k)
                to = x0 + (x - x0) * k + nx * arc, y0 + (y - y0) * k + ny * arc
                _send(_move_event(*to))
                ours.append(to)
                if t >= 1.0:
                    break
                stop.sleep(0.007)
        finally:
            winmm.timeEndPeriod(1)
    _send(_move_event(x, y))


def click(x: int, y: int, stop: StopFlag, button: str = "left", count: int = 1) -> None:
    down, up = {"left": (2, 4), "right": (8, 0x10), "middle": (0x20, 0x40)}[button]
    glide(x, y, stop)
    stop.sleep(0.04)
    for i in range(count):
        _send(_mouse(down))
        time.sleep(0.03)
        _send(_mouse(up))
        if i + 1 < count:
            time.sleep(0.06)


def scroll(notches: int, stop: StopFlag, horizontal: bool = False) -> None:
    for _ in range(abs(notches)):
        stop.check()
        _send(_mouse(0x1000 if horizontal else 0x0800, data=120 if notches > 0 else -120))
        stop.sleep(0.025)


def press(combo: str) -> None:
    keys = [k for k in combo.split("+") if k]
    unknown = [k for k in keys if k not in VK]
    if unknown or not keys:
        raise ValueError(f"unknown key {unknown or combo!r}")
    down: list[int] = []
    try:
        for k in keys:
            _send(_key(VK[k], False))
            down.append(VK[k])
            time.sleep(0.012)
    finally:
        for vk in reversed(down):
            _send(_key(vk, True))


def type_text(text: str, stop: StopFlag, still_here: Callable[[], bool]) -> None:
    for i, ch in enumerate(text.replace("\r\n", "\n")):
        stop.check()
        if i % 8 == 0 and not still_here():
            raise TookOver()
        if ch in "\n\t":
            vk = VK["enter" if ch == "\n" else "tab"]
            _send(_key(vk, False), _key(vk, True))
        else:
            units = ch.encode("utf-16-le")
            events = []
            for j in range(0, len(units), 2):
                code = units[j] | units[j + 1] << 8
                for flags in (4, 6):
                    inp = INPUT(type=1)
                    inp.ki = KEYBDINPUT(0, code, flags, 0, 0)
                    events.append(inp)
            _send(*events)
        stop.sleep(TYPE_GAP_S)


def key_down(name: str) -> bool:
    return bool(user32.GetAsyncKeyState(VK[name]) & 0x8000)


@dataclass(frozen=True)
class Window:
    hwnd: int
    title: str
    process: str
    pid: int
    rect: tuple[int, int, int, int]


def _process_name(pid: int) -> str:
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return os.path.basename(buf.value) if ok else ""
    finally:
        kernel32.CloseHandle(handle)


def describe(hwnd: int) -> Window:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    r = wintypes.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)):
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return Window(int(hwnd or 0), buf.value, _process_name(pid.value), pid.value, (r.left, r.top, r.right, r.bottom))


def foreground() -> Window:
    return describe(user32.GetForegroundWindow())


def foreground_hwnd() -> int:
    return int(user32.GetForegroundWindow() or 0)


_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def is_overlay(hwnd: int) -> bool:
    """A window nobody works in: a floating status, a dictation bubble, a
    toolbar. It is always on top, so it must never pass for the user's app."""
    style = user32.GetWindowLongW(hwnd, -20) & 0xFFFFFFFF
    no_activate, tool, app = style & 0x08000000, style & 0x80, style & 0x40000
    return bool(no_activate or (tool and not app))


def not_responding(hwnd: int) -> bool:
    return bool(user32.IsHungAppWindow(hwnd))


def exists(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindow(hwnd))


def windows(overlays: bool = False) -> list[Window]:
    """Visible titled windows, front to back, without our own."""
    found: list[Window] = []

    def each(hwnd, _):
        if not overlays and is_overlay(hwnd):
            return True
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd):
            cloaked = wintypes.DWORD()
            dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
            if not cloaked.value:
                w = describe(hwnd)
                if w.pid != os.getpid() and w.title != "Program Manager":
                    found.append(w)
        return True

    user32.EnumWindows(_ENUM(each), 0)
    return found


def bring_to_front(hwnd: int) -> bool:
    """True only when the window really is in front. Windows often refuses a
    program in the background, so this tries the two known ways and checks."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    if foreground_hwnd() == hwnd:
        return True

    def arrived(seconds: float) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if foreground_hwnd() == hwnd:
                return True
            time.sleep(0.015)
        return False

    me = kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    joined = bool(other and other != me and user32.AttachThreadInput(me, other, True))
    try:
        user32.BringWindowToTop(wintypes.HWND(hwnd))
        user32.SetForegroundWindow(hwnd)
    finally:
        if joined:
            user32.AttachThreadInput(me, other, False)
    if arrived(0.15):
        return True
    # While Alt is down Windows lets any program change the front window. The
    # unassigned key 0xE8 keeps the Alt from opening the old window's menu.
    _send(_key(VK["alt"], False), _key(0xE8, False), _key(0xE8, True))
    try:
        user32.SetForegroundWindow(hwnd)
        ok = arrived(0.4)
    finally:
        _send(_key(VK["alt"], True))
    return ok or arrived(0.2)


def close_window(hwnd: int) -> None:
    """Ask a window to close, as its X does."""
    user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)


def wheel(amount: int) -> None:
    """A fraction of a notch (120), for smooth scrolling."""
    _send(_mouse(0x0800, data=amount))


def is_windows_10() -> bool:
    import sys

    return sys.getwindowsversion().build < 22000


def idle_and_locked() -> bool:
    """True while the lock screen or a permission prompt owns the desktop."""
    user32.OpenInputDesktop.restype = wintypes.HANDLE
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    desk = user32.OpenInputDesktop(0, False, 0x0100)
    if not desk:
        return True
    user32.CloseDesktop(desk)
    return False
