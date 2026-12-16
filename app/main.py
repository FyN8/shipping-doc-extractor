from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.service import extract_email

MAX_INPUT_CHARS = 50_000

app = FastAPI(title="Shipping Doc Extractor", version="0.2.0")


class EmailIn(BaseModel):
    text: str = Field(..., min_length=1, description="Raw email text")


class ExtractionOut(BaseModel):
    vessel_name: Optional[str]
    port_of_loading: Optional[str]
    port_of_discharge: Optional[str]
    eta: Optional[str] = Field(None, description="ISO date, YYYY-MM-DD")
    cargo_description: Optional[str]
    completeness: float = Field(..., ge=0, le=1, description="Fraction of fields found")
    method: Literal["llm", "regex"]


@app.post("/extract", response_model=ExtractionOut)
def extract_endpoint(email: EmailIn) -> dict:
    if len(email.text) > MAX_INPUT_CHARS:
        raise HTTPException(status_code=413, detail=f"Email text exceeds {MAX_INPUT_CHARS} characters")
    return extract_email(email.text)
