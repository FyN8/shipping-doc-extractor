"""LLM-based extraction using the Google Gemini API (google-genai SDK)."""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import date
from typing import Optional

from google import genai
from google.genai import types

from app.extractor import FIELDS, clean_value

DEFAULT_MODEL = "gemini-3.5-flash-lite"
TIMEOUT_MS = 10_000
DEADLINE_S = TIMEOUT_MS / 1000
_executor = ThreadPoolExecutor(max_workers=4)

RESPONSE_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "vessel_name": types.Schema(type=types.Type.STRING, nullable=True),
        "port_of_loading": types.Schema(type=types.Type.STRING, nullable=True),
        "port_of_discharge": types.Schema(type=types.Type.STRING, nullable=True),
        "eta": types.Schema(
            type=types.Type.STRING, nullable=True, description="Estimated time of arrival as YYYY-MM-DD"
        ),
        "cargo_description": types.Schema(type=types.Type.STRING, nullable=True),
    },
    required=list(FIELDS),
)

SYSTEM_INSTRUCTION = """\
You extract shipping details from a single email.
Return only these fields: vessel_name, port_of_loading, port_of_discharge, eta, cargo_description.
Rules:
- Use only information explicitly stated in the email. Do not guess or infer.
- If a field is not stated, or is a placeholder such as TBA/TBC/N/A, return null for it.
- eta is the estimated time of arrival as an ISO date (YYYY-MM-DD). If no year is stated, return null.
- Copy names and descriptions as written in the email, without the "MV"/"M/V" vessel prefix or voyage numbers.
"""

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def api_key() -> Optional[str]:
    return os.environ.get("GEMINI_API_KEY") or None


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL


def _valid_eta(value: Optional[str]) -> Optional[str]:
    if not value or not _ISO_DATE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _validate(data: object) -> dict:
    if not isinstance(data, dict):
        raise ValueError("LLM response is not a JSON object")
    result = {}
    for field in FIELDS:
        value = data.get(field)
        value = value.strip() if isinstance(value, str) else None
        result[field] = value if value and clean_value(value) else None  # placeholders (TBA, N/A) -> None
    result["eta"] = _valid_eta(result["eta"])
    return result


def extract_with_llm(text: str) -> dict:
    """Extract fields with Gemini. Raises on any API, timeout or parsing error."""
    # httpx timeouts apply per network operation; this caps the whole call.
    future = _executor.submit(_generate, text)
    try:
        return future.result(timeout=DEADLINE_S)
    except TimeoutError:
        future.cancel()  # drop the job if it is still queued behind busy workers
        raise


def _generate(text: str) -> dict:
    client = genai.Client(api_key=api_key(), http_options=types.HttpOptions(timeout=TIMEOUT_MS))
    response = client.models.generate_content(
        model=model_name(),
        contents=text,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_schema=RESPONSE_SCHEMA,
            temperature=0,
        ),
    )
    return _validate(json.loads(response.text))
