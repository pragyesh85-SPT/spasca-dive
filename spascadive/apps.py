"""Find an installed app by the name a person says."""

from __future__ import annotations

import difflib
import json
import re
import subprocess
import threading

ALIASES = {
    "calc": "calculator", "chrome": "google chrome", "vs code": "visual studio code", "vscode": "visual studio code",
    "explorer": "file explorer", "word": "word", "edge": "microsoft edge", "files": "file explorer",
}


def _plain(name: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", name.lower()))


def best(name: str, apps: dict[str, str]) -> str | None:
    """The AppID for a spoken name, or None. Never guesses between weak matches."""
    want = _plain(ALIASES.get(_plain(name), name))
    if not want:
        return None
    names = {_plain(k): v for k, v in apps.items()}
    if want in names:
        return names[want]
    starts = sorted((k for k in names if k.startswith(want + " ") or k.endswith(" " + want)), key=len)
    if starts:
        return names[starts[0]]
    close = difflib.get_close_matches(want, names, n=1, cutoff=0.84)
    return names[close[0]] if close else None


class Apps:
    def __init__(self) -> None:
        self._apps: dict[str, str] = {}
        self._ready = threading.Event()
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                capture_output=True, encoding="utf-8", errors="replace", timeout=40,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ).stdout
            rows = json.loads(out or "[]")
            rows = rows if isinstance(rows, list) else [rows]
            self._apps = {r["Name"]: r["AppID"] for r in rows if r.get("Name") and r.get("AppID")}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        finally:
            self._ready.set()

    def find(self, name: str) -> str | None:
        self._ready.wait(15)
        return best(name, self._apps)

    def names(self) -> list[str]:
        self._ready.wait(15)
        return list(self._apps)
