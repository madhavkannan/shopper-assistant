"""FastAPI app: shopper view, merchant portal and the small JSON API behind them.

Run:  make run   (or: uvicorn app.main:app --port 8000)
"""
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import assistant, catalog, digest, tagging
from app.db import connect
from app.privacy import shopper_hash
from config import ROOT, SPECS_DIR, TREND

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("meridian")
STATIC = ROOT / "app" / "static"
app = FastAPI(title="Meridian Marketplace demo")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/specs", StaticFiles(directory=SPECS_DIR), name="specs")
LAST_TAG: dict[str, dict] = {}  # session_id -> last tag, for the "behind the scenes" view


@app.exception_handler(Exception)
async def friendly_errors(request: Request, exc: Exception):
    """Never show a stack trace to a shopper or merchant; log it instead."""
    log.exception("request failed: %s", request.url.path)
    return JSONResponse(status_code=500, content={
        "error": "Sorry, something went wrong on our side. Please try again in a moment."})


# ---------------------------------------------------------------- pages
@app.get("/")
def shopper_page():
    return FileResponse(STATIC / "index.html")


@app.get("/merchant/{merchant_id}")
def merchant_page(merchant_id: str):
    return FileResponse(STATIC / "merchant.html")


# ---------------------------------------------------------------- shopper API
class Ask(BaseModel):
    session_id: str
    message: str
    listing_id: str | None = None
    language: str | None = None


@app.post("/api/ask")
def ask(body: Ask, background: BackgroundTasks):
    if not body.message.strip():
        return JSONResponse(status_code=400, content={"error": "Please type a question."})
    result = assistant.ask(body.session_id, body.message, body.listing_id, body.language)
    # Tagging runs after the response is sent, so it adds nothing to the shopper's wait.
    # (In production it goes through the Batch API instead - see app/tagging.py.)
    background.add_task(tag_and_remember, body, result)
    return result


@app.post("/api/ask/stream")
def ask_stream(body: Ask):
    """Same as /api/ask, streamed as newline-delimited JSON so the answer appears as it is written."""
    if not body.message.strip():
        return JSONResponse(status_code=400, content={"error": "Please type a question."})
    final = {}

    def events():
        try:
            for event in assistant.ask_stream(body.session_id, body.message, body.listing_id, body.language):
                if event["type"] == "done":
                    final.update({k: v for k, v in event.items() if k != "type"})
                yield json.dumps(event) + "\n"
        except Exception:
            log.exception("streamed answer failed")
            yield json.dumps({"type": "error", "error": "Sorry, something went wrong. Please try again."}) + "\n"

    # Tagging runs after the stream ends, so it adds nothing to the shopper's wait.
    return StreamingResponse(events(), media_type="application/x-ndjson",
                             background=BackgroundTask(lambda: final and tag_and_remember(body, final)))


def tag_and_remember(body: Ask, result: dict):
    try:
        LAST_TAG[body.session_id] = tagging.tag_request(body.session_id, body.message, result, body.listing_id)
    except Exception:
        log.exception("tagging failed")  # tagging must never break the shopper experience


IMAGES_DIR = Path(__file__).resolve().parent / "static" / "images"


@app.get("/api/listings")
def all_listings():
    """Landing page: every listing (catalog fields only - specs stay in the PDFs)."""
    rows = connect().execute("SELECT listing_id, title, category, price_usd, colour, stock_qty, short_description FROM listings "
                             "ORDER BY category, price_usd").fetchall()
    return [dict(r) | {"image": image_url(r["listing_id"])} for r in rows]


def image_url(listing_id: str) -> str | None:
    """Product photo, where one was generated (the demo categories only)."""
    return f"/static/images/{listing_id}.jpg" if (IMAGES_DIR / f"{listing_id}.jpg").exists() else None


@app.get("/api/search")
def search(q: str):
    """Keyword search over titles and descriptions: the "before" in the demo."""
    return catalog.keyword_search(q[:200])


@app.get("/api/listings/{listing_id}")
def listing(listing_id: str):
    row = connect().execute("SELECT * FROM listings WHERE listing_id=?", (listing_id,)).fetchone()
    if not row:
        return JSONResponse(status_code=404, content={"error": "We couldn't find that product."})
    return dict(row) | {"spec_pdf": f"/specs/{listing_id}.pdf", "image": image_url(listing_id)}


@app.get("/api/behind-the-scenes")
def behind_the_scenes(session_id: str):
    rows = connect().execute(
        "SELECT shopper_hash, created_at, intent, category, attributes, price_band, outcome, language "
        "FROM request_tags ORDER BY created_at DESC LIMIT 8").fetchall()
    return {"your_shopper_hash": shopper_hash(session_id), "last_tag": LAST_TAG.get(session_id),
            "recent_rows": [dict(r) for r in rows]}


# ---------------------------------------------------------------- merchant API
@app.get("/api/merchants")
def merchants():
    d = digest.cached_digest()["by_merchant"]
    rows = connect().execute("SELECT merchant_id, name FROM merchants ORDER BY merchant_id").fetchall()
    return [dict(r) | {"opportunities": len(d.get(r["merchant_id"], []))} for r in rows]


@app.get("/api/merchant/{merchant_id}/digest")
def merchant_digest(merchant_id: str):
    m = connect().execute("SELECT * FROM merchants WHERE merchant_id=?", (merchant_id,)).fetchone()
    if not m:
        return JSONResponse(status_code=404, content={"error": "Unknown merchant."})
    return dict(m) | digest.merchant_digest(merchant_id) | {"thresholds": TREND}


class Click(BaseModel):
    opportunity_key: str
    action: str  # add_product | complete_listing


@app.post("/api/merchant/{merchant_id}/click")
def merchant_click(merchant_id: str, body: Click):
    """Logging these clicks is how merchant action on the digest is measured."""
    conn = connect()
    conn.execute("INSERT INTO merchant_clicks (merchant_id, opportunity_key, action, created_at) VALUES (?,?,?,?)",
                 (merchant_id, body.opportunity_key, body.action, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    return {"ok": True}
