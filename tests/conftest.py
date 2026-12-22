import pytest
from tandemd import config


@pytest.fixture(autouse=True)
def no_user_config(monkeypatch, tmp_path):
    """Tests must not read the real ~/.config/tandem/config.json of the person who runs them."""
    monkeypatch.setattr(config, "PATH", tmp_path / "config.json")
    monkeypatch.setattr(config, "HOME", tmp_path / "home")  # the log database goes to a temp folder
