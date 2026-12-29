"""Puts it together: panel, ears, mouth, engine."""

from __future__ import annotations

import ctypes
import re
import sys
import threading
import time
import winreg
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QLockFile, QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QCursor, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine

from . import __version__, router, win
from .config import AUTO, DOCKS, HOME, Config
from .engine import Engine
from .safety import is_stop, yes_or_no
from .voice import Ear, Keys, Mouth
from .win import StopFlag

NAME = re.compile(r"^(?:hey |ok |okay )?(?:(?:spas[ck]+a?|space ?car|स्पास्का?)\s*)?(?:dive|डाइव)(?:[\s,.]+|$)", re.I)
FASTER, SLOWER = {"faster", "scroll faster", "tez", "aur tez", "तेज़"}, {"slower", "scroll slower", "dheere", "aur dheere", "धीरे"}
KEY_LABEL = {"right ctrl": "Right Ctrl", "f8": "F8", "f9": "F9"}


def prefers_dark() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


class App(QObject):
    # For the panel.
    job = Signal("QVariantMap")
    level = Signal(float)
    partial = Signal(str)
    target = Signal(float, float, str)
    aside = Signal(bool, bool)
    note = Signal(str)
    changed = Signal()
    questionChanged = Signal()
    moved = Signal()
    screenChanged = Signal()
    # From any thread to the main one.
    _event = Signal(str, object)
    _move = Signal(int, int)

    def __init__(self, cfg: Config, folder: str) -> None:
        super().__init__()
        self.cfg = cfg
        self._folder = folder
        self._mic, self._hands_free, self._busy = "off", False, False
        self._now, self._ready = "", False
        self._models: list[dict] = []
        self._working_model = ""
        self._limit: dict = {}
        self._question = ""
        self._answer: bool | None = None
        self._answered = threading.Event()
        self._asking = threading.Lock()
        self._rect = (0, 0, 0, 0)
        self._panel = (0.0, 0.0, 0.0, 0.0)
        self._handle = 0
        self._held, self._solid = False, True
        self._style_lock = threading.Lock()
        self._rect_lock = threading.Lock()
        self._window: Any = None
        self._before = 0
        self._early = ""
        self._quiet_since = time.monotonic()
        self._event.connect(self._on_event, Qt.ConnectionType.QueuedConnection)
        self._move.connect(self._make_way, Qt.ConnectionType.QueuedConnection)
        self.mouth = Mouth()
        self.engine = Engine(cfg, folder, _Hooks(self), lambda: [self._own_rect()], self._event.emit)
        self.ear = Ear([*cfg.stop_phrases, "scroll faster", "scroll slower", "stop scrolling"], cfg.whisper_model, self._event.emit)
        self.ear.language = cfg.language
        self.keys = Keys(cfg.talk_key, lambda: self._event.emit("key", "down"),
                         lambda cancelled: self._event.emit("key", "cancel" if cancelled else "up"),
                         lambda: self._event.emit("key", "double"), lambda: self._event.emit("key", "escape"),
                         self._let_through)
        self._home = QTimer(self, singleShot=True, interval=2600)
        self._home.timeout.connect(self._go_home)
        self._tick = QTimer(self, interval=1000)
        self._tick.timeout.connect(self._every_second)
        self._tick.start()

    # -------------------------------------------------------- what QML reads

    def _get_status(self) -> str:
        if self._mic == "talk":
            return "Listening in Hindi" if self.cfg.language == "hi" else "Listening"
        if self._mic == "writing":
            return "Writing it down"
        if self._question:
            return "Waiting for your yes"
        if self._busy:
            return self._now or "Working"
        if not self._ready:
            return "Getting ready"
        return "Hands-free" if self._hands_free else "Spasca Dive"

    def _model_now(self) -> str:
        return (self._working_model if self._busy else "") or self.engine.first_model

    def _name_of(self, model: str) -> str:
        return next((m["name"] for m in self._models if m["id"] == model), model.capitalize())

    def _get_model_label(self) -> str:
        name = self._name_of(self._model_now()).split(" ")[0] if self.cfg.model == AUTO else self._name_of(self._model_now())
        return f"Auto \u00b7 {name}" if self.cfg.model == AUTO else name

    def _get_strength(self) -> int:
        m = self._model_now()
        return 1 if "haiku" in m else 2 if "sonnet" in m else 3

    def _get_ladder(self) -> str:
        names = [self._name_of(m).split(" ")[0] for m in self.cfg.ladder]
        return names[0] + (" first, then " + " and ".join(names[1:]) if names[1:] else "")

    def _get_limit_text(self) -> str:
        used = self._limit.get("utilization") or 0
        span = {"seven_day": "Week", "five_hour": "5 hours"}.get(str(self._limit.get("rateLimitType")), "Plan")
        return f"{span} {round(used * 100)}% used"

    status = Property(str, _get_status, notify=changed)
    mic = Property(str, lambda s: s._mic, notify=changed)
    busy = Property(bool, lambda s: s._busy, notify=changed)
    handsFree = Property(bool, lambda s: s._hands_free, notify=changed)
    language = Property(str, lambda s: s.cfg.language, notify=changed)
    model = Property(str, lambda s: s.cfg.model, notify=changed)
    models = Property("QVariantList", lambda s: s._models, notify=changed)
    modelLabel = Property(str, _get_model_label, notify=changed)
    ladderText = Property(str, _get_ladder, notify=changed)
    strength = Property(int, _get_strength, notify=changed)
    limit = Property(float, lambda s: float(s._limit.get("utilization") or 0), notify=changed)
    limitText = Property(str, _get_limit_text, notify=changed)
    folder = Property(str, lambda s: s._folder, notify=changed)
    options = Property("QVariantMap", lambda s: {k: getattr(s.cfg, k) for k in (
        "talk_key", "speak", "ask_first", "early_open", "pictures", "name_first", "fillers", "stop_phrases")}, notify=changed)
    talkKey = Property(str, lambda s: KEY_LABEL.get(s.cfg.talk_key, s.cfg.talk_key), notify=changed)
    version = Property(str, lambda s: __version__, constant=True)
    question = Property(str, lambda s: s._question, notify=questionChanged)
    questionSeconds = Property(int, lambda s: s.cfg.confirm_timeout_s, notify=questionChanged)
    dark = Property(bool, lambda s: prefers_dark(), notify=changed)
    dock = Property(str, lambda s: s.cfg.dock, notify=moved)
    place = Property(QPointF, lambda s: QPointF(s.cfg.panel_x, s.cfg.panel_y), notify=moved)
    # Without the taskbar, so the bottom edge is where the user sees it.
    area = Property(QRectF, lambda s: QRectF(QGuiApplication.primaryScreen().availableGeometry()), notify=screenChanged)

    # ------------------------------------------------------- what QML can do

    @Slot(str)
    def ask(self, text: str) -> None:
        self._heard(text, False)

    @Slot()
    def stop(self) -> None:
        self.stop_everything()

    @Slot(int)
    def stopJob(self, number: int) -> None:
        self.engine.stop_job(number)

    @Slot(bool)
    def answer(self, yes: bool) -> None:
        if self._question:
            self._answer = yes
            self._answered.set()

    @Slot()
    def talk(self) -> None:
        self.mouth.hush()
        self.engine.hold.set()
        self._early = ""
        self.ear.talk()

    @Slot()
    def release(self) -> None:
        self.ear.release()

    @Slot(str)
    def setModel(self, model: str) -> None:
        self.cfg.model = model
        self._saved()

    @Slot(str)
    def setLanguage(self, language: str) -> None:
        self.cfg.language = self.ear.language = language
        if language == "hi":
            threading.Thread(target=self._load_whisper, daemon=True).start()
            if self._hands_free:
                self.setHandsFree(False)
                self.note.emit("Hands-free works in English only, because Windows has no Hindi dictation here.")
        self._saved()

    def _load_whisper(self) -> None:
        try:
            self.ear.whisper.load()
        except Exception as e:
            self._event.emit("notice", f"The Hindi speech model did not load: {type(e).__name__}")

    @Slot(bool)
    def setHandsFree(self, on: bool) -> None:
        if on and self.cfg.language != "en":
            self.cfg.language = self.ear.language = "en"
            self.note.emit("Hands-free listens in English. For Hindi, hold the talk key.")
        self._hands_free = on
        self._quiet_since = time.monotonic()
        self._listen()
        self._saved()

    @Slot(str, "QVariant")
    def setOption(self, name: str, value: Any) -> None:
        if name in ("ask_first", "early_open", "pictures", "name_first", "fillers"):
            setattr(self.cfg, name, bool(value))
        elif name == "speak" and value in ("off", "hands_free", "always"):
            self.cfg.speak = value
        elif name == "talk_key" and value in KEY_LABEL:
            self.cfg.talk_key = self.keys.key = value
        self._saved()

    @Slot()
    def pickFolder(self) -> None:
        def pick() -> None:
            import subprocess

            script = ("Add-Type -AssemblyName System.Windows.Forms; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                      "$f=New-Object Windows.Forms.Form -Property @{TopMost=$true}; "
                      "$d=New-Object Windows.Forms.FolderBrowserDialog; $d.Description='Folder Spasca Dive works in'; "
                      "if($d.ShowDialog($f) -eq 'OK'){$d.SelectedPath}")
            chosen = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True,
                                    encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
            if chosen and Path(chosen).is_dir():
                self._event.emit("folder", chosen)

        threading.Thread(target=pick, daemon=True).start()

    @Slot()
    def takeKeyboard(self) -> None:
        """The panel never takes the keyboard by itself, only for typing in it."""
        front = win.foreground()
        if front.hwnd != self._hwnd():
            self._before = front.hwnd
        self._no_activate(False)
        win.bring_to_front(self._hwnd())
        self._window.requestActivate()

    @Slot()
    def leaveKeyboard(self) -> None:
        self._no_activate(True)
        if self._before and win.foreground_hwnd() == self._hwnd():
            win.bring_to_front(self._before)
        self._before = 0

    @Slot(str, float, float)
    def placed(self, dock: str, x: float, y: float) -> None:
        """The tab was put somewhere, by dragging or in the settings."""
        if dock in DOCKS:
            self.cfg.dock, self.cfg.panel_x, self.cfg.panel_y = dock, x, y
            self.cfg.save()
            self.moved.emit()

    @Slot(result=QPointF)
    def cursor(self) -> QPointF:
        """The pointer inside the panel's window, read from the screen."""
        p = QCursor.pos()
        return QPointF(p.x() - self._window.x(), p.y() - self._window.y())

    @Slot(bool)
    def hold(self, on: bool) -> None:
        """Keep the mouse while the tab is dragged, even when it gets ahead."""
        self._held = on

    @Slot(float, float, float, float)
    def panelAt(self, x: float, y: float, w: float, h: float) -> None:
        self._panel = (x, y, w, h)
        self._measure()

    @Slot()
    def quit(self) -> None:
        self.cfg.save()
        self.engine.close()
        self.ear.whisper.close()
        QGuiApplication.quit()

    # --------------------------------------------------------------- window

    def attach(self, window: Any) -> None:
        self._window = window
        self._handle = self._hwnd()
        self._no_activate(True)
        for signal in (window.xChanged, window.yChanged):
            signal.connect(self._measure)
        screen = QGuiApplication.primaryScreen()
        screen.availableGeometryChanged.connect(lambda _: self.screenChanged.emit())
        self._measure()
        self.engine.start()
        if self.cfg.language == "hi":
            self.setLanguage("hi")

    def _hwnd(self) -> int:
        return int(self._window.winId())

    def _style(self, bit: int, on: bool) -> None:
        with self._style_lock:  # the key thread changes one bit, the main thread another
            old = win.user32.GetWindowLongW(self._handle, -20)
            new = old | bit if on else old & ~bit
            if new != old:
                win.user32.SetWindowLongW(self._handle, -20, new)

    def _no_activate(self, on: bool) -> None:
        self._style(0x08000000, on)

    def _let_through(self) -> None:
        """Our window covers the screen, so it must not be there for the mouse
        except on the panel. Runs many times a second on the key thread.

        The window keeps its shape on purpose: cutting it to the panel would make
        the apps below paint again whenever the panel moves or grows."""
        if not self._handle:
            return
        x, y = win.cursor()
        left, top, right, bottom = self._own_rect()
        ours = self._held or (left <= x < right and top <= y < bottom)
        if ours != self._solid:
            if not ours and win.user32.GetAsyncKeyState(0x01) & 0x8000:
                return  # a press that began on the panel ends there
            self._solid = ours
            self._style(0x20, not ours)

    def _measure(self) -> None:
        if not self._window:
            return
        ratio = self._window.devicePixelRatio()
        x, y, w, h = self._panel
        x, y = x + self._window.x(), y + self._window.y()
        with self._rect_lock:
            self._rect = tuple(round(v * ratio) for v in (x, y, x + w, y + h))  # type: ignore[assignment]

    def _own_rect(self) -> tuple[int, int, int, int]:
        with self._rect_lock:
            return self._rect

    def covers(self, x: int, y: int) -> bool:
        left, top, right, bottom = self._own_rect()
        return left - 6 <= x <= right + 6 and top - 6 <= y <= bottom + 6

    def _make_way(self, x: int, _y: int) -> None:
        """Move to the other side, so a click lands on the app and not on us."""
        ratio = self._window.devicePixelRatio()
        self.aside.emit(True, x / ratio > self._window.x() + self._window.width() / 2)
        self._home.start()

    def _go_home(self) -> None:
        self.aside.emit(False, False)

    # --------------------------------------------------------------- events

    def _saved(self) -> None:
        self.cfg.save()
        self.changed.emit()

    def _listen(self) -> None:
        """What the microphone should do when nobody holds the key."""
        if self._busy:
            self.ear.set_base("guard")
        elif self._hands_free and not self.mouth.speaking:
            self.ear.set_base("hands_free")
        else:
            self.ear.set_base("off")
        if self._mic not in ("talk", "writing"):
            self._mic = self.ear._base

    def _every_second(self) -> None:
        if self._hands_free:
            if time.monotonic() - self._quiet_since > 1800 or win.idle_and_locked():
                self.setHandsFree(False)
                self.note.emit("Hands-free is off.")
            self._listen()

    def _on_event(self, kind: str, value: Any) -> None:
        if kind == "level":
            return self.level.emit(value)
        if kind == "partial":
            self._quiet_since = time.monotonic()
            if self._mic == "talk":
                self.partial.emit(value)
                self._open_early(value)
            return
        if kind == "key":
            return self._on_key(value)
        if kind == "job":
            if value["state"] in ("thinking", "acting", "waiting"):
                self._now, self._working_model = value["now"], value["model"]
            self._busy = self.engine.busy
            self._listen()
            self.job.emit(value)
        elif kind == "heard":
            self._heard(*value)
        elif kind == "stop":
            self._on_guard(str(value))
        elif kind == "mic":
            self._mic = value
        elif kind == "models":
            self._models = value
        elif kind == "limit":
            self._limit = value
            if value.get("status") == "rejected":
                self.note.emit("Your Claude plan's limit is reached. It works again after the reset.")
        elif kind == "say":
            self._speak(value)
        elif kind == "routed":
            self.note.emit(f"Handed to {self._name_of(value['to'])}, because it was hard for {self._name_of(value['from'])}.")
        elif kind == "folder":
            self._folder = self.cfg.folder = value
            self._ready = False
            self.engine.set_folder(value)
            self.cfg.save()
        elif kind == "ready":
            self._ready = True
        elif kind in ("notice", "problem"):
            self._ready = True
            self.note.emit(str(value))
        elif kind == "question":
            self._question = value
            self.questionChanged.emit()
        self.changed.emit()

    def _on_key(self, what: str) -> None:
        if what == "down":
            self.talk()
        elif what == "up":
            self.ear.release()
        elif what == "cancel":
            self.ear.release(keep=False)
            self.engine.hold.clear()
            self.partial.emit("")
        elif what == "double":
            self.setLanguage("hi" if self.cfg.language == "en" else "en")
            self.note.emit("Listening in Hindi." if self.cfg.language == "hi" else "Listening in English.")
        elif what == "escape":
            self.stop_everything()

    def _on_guard(self, text: str) -> None:
        low = text.lower().strip(" .")
        if low in FASTER | SLOWER:
            self.engine.scroll_speed(1.6 if low in FASTER else 0.6)
        else:
            self.stop_everything()

    def stop_everything(self) -> None:
        self.mouth.hush()
        self.answer(False)
        stopped = self.engine.stop_all()
        if self._mic == "talk":
            self.ear.release(keep=False)
        self.partial.emit("")
        self.note.emit("Stopped." if stopped else "Nothing was running.")

    def _open_early(self, text: str) -> None:
        if not self.cfg.early_open or self._early:
            return
        app = router.early(text)
        if app:
            self._early = app

            def go() -> None:
                try:
                    if self.engine.apps.find(app):
                        self.engine.hands.open(app, StopFlag())
                except Exception:
                    pass

            threading.Thread(target=go, daemon=True).start()

    def _heard(self, text: str, open_mic: bool) -> None:
        self.engine.hold.clear()
        text = text.strip()
        low = router.clean(text).lower()
        early, self._early = self._early, ""
        if open_mic:
            self._quiet_since = time.monotonic()
            named = NAME.match(text)
            if self.cfg.name_first and not named:
                return
        text = NAME.sub("", text).strip()
        if not text:
            self.partial.emit("")
            if not open_mic:
                self.note.emit("I did not hear anything.")
            return
        if self._question and not is_stop(text, self.cfg.stop_phrases):
            verdict = yes_or_no(text) if not open_mic else None
            if verdict is None:
                self.note.emit("Say yes or no while you hold the key, or press a button." )
            else:
                self.answer(verdict)
            return
        if is_stop(text, self.cfg.stop_phrases) or low in ("cancel", "never mind", "rehne do", "रहने दो"):
            return self.stop_everything()
        if low in ("stop listening", "sunna band karo"):
            return self.setHandsFree(False)
        if low in FASTER | SLOWER and self.engine.scroll_speed(1.6 if low in FASTER else 0.6):
            return
        model = router.model_wanted(text)
        if model:
            self.setModel(model)
            self.partial.emit("")
            self.note.emit(f"Now using {self._get_model_label()}.")
            return
        if self.engine.ask(text, open_mic, early) and self.cfg.fillers and self._may_speak():
            QTimer.singleShot(1500, lambda: self.mouth.say("On it") if self._busy else None)

    def _may_speak(self) -> bool:
        return self.cfg.speak == "always" or (self.cfg.speak == "hands_free" and self._hands_free)

    def _speak(self, said: dict) -> None:
        if self._may_speak():
            self.mouth.say(said["text"])
            QTimer.singleShot(150, self._listen)


