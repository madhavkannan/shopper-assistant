"""SQLite: catalog, demand tags, usage and merchant actions. One file, no ORM."""
import sqlite3
from datetime import datetime, timezone

from app.privacy import shopper_hash
from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS merchants (
    merchant_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    categories TEXT NOT NULL,          -- comma-separated category keys
    avg_price_band TEXT NOT NULL       -- budget | mid | premium
);
CREATE TABLE IF NOT EXISTS listings (
    listing_id TEXT PRIMARY KEY,
    merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id),
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    price_usd REAL NOT NULL,
    colour TEXT NOT NULL,
    stock_qty INTEGER NOT NULL,
    short_description TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS request_tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shopper_hash TEXT NOT NULL,        -- salted hash of session_id; no raw personal data
    created_at TEXT NOT NULL,          -- ISO timestamp (UTC)
    request_text TEXT NOT NULL,        -- the shopper's query, used as an anonymised example
    intent TEXT NOT NULL,
    category TEXT NOT NULL,
    attributes TEXT NOT NULL,          -- JSON list of {name, value}
    price_band TEXT NOT NULL,
    outcome TEXT NOT NULL,
    matched_listing_ids TEXT NOT NULL, -- JSON list
    language TEXT NOT NULL,
    listing_id TEXT                    -- product page the question was asked on, if any
);
CREATE TABLE IF NOT EXISTS usage_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shopper_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    purpose TEXT NOT NULL,             -- answer | tagging
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    cached_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    latency_ms INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS merchant_clicks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id TEXT NOT NULL,
    opportunity_key TEXT NOT NULL,
    action TEXT NOT NULL,              -- add_product | complete_listing
    created_at TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def log_usage(session_id: str, purpose: str, model: str, usage: dict, latency_ms: int) -> None:
    conn = connect()
    conn.execute("INSERT INTO usage_log (shopper_hash, created_at, purpose, model, input_tokens, cached_tokens,"
                 " output_tokens, latency_ms) VALUES (?,?,?,?,?,?,?,?)",
                 (shopper_hash(session_id), datetime.now(timezone.utc).isoformat(), purpose, model,
                  usage["input_tokens"], usage["cached_tokens"], usage["output_tokens"], latency_ms))
    conn.commit()
