"""Commands that need no AI: they run in milliseconds and use none of the plan.

English grammar from OsmoDive and Freefall (MIT); Hindi and Hinglish are ours.
A command that could mean more than one thing returns None and goes to Claude.
"""

from __future__ import annotations

import re
import time

from .sites import site_name, site_url
from .steps import Step, combo, plain

_POLITE = r"^(?:(?:please|hey|okay|ok|can you|could you|now|zara|ज़रा|जरा|प्लीज)[, ]+)+"
# Words that mark a longer task, which belongs to the model.
_TASK = re.compile(
    r"\b(and|then|in|into|on|onto|to|with|for|from|at|about|after|before|until|so|that|which|if|aur|phir|mein|me|"
    r"par|pe|ka|ki|ke|se|usmein|usme)\b|[,;:!?]|(?:^|\s)(और|फिर|में|पर|का|की|के|से|उसमें)(?:\s|$)", re.I)

_FIXED = {
    "copy": "ctrl+c", "paste": "ctrl+v", "cut": "ctrl+x", "undo": "ctrl+z", "redo": "ctrl+y",
    "select all": "ctrl+a", "save": "ctrl+s", "save this": "ctrl+s", "save karo": "ctrl+s",
    "zoom in": "ctrl+=", "zoom out": "ctrl+-", "page down": "pagedown", "page up": "pageup",
    "new tab": "ctrl+t", "open a new tab": "ctrl+t", "open new tab": "ctrl+t", "naya tab": "ctrl+t",
    "new window": "ctrl+n", "next tab": "ctrl+tab", "previous tab": "ctrl+shift+tab",
    "close tab": "ctrl+w", "close this tab": "ctrl+w", "close the tab": "ctrl+w", "tab band karo": "ctrl+w",
    "reopen closed tab": "ctrl+shift+t", "reopen the closed tab": "ctrl+shift+t",
    "close this window": "alt+f4", "close window": "alt+f4", "window band karo": "alt+f4",
    "refresh": "f5", "reload": "f5", "go back": "alt+left", "go forward": "alt+right",
    "full screen": "f11", "show desktop": "win+d", "minimize everything": "win+d", "desktop dikhao": "win+d",
    "volume up": "volumeup", "volume down": "volumedown", "mute": "mute", "unmute": "mute",
    "awaaz badhao": "volumeup", "awaaz kam karo": "volumedown", "आवाज़ बढ़ाओ": "volumeup", "आवाज़ कम करो": "volumedown",
    "play": "playpause", "pause": "playpause", "next song": "nexttrack", "previous song": "prevtrack",
    "agla gaana": "nexttrack", "take a screenshot": "win+printscreen", "screenshot": "win+printscreen",
    "कॉपी करो": "ctrl+c", "पेस्ट करो": "ctrl+v", "सेव करो": "ctrl+s",
}
_SLOW = {"keep scrolling", "start scrolling", "scroll slowly", "scroll down slowly", "auto scroll", "autoscroll",
         "keep scrolling down", "scroll through this", "scroll through the page", "dheere scroll karo",
         "scroll karte raho", "धीरे स्क्रॉल करो"}
_SLOW_UP = {"keep scrolling up", "scroll up slowly", "start scrolling up"}
_AMOUNT = {"": 6, "more": 6, "a little": 2, "a bit": 2, "a lot": 20, "thoda": 2, "karo": 6}
_PRONOUN = {"it", "this", "that", "tab", "window", "file", "folder", "isko", "ise", "yeh", "ye", "usko", "वो", "यह", "इसे", "इसको"}


def clean(raw: str) -> str:
    s = raw.strip().replace("\u2019", "'").rstrip(".!?,।").strip()
    s = re.sub(_POLITE, "", s, flags=re.I)
    return re.sub(r",? (please|na|yaar|प्लीज)$", "", s, flags=re.I).strip()


def _app(name: str) -> str | None:
    name = re.sub(r"^(the|my|mera|meri) | (app|application|wala app|ऐप)$", "", name.strip(), flags=re.I).strip()
    if not name or len(name.split()) > 4 or _TASK.search(name) or name.lower() in _PRONOUN:
        return None
    return name


def opened(text: str) -> str | None:
    """The app in "open X", "X kholo", "X खोलो"."""
    m = re.fullmatch(r"(?:open|launch|start|kholo|खोलो) (.+)", text, re.I) or re.fullmatch(
        r"(.+?)(?: ko| को)? (?:kholo|khol do|khol de|kholiye|open karo|open kar do|open kro|chalu karo|start karo|"
        r"खोलो|खोल दो|खोलिए|ओपन करो|ओपन कर दो|चालू करो|स्टार्ट करो)", text, re.I)
    return _app(m[1]) if m else None


