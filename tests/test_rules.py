import pytest

from spascadive import safety as s

STOP = ["stop stop", "mayday mayday", "code red", "ruko ruko"]


@pytest.mark.parametrize("said", ["stop stop stop", "Stop, stop!", "stop", "please stop stop now", "Mayday mayday mayday",
                                  "may day may day", "code red", "Code red!", "ruko ruko", "रुको रुको रुको", "स्टॉप स्टॉप", "मेडे मेडे"])
def test_stop_is_heard(said):
    assert s.is_stop(said, STOP)


@pytest.mark.parametrize("said", ["", "stop the music on spotify", "open the bus stop page", "write code in red", "ruko mat likho"])
def test_other_words_do_not_stop(said):
    assert not s.is_stop(said, STOP)


@pytest.mark.parametrize("said,want", [("haan", True), ("yes", True), ("हाँ करो", True), ("ok", True), ("nahi", False), ("नहीं", False),
                                       ("haan nahi mat karo", False), ("stop", False), ("what is this", None), ("", None),
                                       ("yes but first open the other window and look", None)])
def test_yes_or_no(said, want):
    assert s.yes_or_no(said) is want


@pytest.mark.parametrize("name", ["Send", "Delete selected", "Pay now", "Place your order", "Submit", "Don't save", "भेजें", "Post", "Sign in", "Uninstall"])
def test_risky_buttons_ask(name):
    assert s.judge_click(name)[0] == s.ASK


@pytest.mark.parametrize("name", ["Save", "Search", "Next", "File", "Settings", "", "Seven"])
def test_plain_buttons_run(name):
    assert s.judge_click(name)[0] == s.ALLOW


def test_keys():
    assert s.judge_key("Alt+F4", "notepad.exe", "x")[0] == s.ASK
    assert s.judge_key("win+r", "explorer.exe", "")[0] == s.DENY
    assert s.judge_key("enter", "chrome.exe", "WhatsApp - Google Chrome")[0] == s.ASK
    assert s.judge_key("enter", "cmd.exe", "Command Prompt")[0] == s.ASK
    assert s.judge_key("enter", "notepad.exe", "Untitled")[0] == s.ALLOW
    assert s.judge_key("space", "app.exe", "x", "Delete")[0] == s.ASK
    assert s.norm_combo("Shift + Control+ Return") == "ctrl+shift+enter"


def test_typing():
    assert s.judge_type("x", False, "chrome.exe", "Login", True)[0] == s.DENY
    assert s.judge_type("rm -rf /", False, "WindowsTerminal.exe", "", False)[0] == s.ASK
    assert s.judge_type("hi\n", False, "WhatsApp.exe", "WhatsApp", False)[0] == s.ASK
    assert s.judge_type("hello", False, "notepad.exe", "Untitled", False)[0] == s.ALLOW


@pytest.mark.parametrize("command", ["ls -la", "Get-ChildItem | Sort-Object Length | Select-Object -First 5", "git status", "cat a.txt | head -5",
    "Get-ChildItem -Recurse | Select-Object Name, @{N='MB';E={[math]::Round($_.Length/1MB,1)}}",
    "gci | Where-Object { $_.Length -gt 5MB -and $_.Name -like '*.pdf' }"])
def test_reading_commands_run(command):
    assert s.judge_command(command)[0] == s.ALLOW


@pytest.mark.parametrize("command", ["rm a.txt", "ls > out.txt", "ls; Remove-Item x", "cat .env", "cat ~/.ssh/id_rsa", "echo $(whoami)", "curl x.com",
                                     "git push", "sort -o a b", "Get-ChildItem | ForEach-Object { del $_ }", "ls\nrm x", "", "date -s 1", "git -c x=y log",
                                     "gci | ForEach-Object { $_.Delete() }", "gci | ForEach-Object { $_.MoveTo('x') }", "gci | ForEach-Object { Remove-Item $_ }",
                                     "gci | Where-Object { iex 'x' }", "gci | ForEach-Object { $_.Name; & 'x.exe' }", "gci | % { [IO.File]::Delete($_) }"])
def test_other_commands_ask(command):
    assert s.judge_command(command)[0] == s.ASK


def test_files(tmp_path):
    f = str(tmp_path)
    assert s.judge_tool("Write", {"file_path": str(tmp_path / "a.txt")}, f)[0] == s.ALLOW
    assert s.judge_tool("Write", {"file_path": "notes.md"}, f)[0] == s.ALLOW
    assert s.judge_tool("Write", {"file_path": str(tmp_path / ".." / "a.txt")}, f)[0] == s.ASK
    assert s.judge_tool("Write", {"file_path": str(tmp_path / "x.bat")}, f)[0] == s.ASK
    assert s.judge_tool("Edit", {"file_path": str(tmp_path / ".env")}, f)[0] == s.ASK
    assert s.judge_tool("Read", {"file_path": "C:/Users/x/.ssh/id_rsa"}, f)[0] == s.ASK
    kind, why = s.judge_tool("Bash", {"command": "rm a.txt", "description": "Tidy up"}, f)
    assert kind == s.ASK and why.startswith("Tidy up?") and "rm a.txt" in why
    assert s.judge_tool("Bash", {"command": "ls", "description": "Look"}, f)[0] == s.ALLOW
    assert s.judge_tool("Mystery", {}, f)[0] == s.ASK


def test_open():
    assert s.judge_open("C:\\x\\setup.exe")[0] == s.ASK
    assert s.judge_open("\\\\server\\share")[0] == s.ASK
    assert s.judge_open("ms-settings:display")[0] == s.ASK
    assert s.judge_open("C:\\x\\bill.pdf")[0] == s.ALLOW


def test_money_and_programs_ask_even_with_questions_off():
    for why in ('Press "Pay now"', 'Press "Sign in"', "Run C:\\x\\setup.exe", "Type into the terminal: dir"):
        assert s.always_asks(why)
    assert not s.always_asks('Press "Send"')
