"""All settings in one place: env vars, file paths, trend thresholds, token prices."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

# --- OpenAI (model names are never hard-coded; they come from .env) ---
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "")              # answers
OPENAI_SMALL_MODEL = os.getenv("OPENAI_SMALL_MODEL", "")  # request tagging

# --- Paths ---
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "meridian.db"
SPECS_DIR = DATA_DIR / "specs"
GROUND_TRUTH_PATH = DATA_DIR / "ground_truth.json"
INDEX_STATE_PATH = DATA_DIR / "index_state.json"   # vector_store_id + file_id -> listing_id
PDF_PAGES_PATH = DATA_DIR / "pdf_pages.json"       # page text per PDF, to map citations to pages

# --- Privacy: shopper IDs are stored only as salted hashes ---
SHOPPER_ID_SALT = os.getenv("SHOPPER_ID_SALT", "change-me-in-production")

# --- Price bands, shared by tagging, catalog and digest ---
PRICE_BANDS = {            # band -> (min_usd inclusive, max_usd exclusive)
    "budget": (0, 15),     # "under $15"
    "mid": (15, 25),
    "premium": (25, 10_000),
}

# --- What counts as a trend (the merchant portal shows these values) ---
TREND = {
    "min_shoppers_7d": 2000,        # distinct anonymised shoppers in the last 7 days
    "rising_pct": 0.50,             # >= +50% vs prior 4-week weekly average
    "unmet_share": 0.40,            # > 40% of requests end in no_match / detail_not_stated...
    "unmet_weeks": 3,               # ...for 3 weeks running
    "expected_conversion": 0.10,    # lost sales = shoppers x 10% x median band price
    "min_lost_sales_usd": 2500.0,   # per week
    "history_weeks": 4,             # prior weeks used as the baseline
    "min_askers_detail": 500,       # "complete your listing": shoppers asking about one missing detail
    "top_merchants": 20,            # trends go to the top 20 best-fit merchants, never everyone
    "max_per_merchant": 5,          # at most 5 opportunities per merchant per digest
}

# --- Prices: OpenAI API pricing page, Standard tier, short context (checked 2026-12-17) ---
TOKEN_PRICES_PER_1M = {
    "answer": {"input": 2.00, "cached_input": 0.10, "output": 10.00},   # gpt-6.2-sol
    "tagging": {"input": 0.10, "cached_input": 0.01, "output": 0.50},   # gpt-6-luna (Batch API: half this)
}
FILE_SEARCH_PER_CALL = 2.50 / 1000   # file_search tool: $2.50 per 1k calls (one call per answer, assumed)
