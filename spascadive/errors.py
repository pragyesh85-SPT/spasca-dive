"""A small log for bug reports, kept on this PC only.

It holds the kind of error and the places in our code. Not the message, because
messages can carry window titles, paths or what the user asked for.
"""

from __future__ import annotations

import time
import traceback

from . import __version__
from .config import HOME

PATH = HOME / "errors.log"
LIMIT = 200_000


def describe(e: BaseException) -> str:
    code = getattr(e, "hresult", None) or getattr(e, "winerror", None) or getattr(e, "errno", None)
    kind = type(e).__name__ + (f" 0x{code & 0xFFFFFFFF:08X}" if isinstance(code, int) else "")
    places = [f"  {f.filename.replace(chr(92), '/').rsplit('/', 1)[-1]}:{f.lineno} {f.name}"
              for f in traceback.extract_tb(e.__traceback__)]
    return "\n".join([f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {__version__}  {kind}", *places])


def note(e: BaseException) -> None:
    try:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        if PATH.exists() and PATH.stat().st_size > LIMIT:
            PATH.replace(PATH.with_suffix(".old.log"))
        with PATH.open("a", encoding="utf-8") as f:
            f.write(describe(e) + "\n")
    except OSError:
        pass
