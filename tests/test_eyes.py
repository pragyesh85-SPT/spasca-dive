import threading
import time

import pytest
from comtypes import COMError

from spascadive import errors, eyes, win
from spascadive.uia import Element

GONE = COMError(-2147220991, "An event was unable to invoke any of the subscribers", (None, None, None, 0, None))
BUTTON = Element(1, "button", "Save", "", False, (0, 0, 10, 10))


def window(hwnd, process="app.exe", pid=1):
    return win.Window(hwnd, f"window {hwnd}", process, pid, (0, 0, 100, 100))


class Reader:
    """Stands in for UI Automation: `closed` windows raise what Windows raises."""

    def __init__(self, closed=(), stuck=None):
        self.closed, self.stuck, self.asked = set(closed), stuck, []

    def elements(self, hwnd, rect, read=False):
        self.asked.append(hwnd)
        if self.stuck and hwnd == self.stuck[0]:
            self.stuck[1].wait(20)
        if hwnd in self.closed:
            raise GONE
        return [BUTTON], []

    def focused(self):
        raise GONE

    name_at = rect_now = lambda self, *a: self.focused()


@pytest.fixture
def desk(monkeypatch):
    state = {"front": window(5), "others": [window(5)], "overlay": set(), "hung": set(), "exists": lambda h: bool(h)}
    monkeypatch.setattr(win, "foreground", lambda: state["front"])
    monkeypatch.setattr(win, "windows", lambda overlays=False: state["others"])
    monkeypatch.setattr(win, "describe", window)
    monkeypatch.setattr(win, "exists", lambda h: state["exists"](h))
    monkeypatch.setattr(win, "is_overlay", lambda h: h in state["overlay"])
    monkeypatch.setattr(win, "not_responding", lambda h: h in state["hung"])
    return state


def test_an_overlay_is_never_the_users_window(desk):
    desk.update(front=window(9), overlay={9}, others=[window(5)])
    assert eyes.Eyes(make_reader=Reader).front().hwnd == 5


def test_a_window_that_closes_is_replaced_by_the_next(desk):
    reader = Reader(closed=[7])
    view = eyes.Eyes(make_reader=lambda: reader).scan(7)
    assert view.window.hwnd == 5 and view.elements == [BUTTON] and reader.asked == [7, 5]


def test_nothing_readable_gives_an_empty_view_not_an_error(desk):
    view = eyes.Eyes(make_reader=lambda: Reader(closed=[5])).scan()
    assert view.elements == [] and view.note


def test_no_window_at_all(desk):
    desk.update(front=window(0), others=[])
    assert eyes.Eyes(make_reader=Reader).scan().elements == []


def test_a_hung_program_is_not_read(desk):
    desk["hung"] = {5}
    reader = Reader()
    view = eyes.Eyes(make_reader=lambda: reader).scan()
    assert "not responding" in view.note and reader.asked == []


def test_a_stuck_reader_is_replaced(desk):
    free = threading.Event()
    e = eyes.Eyes(make_reader=lambda: Reader(stuck=(5, free)), patience=0.2)
    began = time.monotonic()
    assert e.scan().elements == []
    assert time.monotonic() - began < 2
    assert e.scan(6).elements == [BUTTON]  # the very next request works, while the old call still hangs
    free.set()


def test_small_questions_never_raise(desk):
    e = eyes.Eyes(make_reader=Reader)
    assert e.focused() == ("", False) and e.name_at(1, 1) == "" and e.rect_now(BUTTON) is None


def test_the_log_names_the_error_but_not_its_words(tmp_path, monkeypatch):
    monkeypatch.setattr(errors, "PATH", tmp_path / "errors.log")
    try:
        raise OSError(2, "C:/Users/me/secret plan.docx")
    except OSError as e:
        errors.note(e)
    try:
        raise GONE
    except COMError as e:
        errors.note(e)
    log = (tmp_path / "errors.log").read_text(encoding="utf-8")
    assert "0x80040201" in log and "test_eyes.py" in log and "secret" not in log


def test_the_real_reader_still_starts():
    """The time limits need a newer UI Automation object than the basic one."""
    result = eyes._Worker(eyes.Reader).ask(lambda r: (r.api.ConnectionTimeout, r.api.TransactionTimeout), 15)
    assert result == (1500, 4000)
