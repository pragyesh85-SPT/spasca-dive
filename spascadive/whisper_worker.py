"""Whisper in a process of its own.

It must not share one with Windows' speech: both bring their own C++ runtime
and loading the model then crashes. Alone, a crash here never takes the app
down. Input: a JSON line {"language", "samples"} and that many float32 values.
Output: one JSON line {"text"}.
"""

from __future__ import annotations

import json
import sys

import faster_whisper.transcribe as engine
import numpy as np
from faster_whisper import WhisperModel

RATE = 16000
# Whisper answers unclear speech with a sentence from its hint, so nothing here
# may do anything by itself: no "open ...", and "ruko ruko" only ever stops.
HINT = ("Ruko ruko ruko. Notepad mein likho, kal subah meeting hai. Calculator mein multiply karo. File ko folder mein "
        "rakho. Chrome mein search karo. WhatsApp par message likho. YouTube par gaana. Scroll karte raho.")
ENGLISH = ("Write this down for me. Add these numbers. Search the web. Put the files into folders. Reply to the message. "
           "Stop, stop, stop.")
_pad = engine.pad_or_trim


def load(name: str) -> WhisperModel:
    try:
        return WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
    except Exception:  # not on this PC yet: the first use downloads it
        return WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=4)


def write_down(model: WhisperModel, audio: np.ndarray, language: str) -> str:
    """Whisper always works on 30 s; most commands take 3. A shorter window
    gives the same words about four times faster."""
    seconds = len(audio) / RATE
    frames = 1000 if seconds < 9.5 else 2000 if seconds < 19.5 else 3000
    engine.pad_or_trim = lambda a, length=3000, *, axis=-1: _pad(a, frames, axis=axis)
    hint = ENGLISH if language == "en" else HINT
    parts, _ = model.transcribe(audio, language=language, beam_size=1, initial_prompt=hint, without_timestamps=True,
                                condition_on_previous_text=False, vad_filter=True, max_new_tokens=160)
    said = " ".join(p.text.strip() for p in parts if p.no_speech_prob < 0.7).strip()
    # On near-silence Whisper likes to repeat its hint.
    return "" if len(said) > 24 and said.rstrip(".") in hint else said


def main() -> None:
    out = open(1, "w", encoding="utf-8", closefd=False, buffering=1)
    model = load(sys.argv[1])
    write_down(model, np.zeros(RATE, np.float32), "hi")
    print(json.dumps({"ready": True}), file=out)
    pipe = sys.stdin.buffer
    while line := pipe.readline():
        ask = json.loads(line)
        audio = np.frombuffer(pipe.read(ask["samples"] * 4), np.float32)
        try:
            answer = {"text": write_down(model, audio, ask["language"])}
        except Exception as e:
            answer = {"error": type(e).__name__}
        print(json.dumps(answer), file=out)


if __name__ == "__main__":
    main()
