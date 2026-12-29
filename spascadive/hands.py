"""Runs one step on the real screen. Safety is asked here, right before acting."""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Callable, Protocol

from . import safety, win
from .apps import Apps
from .eyes import Eyes, Picture, View
from .sites import SITES, site_name, site_url, was_said
from .steps import Step, fits, plain
from .uia import Element
from .win import StopFlag, TookOver


class Miss(Exception):
    """The step did not fit the screen. The model gets told and plans again."""


class Refused(Exception):
    """A rule or the owner said no."""


class Declined(Refused):
    """The owner said no, so nothing more needs saying."""


class Screen(Protocol):
    def confirm(self, question: str, stop: StopFlag) -> bool: ...
    def target(self, x: int, y: int, label: str) -> None: ...
    def make_way(self, x: int, y: int) -> None: ...


class Hands:
    def __init__(self, eyes: Eyes, apps: Apps, screen: Screen, folder: Callable[[], str],
                 ask_first: Callable[[], bool]) -> None:
        self.eyes, self.apps, self.screen = eyes, apps, screen
        self.folder, self.ask_first = folder, ask_first
        self.glide_speed = 1.0

    # --------------------------------------------------------------- safety

    def check(self, verdict: tuple[str, str], stop: StopFlag, always: bool = False) -> None:
        kind, why = verdict
        if kind == safety.DENY:
            raise Refused(why)
        if kind == safety.ALLOW or (not self.ask_first() and not always and not safety.always_asks(why)):
            return
        before = win.foreground_hwnd()
        if not self.screen.confirm(why, stop):
            stop.check()
            raise Declined("okay, I left that")
        stop.check()
        # The question took a while: the action must still land where they agreed.
        if win.foreground_hwnd() != before and not win.bring_to_front(before):
            raise TookOver()

    # ------------------------------------------------------------- the steps

    def run(self, s: Step, view: View, request: str, stop: StopFlag, picture: Picture | None = None) -> str:
        """Do it and say in a few words what was done."""
        stop.check()
        if s.verb in ("click", "double", "right", "type") and s.n >= 0:
            element = self.locate(s, view, stop)
            if s.verb == "type":
                return self._type(s.text, stop, element)
            return self._press(element.name or element.role, *element.center, stop,
                               button="right" if s.verb == "right" else "left", count=2 if s.verb == "double" else 1)
        if s.verb == "type":
            return self._type(s.text, stop, None)
        if s.verb == "point":
            if picture is None:
                raise Miss("point needs a picture first; use see")
            x, y = round(picture.left + s.x * picture.scale), round(picture.top + s.y * picture.scale)
            real = self.eyes.name_at(x, y)
            return self._press(real or s.name, x, y, stop, also=s.name)
        if s.verb == "here":
            x, y = win.cursor()
            return self._press(self.eyes.name_at(x, y), x, y, stop, button="right" if s.flag else "left", count=s.n)
        if s.verb == "key":
            front = self.eyes.front()
            focused = self.eyes.focused()[0] if s.text in ("enter", "space") else ""
            self.check(safety.judge_key(s.text, front.process, front.title, focused), stop)
            self._to(front.hwnd)
            win.press(s.text)
            stop.sleep(0.1)
            return f"key {s.text}"
        if s.verb == "scroll":
            self._over(self.eyes.front(), stop)
            win.scroll(s.n, stop)
            return "scrolled up" if s.n > 0 else "scrolled down"
        if s.verb == "glide":
            return self._glide(s, stop)
        if s.verb == "notifications":
            win.press("win+a" if win.is_windows_10() else "win+n")
            stop.sleep(0.4)
            return "opened notifications"
        if s.verb == "web":
            return self._web(s.name, s.text, request, stop)
        if s.verb == "open":
            return self.open(s.text, stop, request)
        raise Miss(f"cannot do {s.verb}")

    def locate(self, s: Step, view: View, stop: StopFlag) -> Element:
        if s.n > 0:
            if s.n > len(view.elements):
                raise Miss(f"there is no {s.n} in the list")
            element = view.elements[s.n - 1]
            # `type 3 "Name" "x"` and `click 3 "Save"` carry the name on purpose.
            if s.name and not fits(s.name, element.name, element.role):
                same = [e for e in view.elements if fits(s.name, e.name, e.role) and e.name]
                if len(same) != 1:
                    raise Miss(f'{s.n} is "{element.name}", not "{s.name}"')
                element = same[0]
            self._to(view.window.hwnd)
            rect = self.eyes.rect_now(element)
            if rect is not None:
                element.rect = rect
                return element
            if not element.name:
                raise Miss(f"{s.n} is gone")
            s = Step(s.verb, 0, s.text, element.name)
        # By name, on a screen that is still appearing.
        deadline = time.monotonic() + 3.0
        found: list[Element] = []
        while True:
            now = self.eyes.scan()
            pool = [e for e in now.elements if s.verb != "type" or e.role in ("field", "document", "dropdown")]
            exact = [e for e in pool if e.name.lower() == s.name.lower()]
            found = exact or [e for e in pool if e.name and fits(s.name, e.name, e.role)]
            if len(found) == 1:
                return found[0]
            if time.monotonic() > deadline or (len(found) > 1 and time.monotonic() > deadline - 2.2):
                break
            stop.sleep(0.12)
        raise Miss(f'"{s.name}" is there {len(found)} times' if found else f'"{s.name}" did not show up')

    def _to(self, hwnd: int) -> None:
        if win.foreground_hwnd() != hwnd and not win.bring_to_front(hwnd):
            raise Miss("another window is in front")

    def _press(self, name: str, x: int, y: int, stop: StopFlag, button: str = "left", count: int = 1,
               also: str = "") -> str:
        self.check(safety.judge_click(name), stop)
        if also and also != name:
            self.check(safety.judge_click(also), stop)
        self.screen.make_way(x, y)
        self.screen.target(x, y, name[:34])
        win.click(x, y, stop, button, count)
        stop.sleep(0.12)
        return f'clicked "{name[:50]}"' if name else "clicked"

    def _type(self, value: str, stop: StopFlag, element: Element | None) -> str:
        if element is not None:
            if element.password:
                raise Refused("that is a password field; the owner types passwords")
            x, y = element.center
            if element.role == "document":  # the middle of a long page is not where the caret belongs
                y = min(y, element.rect[1] + 60)
            self.screen.make_way(x, y)
            self.screen.target(x, y, element.name[:34])
            win.click(x, y, stop)
            stop.sleep(0.1)
        front = self.eyes.front()
        password = self.eyes.focused()[1]
        self.check(safety.judge_type(value, False, front.process, front.title, password), stop)
        self._to(front.hwnd)
        win.type_text(value, stop, lambda: win.foreground_hwnd() == front.hwnd)
        return f'typed "{value[:40]}"'

    def _over(self, w: win.Window, stop: StopFlag) -> None:
        """The wheel turns what the pointer is on, so bring it over the window."""
        x, y = win.cursor()
        left, top, right, bottom = w.rect
        if not (left < x < right and top < y < bottom):
            win.glide((left + right) // 2, (top + bottom) // 2, stop)

    def _glide(self, s: Step, stop: StopFlag) -> str:
        """Slow, steady scrolling to read along, or a run to one end of the page."""
        w = self.eyes.front()
        self._over(w, stop)
        if s.flag:
            win.press("ctrl+home" if s.n > 0 else "ctrl+end")
            return "went to the " + ("top" if s.n > 0 else "end")
        self.glide_speed = 1.0
        began = time.monotonic()
        while time.monotonic() - began < 600:
            if win.foreground_hwnd() != w.hwnd:
                break
            win.wheel(12 if s.n > 0 else -12)
            stop.sleep(0.05 / self.glide_speed)
        return "stopped scrolling"

    # --------------------------------------------------------------- opening

    def _web(self, site: str, words: str, request: str, stop: StopFlag) -> str:
        url = site_url(site, words)
        if url is None:
            raise Miss(f"{site} has no direct search; open it and use its search box")
        if not was_said(site, request):
            self.check((safety.ASK, f"Open {site}, which you did not name"), stop, always=True)
        before = win.windows()
        os.startfile(url)
        self._arrive(before, stop, 8, site)
        return f"opened {site}" + (f' for "{words[:40]}"' if words else "")

    def open(self, target: str, stop: StopFlag, request: str = "") -> str:
        target = target.strip().strip('"')
        path = Path(os.path.expandvars(os.path.expanduser(target)))
        before = win.windows()
        if not path.is_absolute() and "://" not in target:
            app = self.apps.find(target)
            if app:
                running = self._running(target)
                if running:
                    if not win.bring_to_front(running):
                        raise Miss(f"{target} is open but would not come to the front")
                    return f"switched to {target}"
                os.startfile(f"shell:AppsFolder\\{app}")
                self._arrive(before, stop, 10, target)
                return f"opened {target}"
            if site_name(target) in SITES:
                return self._web(site_name(target) or "", "", request, stop)
            known = self._known_folder(target)
            path = known or Path(self.folder()) / path
        if "://" in target:
            domain = re.sub(r"^https?://(www\.)?", "", target).split("/")[0]
            if not target.startswith(("http://", "https://")) or domain not in request.lower():
                self.check((safety.ASK, f"Open {target[:120]}"), stop, always=True)
            os.startfile(target)
        else:
            if not path.exists():
                raise Miss(f'no app or file is called "{target}"')
            self.check(safety.judge_open(str(path)), stop, always=True)
            os.startfile(str(path))
        self._arrive(before, stop, 8, path.stem or target)
        return f"opened {path.name or target}"

    @staticmethod
    def _known_folder(name: str) -> Path | None:
        name = re.sub(r"\b(folder|the|my)\b", "", name.lower()).strip()
        known = {"downloads": "Downloads", "download": "Downloads", "documents": "Documents", "desktop": "Desktop",
                 "pictures": "Pictures", "photos": "Pictures", "videos": "Videos", "music": "Music",
                 "डाउनलोड": "Downloads", "डाउनलोड्स": "Downloads", "डेस्कटॉप": "Desktop"}
        folder = Path.home() / known[name] if name in known else None
        return folder if folder and folder.is_dir() else None

    def _running(self, name: str) -> int:
        """A window of that app, so "open Chrome" does not pile up windows."""
        want = name.lower().split()[-1]
        for w in win.windows():
            tail = re.split(r" [-\u2013\u2014] ", w.title)[-1].lower()
            if want in tail or want == w.process.lower().removesuffix(".exe"):
                return w.hwnd
        return 0

    def _arrive(self, before: list[win.Window], stop: StopFlag, seconds: float, name: str) -> None:
        """Wait for what was opened and put it in front. Without that the next
        words would land in whatever the owner had open, so not finding it is
        a miss, never a success."""
        old = {w.hwnd: w.title for w in before}
        front = before[0].hwnd if before else 0
        want = plain(name).split()[-1:] or [""]
        began = time.monotonic()
        while time.monotonic() - began < seconds:
            stop.sleep(0.06)
            open_now = win.windows()
            fresh = [w for w in open_now if w.hwnd not in old]
            changed = [w for w in open_now if w.hwnd in old and w.title != old[w.hwnd]]
            named = [w for w in fresh + changed if want[0] and want[0] in plain(f"{w.title} {w.process}")]
            now = win.foreground()
            found = (named or fresh)[:1] or ([now] if now.hwnd not in (0, front) and now.pid != os.getpid() else [])
            if not found and time.monotonic() - began > 1.5:
                found = changed[:1]  # a new tab in a browser that was open
            if found and win.bring_to_front(found[0].hwnd):
                stop.sleep(0.2)
                return
        raise Miss(f"{name} did not come to the front")


def settle(eyes: Eyes, stop: StopFlag, read: bool = False, most: float = 1.2) -> View:
    """The screen once two looks in a row agree, or the newest one after `most`."""
    began = time.monotonic()
    view = eyes.scan()
    while time.monotonic() - began < most:
        stop.sleep(0.1)
        again = eyes.scan()
        same = again.signature == view.signature and again.elements
        view = again
        if same:
            break
    return eyes.scan(read=True) if read else view
