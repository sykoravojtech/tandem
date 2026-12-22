"""STT engines without network: transcript assembly from fake server messages."""
from tandemd.stt.gemini_live import Transcript


def interim(t): return {"serverContent": {"interimInputTranscription": {"text": t}}}


def test_interim_replaces_and_grows():
    t = Transcript()
    for s in ["Open", "Open Slack", "Open Slack and go"]:
        assert t.add(interim(s))
    assert t.text == "Open Slack and go"


def test_new_segment_keeps_old_text():
    t = Transcript()
    t.add(interim("Hello there."))
    t.add({"voiceActivity": {"type": "ACTIVITY_START"}, "serverContent": {}})
    t.add(interim("Second part"))
    assert t.text == "Hello there. Second part"


def test_final_replaces_interim_and_noise_is_ignored():
    t = Transcript()
    t.add(interim("open slack"))
    assert not t.add({"serverContent": {}})
    t.add({"serverContent": {"inputTranscription": {"text": "Open Slack."}}})
    assert t.text == "Open Slack."


def test_empty():
    assert Transcript().text == ""
