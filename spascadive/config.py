"""Settings, kept in ~/.spasca-dive/config.json. Nothing secret is stored here."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

HOME = Path.home() / ".spasca-dive"

AUTO = "auto"
DOCKS = {"free", "top", "bottom", "left", "right", "top-left", "top-right", "bottom-left", "bottom-right"}
LADDER = ["haiku", "sonnet", "opus"]  # auto starts at the left and moves right when a job is hard


@dataclass
class Config:
    model: str = AUTO  # or a model id, which then does everything
    ladder: list[str] = field(default_factory=lambda: list(LADDER))
    folder: str = ""  # working folder; empty means the folder Spasca Dive was started for
    language: str = "en"  # "en" = Windows built-in speech, "hi" = local Whisper
    talk_key: str = "right ctrl"
    whisper_model: str = "small"
    speak: str = "hands_free"  # "off", "hands_free" or "always"
    fillers: bool = False  # say "On it" when a request takes a moment
    name_first: bool = False  # hands-free only listens after "Spasca Dive"
    early_open: bool = True  # "open Spotify and ..." opens it while you still talk
    pictures: bool = True  # the model may ask for a picture of the screen
    ask_first: bool = True  # sending, deleting and the like wait for a yes
    dock: str = "top"  # where the tab sticks: an edge, a corner such as "top-left", or "free"
    panel_x: float = 0.5  # the middle of the tab, as a part of the screen
    panel_y: float = 0.0
    stop_phrases: list[str] = field(
        default_factory=lambda: ["stop stop", "mayday mayday", "code red", "ruko ruko"]
    )
    confirm_timeout_s: int = 60
    use_claude_memory: bool = True  # give the model this folder's CLAUDE.md and memory index

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = path or HOME / "config.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        cfg = cls(**{k: v for k, v in raw.items() if k in known})
        cfg.ladder = [m for m in cfg.ladder if isinstance(m, str) and m] or list(LADDER)
        if cfg.language not in ("en", "hi"):
            cfg.language = "en"
        if cfg.dock not in DOCKS:
            cfg.dock = "top"
        for name in ("panel_x", "panel_y"):
            value = getattr(cfg, name)
            ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value == value
            setattr(cfg, name, max(0.0, min(1.0, float(value))) if ok else 0.5)
        # An empty list would leave the user without a spoken stop.
        if not [p for p in cfg.stop_phrases if str(p).strip()]:
            cfg.stop_phrases = cls().stop_phrases
        return cfg

    def save(self, path: Path | None = None) -> None:
        path = path or HOME / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
