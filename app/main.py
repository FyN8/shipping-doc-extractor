from typing import Optional

from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.extractor import extract

app = FastAPI(title="Shipping Doc Extractor", version="0.1.0")


class EmailIn(BaseModel):
    text: str = Field(..., min_length=1, description="Raw email text")


class ExtractionOut(BaseModel):
    vessel_name: Optional[str]
    port_of_loading: Optional[str]
    port_of_discharge: Optional[str]
    eta: Optional[str] = Field(None, description="ISO date, YYYY-MM-DD")
    cargo_description: Optional[str]
    confidence: float = Field(..., ge=0, le=1, description="Fraction of fields found")


@app.post("/extract", response_model=ExtractionOut)
def extract_endpoint(email: EmailIn) -> dict:
    return extract(email.text)
