"""What runs at once, what asks first, what never runs. No model is involved.

The rules are deliberately plain: when a rule cannot tell, it asks.
"""

from __future__ import annotations

import re
from pathlib import Path

ALLOW, ASK, DENY = "allow", "ask", "deny"

# ---------------------------------------------------------------- stop phrase

_DEVANAGARI = {
    "स्टॉप": "stop", "स्टाप": "stop", "स्टोप": "stop",
    "रुको": "ruko", "रूको": "ruko", "रुकिए": "ruko", "रुक": "ruko",
    "मेडे": "mayday", "मेडै": "mayday", "मेयडे": "mayday",
    "कोड": "code", "रेड": "red",
}
_LATIN = {"rukho": "ruko", "luko": "ruko", "rukko": "ruko", "roko": "ruko", "rukko": "ruko", "rooko": "ruko", "mede": "mayday", "medey": "mayday"}


def words(text: str) -> list[str]:
    text = re.sub(r"\bmay\s+day\b", "mayday", text.lower())
    # \w leaves out Devanagari vowel signs, so keep that block explicitly.
    found = re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", text)
    return [_DEVANAGARI.get(w, _LATIN.get(w, w)) for w in found]


def is_stop(text: str, phrases: list[str]) -> bool:
    heard = words(text)
    for phrase in phrases:
        want = words(phrase)
        if want and any(heard[i : i + len(want)] == want for i in range(len(heard) - len(want) + 1)):
            return True
    # A lone "stop" / "ruko" is the whole message: that is a stop too.
    return bool(heard) and set(heard) <= {"stop", "ruko", "mayday"}


_YES = {"yes", "yeah", "yep", "haan", "han", "ha", "haa", "ok", "okay", "karo", "sure", "confirm", "हां", "हाँ", "हा", "करो", "ओके", "जी"}
_NO = {"no", "nope", "nahi", "nahin", "na", "mat", "cancel", "dont", "don", "not", "नहीं", "नही", "मत", "ना", "कैंसल"}


def yes_or_no(text: str) -> bool | None:
    """True, False, or None when the answer is unclear. A "no" word always wins."""
    heard = set(words(text))
    if heard & _NO or heard & {"stop", "ruko", "mayday"}:
        return False
    if heard & _YES and len(heard) <= 5:
        return True
    return None


# -------------------------------------------------------------- screen actions

_RISKY_NAME = re.compile(
    r"\b(send|delete|remove|erase|discard|pay|buy|purchase|order|checkout|check out|subscribe|transfer|withdraw|"
    r"submit|post|publish|tweet|share|reply|forward|confirm|approve|accept|agree|authori[sz]e|"
    r"uninstall|format|reset|sign in|log in|login|sign out|log out|shut down|restart|empty recycle bin|"
    r"don'?t save|replace|overwrite|install|run anyway|deploy|merge|push|bhej\w*|hatao|mitao)\b"
    r"|भेज|हटा|मिटा|डिलीट|भुगतान|खरीद|सेंड",
    re.I,
)
_MONEY = re.compile(
    r"\b(pay|buy|purchase|order|checkout|check out|subscribe|transfer|withdraw|sign in|log in|login|authori[sz]e|"
    r"uninstall|format|reset|run anyway|shut down)\b|भुगतान|खरीद|^Run |^Open |terminal", re.I)


def always_asks(why: str) -> bool:
    """Asked even when the owner switched questions off: money, logins, running programs."""
    return bool(_MONEY.search(why))


_MESSAGING = re.compile(
    r"whatsapp|telegram|slack|discord|teams|messenger|instagram|signal|outlook|gmail|thunderbird|mail|"
    r"linkedin|twitter|facebook|reddit|/ x\b|threads|compose|new message",
    re.I,
)
_TERMINALS = {
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe",
    "wsl.exe", "bash.exe", "mintty.exe", "putty.exe", "git-bash.exe", "alacritty.exe", "wezterm-gui.exe",
}
_ALWAYS_ASK_KEYS = {
    "alt+f4", "shift+delete", "ctrl+enter", "ctrl+w", "ctrl+shift+w", "win+l", "ctrl+alt+delete", "alt+s", "delete",
}
_NEVER_KEYS = {"win+r", "win+x"}  # a way around the shell rules below


