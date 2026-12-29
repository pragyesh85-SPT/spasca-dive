"""What is on the screen, read on one thread of its own."""

from __future__ import annotations

import base64
import io
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from . import win
from .uia import Element, Reader

PASSWORD_APPS = {"1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe", "dashlane.exe", "lastpass.exe",
                 "protonpass.exe", "credentialuibroker.exe"}


@dataclass
class View:
    window: win.Window
    elements: list[Element] = field(default_factory=list)
    text: list[str] = field(default_factory=list)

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


class Eyes:
    def __init__(self, own_rects: Callable[[], list[tuple[int, int, int, int]]] = lambda: []) -> None:
        self._own = own_rects
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="eyes")
        self._reader: Reader | None = None
        self._thread.submit(self._get)

    def _get(self) -> Reader:
        if self._reader is None:
            self._reader = Reader()
        return self._reader

    def front(self) -> win.Window:
        """The user's window, even while Spasca Dive's own panel has the keyboard."""
        w = win.foreground()
        if w.pid == os.getpid() or not w.hwnd:
            others = win.windows()
            return others[0] if others else w
        return w

    def scan(self, hwnd: int = 0, read: bool = False) -> View:
        w = win.describe(hwnd) if hwnd else self.front()
        if w.process.lower() in PASSWORD_APPS:
            return View(w)
        elements, text = self._thread.submit(lambda: self._get().elements(w.hwnd, w.rect, read)).result(15)
        return View(w, elements, text)

    def rect_now(self, element: Element):
        return self._thread.submit(lambda: self._get().rect_now(element)).result(5)

    def name_at(self, x: int, y: int) -> str:
        return self._thread.submit(lambda: self._get().name_at(x, y)).result(5)

    def focused(self) -> tuple[str, bool]:
        return self._thread.submit(lambda: self._get().focused()).result(5)

    def picture(self, whole: bool = False) -> Picture:
        from PIL import ImageDraw, ImageGrab

        image = ImageGrab.grab(all_screens=True).convert("RGB")
        vx, vy = win.user32.GetSystemMetrics(76), win.user32.GetSystemMetrics(77)
        draw = ImageDraw.Draw(image)
        hidden = [w.rect for w in win.windows() if w.process.lower() in PASSWORD_APPS]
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
