import os

import pytest

# The engine's device "Manual" only runs when a test asks for sound. No test opens a sound card.
os.environ["AETHERFORGE_AUDIO"] = "manual"


@pytest.fixture(scope="session", autouse=True)
def engine():
    yield
    from audio.engine_process import shutdown
    shutdown()


@pytest.fixture(autouse=True)
def standing_clock(monkeypatch):
    """The song position is exactly where the last sound ended, however long the test takes."""
    for module in ("engine_process", "engine_session"):
        monkeypatch.setattr(f"audio.{module}.perf_counter", lambda: 0.0)
