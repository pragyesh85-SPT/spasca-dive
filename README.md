# Spasca Dive

[![Spasca Dive launch film](docs/poster.jpg)](https://pragyesh85-spt.github.io/spasca-dive/)

**[Watch the film and the demo](https://pragyesh85-spt.github.io/spasca-dive/)**

Talk to your Windows PC and watch it do the work.

"Open Notepad and write: meeting tomorrow at ten." The pointer glides, Notepad opens, the words appear. A small tab on the screen shows what it heard, its to-do list and what it is doing now.

It works through [Claude Code](https://code.claude.com), installed and signed in by you. Spasca Dive is an independent project, not made or endorsed by Anthropic.

## Start

You need Windows 10 (2004) or 11, Python 3.11 or newer, and Claude Code signed in (run `claude` once).

Double-click `START.bat`. The first start sets itself up. To work in another folder, pass it: `START.bat "D:\My project"`, or change it in the settings.

## Use

| Do this | To |
|---|---|
| Hold **Right Ctrl** and speak | give a request |
| Tap **Right Ctrl** twice | switch the listening language between English and Hindi |
| Say "stop stop", "mayday mayday", "code red" or "ruko ruko" | stop everything |
| Press **Esc** twice, or Stop on the tab | stop everything |
| Drag the tab | put it anywhere: it sticks to edges and corners, or floats free |
| Click the model name on the tab | choose Auto or any model your plan has |

You can start up to three jobs side by side. They think at the same time and take turns with the mouse. Move the mouse yourself and the job pauses.

## Which model does what

| Request | Who does it |
|---|---|
| "Open Chrome", "scroll down", "copy", "search YouTube for..." | nobody: it runs at once, with no AI |
| Ordinary work on the screen | the first model, Haiku |
| Hard, or the job is stuck | the next one: Sonnet, then Opus |
| Files, folders, code, research | a Claude Code agent in the background, with your folder's notes |

Measured on a 4-core i5-6400 with Haiku: open Calculator 0.7 s, "multiply 42 by 7" 1.2 s, open Notepad and type a sentence 1.7 s, press a button by name 1.4 s, stop 0.03 s. These times start after the words are written down. Hindi speech adds about 0.7 s for a short sentence.

## What asks first

- Sending, deleting, posting and closing windows wait for your yes. No answer in 60 seconds means no.
- Payments, logins, starting programs and shell commands that change something ask even when you switch questions off.
- It never types into a password field and does not read password managers.
- Before the file agent changes a file, the old one is copied to `~/.spasca-dive/backups`.

These are rules in code, not guarantees. A model can press the wrong button. Do not use it for banking.

## What leaves your PC

- **To Anthropic**, through Claude Code: your request, the names of controls in the window in front, sometimes its text, and one picture of the window when names are not enough. The file agent sends what it reads.
- **To Microsoft**: your voice in English, because it uses Windows' own dictation. Your voice in Hindi stays on the PC (Whisper).
- **To us**: nothing. There is no analytics.

## Your Claude plan

Spasca Dive starts the unmodified `claude` program on your PC and never touches your login. Requests count toward your own limits; the tab shows how much is used. Anthropic's terms are for ordinary, individual use, and they do not let developers offer Claude.ai login or plan limits as part of their own product. If you build something for other people on this, use an API key. Claude Code uses `ANTHROPIC_API_KEY` by itself when it is set.

## Known limits

- The tab stays on the main screen when you have several.
- Early version, tested on one Windows 10 PC. Speech through a live microphone and the spoken stop phrases need more testing.
- Numbers spoken in Hindi are sometimes misheard. Say them in English.
- Hands-free listens in English only: Windows has no Hindi dictation.
- Apps that run as administrator cannot be controlled.
- Not included from OsmoDive: eye tracking, ChatGPT or local models, and connected cloud voices.

## Report a problem

Open an [issue](https://github.com/pragyesh85-SPT/spasca-dive/issues) and say what you asked for and what happened. `%USERPROFILE%\.spasca-dive\errors.log` helps: it has the kind of error and the place in the code, not your requests or what was on your screen.

## Develop

```powershell
.venv\Scripts\python.exe -m pip install pytest==8.3.5
.venv\Scripts\python.exe -m pytest
```

`SPASCA_DIVE_TRACE=1` prints each line the model writes.

`engine.py` routes and runs jobs, `hands.py` acts, `eyes.py` and `uia.py` read the screen, `safety.py` holds the rules, `voice.py` listens and speaks, `claude.py` talks to Claude Code, `ui/` is the tab.

## Credits

Built on ideas and some code from [OsmoDive](https://github.com/shreyvaughn/osmodive) by Shrey Vaughn and [Freefall](https://github.com/walidboulanouar/freefall), both MIT. See [NOTICE](NOTICE). MIT licensed.
