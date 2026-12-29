"""What is on the screen, read on one thread of its own."""

from __future__ import annotations

import base64
import io
import os
import queue
import threading
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any, Callable

from comtypes import COMError

from . import win
from .uia import Element, Reader

PASSWORD_APPS = {"1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe", "dashlane.exe", "lastpass.exe",
                 "protonpass.exe", "credentialuibroker.exe"}


@dataclass
class View:
    window: win.Window
    elements: list[Element] = field(default_factory=list)
    text: list[str] = field(default_factory=list)
    note: str = ""  # why there is nothing to see

    @property
    def signature(self) -> int:
        return hash((self.window.hwnd, self.window.title, tuple((e.role, e.name, e.value) for e in self.elements)))

    def lines(self) -> list[str]:
        out = []
        for e in self.elements:
            line = f"{e.n} {e.role}" + (f" {e.name}" if e.name else "")
            if e.password:
                line += " [password, only the owner types here]"
            elif e.value and e.value != e.name:
                line += f' = "{e.value}"'
            out.append(line + e.state)
        return out


@dataclass
class Picture:
    data: str
    left: int
    top: int
    scale: float
    width: int
    height: int
    whole: bool


class Unreadable(Exception):
    """This window cannot be read now. `stuck`: the call never came back."""

    def __init__(self, stuck: bool = False) -> None:
        super().__init__("the window could not be read")
        self.stuck = stuck


class _Worker:
    """The one thread UI Automation runs on. A daemon, so a call that never
    comes back can be left behind without keeping the app open."""

    def __init__(self, make: Callable[[], Any]) -> None:
        self._jobs: queue.Queue = queue.Queue()
        self._make = make
        threading.Thread(target=self._run, daemon=True, name="eyes").start()

    def _run(self) -> None:
        reader = None
        while True:
            job, answer = self._jobs.get()
            try:
                if reader is None:
                    reader = self._make()
                answer.set_result(job(reader))
            except BaseException as e:
                answer.set_exception(e)

    def ask(self, job: Callable[[Any], Any], seconds: float) -> Any:
        answer: Future = Future()
        self._jobs.put((job, answer))
        return answer.result(seconds)


class Eyes:
    def __init__(self, own_rects: Callable[[], list[tuple[int, int, int, int]]] = lambda: [],
                 make_reader: Callable[[], Any] = Reader, patience: float = 8.0) -> None:
        self._own, self._make, self._patience = own_rects, make_reader, patience
        self._worker = _Worker(make_reader)
        self._lock = threading.Lock()

    def _ask(self, job: Callable[[Any], Any], seconds: float) -> Any:
        worker = self._worker
        try:
            return worker.ask(job, seconds)
        except FutureTimeout:
            with self._lock:  # leave the stuck thread behind; the next request gets a new one
                if self._worker is worker:
                    self._worker = _Worker(self._make)
            raise Unreadable(stuck=True) from None
        except (COMError, OSError) as e:
            raise Unreadable() from e

    def front(self) -> win.Window:
        """The user's window, even while our own panel or some overlay is in front."""
        w = win.foreground()
        if not w.hwnd or w.pid == os.getpid() or win.is_overlay(w.hwnd):
            others = win.windows()
            return others[0] if others else w
        return w

    def scan(self, hwnd: int = 0, read: bool = False) -> View:
        """What is in the window. A window can close at any moment, so a failed
        read moves on to the one that is in front by then. It never raises for
        that: with nothing readable the caller gets an empty view and a note."""
        w = win.describe(hwnd) if win.exists(hwnd) else self.front()
        for attempt in range(4):
            if attempt:
                time.sleep(0.12 * attempt)
                w = self.front()
            if not win.exists(w.hwnd):
                continue
            if w.process.lower() in PASSWORD_APPS:
                return View(w)
            if win.not_responding(w.hwnd):
                return View(w, note="this program is not responding")
            try:
                window = w
                elements, text = self._ask(lambda r: r.elements(window.hwnd, window.rect, read), self._patience)
                return View(w, elements, text)
            except Unreadable as e:
                if e.stuck:
                    break
        return View(w, note="its controls could not be read")

    def rect_now(self, element: Element):
        try:
            return self._ask(lambda r: r.rect_now(element), 5)
        except Unreadable:
            return None

    def name_at(self, x: int, y: int) -> str:
        try:
            return self._ask(lambda r: r.name_at(x, y), 5)
        except Unreadable:
            return ""

    def focused(self) -> tuple[str, bool]:
        try:
            return self._ask(lambda r: r.focused(), 5)
        except Unreadable:
            return "", False

    def picture(self, whole: bool = False) -> Picture:
        from PIL import ImageDraw, ImageGrab

        image = ImageGrab.grab(all_screens=True).convert("RGB")
        vx, vy = win.user32.GetSystemMetrics(76), win.user32.GetSystemMetrics(77)
        draw = ImageDraw.Draw(image)
        hidden = [w.rect for w in win.windows(overlays=True) if w.process.lower() in PASSWORD_APPS]
        for left, top, right, bottom in [*hidden, *self._own()]:
            draw.rectangle((left - vx, top - vy, right - vx, bottom - vy), fill=(120, 120, 120))
        left, top = vx, vy
        if not whole:
            r = self.front().rect
            box = (max(0, r[0] - vx), max(0, r[1] - vy), min(image.width, r[2] - vx), min(image.height, r[3] - vy))
            if box[2] - box[0] > 20 and box[3] - box[1] > 20:
                image = image.crop(box)
                left, top = box[0] + vx, box[1] + vy
        scale = max(1.0, max(image.size) / 1280)
        if scale > 1:
            image = image.resize((round(image.width / scale), round(image.height / scale)))
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=72)
        return Picture(base64.b64encode(buf.getvalue()).decode(), left, top, scale, image.width, image.height, whole)
