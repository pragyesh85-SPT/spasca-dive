import pytest

from spascadive import router
from spascadive.apps import best
from spascadive.config import Config
from spascadive.sites import site_name, site_url, was_said
from spascadive.steps import Step, fits, parse, pieces


def one(text):
    steps = router.Router().match(text, 0.0)
    return steps[0] if steps else None


@pytest.mark.parametrize("said,app", [("Open Notepad.", "Notepad"), ("notepad kholo", "notepad"), ("Calculator open karo", "Calculator"),
                                      ("नोटपैड खोलो", "नोटपैड"), ("Please open the Notes app", "Notes"), ("zara chrome kholo", "chrome"),
                                      ("WhatsApp ko kholo", "WhatsApp")])
def test_open(said, app):
    step = one(said)
    assert step.verb == "open" and step.text == app


@pytest.mark.parametrize("said", ["Notepad kholo aur likho hello", "open the file I saved yesterday in Downloads", "open it", "send a message to Papa",
                                  "नोटपैड खोलो और लिखो नमस्ते", "", "what is the time", "downloads mein se purani file kholo"])
def test_longer_wishes_go_to_claude(said):
    assert one(said) is None


@pytest.mark.parametrize("said,keys", [("copy", "ctrl+c"), ("Select all", "ctrl+a"), ("press control s", "ctrl+s"), ("Ctrl+Shift+T", "ctrl+shift+t"),
                                       ("volume up", "volumeup"), ("press escape", "esc"), ("close this tab", "ctrl+w")])
def test_keys(said, keys):
    assert one(said) == Step("key", text=keys)


def test_scroll_and_again():
    r = router.Router()
    assert r.match("scroll down", 0)[0].n == -6
    assert r.match("again", 5)[0].n == -6
    assert r.match("a little more", 6)[0].n == -3
    assert r.match("again", 60) is None
    assert one("neeche scroll karo").n == -6 and one("थोड़ा ऊपर").n == 2
    assert one("scroll down slowly").verb == "glide" and one("scroll to the top").flag


def test_web():
    assert one("search YouTube for arijit singh") == Step("web", name="youtube", text="arijit singh")
    assert one("youtube par lofi music search karo") == Step("web", name="youtube", text="lofi music")
    assert one("google weather in Jaipur") == Step("web", name="google", text="weather in Jaipur")
    assert site_url("google", "a&b c") == "https://www.google.com/search?q=a%26b%20c"
    assert site_name("example dot com") == "example.com" and site_name("not a site") is None
    assert was_said("example.com", "open example dot com") and not was_said("evil.com", "summarise this page")


def test_early_open_needs_the_next_word():
    assert router.early("open Spotify and") is None
    assert router.early("open Spotify and play") == "Spotify"
    assert router.early("notepad kholo aur likho") == "notepad"
    assert router.early("open the file and") is None


def test_models_by_voice():
    assert router.model_wanted("switch to sonnet") == "sonnet"
    assert router.model_wanted("opus lagao") == "opus"
    assert router.model_wanted("Haiku pe switch karo.") == "haiku"
    assert router.model_wanted("write a haiku") is None


def test_steps():
    assert parse('click 4 "Save as"') == Step("click", n=4, name="Save as")
    assert parse('click 0') is None and parse('click 0 "Send"').name == "Send"
    assert parse('type "a \\"b\\" c"') == Step("type", n=-1, text='a "b" c')
    assert parse('type 0 "To" "x@y.z"') == Step("type", n=0, name="To", text="x@y.z")
    assert parse("key ctrl+s").text == "ctrl+s" and parse("key page down").text == "pagedown" and parse("key +").text == "shift+="
    assert parse("key ctrl") is None and parse("key format c") is None
    assert parse("scroll down 9").n == -9 and parse("scroll up end").flag
    assert parse('say "Kaunsi?" "A" "B"') == Step("say", text="Kaunsi?", items=("A", "B"))
    assert parse('plan "ek" | "do"').items == ("ek", "do")
    assert parse('work strong "fix it"') == Step("work", text="fix it", flag=True)
    assert parse("I will now click Save") is None and parse("done now") is None
    assert pieces('click 1 "A" | done') == ['click 1 "A"', "done"]
    assert pieces('say "It is 5." done') == ['say "It is 5."', "done"]
    assert pieces("I am done") == ["I am done"]
    assert pieces('type "a | b"') == ['type "a | b"']


def test_names_must_fit():
    assert fits("Seven", "Seven") and fits("button Save", "Save", "button") and fits("Anna", "Anna Lee, online")
    assert not fits("Send", "Delete") and not fits("Save", "Safe")
    assert router.same_name("seven", ["7", "8"]) == 0 and router.same_name("ok", ["OK", "Ok"]) is None


def test_apps():
    apps = {"Notepad": "n", "Google Chrome": "c", "Visual Studio Code": "v", "Calculator": "k", "Notepad++": "p"}
    assert best("chrome", apps) == "c" and best("vs code", apps) == "v" and best("calc", apps) == "k"
    assert best("photoshop", apps) is None


def test_config(tmp_path):
    f = tmp_path / "c.json"
    f.write_text('{"model":"sonnet","stop_phrases":[],"ladder":[],"odd":1,"language":"xx"}')
    c = Config.load(f)
    assert c.model == "sonnet" and c.stop_phrases and c.ladder and c.language == "en"
    f.write_text('{"dock":"ceiling","panel_x":7,"panel_y":"x"}')
    c = Config.load(f)
    assert (c.dock, c.panel_x, c.panel_y) == ("top", 1.0, 0.5)
    f.write_text('{"dock":"bottom-left","panel_x":0.25}')
    assert Config.load(f).dock == "bottom-left" and Config.load(f).panel_x == 0.25
    f.write_text("broken")
    assert Config.load(f).model == "auto"


@pytest.mark.parametrize("said,rest", [("Dive, open Notepad", "open Notepad"), ("Spasca Dive open Notepad", "open Notepad"),
                                       ("Hey Spask dive scroll down", "scroll down"), ("Divergent is a film", "Divergent is a film"),
                                       ("स्पास्का डाइव नोटपैड खोलो", "नोटपैड खोलो")])
def test_name_first(said, rest):
    from spascadive.app import NAME

    assert NAME.sub("", said) == rest