class Router:
    def __init__(self) -> None:
        self._scrolled: tuple[float, int] | None = None

    def match(self, raw: str, now: float | None = None) -> list[Step] | None:
        now = time.monotonic() if now is None else now
        text = clean(raw)
        low = text.lower()
        if not text:
            return None
        recent = self._scrolled if self._scrolled and now - self._scrolled[0] < 15 else None
        if recent and low in ("again", "more", "scroll more", "aur", "aur scroll karo", "और"):
            return self._scroll(recent[1], now)
        if recent and low in ("a little more", "a bit more", "thoda aur", "थोड़ा और"):
            return self._scroll(int(recent[1] / 2) or recent[1], now)
        if low in _SLOW or (low == "keep going" and recent):
            return [Step("glide", n=-1)]
        if low in _SLOW_UP:
            return [Step("glide", n=1)]
        if re.fullmatch(r"(scroll|go) (all the way )?(down )?to the (very )?(bottom|end)( of (the|this) page)?|sabse neeche( jao)?|सबसे नीचे( जाओ)?", low):
            return [Step("glide", n=-1, flag=True)]
        if re.fullmatch(r"(scroll|go) (all the way )?(back )?(up )?to the (very )?top( of (the|this) page)?|sabse upar( jao)?|सबसे ऊपर( जाओ)?", low):
            return [Step("glide", n=1, flag=True)]
        m = re.fullmatch(r"scroll (up|down)(?: (.+))?", low)
        if m and (m[2] or "") in _AMOUNT:
            return self._scroll((1 if m[1] == "up" else -1) * _AMOUNT[m[2] or ""], now)
        m = re.fullmatch(r"(thoda |थोड़ा )?(neeche|niche|upar|नीचे|ऊपर)( scroll)?( karo| करो| jao| जाओ)?", low)
        if m:
            size = 2 if m[1] else 6
            return self._scroll(size if m[2] in ("upar", "ऊपर") else -size, now)
        self._scrolled = None
        if low in _FIXED:
            return [Step("key", text=_FIXED[low])]
        if re.fullmatch(r"(open|show)( me)?( the| my)? notifications?( cent(er|re))?|notifications? dikhao|नोटिफिकेशन दिखाओ", low):
            return [Step("notifications")]
        m = re.fullmatch(r"(?:press |hit )(?:the )?(.+)", low)
        if m and combo(m[1]):
            return [Step("key", text=combo(m[1]) or "")]
        if re.match(r"(control|ctrl|alt|shift|windows)\b", low):
            keys = combo(low)
            if keys and "+" in keys:
                return [Step("key", text=keys)]
        web = self._web(text)
        if web:
            return [web]
        app = opened(text)
        if app:
            site = site_name(app)
            # "open youtube" means the site unless an app has that name; Hands checks.
            return [Step("open", text=app, name=site or "")]
        m = re.fullmatch(r"type (.+)", text, re.I)
        if m and not _TASK.search(m[1]) and not re.match(r"(a|an|the|my|some|this|that)\b", m[1], re.I):
            return [Step("type", n=-1, text=m[1])]
        if low in ("click", "click here", "click it", "click this", "click that", "yahan click karo", "यहाँ क्लिक करो"):
            return [Step("here", n=1)]
        if low in ("double click", "double-click"):
            return [Step("here", n=2)]
        if low in ("right click", "right-click"):
            return [Step("here", n=1, flag=True)]
        m = re.fullmatch(r"(?:click on|click|tap|press|choose|select) (?:the )?(?:button )?(.+)", text, re.I) or re.fullmatch(
            r"(.+?) (?:par|pe|पर) (?:click karo|click kro|dabao|क्लिक करो|दबाओ)", text, re.I)
        if m and len(m[1].split()) <= 6:
            return [Step("label", name=re.sub(r" (button|link|tab|icon|field|बटन)$", "", m[1], flags=re.I))]
        return None

    def _scroll(self, notches: int, now: float) -> list[Step]:
        self._scrolled = (now, notches)
        return [Step("scroll", n=notches)]

    @staticmethod
    def _web(text: str) -> Step | None:
        for pattern, site, query in (
            (r"(?:search|find|look up) (?:on |in )?(\S+(?: \S+)?) for (.+)", 1, 2),
            (r"(?:search|find|look up) (?:for )?(.+) (?:on|in) (\S+(?: \S+)?)", 2, 1),
            (r"(\S+(?: \S+)?) (?:par|pe|mein|me|पर|में) (.+?) (?:search karo|search kro|dhundo|dhoondo|सर्च करो|ढूंढो)", 1, 2),
            (r"(google) (.+)", 1, 2),
        ):
            m = re.fullmatch(pattern, text, re.I)
            if not m:
                continue
            name, words = site_name(m[site]), m[query].strip()
            longer = re.search(r"\b(then|and (click|open|play|send|type|scroll|go|find|select|show|tell|read)|aur|phir)\b|और|फिर", words, re.I)
            if name and words and not longer and site_url(name, words):
                return Step("web", name=name, text=words)
        return None


def early(partial: str) -> str | None:
    """While the user still talks: the app in "open Spotify and ...", once the
    next word shows that the name is complete."""
    m = re.match(r"(?:open|launch) (.+?)(?:,| and| then) \S", clean(partial) + " ", re.I) or re.match(
        r"(.+?) (?:kholo|open karo|खोलो|ओपन करो)(?:,| aur| और| phir| फिर) \S", clean(partial) + " ", re.I)
    return _app(m[1]) if m else None


_MODEL = re.compile(
    r"(?:switch to|use|change to|change model to) (?:the )?(auto|haiku|sonnet|opus|fable)(?: model)?|"
    r"(auto|haiku|sonnet|opus|fable)(?: model)? (?:lagao|use karo|chalao|par switch karo|pe switch karo|par jao|pe jao)", re.I)


def model_wanted(text: str) -> str | None:
    m = _MODEL.fullmatch(clean(text))
    return (m[1] or m[2]).lower() if m else None


def same_name(spoken: str, labels: list[str]) -> int | None:
    """The index of the one control with that name. Two matches go to Claude."""
    numbers = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
               "eight": "8", "nine": "9", "ten": "10"}
    want = " ".join(numbers.get(w, w) for w in plain(spoken).split())
    hits = [i for i, label in enumerate(labels) if want and plain(label) == want]
    return hits[0] if len(hits) == 1 else None