def norm_combo(combo: str) -> str:
    alias = {"control": "ctrl", "return": "enter", "del": "delete", "windows": "win", "cmd": "win", "escape": "esc"}
    parts = [alias.get(p, p) for p in re.split(r"\s*\+\s*", combo.strip().lower()) if p]
    mods = [m for m in ("ctrl", "alt", "shift", "win") if m in parts]
    return "+".join(mods + [p for p in parts if p not in ("ctrl", "alt", "shift", "win")])


def judge_click(name: str) -> tuple[str, str]:
    if not name.strip():
        return ALLOW, ""
    # Long names are document text or links, not a button's label.
    if len(name) <= 60 and _RISKY_NAME.search(name):
        return ASK, f'Press "{name.strip()}"'
    return ALLOW, ""


def judge_key(combo: str, process: str, title: str, focused: str = "") -> tuple[str, str]:
    combo = norm_combo(combo)
    if combo in _NEVER_KEYS:
        return DENY, f"{combo} is blocked; use the shell tool, which has its own check"
    if combo in _ALWAYS_ASK_KEYS:
        return ASK, f"Press {combo} in {title or process}"
    if combo == "enter":
        if process.lower() in _TERMINALS:
            return ASK, f"Press Enter in the terminal {title or process}"
        if _MESSAGING.search(title) or _MESSAGING.search(process):
            return ASK, f"Press Enter in {title or process} (this can send a message)"
    if combo in ("enter", "space") and judge_click(focused)[0] == ASK:
        return ASK, f'Press "{focused}"'
    return ALLOW, ""


def judge_type(text: str, enter: bool, process: str, title: str, password: bool) -> tuple[str, str]:
    if password:
        return DENY, "this is a password field; the user types passwords themselves"
    if process.lower() in _TERMINALS:
        return ASK, f"Type into the terminal: {text[:200]}"
    if (enter or "\n" in text) and (_MESSAGING.search(title) or _MESSAGING.search(process)):
        return ASK, f"Type and send in {title or process}: {text[:200]}"
    return ALLOW, ""


_RUNNABLE = {
    ".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".scr", ".com", ".pif",
    ".reg", ".hta", ".jar", ".py", ".pyw", ".lnk", ".url", ".cpl", ".msc", ".appx", ".msix", ".iso", ".chm",
}


def judge_open(target: str) -> tuple[str, str]:
    target = target.strip()
    if re.match(r"https?://", target, re.I):
        return ALLOW, ""
    if re.match(r"[a-z][a-z0-9+.-]+:", target, re.I) and not re.match(r"[a-z]:[\\/]", target, re.I):
        return ASK, f"Open {target}"
    if target.startswith(("\\\\", "//")):
        return ASK, f"Open the network path {target}"
    if Path(target).suffix.lower() in _RUNNABLE:
        return ASK, f"Run {target}"
    return ALLOW, ""


# -------------------------------------------------- Claude Code's own tools

_SENSITIVE = re.compile(
    r"\.ssh|\.aws|\.gnupg|\.kube|(^|[\\/\s\"'])\.env|\.credentials|credentials?\.json|id_rsa|id_ed25519|\.pem\b|\.pfx\b|"
    r"\.kdbx|login data|cookies|token|secret|passw|\.spasca-dive|[\\/]startup[\\/]",
    re.I,
)
_READ_ONLY = {
    "ls", "dir", "cat", "type", "head", "tail", "wc", "grep", "rg", "pwd", "echo", "du", "df", "tree", "stat", "file",
    "date", "whoami", "hostname", "sort", "uniq", "cut", "get-childitem", "gci", "get-content", "gc", "get-item",
    "select-object", "select", "sort-object", "measure-object", "format-table", "ft", "format-list", "fl",
    "select-string", "get-date", "get-process", "get-location", "test-path", "resolve-path", "get-psdrive",
    "get-volume", "get-computerinfo", "where-object", "where", "foreach-object", "group-object", "convertto-json", "systeminfo", "tasklist", "out-string", "cd", "set-location",
}
_GIT_READ = {"status", "log", "diff", "show", "rev-parse", "ls-files", "blame", "shortlog"}


