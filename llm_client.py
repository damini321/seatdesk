"""Turns a traveller's sentence into a validated TripQuery."""
import os

from dotenv import load_dotenv
from pydantic import ValidationError

from mock_llm import mock_parse_trip_request
from schemas import TripQuery

load_dotenv()


class LLMError(Exception):
    """The model gave an empty or invalid reply (the endpoint turns this into HTTP 502)."""


def extract_trip_query(text: str) -> TripQuery:
    mode = os.getenv("LLM_MODE", "mock")
    if mode != "mock":
        raise LLMError(f"LLM_MODE '{mode}' is not available; use mock")
    raw = mock_parse_trip_request(text)        # a JSON string, or "" when nothing was understood
    if not raw:
        raise LLMError("The model returned an empty reply")
    try:
        return TripQuery.model_validate_json(raw)
    except ValidationError as exc:
        raise LLMError("The model returned an invalid reply") from exc