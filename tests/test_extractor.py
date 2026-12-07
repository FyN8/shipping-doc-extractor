from pathlib import Path

import pytest

from app.extractor import extract, parse_date

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def load(name: str) -> str:
    return (SAMPLES / name).read_text()


@pytest.mark.parametrize(
    "sample, expected",
    [
        (
            "01_standard_labels.txt",
            {
                "vessel_name": "Ever Given",
                "port_of_loading": "Shanghai, China",
                "port_of_discharge": "Rotterdam, Netherlands",
                "eta": "2026-12-15",
                "cargo_description": "1,200 TEU general merchandise",
                "completeness": 1.0,
            },
        ),
        (
            "02_abbreviations.txt",
            {
                "vessel_name": "MSC Oscar",
                "port_of_loading": "Singapore",
                "port_of_discharge": "Jebel Ali, UAE",
                "eta": "2027-01-03",
                "cargo_description": "Frozen poultry, 40 x 40' reefers",
                "completeness": 1.0,
            },
        ),
        (
            "03_textual_date.txt",
            {
                "vessel_name": "Nordic Star",
                "port_of_loading": "Santos, Brazil",
                "port_of_discharge": "Qingdao, China",
                "eta": "2027-02-21",
                "cargo_description": "65,000 MT soybeans in bulk",
                "completeness": 1.0,
            },
        ),
        (
            "04_missing_fields.txt",
            {
                "vessel_name": "Atlantic Pioneer",
                "port_of_loading": "Houston, USA",
                "port_of_discharge": None,
                "eta": None,
                "cargo_description": "Crude oil, 750,000 bbl",
                "completeness": 0.6,
            },
        ),
        (
            "05_us_date_format.txt",
            {
                "vessel_name": "Pacific Dawn",
                "port_of_loading": "Busan, Korea",
                "port_of_discharge": "Long Beach, USA",
                "eta": "2026-12-28",
                "cargo_description": "Auto parts, 300 pallets",
                "completeness": 1.0,
            },
        ),
    ],
)
def test_samples(sample, expected):
    assert extract(load(sample)) == expected


def test_empty_email_returns_all_none():
    result = extract("Hello, nothing useful here.")
    assert result == {
        "vessel_name": None,
        "port_of_loading": None,
        "port_of_discharge": None,
        "eta": None,
        "cargo_description": None,
        "completeness": 0.0,
    }


def test_only_some_fields_present():
    result = extract("Vessel: Blue Whale\nETA: 2026-05-01")
    assert result["vessel_name"] == "Blue Whale"
    assert result["eta"] == "2026-05-01"
    assert result["port_of_loading"] is None
    assert result["port_of_discharge"] is None
    assert result["cargo_description"] is None
    assert result["completeness"] == 0.4


def test_placeholder_values_are_treated_as_missing():
    result = extract("POL: TBC\nPOD: n/a\nCargo: -")
    assert result["port_of_loading"] is None
    assert result["port_of_discharge"] is None
    assert result["cargo_description"] is None


def test_eta_with_unparseable_date_is_none():
    assert extract("ETA: next week sometime")["eta"] is None


def test_invalid_calendar_date_is_none():
    assert extract("ETA: 2026-02-30")["eta"] is None


def test_labels_are_case_insensitive():
    result = extract("VESSEL NAME: Sea Breeze\nport of loading: Hamburg")
    assert result["vessel_name"] == "Sea Breeze"
    assert result["port_of_loading"] == "Hamburg"


def test_shipper_line_is_not_mistaken_for_vessel():
    assert extract("Shipper: ACME Corp")["vessel_name"] is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2026-12-15", "2026-12-15"),
        ("2026/12/15", "2026-12-15"),
        ("20261215", "2026-12-15"),
        ("15/12/2026", "2026-12-15"),
        ("15.12.2026", "2026-12-15"),
        ("15-12-26", "2026-12-15"),
        ("12/25/2026", "2026-12-25"),  # month-first fallback when day-first is invalid
        ("03/04/2026", "2026-04-03"),  # ambiguous: day-first by default
        ("15 Dec 2026", "2026-12-15"),
        ("15-Dec-26", "2026-12-15"),
        ("1st January 2027", "2027-01-01"),
        ("21st February, 2027", "2027-02-21"),
        ("December 15, 2026", "2026-12-15"),
        ("Dec. 15th 2026", "2026-12-15"),
        ("Sept 9 2026", "2026-09-09"),
        ("on or about 2026-12-15 0800 hrs", "2026-12-15"),
        ("sometime soon", None),
        ("32/13/2026", None),
        ("15 Foo 2026", None),
    ],
)
def test_parse_date_formats(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    "line, expected",
    [
        ("ETA: 15/12/2026", "2026-12-15"),
        ("ETA Rotterdam: 15 Dec 2026 AM", "2026-12-15"),
        ("E.T.A. - December 15, 2026", "2026-12-15"),
        ("Expected arrival 2026.12.15", "2026-12-15"),
        ("Estimated Time of Arrival: 15th Dec 2026", "2026-12-15"),
    ],
)
def test_eta_label_variants(line, expected):
    assert extract(line)["eta"] == expected


@pytest.mark.parametrize("text", ["ETA: 15 Dec 14:00 LT", "ETA: Dec 15 14:00", "ETA: 15/12 14:00"])
def test_time_is_not_read_as_year(text):
    assert extract(text)["eta"] is None


def test_time_after_full_date_is_ignored():
    assert extract("ETA: 15 Dec 2026 14:00 LT")["eta"] == "2026-12-15"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ETA: 20 Dec 2026 (prev. 2026-12-15)", "2026-12-20"),
        ("ETA: 2026-12-20 (was 15 Dec 2026)", "2026-12-20"),
        ("ETA: December 20, 2026, previously 15/12/2026", "2026-12-20"),
    ],
)
def test_first_date_in_value_wins(text, expected):
    assert extract(text)["eta"] == expected


def test_current_placeholder_beats_older_quoted_value():
    text = "POD: TBA\nETA: TBC\n\n> POD: Rotterdam\n> ETA: 15 Dec 2026"
    result = extract(text)
    assert result["port_of_discharge"] is None
    assert result["eta"] is None


def test_body_eta_beats_subject_date():
    text = "Subject: ETA update sent 05/12/2026\n\nETA: 15/12/2026"
    assert extract(text)["eta"] == "2026-12-15"


def test_subject_eta_used_when_body_has_none():
    assert extract("Subject: MV Sea Breeze ETA 15 Dec 2026\n\nThanks")["eta"] == "2026-12-15"


@pytest.mark.parametrize(
    "text",
    ["ETA: 15/12/2026: subject to berth", "ETA: 15 Dec 2026: weather permitting", "ETA: Dec 15, 2026: tbc"],
)
def test_colon_after_four_digit_year_keeps_date(text):
    assert extract(text)["eta"] == "2026-12-15"


def test_eta_prose_does_not_hide_later_eta_field():
    text = "Please find below the updated ETA.\n\nETA: 15 Dec 2026"
    assert extract(text)["eta"] == "2026-12-15"


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_blank_field_does_not_hide_later_value(newline):
    text = newline.join(["Vessel:", "ETA:   ", "", "Vessel: Sea Breeze", "ETA: 15 Dec 2026", ""])
    result = extract(text)
    assert result["vessel_name"] == "Sea Breeze"
    assert result["eta"] == "2026-12-15"


def test_crlf_values_are_clean():
    result = extract("POL: Hamburg\r\nPOD: Oslo\r\n")
    assert result["port_of_loading"] == "Hamburg"
    assert result["port_of_discharge"] == "Oslo"
