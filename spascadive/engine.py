"""Jobs: routes a request, runs up to three at once, and remembers the last few.

    instant  no AI            open, scroll, copy, click by name
    quick    first model      ordinary work on the screen
    strong   next models      when the model says `hard`, or a job stops moving
    work     agent with tools files, folders, code, research, in the background

The mouse and keyboard are shared: jobs think side by side and take turns.
"""

from __future__ import annotations

import itertools
import json
import os
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import errors, prompt, router, safety, win
from .apps import Apps
from .claude import ClaudeError, Quick, Worker
from .config import AUTO, HOME, Config
from .eyes import Eyes, Picture, View
from .hands import Declined, Hands, Miss, Refused, Screen, settle
from .server import ToolServer
from .steps import ENDS, Step, parse
from .win import Stopped, StopFlag, TookOver

TRACE = bool(os.environ.get("SPASCA_DIVE_TRACE"))  # for debugging: prints what the model writes
ROUNDS, SECONDS, SIDE_BY_SIDE = 40, 15 * 60, 3


@dataclass
class Job:
    id: int
    request: str
    stop: StopFlag = field(default_factory=StopFlag)
    kind: str = "quick"  # instant, quick, work
    model: str = ""
    state: str = "thinking"  # thinking, acting, waiting, done, failed, stopped
    now: str = ""
    history: list[str] = field(default_factory=list)
    plan: list[str] = field(default_factory=list)
    ticks: int = 0
    result: str = ""
    options: list[str] = field(default_factory=list)
    window: int = 0
    title: str = ""
    began: float = field(default_factory=time.monotonic)
    open_mic: bool = False
    already: str = ""  # the app that opened while they still talked

    @property
    def live(self) -> bool:
        return self.state in ("thinking", "acting", "waiting")

    def card(self) -> dict[str, Any]:
        return {"id": self.id, "request": self.request, "state": self.state, "now": self.now, "kind": self.kind,
                "model": self.model, "result": self.result, "options": self.options if not self.live else [],
                "plan": [{"text": t, "done": i < self.ticks or self.state == "done", "current": i == self.ticks and self.live}
                         for i, t in enumerate(self.plan)]}


