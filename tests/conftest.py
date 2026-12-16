import os

import pytest

# Captured before any test runs so only the opt-in live test can use a real key.
LIVE_GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")


@pytest.fixture(autouse=True)
def no_gemini_key_by_default(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
