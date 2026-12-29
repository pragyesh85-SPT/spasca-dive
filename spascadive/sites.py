"""Sites that open or search directly, so nobody hunts for an address bar.
The table comes from OsmoDive (MIT), with Indian shops and services added."""

from __future__ import annotations

import re
from urllib.parse import quote

SITES: dict[str, tuple[str, str]] = {
    "google": ("https://www.google.com/", "https://www.google.com/search?q="),
    "youtube": ("https://www.youtube.com/", "https://www.youtube.com/results?search_query="),
    "instagram": ("https://www.instagram.com/", "https://www.instagram.com/explore/search/keyword/?q="),
    "wikipedia": ("https://en.wikipedia.org/", "https://en.wikipedia.org/w/index.php?search="),
    "reddit": ("https://www.reddit.com/", "https://www.reddit.com/search/?q="),
    "github": ("https://github.com/", "https://github.com/search?q="),
    "amazon": ("https://www.amazon.in/", "https://www.amazon.in/s?k="),
    "flipkart": ("https://www.flipkart.com/", "https://www.flipkart.com/search?q="),
    "linkedin": ("https://www.linkedin.com/", "https://www.linkedin.com/search/results/all/?keywords="),
    "x": ("https://x.com/", "https://x.com/search?q="),
    "facebook": ("https://www.facebook.com/", "https://www.facebook.com/search/top?q="),
    "gmail": ("https://mail.google.com/", "https://mail.google.com/mail/u/0/#search/"),
    "drive": ("https://drive.google.com/", "https://drive.google.com/drive/search?q="),
    "maps": ("https://www.google.com/maps", "https://www.google.com/maps/search/"),
    "whatsapp": ("https://web.whatsapp.com/", ""),
    "claude": ("https://claude.ai/", ""),
    "vercel": ("https://vercel.com/dashboard", ""),
}
_ALIAS = {
    "twitter": "x", "google maps": "maps", "you tube": "youtube", "insta": "instagram", "git hub": "github",
    "linked in": "linkedin", "google drive": "drive", "whatsapp web": "whatsapp", "the web": "google", "web": "google",
    "internet": "google", "यूट्यूब": "youtube", "गूगल": "google", "इंस्टाग्राम": "instagram", "जीमेल": "gmail",
}


def site_name(raw: str) -> str | None:
    """A known site, or a plain domain. Never a path or a full link."""
    s = raw.lower().strip().replace(" dot ", ".")
    s = _ALIAS.get(s, s)
    if s in SITES:
        return s
    bare = s.removeprefix("www.")
    if bare.endswith(".com") and bare[:-4] in SITES:
        return bare[:-4]
    return bare if re.fullmatch(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}", bare) else None


def site_url(site: str, query: str = "") -> str | None:
    if site in SITES:
        home, search = SITES[site]
        return search + quote(query, safe="") if query and search else None if query else home
    return None if query else f"https://{site}/"


def was_said(site: str, request: str) -> bool:
    """A site outside the table opens only when the user named it. Text on a
    page can otherwise talk the model into sending words to a strange server."""
    if site in SITES:
        return True
    heard = request.lower().replace(" dot ", ".")
    return site in heard or site.split(".")[0] in re.findall(r"[a-z0-9-]+", heard)
