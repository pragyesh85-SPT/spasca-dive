"""Hearing and speaking.

English  Windows' built-in dictation (en-IN): words appear while you talk.
         Windows sends this audio to Microsoft's speech service.
Hindi    Whisper on this PC, because Windows 10 has no Hindi dictation.
         Nothing leaves the PC. Also the fallback when English dictation fails.
Stop     Windows' offline phrase list, listening while a job runs. No model and
         no network, so it works when everything else is stuck.
"""

from __future__ import annotations

import asyncio
import json
import queue
import subprocess
import sys
import threading
import time
import winreg
from pathlib import Path
from typing import Any, Callable

import numpy as np

from . import win
from .safety import is_stop

RATE = 16000


class Whisper:
    """The Whisper process (see whisper_worker.py): started once, then kept."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def load(self) -> None:
        with self._lock:
            self._start()

    def _start(self) -> subprocess.Popen:
        if self._process and self._process.poll() is None:
            return self._process
        exe = Path(sys.executable).with_name("python.exe")
        self._process = subprocess.Popen(
            [str(exe), "-m", "spascadive.whisper_worker", self.name], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, cwd=Path(__file__).parent.parent, creationflags=subprocess.CREATE_NO_WINDOW)
        self._answer(self._process)
        return self._process

    @staticmethod
    def _answer(process: subprocess.Popen) -> dict:
        assert process.stdout
        line = process.stdout.readline()
        if not line:
            raise RuntimeError("the Whisper process closed")
        return json.loads(line)

    def text(self, audio: np.ndarray, language: str) -> str:
        with self._lock:
            for last_try in (False, True):
                process = self._start()
                assert process.stdin
                try:
                    head = json.dumps({"language": language, "samples": len(audio)}) + "\n"
                    process.stdin.write(head.encode() + audio.astype(np.float32).tobytes())
                    process.stdin.flush()
                    return str(self._answer(process).get("text", ""))
                except (OSError, RuntimeError, ValueError):
                    process.kill()
                    if last_try:
                        raise
        return ""

    def close(self) -> None:
        if self._process:
            self._process.kill()


def other_app_records() -> bool:
    """True while another program uses the microphone (Windows keeps this list)."""
    root = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    own = sys.executable.lower().replace("\\", "#")
    own_base = getattr(sys, "_base_executable", sys.executable).lower().replace("\\", "#")
    for branch in ("", r"\NonPackaged"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, root + branch) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, i)
                    # SpeechRuntime is Windows' own dictation, which is us.
                    if name.lower() in (own, own_base) or name == "NonPackaged" or name.endswith("SpeechRuntime.exe"):
                        continue
                    try:
                        with winreg.OpenKey(key, name) as app:
                            if winreg.QueryValueEx(app, "LastUsedTimeStop")[0] == 0:
                                return True
                    except OSError:
                        continue
        except OSError:
            continue
    return False


class Ear:
    """emit: level(float) partial(str) heard((text, open_mic)) stop(str) mic(str) notice(str)

    `mic` is what the microphone is doing now: off, talk, hands_free, guard.
    """

    def __init__(self, phrases: list[str], whisper: str, emit: Callable[[str, Any], None]) -> None:
        self.emit, self.language = emit, "en"
        self.whisper = Whisper(whisper)
        self._phrases = phrases
        self._want = "off"
        self._talking = False
        self._base = "off"  # what to return to after talking
        self._audio: list[np.ndarray] = []
        self._stream: Any = None
        self._loop = asyncio.new_event_loop()
        self._change = asyncio.Event()
        self._final: list[str] = []
        self._hypothesis = ""
        self._english_works = True
        self._session: Any = None
        self._session_kind = "off"
        self._ended = asyncio.Event()
        self._recognizers: dict[str, Any] = {}
        self._voice_at = 0.0
        threading.Thread(target=self._thread, daemon=True, name="ear").start()

    # ------------------------------------------------------ calls from outside

    def set_base(self, kind: str) -> None:
        """off, guard (stop phrases only) or hands_free, when nobody holds the key."""
        self._base = kind
        self._poke()

    def talk(self) -> None:
        self._talking = True
        self._final, self._hypothesis, self._audio = [], "", []
        self._record()
        self._poke()
        self.emit("mic", "talk")

    def release(self, keep: bool = True) -> None:
        if not self._talking:
            return
        self._talking = False
        audio = self._stop_recording()
        asyncio.run_coroutine_threadsafe(self._finish(audio, keep), self._loop)

    def _poke(self) -> None:
        self._loop.call_soon_threadsafe(self._change.set)

    # --------------------------------------------------------------- recording

    def _record(self) -> None:
        import sounddevice as sd

        def block(data, _frames, _time, _status) -> None:
            mono = data[:, 0].copy()
            self._audio.append(mono)
            self.emit("level", min(1.0, float(np.sqrt(np.mean(mono * mono))) * 14))

        try:
            self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=512, callback=block)
            self._stream.start()
        except Exception as e:
            self._stream = None
            self.emit("notice", f"The microphone did not open: {e}"[:140])

    def _stop_recording(self) -> np.ndarray:
        stream, self._stream = self._stream, None
        if stream:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self.emit("level", 0.0)
        return np.concatenate(self._audio) if self._audio else np.zeros(0, np.float32)

    async def _finish(self, audio: np.ndarray, keep: bool) -> None:
        if self._talking:  # pressed again already: that session is the new one's
            return
        await self._close_session()  # flushes the last words
        text = " ".join(self._final).strip() or self._hypothesis.strip()
        self._change.set()
        loud = float(np.sqrt(np.mean(audio * audio))) if len(audio) else 0.0
        if keep and not text and len(audio) > RATE * 0.35 and loud > 0.0015:
            self.emit("mic", "writing")
            try:
                text = await asyncio.to_thread(self.whisper.text, audio, self.language)
            except Exception as e:
                self.emit("notice", f"Could not write down the speech: {type(e).__name__}")
        if not self._talking:
            self.emit("mic", self._base)
        if keep:
            self.emit("heard", (text, False))

    # -------------------------------------------------------- Windows' speech

    def _thread(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._main())

    async def _main(self) -> None:
        for kind in ("dictate", "guard"):
            try:
                await self._recognizer(kind)
            except Exception:
                pass
        while True:
            try:
                await asyncio.wait_for(self._change.wait(), 1.0)
            except asyncio.TimeoutError:
                pass
            self._change.clear()
            try:
                await self._apply()
            except Exception as e:
                self._session, self._session_kind = None, "off"
                self.emit("notice", self._why(e))
                await asyncio.sleep(1.5)

    def _why(self, e: Exception) -> str:
        code = getattr(e, "winerror", 0) or 0
        if code & 0xFFFFFFFF == 0x80045509:
            self._english_works = False
            return "Windows speech is off (Settings > Privacy > Speech). Using Whisper on this PC instead."
        return f"Windows speech did not start: {e}"[:140]

    async def _apply(self) -> None:
        want = "off"
        if self._talking:
            want = "dictate" if self.language == "en" and self._english_works else "off"
        elif self._base == "guard":
            want = "guard"
        elif self._base == "hands_free":
            want = "off" if other_app_records() else "dictate"
        if want == self._session_kind and self._session is not None or want == "off" == self._session_kind:
            return
        await self._close_session()
        if want == "off":
            return
        recognizer = await self._recognizer(want)
        self._ended.clear()
        await recognizer.continuous_recognition_session.start_async()
        self._session, self._session_kind = recognizer.continuous_recognition_session, want
        # The key may have been let go, or a job started, while it was opening.
        self._change.set() if self._talking != (want == "dictate" and self._base != "hands_free") else None

    async def _close_session(self) -> None:
        session, self._session = self._session, None
        self._session_kind = "off"
        if session is None:
            return
        try:
            await session.stop_async()
            await asyncio.sleep(0.05)
        except Exception:
            pass

    async def _recognizer(self, kind: str) -> Any:
        if kind in self._recognizers:
            return self._recognizers[kind]
        from datetime import timedelta

        from winrt.windows.globalization import Language
        from winrt.windows.media import speechrecognition as s

        r = s.SpeechRecognizer(Language("en-IN"))
        if kind == "dictate":
            r.constraints.append(s.SpeechRecognitionTopicConstraint(s.SpeechRecognitionScenario.DICTATION, "dictation"))
            r.timeouts.end_silence_timeout = timedelta(milliseconds=700)
        else:
            r.constraints.append(s.SpeechRecognitionListConstraint(self._guard_list()))
        result = await r.compile_constraints_async()
        if result.status != s.SpeechRecognitionResultStatus.SUCCESS:
            raise RuntimeError(f"speech setup: {result.status}")
        session = r.continuous_recognition_session
        session.auto_stop_silence_timeout = timedelta(hours=1)
        r.add_hypothesis_generated(lambda _s, a: self._on_partial(a.hypothesis.text))
        if kind == "dictate":
            session.add_result_generated(lambda _s, a: self._on_words(a.result.text))
        else:
            # 0 high, 1 medium, 2 low, 3 rejected
            session.add_result_generated(
                lambda _s, a: self.emit("stop", a.result.text) if int(a.result.confidence) <= 1 else None)
        session.add_completed(lambda _s, _a: self._on_completed(kind))
        self._recognizers[kind] = r
        return r

    def _guard_list(self) -> list[str]:
        """Each phrase as said, and once more repeated: "stop stop stop"."""
        out: list[str] = []
        for p in self._phrases:
            words = p.split()
            out.append(p)
            if len(set(words)) == 1:
                out.append(f"{p} {words[0]}")
        return list(dict.fromkeys(out))

    def _on_completed(self, kind: str) -> None:
        def ended() -> None:
            if self._session_kind == kind:  # Windows ended it, not we
                self._session, self._session_kind = None, "off"
                self._change.set()

        self._loop.call_soon_threadsafe(ended)

    def _on_partial(self, text: str) -> None:
        self._voice_at = time.monotonic()
        if self._session_kind != "dictate":
            return
        self._hypothesis = text
        whole = " ".join([*self._final, text]).strip() if self._talking else text
        if is_stop(text, self._phrases):
            self.emit("stop", text)
        else:
            self.emit("partial", whole)

    def _on_words(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if self._talking or self._base != "hands_free":
            self._final.append(text)
            self._hypothesis = ""
        else:
            self.emit("heard", (text, True))


class Mouth:
    """Windows' own voices, on this PC. Prefers an Indian English one."""

    def __init__(self) -> None:
        self._queue: queue.Queue[str | None] = queue.Queue()
        self.speaking = False
        self._cut = threading.Event()
        threading.Thread(target=self._thread, daemon=True, name="mouth").start()

    def say(self, text: str) -> None:
        self._cut.clear()
        self._queue.put(text)

    def hush(self) -> None:
        while not self._queue.empty():
            self._queue.get_nowait()
        self._cut.set()

    def _thread(self) -> None:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        try:
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            try:
                category = comtypes.client.CreateObject("SAPI.SpObjectTokenCategory")
                category.SetId(r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices", False)
                tokens = category.EnumerateTokens()
                every = [tokens.Item(i) for i in range(tokens.Count)]
                indian = [t for t in every if "IN" in t.Id.split("\\")[-1].split("_")[2][2:]]
                if indian:
                    voice.Voice = indian[0]
            except Exception:
                pass
            voice.Rate = 2
        except Exception:
            return
        while True:
            text = self._queue.get()
            if text is None:
                return
            if self._cut.is_set():
                continue
            self.speaking = True
            try:
                voice.Speak(text, 1)
                while not voice.WaitUntilDone(40):
                    if self._cut.is_set():
                        voice.Speak("", 3)
                        break
            except Exception:
                pass
            self.speaking = False


class Keys:
    """Watches the talk key and Esc by asking Windows for their state. No hook
    and no record of what is typed.

    down() up(cancelled) double() escape()
    """

    def __init__(self, key: str, down: Callable[[], None], up: Callable[[bool], None], double: Callable[[], None],
                 escape: Callable[[], None], tick: Callable[[], None] = lambda: None) -> None:
        self.key, self._tick = key, tick
        self._down, self._up, self._double, self._escape = down, up, double, escape
        threading.Thread(target=self._thread, daemon=True, name="keys").start()

    def _thread(self) -> None:
        held = False
        since = last_tap = last_esc = 0.0
        esc_was = False
        others = [win.VK[k] for k in "abcdefghijklmnopqrstuvwxyz0123456789"] + [0x20, 0x09, 0x0D, 0x25, 0x26, 0x27, 0x28]
        while True:
            time.sleep(0.012)
            now = time.monotonic()
            self._tick()
            try:
                pressed = win.key_down(self.key)
            except KeyError:
                self.key, pressed = "right ctrl", False
            if pressed and not held:
                held, since = True, now
                self._down()
            elif held and pressed:
                # Right Ctrl + C is a shortcut, not talking.
                if now - since < 0.6 and not win.we_type() and any(win.user32.GetAsyncKeyState(v) & 0x8000 for v in others):
                    held, last_tap = False, 0.0
                    self._up(True)
                    while win.key_down(self.key):
                        time.sleep(0.02)
            elif held:
                held = False
                tap = now - since < 0.28
                self._up(tap)
                if tap and now - last_tap < 0.5:
                    last_tap = 0.0
                    self._double()
                else:
                    last_tap = now if tap else 0.0
            esc = win.key_down("esc") and not win.we_type()
            if esc and not esc_was:
                if now - last_esc < 1.0:
                    last_esc = 0.0
                    self._escape()
                else:
                    last_esc = now
            esc_was = esc