class _Hooks:
    """What the hands need from the panel. Called from job threads."""

    def __init__(self, app: App) -> None:
        self.app = app

    def confirm(self, question: str, stop: StopFlag) -> bool:
        app = self.app
        while not app._asking.acquire(timeout=0.1):  # one question at a time
            stop.check()
        try:
            app._answer = None
            app._answered.clear()
            app._event.emit("question", question)
            deadline = time.monotonic() + app.cfg.confirm_timeout_s
            while time.monotonic() < deadline and not stop.is_set:
                if app._answered.wait(0.05):
                    return app._answer is True
            return False  # silence is a no
        finally:
            app._event.emit("question", "")
            app._asking.release()

    def target(self, x: int, y: int, label: str) -> None:
        ratio = self.app._window.devicePixelRatio()
        self.app.target.emit(x / ratio, y / ratio, label)

    def make_way(self, x: int, y: int) -> None:
        if self.app.covers(x, y):
            self.app._move.emit(x, y)
            deadline = time.monotonic() + 0.6
            while self.app.covers(x, y) and time.monotonic() < deadline:
                time.sleep(0.02)


def main() -> int:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("spasca.dive")
    HOME.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(HOME / "app.lock"))
    if not lock.tryLock(100):
        print("Spasca Dive is already running: look at the top of the screen.")
        return 0
    cfg = Config.load()
    given = sys.argv[1] if len(sys.argv) > 1 else cfg.folder
    folder = Path(given).expanduser() if given else Path.home() / "Downloads"
    folder = folder.resolve() if folder.is_dir() else Path.home()
    qt = QGuiApplication(sys.argv[:1])
    qt.setQuitOnLastWindowClosed(False)
    qt.setWindowIcon(QIcon(str(Path(__file__).parent / "ui" / "icon.ico")))
    app = App(cfg, str(folder))
    qml = QQmlApplicationEngine()
    qml.rootContext().setContextProperty("app", app)
    qml.load(QUrl.fromLocalFile(str(Path(__file__).parent / "ui" / "Main.qml")))
    if not qml.rootObjects():
        return 1
    app.attach(qml.rootObjects()[0])
    code = qt.exec()
    lock.unlock()
    return code
