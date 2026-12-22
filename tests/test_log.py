import sqlite3
from tandemd import config


def test_log_writes_a_row():
    config.log("events", {"type": "final", "text": "hello"})
    rows = sqlite3.connect(config.HOME / "tandem.db").execute("select kind, type, data from log").fetchall()
    assert rows == [("events", "final", '{"type": "final", "text": "hello"}')]