class Engine:
    """`emit(kind, value)` may be called from any thread."""

    def __init__(self, cfg: Config, folder: str, screen: Screen, own_rects: Callable[[], list],
                 emit: Callable[[str, Any], None]) -> None:
        self.cfg, self.folder, self.emit = cfg, folder, emit
        self.eyes, self.apps = Eyes(own_rects), Apps()
        self.hands = Hands(self.eyes, self.apps, screen, lambda: self.folder, lambda: self.cfg.ask_first)
        self.screen, self.router = screen, router.Router()
        self.jobs: list[Job] = []
        self.talk: deque[Job] = deque(maxlen=8)
        self.hold = threading.Event()  # set while the owner talks: nothing clicks meanwhile
        self._mouse = threading.Lock()
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self._quicks: list[Quick] = []
        self._worker: Worker | None = None
        self._work_job: Job | None = None
        self.server = ToolServer(TOOLS, self.tool)

    # ------------------------------------------------------------- lifecycle

    def start(self) -> None:
        threading.Thread(target=self._warm, daemon=True).start()

    def _warm(self) -> None:
        quick = self._quick()
        try:
            quick.warm()
            self.emit("ready", None)
        finally:
            quick.lock.release()
        try:
            self._get_worker().warm(self.first_model)
        except ClaudeError as e:
            self.emit("problem", str(e))

    def _get_worker(self) -> Worker:
        with self._lock:
            if self._worker is None:
                self._worker = Worker(self.folder, self.cfg.use_claude_memory, self.server.url, self.server.token, self.emit)
            return self._worker

    def _quick(self) -> Quick:
        """An idle session, locked for the caller. More are made as jobs overlap."""
        with self._lock:
            for q in self._quicks:
                if q.lock.acquire(blocking=False):
                    return q
            q = Quick(prompt.instructions(self.folder, self.apps.names()), self.folder, self.first_model, self.emit)
            q.lock.acquire()
            self._quicks.append(q)
            return q

    def close(self) -> None:
        self.stop_all()
        for q in self._quicks:
            q.close()
        if self._worker:
            self._worker.close()
        self.server.close()

    def set_folder(self, folder: str) -> None:
        self.stop_all()
        with self._lock:
            old, self._quicks = self._quicks, []
            worker, self._worker = self._worker, None
        self.folder = folder
        for q in old:
            q.close()
        if worker:
            worker.close()
        self.start()

    # -------------------------------------------------------- model routing

    @property
    def first_model(self) -> str:
        return self.cfg.ladder[0] if self.cfg.model == AUTO else self.cfg.model

    def stronger(self, model: str) -> str | None:
        """The next model up, only in auto: a model picked by hand is a choice."""
        if self.cfg.model != AUTO or model not in self.cfg.ladder:
            return None
        rest = self.cfg.ladder[self.cfg.ladder.index(model) + 1 :]
        return rest[0] if rest else None

    # --------------------------------------------------------------- requests

    @property
    def busy(self) -> bool:
        return any(j.live for j in self.jobs)

    def stop_all(self) -> bool:
        live = [j for j in self.jobs if j.live]
        for j in live:
            j.stop.set()
        self.hold.clear()
        return bool(live)

    def stop_job(self, number: int) -> None:
        for j in self.jobs:
            if j.id == number:
                j.stop.set()

    def ask(self, request: str, open_mic: bool = False, already: str = "") -> Job | None:
        """Take a request. Returns at once; the work happens on its own thread."""
        request = request.strip()
        if not request:
            return None
        steps = None if already else self.router.match(request)
        with self._lock:
            if steps and steps[0].verb == "glide":
                for j in self.jobs:  # a new scroll replaces the old one
                    if j.live and j.kind == "instant":
                        j.stop.set()
            job = Job(next(self._ids), request, open_mic=open_mic, already=already)
            if steps:
                job.kind = "instant"
            elif sum(j.live and j.kind == "quick" for j in self.jobs) >= SIDE_BY_SIDE:
                self.emit("notice", "Three jobs are already running. Say stop, or wait for one to finish.")
                return None
            self.jobs = [j for j in self.jobs if j.live] + [job]
        self._show(job)
        threading.Thread(target=self._run, args=(job, steps), daemon=True, name=f"job-{job.id}").start()
        return job

    def scroll_speed(self, factor: float) -> bool:
        """ "faster" / "slower" while it scrolls by itself."""
        if not any(j.live and j.kind == "instant" for j in self.jobs):
            return False
        self.hands.glide_speed = max(0.3, min(5.0, self.hands.glide_speed * factor))
        return True

    def _show(self, job: Job, now: str | None = None, state: str | None = None) -> None:
        if now is not None:
            job.now = now
        if state is not None:
            job.state = state
        self.emit("job", job.card())

    def _run(self, job: Job, steps: list[Step] | None) -> None:
        try:
            if steps:
                self._instant(job, steps)
            else:
                self._quick_job(job)
            if job.state in ("thinking", "acting", "waiting"):
                self._show(job, "", "done")
        except Stopped:
            job.result = ""
            self._show(job, "", "stopped")
        except TookOver:
            job.result = "I paused because you took the mouse."
            self._show(job, "", "stopped")
        except Declined as e:
            job.result = str(e).capitalize() + "."
            self._show(job, "", "stopped")
        except (Refused, Miss, ClaudeError) as e:
            job.result = str(e)[:1].upper() + str(e)[1:]
            self._show(job, "", "failed")
        except Exception as e:  # a job must never take the app down
            errors.note(e)
            job.result = "Something broke on my side, so I stopped. Please try again."
            self._show(job, "", "failed")
        finally:
            try:
                w = self.eyes.front()
                job.window, job.title = job.window or w.hwnd, job.title or w.title
            except Exception:
                pass
            self.talk.append(job)
            if job.result:
                self.emit("say", {"text": job.result, "ok": job.state == "done", "id": job.id})

    # --------------------------------------------------------------- instant

    def _instant(self, job: Job, steps: list[Step]) -> None:
        with self._mouse:
            for s in steps:
                if s.verb == "label":
                    view = self.eyes.scan()
                    at = router.same_name(s.name, [e.name for e in view.elements])
                    if at is None:
                        break  # not one clear match: Claude picks
                    s = Step("click", n=at + 1, name=view.elements[at].name)
                else:
                    view = View(self.eyes.front())
                self._show(job, words(s), "acting")
                try:
                    job.history.append(self.hands.run(s, view, job.request, job.stop))
                except Miss:
                    if s.verb not in ("open", "click"):
                        raise
                    break  # no such app: Claude may know what was meant
            else:
                return
        job.kind = "quick"
        self._quick_job(job)

    # ----------------------------------------------------------- quick, strong

    def _wait_for_owner(self, job: Job) -> None:
        while self.hold.is_set():
            job.stop.sleep(0.05)
        job.stop.check()

    def _scene(self, job: Job, view: View, read: bool, listing: bool, picture: Picture | None) -> str:
        x, y = win.cursor()
        spoken = f" {job.request.lower()} "
        pointed = any(f" {w} " in spoken for w in ("this", "here", "that", "yeh", "ye", "yahan", "isko", "ise", "यह", "ये", "यहाँ", "इसको", "इसे"))
        now = time.monotonic()
        return prompt.turn(prompt.Scene(
            app=f'{view.window.process.removesuffix(".exe")}, window "{prompt.one_line(view.window.title)}"' + (f" ({view.note})" if view.note else ""),
            controls=view.lines(), request=job.request, history=job.history,
            talk=[f'#{j.id} ({int((now - j.began) / 60)} min ago, in "{prompt.one_line(j.title, 50)}"): '
                  f'"{prompt.one_line(j.request, 140)}" -> {j.state} {prompt.one_line(j.result, 140)}' for j in self.talk],
            running=[f'#{j.id} "{prompt.one_line(j.request, 120)}" now: {j.now}' for j in self.jobs if j.live and j is not job],
            text=view.text if read else None,
            windows=[f'{i} "{prompt.one_line(w.title, 60)}" {w.rect}' for i, w in enumerate(win.windows()[:14], 1)] if listing else None,
            pointer=self.eyes.name_at(x, y) if pointed else "",
            picture=f"The picture shows {'the whole screen' if picture.whole else 'the window in front'}, "
                    f"{picture.width} x {picture.height}." if picture else "",
            open_mic=job.open_mic))

    def _quick_job(self, job: Job) -> None:
        job.model = job.model or self.first_model
        if job.already:
            job.history.append(f"opened {job.already} while they were still talking")
        quick = self._quick()
        try:
            read = listing = False
            picture: Picture | None = None
            seen: dict[tuple, int] = {}
            misses = 0
            for round_ in range(ROUNDS):
                if time.monotonic() - job.began > SECONDS:
                    raise Miss("that took too long, so I stopped")
                self._show(job, "Thinking" if round_ == 0 else "Looking", "thinking")
                view = settle(self.eyes, job.stop, read) if round_ else self.eyes.scan(read=read)
                scene = self._scene(job, view, read, listing, picture)
                last, did, lines, missed = "", 0, [], ""
                stream = quick.lines(scene, job.model, job.stop, picture.data if picture else None)
                shot, read, listing, picture = picture, False, False, None
                held = False
                try:
                    for line in stream:
                        s = parse(line)
                        if TRACE:
                            print(f"#{job.id} {job.model}: {line}{'' if s else '   (not a step)'}", flush=True)
                        if s is None:
                            continue
                        lines.append(line)
                        if s.verb in ENDS:
                            last = s.verb
                            if s.verb == "work":
                                stream.close()
                                return self._work(job, s.text, s.flag)
                            if s.verb == "see":
                                if self.cfg.pictures:
                                    picture = self.eyes.picture(s.flag)
                                else:
                                    job.history.append("pictures are switched off in Spasca Dive's settings")
                            read, listing = s.verb == "read", s.verb == "windows"
                            break
                        if self._talk_step(job, s):
                            continue
                        self._wait_for_owner(job)
                        if not held:
                            if not self._mouse.acquire(blocking=False):
                                self._show(job, "Waiting for the mouse", "waiting")
                                while not self._mouse.acquire(timeout=0.05):
                                    job.stop.check()
                            held = True
                        self._show(job, words(s), "acting")
                        try:
                            job.history.append(self._screen_step(job, s, view, shot))
                            did += 1
                        except Miss as e:
                            missed = str(e)
                            break
                finally:
                    stream.close()
                    if held:
                        w = self.eyes.front()
                        job.window, job.title = w.hwnd, w.title
                        self._mouse.release()
                if missed:
                    misses += 1
                    job.history.append(f"could not: {missed}")
                elif last == "done":
                    return
                else:
                    misses = 0
                # The same answer to the same screen means it is going in circles.
                key = (view.signature, tuple(lines))
                seen[key] = seen.get(key, 0) + 1
                if last == "hard" or misses >= 2 or seen[key] >= 2 or not lines:
                    up = self.stronger(job.model)
                    if up:
                        self.emit("routed", {"id": job.id, "from": job.model, "to": up})
                        job.model, misses = up, 0
                        seen.clear()
                        job.history.append("handed to a stronger model")
                    elif misses >= 3 or seen[key] >= 3 or not lines:
                        raise Miss(missed or "I was not getting any further, so I stopped")
            raise Miss("that needed too many steps, so I stopped")
        finally:
            tired = quick.rest()
            quick.lock.release()
            if tired and not job.stop.is_set:
                threading.Thread(target=self._warm, daemon=True).start()

    def _talk_step(self, job: Job, s: Step) -> bool:
        """Steps that touch no screen."""
        if s.verb == "say":
            job.result, job.options = s.text[:300], list(s.items)
            job.history.append(f'said "{s.text[:120]}"')
        elif s.verb == "note":
            job.history.append(f"note: {s.text[:300]}")
        elif s.verb == "plan":
            job.plan, job.ticks = list(s.items), 0
        elif s.verb == "tick":
            job.ticks = min(len(job.plan), job.ticks + 1)
        elif s.verb == "take":
            other = next((j for j in self.jobs if j.id == s.n and j is not job), None)
            if other:
                other.stop.set()
                job.history += [f'took over #{other.id} "{other.request}"', *other.history[-12:]]
                job.plan, job.ticks = other.plan or job.plan, other.ticks or job.ticks
        else:
            return False
        self._show(job)
        return True

    def _screen_step(self, job: Job, s: Step, view: View, shot: Picture | None) -> str:
        if s.verb == "window":
            open_now = win.windows()
            if not 1 <= s.n <= len(open_now) or not win.bring_to_front(open_now[s.n - 1].hwnd):
                raise Miss(f"window {s.n} is not there")
            return f'switched to "{open_now[s.n - 1].title[:50]}"'
        if s.verb == "back":
            old = next((j for j in self.talk if j.id == s.n), None)
            if not old or not old.window or not win.bring_to_front(old.window):
                raise Miss(f"the window of #{s.n} is closed")
            return f"went back to the window of #{s.n}"
        if s.verb == "open" and job.already and s.text.lower() in (job.already.lower(), ""):
            job.already = ""
            return f"{s.text} is open"
        return self.hands.run(s, view, job.request, job.stop, shot)

    # ------------------------------------------------------------------ work

    def _work(self, job: Job, task: str, strong: bool) -> None:
        job.kind = "work"
        if strong:
            job.model = self.stronger(self.first_model) or self.first_model
        self._show(job, "Starting", "thinking")
        worker = self._get_worker()
        if worker.lock.locked():
            self._show(job, "Waiting for the file job before it", "waiting")
        while not worker.lock.acquire(timeout=0.1):
            job.stop.check()
        try:
            self._work_job = job
            full = task if task.strip() == job.request else f"{task}\n\n(The owner's own words: {job.request})"
            answer = worker.run(full, job.model, job.stop, lambda text: self._show(job, text, "acting"))
            kept = [line for line in answer.splitlines() if not line.lstrip().startswith(">>")]
            offers = [line.lstrip()[2:] for line in answer.splitlines() if line.lstrip().startswith(">>")]
            job.result = "\n".join(kept).strip()[:600]
            job.options = [o.strip(" .")[:40] for o in offers[-1].split("|") if o.strip(" .")][:3] if offers else []
            job.ticks = len(job.plan)
        finally:
            self._work_job = None
            worker.lock.release()

    def tool(self, name: str, args: dict) -> dict:
        """Calls from the worker, over the local tool server."""
        def text(value: str, error: bool = False) -> dict:
            return {"content": [{"type": "text", "text": value}], "isError": error}

        job = self._work_job
        if job is None or job.stop.is_set:
            stopped = "The owner said stop. Do nothing more."
            return text(json.dumps({"behavior": "deny", "message": stopped}) if name == "approve" else stopped, True)
        if name == "plan":
            items = [i for i in args.get("items") or [] if isinstance(i, dict)][:8]
            items.sort(key=lambda i: i.get("status") != "done")
            job.plan = [str(i.get("text", ""))[:80] for i in items]
            job.ticks = sum(i.get("status") == "done" for i in items)
            self._show(job)
            return text("shown")
        if name == "show":
            try:
                with self._mouse:
                    return text(self.hands.open(str(args.get("target", "")), job.stop, job.request))
            except (Miss, Refused, Stopped, TookOver, OSError) as e:
                return text(str(e) or "stopped", True)
        if name == "approve":
            return text(json.dumps(self._approve(job, str(args.get("tool_name", "")), dict(args.get("input") or {}))))
        return text(f"no tool named {name}", True)

    def _approve(self, job: Job, name: str, given: dict) -> dict:
        kind, why = safety.judge_tool(name, given, self.folder)
        if name == "mcp__desk__show":  # `open` asks for itself where it must
            kind = safety.ALLOW
        if kind == safety.DENY:
            return {"behavior": "deny", "message": why}
        # Shell commands and files outside the folder ask even with questions off.
        if kind == safety.ASK and not self.screen.confirm(why, job.stop):
            return {"behavior": "deny", "message": "The owner said no. Do not try it another way."}
        if job.stop.is_set:
            return {"behavior": "deny", "message": "The owner said stop. Do nothing more."}
        if name in ("Write", "Edit"):
            self._backup(str(given.get("file_path", "")))
        return {"behavior": "allow", "updatedInput": given}

    def _backup(self, path: str) -> None:
        """Keep the old file before the model changes it."""
        source = Path(path) if Path(path).is_absolute() else Path(self.folder) / path
        if source.is_file() and source.stat().st_size < 50_000_000:
            folder = HOME / "backups" / time.strftime("%Y-%m-%d")
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, folder / f"{time.strftime('%H%M%S')}-{time.time_ns() // 1000 % 1000:03d}-{source.name}")


