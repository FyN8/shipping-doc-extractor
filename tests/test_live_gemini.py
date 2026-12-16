"""Live Gemini integration test. Skipped unless GEMINI_API_KEY is set; never runs in CI."""

import time
from pathlib import Path

import pytest
from google.genai import errors

from app import llm_extractor
from tests.conftest import LIVE_GEMINI_API_KEY

SAMPLES = Path(__file__).resolve().parent.parent / "samples"

pytestmark = pytest.mark.skipif(not LIVE_GEMINI_API_KEY, reason="GEMINI_API_KEY not set")


@pytest.fixture
def live_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", LIVE_GEMINI_API_KEY)


def _extract_with_retry(text, attempts=3):
    """Retry transient overload/rate-limit errors; skip (not fail) if Gemini stays unavailable."""
    for attempt in range(attempts):
        try:
            return llm_extractor.extract_with_llm(text)
        except (errors.ServerError, errors.ClientError) as exc:
            if not isinstance(exc, errors.ServerError) and exc.code != 429:
                raise
            if attempt == attempts - 1:
                pytest.skip(f"Gemini unavailable or rate limited ({exc.code})")
            time.sleep(5 * (attempt + 1))


def test_live_gemini_extracts_samples(live_key):
    results = {sample.name: _extract_with_retry(sample.read_text()) for sample in sorted(SAMPLES.glob("*.txt"))}

    standard = results["01_standard_labels.txt"]
    assert "Ever Given" in standard["vessel_name"]
    assert "Shanghai" in standard["port_of_loading"]
    assert "Rotterdam" in standard["port_of_discharge"]
    assert standard["eta"] == "2026-12-15"

    missing = results["04_missing_fields.txt"]
    assert missing["eta"] is None
    assert missing["port_of_discharge"] is None
