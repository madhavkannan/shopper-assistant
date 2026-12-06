"""Catalog lookups exposed to the model as function tools.

These stand in for Meridian's existing search and catalog APIs. They read only the
fields a merchant fills in (title, price, colour, stock). Technical specs are NOT
here: they live in the spec PDFs and are reached through file_search.
"""
import json
import re

from app.db import connect

CATEGORIES = ["frying_pan", "wok", "kettle", "rice_cooker", "air_fryer", "knife",
              "storage_container", "blender", "saucepan", "baking_tray"]

FIELDS = "listing_id, title, category, price_usd, colour, stock_qty, merchant_id"


def search_catalog(category: str | None, max_price: float | None, keywords: str | None) -> list[dict]:
    sql, args = f"SELECT {FIELDS}, short_description FROM listings WHERE 1=1", []
    if category:
        sql += " AND category = ?"
        args.append(category)
    if max_price:
        sql += " AND price_usd <= ?"
        args.append(max_price)
    rows = [dict(r) for r in connect().execute(sql + " ORDER BY price_usd", args)]
    words = [w.lower() for w in (keywords or "").split() if len(w) > 2]
    if words:  # rank by keyword hits in title/description; spec words won't match (they're in PDFs)
        for r in rows:
            text = f"{r['title']} {r['short_description']}".lower()
            r["_hits"] = sum(w in text for w in words)
        if any(r["_hits"] for r in rows):
            rows = sorted((r for r in rows if r["_hits"]), key=lambda r: -r["_hits"])
        for r in rows:
            r.pop("_hits")
    for r in rows:
        r.pop("short_description")
        r["spec_pdf"] = f"{r['listing_id']}.pdf"
    return rows[:15]


# ---------------------------------------------------------------- keyword search ("before")
# A plain keyword search over the fields merchants fill in (title, description), like a typical
# marketplace search box. Shown in the demo as the starting point: spec details such as induction
# only exist in the PDFs, so keyword search can't see them.
STOPWORDS = {"a", "an", "and", "the", "for", "with", "that", "this", "which", "is", "it", "on", "in", "of", "to",
             "my", "i", "me", "need", "want", "looking", "works", "work", "can", "be", "use", "good", "best"}


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower().replace("-", ""))
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]


def keyword_search(query: str) -> dict:
    """All terms must match the title or description. Terms that match no listing at all are dropped,
    as most marketplace search engines do, and reported back so the page can say so."""
    rows = [dict(r) for r in connect().execute(
        "SELECT listing_id, title, category, price_usd, colour, stock_qty, short_description FROM listings")]
    text = {r["listing_id"]: set(_tokens(f"{r['title']} {r['short_description']}")) for r in rows}
    terms = list(dict.fromkeys(t for t in _tokens(query) if t not in STOPWORDS))
    used = [t for t in terms if any(t in words for words in text.values())]
    ignored = [t for t in terms if t not in used]
    results = [r for r in rows if used and all(t in text[r["listing_id"]] for t in used)]
    shown = " ".join(w for w in query.split() if any(t in used for t in _tokens(w)))
    return {"query": query, "used_terms": used, "ignored_terms": ignored, "showing_for": shown,
            "results": [r["listing_id"] for r in results]}


def get_listing(listing_id: str) -> dict | None:
    row = connect().execute(f"SELECT {FIELDS} FROM listings WHERE listing_id = ?", (listing_id,)).fetchone()
    return dict(row) | {"spec_pdf": f"{listing_id}.pdf"} if row else None


# Function tool definitions for the Responses API (strict: every field required, null allowed).
TOOLS = [
    {
        "type": "function",
        "name": "search_catalog",
        "description": "Search Meridian listings by category, max price and title keywords. "
                       "Returns title, price, colour and stock only - no technical specs.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "category": {"type": ["string", "null"], "enum": CATEGORIES + [None]},
                "max_price": {"type": ["number", "null"], "description": "Maximum price in USD"},
                "keywords": {"type": ["string", "null"], "description": "Words to match in titles, e.g. 'non-stick'"},
            },
            "required": ["category", "max_price", "keywords"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "get_listing",
        "description": "Get one listing's title, price, colour and stock.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {"listing_id": {"type": "string"}},
            "required": ["listing_id"],
            "additionalProperties": False,
        },
    },
]


def call_tool(name: str, arguments: str) -> str:
    args = json.loads(arguments)
    result = search_catalog(**args) if name == "search_catalog" else get_listing(**args)
    return json.dumps(result)