def _plain_blocks(command: str) -> str:
    """Drop PowerShell blocks that only compute with $_, such as
    @{N='MB';E={[math]::Round($_.Length/1MB)}}. Anything else keeps its braces
    and so gets asked about. Calling a method on $_ is never plain."""

    def plain(block: re.Match) -> str:
        body = re.sub(r"'[^']*'", "", block[1])
        if '"' in body or re.search(r"\$_(\.\w+)*\.(?!ToString\()\w+\(", body):
            return block[0]
        body = re.sub(r"\$_(\.\w+)*(\(\))?|\[math\]::(Round|Floor|Ceiling)|-(gt|lt|ge|le|eq|ne|like|notlike|match|notmatch|and|or|not)\b"
                      r"|\b\d+(\.\d+)?([KMGT]B)?\b|\b(N|E|L|Name|Expression|Label)\b", "", body, flags=re.I)
        return " " if re.fullmatch(r"[\s()+\-*/%,;=.@]*", body) else block[0]

    before = None
    while before != command:
        before, command = command, re.sub(r"@?\{([^{}]*)\}", plain, command)
    return command


def judge_command(command: str) -> tuple[str, str]:
    ask = (ASK, f"Run: {command.strip()[:400]}")
    command = _plain_blocks(command)
    if _SENSITIVE.search(command) or re.search(r"[>`{}]|\$\(|<\(|\\\\[\w.]+\\|//[\w.]+/", command):
        return ask
    segments = [s.strip() for s in re.split(r"\|\||&&|[|;&\n]", command) if s.strip()]
    if not segments:
        return ask
    for segment in segments:
        parts = segment.split()
        name = parts[0].strip("\"'").lower()
        if name == "git" and len(parts) > 1 and parts[1] in _GIT_READ and "--output" not in segment and "--ext-diff" not in segment:
            continue
        # sort -o, tree -o, date -s and rg --pre write files, change state or run programs.
        if name in {"sort", "tree"} and re.search(r"\s-{1,2}o", segment):
            return ask
        if name == "date" and re.search(r"\s(-s|--set)", segment):
            return ask
        if name == "rg" and "--pre" in segment:
            return ask
        if name not in _READ_ONLY:
            return ask
    return ALLOW, ""


def inside(path: str, folder: str) -> bool:
    try:
        target = Path(path)
        if not target.is_absolute():
            target = Path(folder) / target
        return target.resolve().is_relative_to(Path(folder).resolve())
    except (OSError, ValueError):
        return False


def judge_tool(name: str, args: dict, folder: str) -> tuple[str, str]:
    if name in ("Bash", "PowerShell"):
        command = str(args.get("command", ""))
        kind, why = judge_command(command)
        said = " ".join(str(args.get("description", "")).split())[:90]
        # The model's own words first, for people; the real command always below them.
        return kind, f"{said}?\n{' '.join(command.split())[:220]}" if kind == ASK and said else why
    if name in ("Read", "Glob", "Grep"):
        where = " ".join(str(args.get(k, "")) for k in ("file_path", "path", "pattern", "glob"))
        if _SENSITIVE.search(where) or where.strip().startswith(("\\\\", "//")):
            return ASK, f"Read {where.strip()[:300]}"
        return ALLOW, ""
    if name in ("Write", "Edit"):
        path = str(args.get("file_path", ""))
        if not path:
            return DENY, "no file path"
        runnable = Path(path).suffix.lower() in _RUNNABLE - {".py", ".js"}
        if _SENSITIVE.search(path) or runnable or not inside(path, folder):
            return ASK, f"{'Write' if name == 'Write' else 'Change'} the file {path}"
        return ALLOW, ""
    if name == "WebSearch":
        return ALLOW, ""
    return ASK, f"Use the tool {name}"
