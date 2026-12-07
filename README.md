# shipping-doc-extractor

Small FastAPI service that extracts structured data from shipping emails.

It uses Google Gemini when `GEMINI_API_KEY` is set, and falls back to a rule-based regex extractor when no key is set or the LLM call fails.

## Setup

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Gemini (optional)

Without a key the service runs regex-only. To enable LLM extraction:

1. Sign in at [Google AI Studio](https://aistudio.google.com/apikey) and click **Create API key**. The free tier needs no billing account.
2. Export it (never commit it):

   ```bash
   export GEMINI_API_KEY="your-key"
   export GEMINI_MODEL="gemini-3.5-flash-lite"   # optional, this is the default
   ```

**Model choice:** the default is `gemini-3.5-flash-lite`. It is a stable (non-preview) Flash-Lite model, is free of charge on the free tier, and is the Flash-Lite model Google's [models page](https://ai.google.dev/gemini-api/docs/models) recommends for new projects. `gemini-3.1-flash-lite` is a slightly cheaper paid-tier alternative ([pricing](https://ai.google.dev/gemini-api/docs/pricing)). Override with `GEMINI_MODEL`.

**Free-tier rate limits:** limits are applied per Google Cloud project (not per key) across requests per minute (RPM), input tokens per minute (TPM) and requests per day (RPD). RPD resets at midnight Pacific time. Google no longer publishes fixed free-tier numbers; check your project's current limits in [AI Studio](https://aistudio.google.com/rate-limit). See [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits). Exceeding a limit returns `429 RESOURCE_EXHAUSTED`, and this service then falls back to regex.

> **Warning:** on the free tier, content you send (and the responses) may be used by Google to improve its products, and human reviewers may read it ([terms](https://ai.google.dev/gemini-api/terms#data-use-unpaid)). Only send sample or non-sensitive data, such as the files in `samples/`, when using a free-tier key.

### How the LLM path works

- Uses the official `google-genai` SDK with a JSON `response_schema` matching the response fields (all nullable). The system instruction tells the model to return `null` for anything not explicitly stated rather than guessing.
- The output is validated: `eta` must be a real `YYYY-MM-DD` date, otherwise it is discarded (set to `null`); non-string or blank values become `null`.
- Fallback to regex happens when no key is set, on a 10 s timeout, on rate-limit (429) errors, on any other API error, or on malformed output. The `method` field shows which path produced the result.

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
| `completeness`      | float (0-1)    | Fraction of the 5 fields that were found |
| `method`            | `llm` / `regex` | Which extractor produced the result     |

Missing fields, or placeholders such as `TBA`, `TBC`, `N/A`, come back as `null`. An empty `text` returns 422; `text` longer than 50,000 characters returns 413.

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
  "completeness": 1.0,
  "method": "regex"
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
  "completeness": 0.6,
  "method": "regex"
}
```

## How regex parsing works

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

Tests mock the Gemini client, so they never call the real API, and `GEMINI_API_KEY` is cleared for every test. `tests/test_live_gemini.py` runs the 5 samples against the real API and is skipped unless `GEMINI_API_KEY` is set (CI does not set it).

CI runs `pytest` on every pull request (and on pushes to `main`) via GitHub Actions: see `.github/workflows/tests.yml`.
