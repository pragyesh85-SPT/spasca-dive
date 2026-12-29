"""The step language: one line of model output is one action.

The model streams plain lines and each one runs the moment it is complete, so
the pointer moves while the rest of the answer is still being written. The
idea and most verbs come from OsmoDive (MIT, see NOTICE).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .safety import norm_combo
from .sites import site_name
from .win import VK

# Steps that end a reply: finish, or plan again with something more to see.
ENDS = {"done", "look", "read", "see", "windows", "hard", "work"}


@dataclass(frozen=True)
class Step:
    verb: str
    n: int = 0
    text: str = ""
    name: str = ""  # what the model calls the control
    x: int = 0
    y: int = 0
    flag: bool = False
    items: tuple[str, ...] = field(default=())


def unquote(s: str) -> str | None:
    s = s.strip()
    if len(s) < 2 or s[0] != '"' or s[-1] != '"':
        return None
    try:
        return str(json.loads(s, strict=False))
    except ValueError:
        return s[1:-1].replace('\\"', '"')


def _quoted(s: str) -> list[str] | None:
    """Every quoted string in s, or None when anything else is in between."""
    parts = re.findall(r'"(?:[^"\\]|\\.)*"', s)
    if re.sub(r'"(?:[^"\\]|\\.)*"', "", s).strip(" |,"):
        return None
    return [unquote(p) or "" for p in parts]


def combo(raw: str) -> str | None:
    raw = raw.strip().lower()
    if raw in ("+", "plus"):
        return "shift+="
    raw = re.sub(r"\bpage (up|down)\b", r"page\1", raw)
    parts = [p for p in re.split(r"[+\s-]+", raw) if p] if len(raw) > 1 else [raw]
    keys = norm_combo("+".join(parts))
    known = keys.split("+")
    if not 1 <= len(known) <= 4 or any(k not in VK for k in known) or known[-1] in ("ctrl", "alt", "shift"):
        return None
    return keys


def parse(raw: str) -> Step | None:
    """One line, or None. An unknown line never runs."""
    line = raw.strip().strip("`")
    verb, _, rest = line.partition(" ")
    verb, rest = verb.lower(), rest.strip()
    if verb in ("done", "look", "read", "windows", "hard", "notifications", "tick"):
        return Step(verb) if not rest else None
    if verb == "see":
        return Step("see", flag=rest.lower() == "screen") if rest.lower() in ("", "screen") else None
    if verb in ("click", "double", "right"):
        m = re.fullmatch(r"(\d+)(?:\s+(\".*\"))?", rest)
        if not m:
            return None
        name = unquote(m[2]) if m[2] else ""
        if name is None or (int(m[1]) == 0 and not name):
            return None
        return Step(verb, n=int(m[1]), name=name.strip())
    if verb == "type":
        m = re.match(r"(\d+)\s+(.*)", rest, re.S)
        strings = _quoted(m[2] if m else rest)
        if not strings or len(strings) > 2 or (m is None and len(strings) != 1):
            return None
        n = int(m[1]) if m else -1  # -1: wherever the cursor already is
        name = strings[0] if len(strings) == 2 else ""
        return None if n == 0 and not name else Step("type", n=n, name=name, text=strings[-1])
    if verb == "key":
        keys = combo(rest)
        return Step("key", text=keys) if keys else None
    if verb == "scroll":
        m = re.fullmatch(r"(up|down)(?:\s+(\d+|end|slowly))?", rest.lower())
        if not m:
            return None
        sign = 1 if m[1] == "up" else -1
        if m[2] in ("end", "slowly"):
            return Step("glide", n=sign, flag=m[2] == "end")
        return Step("scroll", n=sign * min(40, max(1, int(m[2] or 6))))
    if verb == "point":
        m = re.fullmatch(r"(\d+)\s+(\d+)\s+(\".*\")", rest)
        name = unquote(m[3]) if m else None
        return Step("point", x=int(m[1]), y=int(m[2]), name=name.strip()) if m and name and name.strip() else None
    if verb == "web":
        site, _, words = rest.partition(" ")
        known = site_name(site.strip('"'))
        query = unquote(words) if words.strip() else ""
        return Step("web", name=known, text=query) if known and query is not None else None
    if verb == "say":
        strings = _quoted(rest) if rest.startswith('"') else [rest]
        return Step("say", text=strings[0], items=tuple(o[:40] for o in strings[1:5])) if strings and strings[0] else None
    if verb in ("open", "note"):
        text = unquote(rest) if rest.startswith('"') else rest
        return Step(verb, text=text.strip()) if text and text.strip() else None
    if verb == "work":
        strong = rest.lower().startswith("strong ")
        text = unquote(rest[7:] if strong else rest)
        return Step("work", text=text, flag=strong) if text else None
    if verb == "plan":
        items = _quoted(rest)
        return Step("plan", items=tuple(i[:80] for i in items[:8])) if items else None
    if verb in ("window", "back", "take"):
        number = rest.lstrip("#")
        return Step(verb, n=int(number)) if number.isdigit() else None
    return None


def pieces(line: str) -> list[str]:
    """A plan written on one line, `click 4 "A" | done`, becomes its steps."""
    if parse(line) is not None:
        return [line]
    # `say "Done." done`: the closing word slipped onto the same line.
    m = re.fullmatch(r"(.+\S)\s+(done|look|read)", line.strip())
    if m and parse(m[1]) is not None:
        return [m[1], m[2]]
    if " | " not in line:
        return [line]
    bits = [b.strip() for b in line.split(" | ")]
    return bits if all(parse(b) for b in bits) else [line]


def plain(s: str) -> str:
    """Letters and digits only, any script, for comparing names."""
    return " ".join(re.findall(r"[^\W_]+(?:[\u0900-\u097f]*)", s.lower()))


def fits(said: str, label: str, role: str = "") -> bool:
    """The model names what it clicks; a wrong number then shows as a wrong name."""
    a, b = plain(said), plain(label)
    if not a or not b:
        return said.strip() == label.strip() or not label.strip()
    if role and a.startswith(plain(role) + " "):
        a = a[len(plain(role)) + 1 :]
    return a == b or b.startswith(a + " ") or (len(a) >= 10 and b.startswith(a)) or a.startswith(b + " ")
