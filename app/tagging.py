"""Tag every shopper request with structured outputs (strict JSON schema), using the small model.

The tags roll up into the weekly merchant demand digest (app/digest.py).
Stored with an anonymised shopper ID (salted hash of session_id) and a timestamp.
No raw personal data: the request text is kept only after redacting emails and phone numbers.

PRODUCTION NOTE: the digest is weekly, so tagging does not need to happen in the
request path. In production the requests are queued and tagged through the
OpenAI Batch API (asynchronous, lower cost). The demo tags inline so the panel
can see the tag JSON straight away.
"""
import json
import re
import time
from datetime import datetime, timezone

from openai import OpenAI

from app.catalog import CATEGORIES
from app.db import connect, log_usage
from app.privacy import shopper_hash
from config import OPENAI_SMALL_MODEL

client = OpenAI()

# Canonical attribute names so similar requests cluster together in the digest.
ATTRIBUTE_NAMES = ["material", "coating", "diameter_cm", "induction_compatible", "oven_safe_max_c",
                   "dishwasher_safe", "capacity_l", "wattage", "auto_shut_off", "boil_dry_protection",
                   "keep_warm", "microwave_safe", "bpa_free", "blade_material", "blade_length_cm",
                   "colour", "other"]

TAG_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["search", "product_question", "other"]},
        "category": {"type": "string", "enum": CATEGORIES + ["other"]},
        "attributes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string", "enum": ATTRIBUTE_NAMES},
                               "value": {"type": "string"}},
                "required": ["name", "value"],
                "additionalProperties": False,
            },
        },
        "price_band": {"type": "string", "enum": ["budget", "mid", "premium", "unspecified"]},
        "outcome": {"type": "string", "enum": ["full_match", "partial_match", "detail_not_stated", "no_match"]},
        "matched_listing_ids": {"type": "array", "items": {"type": "string"}},
        "language": {"type": "string", "enum": ["en", "ms", "other"]},
    },
    "required": ["intent", "category", "attributes", "price_band", "outcome", "matched_listing_ids", "language"],
    "additionalProperties": False,
}

INSTRUCTIONS = """Tag one shopper request to a Home & Kitchen marketplace assistant, for demand analytics.
- attributes: only what the SHOPPER asked for, with canonical names. Values lowercase and normalised:
  booleans as "true"/"false", sizes as plain numbers ("28"), materials as words ("carbon steel", "non-stick").
  A non-stick request is {name: coating, value: non-stick}. Do not include price here.
- price_band from the shopper's budget: budget = under $15, mid = $15-25, premium = over $25, else unspecified.
- outcome, judged from the assistant's answer. Only the shopper's own question counts: ignore extra details
  the assistant mentions unprompted.
  For a search:
    full_match: at least one recommended product meets every requirement the shopper stated;
    partial_match: products meet the main need, but some stated requirement could only be partly confirmed;
    no_match: no product meets all the stated requirements (even if near alternatives were suggested).
  For a product_question:
    full_match: the asked-about detail is stated and the answer is "yes" or a value (e.g. "made of aluminium");
    no_match: the asked-about detail is stated and the answer is "no" (e.g. "not dishwasher safe");
    detail_not_stated: the asked-about detail itself is not stated by the merchant.
- matched_listing_ids: only listings that meet the requirements, chosen from the given recommended IDs.
  Empty for no_match and detail_not_stated: alternatives are not matches.
- language: en, ms (Bahasa Indonesia/Malay), or other."""

PII_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d\s-]{7,}\d")


def redact(text: str) -> str:
    return PII_RE.sub("[redacted]", text)


def tag_request(session_id: str, message: str, result: dict, listing_id: str | None = None) -> dict:
    started = time.perf_counter()
    recommended = [r["listing_id"] for r in result["recommended"]]
    context = {
        "shopper_message": message,
        "product_page": listing_id,
        "assistant_answer": result["answer"],
        "recommended_listing_ids": recommended,
    }
    response = client.responses.create(
        model=OPENAI_SMALL_MODEL,
        instructions=INSTRUCTIONS,
        input=json.dumps(context, ensure_ascii=False),
        text={"format": {"type": "json_schema", "name": "request_tag", "schema": TAG_SCHEMA, "strict": True}},
        reasoning={"effort": "low"},
    )
    tag = json.loads(response.output_text)
    tag["matched_listing_ids"] = [i for i in tag["matched_listing_ids"] if i in recommended + [listing_id]]

    u = response.usage
    log_usage(session_id, "tagging", OPENAI_SMALL_MODEL,
              {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
               "cached_tokens": u.input_tokens_details.cached_tokens or 0},
              int((time.perf_counter() - started) * 1000))
    store(session_id, message, tag, listing_id)
    return tag


INSERT_SQL = ("INSERT INTO request_tags (shopper_hash, created_at, request_text, intent, category, attributes,"
              " price_band, outcome, matched_listing_ids, language, listing_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)")


def tag_row(session_id: str, message: str, tag: dict, listing_id: str | None, created_at: str | None = None) -> tuple:
    """One request_tags row: hashed shopper ID, redacted text."""
    return (shopper_hash(session_id), created_at or datetime.now(timezone.utc).isoformat(), redact(message),
            tag["intent"], tag["category"], json.dumps(tag["attributes"]), tag["price_band"], tag["outcome"],
            json.dumps(tag["matched_listing_ids"]), tag["language"], listing_id)


def store(session_id: str, message: str, tag: dict, listing_id: str | None,
          created_at: str | None = None) -> None:
    conn = connect()
    conn.execute(INSERT_SQL, tag_row(session_id, message, tag, listing_id, created_at))
    conn.commit()
