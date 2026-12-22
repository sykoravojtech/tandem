"""Brain engine parsing and argv, no real claude process."""
import json
from tandemd import config
from tandemd.brain import claude_code as cc


def line(**kw):
    return json.dumps(kw)


def tool(name, **inp):
    return line(type="assistant", message={"content": [{"type": "tool_use", "name": name, "input": inp}]})


def test_status_words():
    assert cc.parse_line(tool("Bash", command="peekaboo see --app Slack --json")) == (["Looking at Slack"], None)
    assert cc.parse_line(tool("Bash", command="peekaboo click --on e4 --foreground"))[0] == ["Clicking"]
    assert cc.parse_line(tool("Bash", command="open -a Calculator"))[0] == ["Opening"]
    assert cc.parse_line(tool("WebSearch", query="x"))[0] == ["Searching the web"]


def test_text_and_result():
    assert cc.parse_line(line(type="assistant", message={"content": [{"type": "text", "text": "hi"}]})) == ([], None)
    assert cc.parse_line(line(type="result", result="It is 51.")) == ([], "It is 51.")
    assert cc.parse_line("not json") == ([], None)


def test_prompt_and_argv():
    cfg = config.load()
    assert "Hard tasks" not in cc.system_prompt("control", cfg) and "{port}" not in cc.system_prompt("ask", cfg)
    cfg["brain"]["escalate_cmd"] = "big-session {task}"
    assert "big-session {task}" in cc.system_prompt("control", cfg)
    ask, ctl = cc.Engine(cfg).argv("ask"), cc.Engine(cfg).argv("control")
    assert "Bash(peekaboo *)" not in ask and "Bash(peekaboo *)" in ctl and "--bare" not in ask
    assert "Bash(big-session *)" in ctl and "Bash(big-session *)" not in ask
