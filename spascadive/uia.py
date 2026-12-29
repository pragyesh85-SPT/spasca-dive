"""Read the window in front through UI Automation: names and roles, no pictures.

Text is why this is quick: a window is a few hundred words instead of an image.
All calls must come from one thread (Desk's worker).
"""

from __future__ import annotations

from dataclasses import dataclass

import comtypes
import comtypes.client

NAME, TYPE, RECT, ENABLED, PASSWORD, VALUE = 30005, 30003, 30001, 30010, 30019, 30045
ROLES = {
    50000: "button", 50002: "checkbox", 50003: "dropdown", 50004: "field", 50005: "link", 50007: "item",
    50011: "menu", 50013: "radio", 50015: "slider", 50019: "tab", 50020: "text", 50024: "tree", 50029: "row",
    50030: "document", 50031: "button",
}
MAX_ITEMS, MAX_TEXTS, MAX_CHARS = 130, 160, 7000
TOGGLE = 30086  # ToggleState: 0 off, 1 on
SELECTED = 30079


@dataclass
class Element:
    n: int
    role: str
    name: str
    value: str
    password: bool
    rect: tuple[int, int, int, int]
    raw: object = None
    state: str = ""  # " (on)", " (off)", " (selected)"

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.rect
        return (left + right) // 2, (top + bottom) // 2


class Reader:
    def __init__(self) -> None:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U

        self.U = U
        self.api = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation2)
        # Windows waits up to 20 s for a program that hangs. Nobody else would.
        self.api.ConnectionTimeout, self.api.TransactionTimeout = 1500, 4000
        self.cache = self.api.CreateCacheRequest()
        for prop in (NAME, TYPE, RECT, ENABLED, PASSWORD, TOGGLE, SELECTED):
            self.cache.AddProperty(prop)
        on_screen = self.api.CreatePropertyCondition(30022, False)
        self.controls = self.api.CreateAndCondition(on_screen, self._any(r for r in ROLES if r != 50020))
        self.with_text = self.api.CreateAndCondition(on_screen, self._any(ROLES))

    def _any(self, roles):
        wanted = None
        for role in roles:
            c = self.api.CreatePropertyCondition(TYPE, role)
            wanted = c if wanted is None else self.api.CreateOrCondition(wanted, c)
        return wanted

    def elements(self, hwnd: int, clip: tuple[int, int, int, int], read: bool = False) -> tuple[list[Element], list[str]]:
        """(controls, text). Text is only collected when `read`: it is slower."""
        root = self.api.ElementFromHandle(hwnd)
        found = root.FindAllBuildCache(
            self.U.TreeScope_Descendants, self.with_text if read else self.controls, self.cache)
        out: list[Element] = []
        text: list[str] = []
        chars = 0
        for i in range(found.Length):
            raw = found.GetElement(i)
            r = raw.CachedBoundingRectangle
            if r.right - r.left < 3 or r.bottom - r.top < 3:
                continue
            cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
            if not (clip[0] <= cx <= clip[2] and clip[1] <= cy <= clip[3]):
                continue
            role = ROLES[raw.CachedControlType]
            full = " ".join((raw.CachedName or "").split())
            name = full[:90]
            password = bool(raw.CachedIsPassword)
            if role == "text":
                if full and len(text) < MAX_TEXTS and (not text or text[-1] != full[:200]):
                    text.append(full[:200])
                continue
            if len(out) >= MAX_ITEMS or chars > MAX_CHARS:
                if read:
                    continue
                break
            if not name and role not in ("field", "dropdown", "document"):
                continue
            value = self.value(raw) if role in ("field", "dropdown", "document") and not password else ""
            if read and role in ("field", "document") and value:
                text.append(self.value(raw, 1500))
            state = ""
            if role in ("checkbox", "radio", "button", "tab", "item"):
                state = self.state(raw, role)
            chars += len(name) + len(value) + 10
            out.append(Element(len(out) + 1, role, name, value, password, (r.left, r.top, r.right, r.bottom), raw, state))
        return out, text

    def state(self, raw, role: str) -> str:
        try:
            if role in ("tab", "item", "radio"):
                return " (selected)" if raw.GetCachedPropertyValue(SELECTED) is True else ""
            on = raw.GetCachedPropertyValueEx(TOGGLE, True)
            return {0: " (off)", 1: " (on)"}.get(on, "") if isinstance(on, int) and not isinstance(on, bool) else ""
        except Exception:
            return ""

    def value(self, raw, limit: int = 120) -> str:
        try:
            text = raw.GetCurrentPropertyValue(VALUE)
            return " ".join(str(text or "").split())[:limit]
        except Exception:
            return ""

    def rect_now(self, element: Element) -> tuple[int, int, int, int] | None:
        """Where the element is now, or None when it is gone."""
        try:
            r = element.raw.CurrentBoundingRectangle
            name = " ".join((element.raw.CurrentName or "").split())[:90]
        except Exception:
            return None
        if r.right - r.left < 3 or name != element.name:
            return None
        return r.left, r.top, r.right, r.bottom

    def name_at(self, x: int, y: int) -> str:
        """The label under a point; empty when nothing names it."""
        try:
            point = self.U.tagPOINT(x, y) if hasattr(self.U, "tagPOINT") else None
            if point is None:
                from ctypes import wintypes

                point = wintypes.POINT(x, y)
            el = self.api.ElementFromPoint(point)
            for _ in range(3):
                if el is None:
                    return ""
                if (el.CurrentName or "").strip():
                    return el.CurrentName.strip()
                el = self.api.ControlViewWalker.GetParentElement(el)
        except Exception:
            pass
        return ""

    def focused(self) -> tuple[str, bool]:
        """(name, is password) of the element that would get the keys."""
        try:
            el = self.api.GetFocusedElement()
            return (el.CurrentName or "").strip(), bool(el.CurrentIsPassword)
        except Exception:
            return "", False
