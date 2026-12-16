from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def test_extract_endpoint_returns_structured_json():
    text = (SAMPLES / "01_standard_labels.txt").read_text()
    response = client.post("/extract", json={"text": text})
    assert response.status_code == 200
    assert response.json() == {
        "vessel_name": "Ever Given",
        "port_of_loading": "Shanghai, China",
        "port_of_discharge": "Rotterdam, Netherlands",
        "eta": "2026-12-15",
        "cargo_description": "1,200 TEU general merchandise",
        "completeness": 1.0,
        "method": "regex",
    }


def test_extract_endpoint_missing_fields_are_null():
    response = client.post("/extract", json={"text": "Vessel: Blue Whale"})
    assert response.status_code == 200
    body = response.json()
    assert body["vessel_name"] == "Blue Whale"
    assert body["eta"] is None
    assert body["completeness"] == 0.2


def test_extract_endpoint_rejects_empty_text():
    assert client.post("/extract", json={"text": ""}).status_code == 422


def test_extract_endpoint_rejects_missing_body_field():
    assert client.post("/extract", json={}).status_code == 422


def test_extract_endpoint_rejects_input_over_50k_chars():
    response = client.post("/extract", json={"text": "x" * 50_001})
    assert response.status_code == 413


def test_extract_endpoint_accepts_input_of_exactly_50k_chars():
    text = "Vessel: Blue Whale\n" + "x" * (50_000 - len("Vessel: Blue Whale\n"))
    assert len(text) == 50_000
    response = client.post("/extract", json={"text": text})
    assert response.status_code == 200
    assert response.json()["vessel_name"] == "Blue Whale"
