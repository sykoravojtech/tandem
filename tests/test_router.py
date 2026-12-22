import pytest
from tandemd.router.local_match import Engine, norm

e = Engine({})
APPS = set(e.apps.values())


def m(t, mode="control"):
    return e.match(t, mode)


@pytest.mark.parametrize("t,cid", [("volume up", "volume_up"), ("um turn the volume down please", "volume_down"), ("mute", "mute"), ("close this tab", "close_tab"), ("take a screenshot", "screenshot")])
def test_hits(t, cid):
    h = m(t)
    assert h["id"] == cid and h["confidence"] >= 0.9 and h["run"]


def test_slot_exact_and_fuzzy():
    app = "Notes"
    assert app in APPS
    h = m("open the notes app")
    assert h["id"] == "open_app:Notes" and h["run"] == ["open", "-a", "Notes"]
    h = m("open notess")  # mis-heard name
    assert h["id"] == "open_app:Notes" and h["confidence"] < 0.97


def test_quit_slot():
    assert m("quit notes")["run"][0] == "osascript"


@pytest.mark.parametrize("t", [
    "open the pull request about notes", "open notes and send a friend a message", "what is the volume of the moon",
    "turn the volume up and open notes", "delete all my files", "close all the tabs", "open it", "open xyzzy",
    "send a message to a friend", "lock the screen",
])
def test_must_not_route(t):
    assert m(t) is None


def test_only_control_mode():
    assert m("volume up", "ask") is None and m("volume up", "dictate") is None


def test_fast():
    import time
    t = time.perf_counter()
    for _ in range(20):
        m("open notess"); m("what is the weather")
    assert (time.perf_counter() - t) / 40 < 0.005


def test_norm():
    assert norm("Um, open the Slack, please!") == "open slack"
