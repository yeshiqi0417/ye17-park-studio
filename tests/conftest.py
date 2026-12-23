"""The legacy editor tests exercise demo episodes. Normal app starts with none."""

import pytest


@pytest.fixture(autouse=True)
def isolate_studio_data(tmp_path, monkeypatch):
    monkeypatch.setenv("PARK_STUDIO_DATA", str(tmp_path / "studio-home"))
    monkeypatch.setenv("PARK_STUDIO_DEMO", "1")
    monkeypatch.setenv("PARK_STUDIO_DISABLE_RSS", "1")
