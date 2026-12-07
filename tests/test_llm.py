import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import errors

from app import llm_extractor
from app.main import app

client = TestClient(app)

EMAIL = "Vessel: Ever Given\nPOL: Shanghai\nPOD: Rotterdam\nETA: 15 Dec 2026\nCargo: 1,200 TEU"
LLM_OK = {
    "vessel_name": "Ever Given",
    "port_of_loading": "Shanghai, China",
    "port_of_discharge": "Rotterdam, Netherlands",
    "eta": "2026-12-15",
    "cargo_description": "1,200 TEU general merchandise",
}


class FakeGenaiClient:
    """Stands in for google.genai.Client; records calls and returns or raises a canned result."""

    instances = []

    def __init__(self, outcome, **kwargs):
        self.kwargs = kwargs
        self.calls = []
        self.models = SimpleNamespace(generate_content=self._generate_content)
        self._outcome = outcome
        FakeGenaiClient.instances.append(self)

    def _generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self._outcome, BaseException):
            raise self._outcome
        text = self._outcome if isinstance(self._outcome, str) else json.dumps(self._outcome)
        return SimpleNamespace(text=text)


@pytest.fixture
def fake_gemini(monkeypatch):
    FakeGenaiClient.instances = []

    def install(outcome, key="test-key"):
        monkeypatch.setenv("GEMINI_API_KEY", key)
        monkeypatch.setattr(
            llm_extractor.genai, "Client", lambda **kw: FakeGenaiClient(outcome, **kw)
        )
        return FakeGenaiClient.instances

    return install


def post(text=EMAIL):
    response = client.post("/extract", json={"text": text})
    assert response.status_code == 200
    return response.json()


def test_uses_llm_when_key_is_set(fake_gemini):
    fake_gemini(LLM_OK)
    assert post() == {**LLM_OK, "completeness": 1.0, "method": "llm"}


def test_request_uses_schema_null_instruction_timeout_and_default_model(fake_gemini):
    instances = fake_gemini(LLM_OK)
    post()
    (fake,) = instances
    assert fake.kwargs["api_key"] == "test-key"
    assert fake.kwargs["http_options"].timeout == 10_000
    (call,) = fake.calls
    assert call["model"] == llm_extractor.DEFAULT_MODEL
    assert call["contents"] == EMAIL
    config = call["config"]
    assert config.response_mime_type == "application/json"
    assert set(config.response_schema.properties) == set(LLM_OK)
    assert all(p.nullable for p in config.response_schema.properties.values())
    assert "null" in config.system_instruction
    assert "guess" in config.system_instruction


def test_model_can_be_overridden_with_env(fake_gemini, monkeypatch):
    instances = fake_gemini(LLM_OK)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-custom")
    post()
    assert instances[0].calls[0]["model"] == "gemini-custom"


def test_llm_nulls_are_kept_and_completeness_counts_found_fields(fake_gemini):
    fake_gemini({**LLM_OK, "port_of_discharge": None, "eta": None})
    body = post()
    assert body["method"] == "llm"
    assert body["port_of_discharge"] is None
    assert body["eta"] is None
    assert body["completeness"] == 0.6


@pytest.mark.parametrize("bad_eta", ["15 Dec 2026", "2026-02-30", "2026-13-01", "2026-12-15T10:00", "2026-12-15.", "", 20261215])
def test_invalid_llm_eta_is_discarded(fake_gemini, bad_eta):
    fake_gemini({**LLM_OK, "eta": bad_eta})
    body = post()
    assert body["method"] == "llm"
    assert body["eta"] is None
    assert body["vessel_name"] == "Ever Given"


def test_non_string_and_blank_llm_values_become_null(fake_gemini):
    fake_gemini({**LLM_OK, "vessel_name": "  ", "cargo_description": 42, "port_of_loading": None})
    body = post()
    assert body["vessel_name"] is None
    assert body["cargo_description"] is None
    assert body["port_of_loading"] is None


def test_llm_placeholders_become_null_and_do_not_count(fake_gemini):
    fake_gemini({**LLM_OK, "port_of_discharge": "TBA", "cargo_description": "n/a"})
    body = post()
    assert body["port_of_discharge"] is None
    assert body["cargo_description"] is None
    assert body["completeness"] == 0.6


def test_llm_values_are_kept_as_written(fake_gemini):
    cargo = "Auto parts.\n300 pallets"
    fake_gemini({**LLM_OK, "cargo_description": f"  {cargo} "})
    assert post()["cargo_description"] == cargo


def test_no_key_uses_regex_without_creating_client(fake_gemini, monkeypatch):
    instances = fake_gemini(LLM_OK)
    monkeypatch.delenv("GEMINI_API_KEY")
    body = post()
    assert body["method"] == "regex"
    assert body["port_of_loading"] == "Shanghai"
    assert instances == []


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("timed out"),
        errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota"}}),
        errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "overloaded"}}),
        errors.ClientError(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "bad"}}),
        RuntimeError("unexpected"),
    ],
    ids=["timeout", "rate-limit-429", "server-503", "client-400", "other"],
)
def test_api_failures_fall_back_to_regex(fake_gemini, failure):
    fake_gemini(failure)
    body = post()
    assert body["method"] == "regex"
    assert body["vessel_name"] == "Ever Given"
    assert body["eta"] == "2026-12-15"


def test_slow_llm_call_hits_overall_deadline_and_falls_back(fake_gemini, monkeypatch):
    release = threading.Event()
    instances = fake_gemini(LLM_OK)
    monkeypatch.setattr(llm_extractor, "DEADLINE_S", 0.05)
    monkeypatch.setattr(FakeGenaiClient, "_generate_content", lambda self, **kw: release.wait(5))
    try:
        body = post()
    finally:
        release.set()
    assert body["method"] == "regex"
    assert len(instances) == 1


def test_timed_out_job_still_queued_is_cancelled(fake_gemini, monkeypatch):
    release = threading.Event()
    executor = ThreadPoolExecutor(max_workers=1)
    executor.submit(release.wait, 5)  # occupy the only worker
    instances = fake_gemini(LLM_OK)
    monkeypatch.setattr(llm_extractor, "_executor", executor)
    monkeypatch.setattr(llm_extractor, "DEADLINE_S", 0.05)
    try:
        assert post()["method"] == "regex"
    finally:
        release.set()
        executor.shutdown(wait=True)
    assert instances == []


@pytest.mark.parametrize("bad_output", ["not json", "[1, 2]", "null"])
def test_malformed_llm_output_falls_back_to_regex(fake_gemini, bad_output):
    fake_gemini(bad_output)
    assert post()["method"] == "regex"


def test_oversized_input_is_rejected_before_calling_llm(fake_gemini):
    instances = fake_gemini(LLM_OK)
    response = client.post("/extract", json={"text": "x" * 50_001})
    assert response.status_code == 413
    assert instances == []
