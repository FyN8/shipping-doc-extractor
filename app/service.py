import logging

from app import llm_extractor
from app.extractor import completeness, extract

logger = logging.getLogger(__name__)


def extract_email(text: str) -> dict:
    """Use Gemini when GEMINI_API_KEY is set; fall back to regex on any failure."""
    if llm_extractor.api_key():
        try:
            result = llm_extractor.extract_with_llm(text)
            result["completeness"] = completeness(result)
            result["method"] = "llm"
            return result
        except Exception as exc:  # timeout, 429, any API or parsing error
            logger.warning("LLM extraction failed, falling back to regex: %s", type(exc).__name__)
    result = extract(text)
    result["method"] = "regex"
    return result