def words(s: Step) -> str:
    """A step the way the panel shows it."""
    return {
        "open": f"Opening {s.text[:40]}", "web": f"Opening {s.name}" + (f": {s.text[:30]}" if s.text else ""),
        "click": f"Clicking {s.name[:40]}", "double": f"Opening {s.name[:40]}", "right": f"Right-clicking {s.name[:36]}",
        "type": f"Typing {s.text[:40]}", "key": f"Pressing {s.text}", "point": f"Clicking {s.name[:40]}",
        "scroll": "Scrolling", "glide": "Scrolling, say stop", "window": "Switching window", "back": "Going back",
        "notifications": "Opening notifications", "here": "Clicking",
    }.get(s.verb, s.verb)


TOOLS = [
    {"name": "plan", "description": "Show the to-do list on the owner's screen. Send the whole list each time.",
     "inputSchema": {"type": "object", "properties": {"items": {"type": "array", "maxItems": 8, "items": {
         "type": "object", "properties": {"text": {"type": "string"},
                                          "status": {"type": "string", "enum": ["todo", "doing", "done"]}},
         "required": ["text", "status"]}}}, "required": ["items"]}},
    {"name": "show", "description": "Open a file, folder, app or https page on the owner's screen.",
     "inputSchema": {"type": "object", "properties": {"target": {"type": "string"}}, "required": ["target"]}},
    {"name": "approve", "description": "Internal: Claude Code asks here before it runs a tool. Never call it.",
     "inputSchema": {"type": "object", "properties": {
         "tool_name": {"type": "string"}, "input": {"type": "object"}, "tool_use_id": {"type": "string"}}}},
]
