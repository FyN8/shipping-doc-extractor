# shipping-doc-extractor

Small FastAPI service that extracts structured data from shipping emails using rule-based regex parsing only (no LLMs, no API keys).

## Setup

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
uvicorn app.main:app --reload
```

Interactive docs: http://127.0.0.1:8000/docs

## API

### `POST /extract`

Request body:

```json
{ "text": "<raw email text>" }
```

Response:

| Field               | Type           | Notes                                    |
|---------------------|----------------|------------------------------------------|
| `vessel_name`       | string / null  |                                          |
| `port_of_loading`   | string / null  |                                          |
| `port_of_discharge` | string / null  |                                          |
| `eta`               | string / null  | ISO date `YYYY-MM-DD`                    |
| `cargo_description` | string / null  |                                          |
| `confidence`        | float (0-1)    | Fraction of the 5 fields that were found |

Missing fields, or placeholders such as `TBA`, `TBC`, `N/A`, come back as `null`. An empty `text` returns 422.

### Example requests

Inline text:

```bash
curl -s -X POST http://127.0.0.1:8000/extract \
  -H "Content-Type: application/json" \
  -d '{"text": "Vessel: Ever Given\nPOL: Shanghai\nPOD: Rotterdam\nETA: 15 Dec 2026\nCargo: 1,200 TEU general merchandise"}'
```

```json
{
  "vessel_name": "Ever Given",
  "port_of_loading": "Shanghai",
  "port_of_discharge": "Rotterdam",
  "eta": "2026-12-15",
  "cargo_description": "1,200 TEU general merchandise",
  "confidence": 1.0
}
```

From a sample file (uses `jq` to wrap the file as JSON):

```bash
jq -Rs '{text: .}' samples/04_missing_fields.txt | \
  curl -s -X POST http://127.0.0.1:8000/extract -H "Content-Type: application/json" -d @-
```

```json
{
  "vessel_name": "Atlantic Pioneer",
  "port_of_loading": "Houston, USA",
  "port_of_discharge": null,
  "eta": null,
  "cargo_description": "Crude oil, 750,000 bbl",
  "confidence": 0.6
}
```

## How parsing works

- Fields are read from labelled lines like `Label: value` or `Label - value`. Labels are case-insensitive:
  - Vessel: `Vessel Name`, `Vessel`, `Ship Name`, `Ship`, `M/V`, `MV`. Falls back to `MV <Name>` anywhere in the text.
  - Loading port: `Port of Loading`, `Loading Port`, `Load Port`, `POL`.
  - Discharge port: `Port of Discharge`, `Discharge Port`, `Destination Port`, `POD`.
  - Cargo: `Cargo Description`, `Cargo`, `Commodity`, `Goods`.
  - ETA: `ETA`, `E.T.A.`, `Estimated Time of Arrival`, `Expected arrival`. The label can be followed by a port name, e.g. `ETA Rotterdam: ...`.
- Supported ETA formats: `2026-12-15`, `2026/12/15`, `20261215`, `15/12/2026`, `15.12.26`, `15 Dec 2026`, `15-Dec-26`, `21st February, 2027`, `December 15, 2026`, `Dec 15th 2026`. Numeric dates are read day-first (`03/04/2026` is 3 April). If day-first is invalid, month-first is used (`12/25/2026` is 25 December).

## Samples

`samples/` contains 5 example emails covering standard labels, abbreviations (POL/POD), textual dates, missing fields, and quoted `Label - value` formatting.

## Tests

```bash
pytest
```

CI runs `pytest` on every pull request (and on pushes to `main`) via GitHub Actions: see `.github/workflows/tests.yml`.
