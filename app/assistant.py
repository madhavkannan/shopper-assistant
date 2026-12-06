"""The shopping assistant: one streamed Responses API call (plus a short tool loop).

Tools given to the model:
  - file_search  (built-in) over the spec-PDF vector store. On a product page it is
                 filtered by the file attribute listing_id, so only that PDF is searched.
  - search_catalog / get_listing  (function tools) over SQLite, standing in for
                 Meridian's existing search and catalog APIs.

Returns the answer, grounded recommendations and citations mapped back to listings,
PDF pages and quotes. Token usage is logged per call for cost-per-session estimates.
"""
import json
import logging
import re
import time

from openai import OpenAI

from app import catalog
from app.db import connect, log_usage
from config import INDEX_STATE_PATH, OPENAI_MODEL, PDF_PAGES_PATH

log = logging.getLogger("assistant")
client = OpenAI()
INDEX = json.loads(INDEX_STATE_PATH.read_text())
FILE_TO_LISTING = INDEX["file_to_listing"]
PDF_PAGES = json.loads(PDF_PAGES_PATH.read_text())
LAST_RESPONSE: dict[str, str] = {}  # session_id -> previous_response_id (conversation memory)

INSTRUCTIONS = """You are the shopping assistant for Meridian Marketplace (Home & Kitchen).

Sources:
- Spec PDFs via file_search. Each file is named <listing_id>.pdf, e.g. L0001.pdf is listing L0001.
- search_catalog / get_listing for title, price, colour and stock. These do NOT contain specs.

Rules:
1. Answer ONLY from file_search results and catalog tool results. Never use general knowledge about products.
2. Every factual claim about a product must name the listing title and be backed by its spec PDF (file_search citation).
3. If an attribute is not found in the product's spec PDF or the catalog, say the merchant has not stated it.
   Never infer it from materials, price, brand or similar products.
4. If no product matches all requirements, say so plainly in the first line (e.g. "No listing matches a 28 cm
   carbon-steel wok under $15."), then suggest the closest alternatives and say how each differs.
5. For searches: in your FIRST turn call search_catalog and file_search in parallel (do not wait for one before
   the other); search_catalog gives prices and stock, file_search gives the specs. Then answer.
   Do not call get_listing for products already returned by search_catalog. Recommend at most 3 listings.
6. Reply in the shopper's language (English, or Bahasa Indonesia/Malay if they write in it).
7. Be short and mobile-friendly: 2-5 short lines or bullets, prices in USD like $18.90. No markdown headings or tables.
   Refer to products by title only; never show listing IDs or file names in the text.
   Answer only what was asked; don't list other details the merchant hasn't stated.
8. Finish with one final line exactly like: RECOMMENDED: L0001, L0002  (or RECOMMENDED: none).
"""

RECOMMENDED_RE = re.compile(r"\n?\s*RECOMMENDED:\s*(.*)\s*$", re.IGNORECASE)
RAW_MARKER_RE = re.compile(r"\s*\S*filecite\S*")  # occasional raw citation markers in the text
BOILERPLATE_RE = re.compile(r"Specification Sheet|Model:|Product:|Page \d+ of \d+|^Specification Detail", re.I)
REASONING_EFFORT = "low"  # lowest effort that file_search supports; keeps latency down


def ask(session_id: str, message: str, listing_id: str | None = None, language: str | None = None) -> dict:
    """Non-streaming: the final result only (evals, scripts)."""
    for event in ask_stream(session_id, message, listing_id, language):
        if event["type"] == "done":
            return {k: v for k, v in event.items() if k != "type"}
    raise RuntimeError("the assistant returned no answer")


def ask_stream(session_id: str, message: str, listing_id: str | None = None, language: str | None = None):
    """Streams the answer as it is generated. Yields events:
      {"type": "status", "status": "specs" | "catalog"}   a tool call started (shown while the shopper waits)
      {"type": "delta", "text": "..."}                     answer text as it arrives (raw: may end with the
                                                           RECOMMENDED line, which the page hides)
      {"type": "done", "answer", "recommended", "citations", ...}   the final, cleaned and grounded result
    Citations, the grounding check and recommendations need the whole answer, so they come with "done"."""
    started = time.perf_counter()
    file_search = {"type": "file_search", "vector_store_ids": [INDEX["vector_store_id"]], "max_num_results": 8}
    context = []
    if listing_id:  # product page: search only this product's PDF
        file_search |= {"filters": {"type": "eq", "key": "listing_id", "value": listing_id}, "max_num_results": 4}
        listing = catalog.get_listing(listing_id)
        context.append(f"The shopper is on the product page of {listing_id} ({listing['title']}). "
                       "'This product' means that listing.")
    if language == "ms":
        context.append("The shopper's interface language is Bahasa (Indonesia/Malay).")

    request = dict(
        model=OPENAI_MODEL,
        instructions=INSTRUCTIONS + ("\n" + "\n".join(context) if context else ""),
        tools=[file_search, *catalog.TOOLS],
        include=["file_search_call.results"],  # retrieved chunks, for quotes and page numbers
        previous_response_id=LAST_RESPONSE.get(session_id),
        reasoning={"effort": REASONING_EFFORT},
    )
    usage = {"input_tokens": 0, "cached_tokens": 0, "output_tokens": 0}
    tool_listing_ids, search_results = set(), []
    next_input = [{"role": "user", "content": message}]
    first_text_ms = None  # when the shopper starts seeing the answer (streamed)

    for _ in range(5):  # tool loop: run function calls until the model answers
        response = None
        for ev in client.responses.create(input=next_input, stream=True, **request):
            if ev.type == "response.output_item.added" and ev.item.type in ("file_search_call", "function_call"):
                yield {"type": "status", "status": "specs" if ev.item.type == "file_search_call" else "catalog"}
            elif ev.type == "response.output_text.delta":
                first_text_ms = first_text_ms or int((time.perf_counter() - started) * 1000)
                yield {"type": "delta", "text": ev.delta}
            elif ev.type == "response.completed":
                response = ev.response
            elif ev.type in ("response.failed", "response.incomplete", "error"):
                raise RuntimeError(f"model stream ended with {ev.type}")
        if response is None:
            raise RuntimeError("model stream ended without a response")
        add_usage(usage, response.usage)
        request["previous_response_id"] = response.id
        next_input = []
        for item in response.output:
            if item.type == "file_search_call":
                search_results += item.results or []
            elif item.type == "function_call":
                output = catalog.call_tool(item.name, item.arguments)
                tool_listing_ids |= set(re.findall(r"L\d{4}", output))
                next_input.append({"type": "function_call_output", "call_id": item.call_id, "output": output})
        if not next_input:
            break
    LAST_RESPONSE[session_id] = response.id

    text, annotations = answer_text(response)
    citations = map_citations(text, annotations, search_results, message)
    recommended_ids, text = split_recommended(text)
    citations += fallback_citations(text, recommended_ids + [listing_id], citations, search_results, message)
    text = RAW_MARKER_RE.sub("", text)
    recommended = ground(recommended_ids, citations, tool_listing_ids, listing_id)

    latency_ms = int((time.perf_counter() - started) * 1000)
    log_usage(session_id, "answer", OPENAI_MODEL, usage, latency_ms)
    yield {"type": "done", "answer": text, "recommended": recommended, "citations": citations,
           "usage": usage, "latency_ms": latency_ms, "first_text_ms": first_text_ms or latency_ms,
           "response_id": response.id}


def add_usage(total: dict, u) -> None:
    if u:
        total["input_tokens"] += u.input_tokens
        total["output_tokens"] += u.output_tokens
        total["cached_tokens"] += (u.input_tokens_details.cached_tokens or 0) if u.input_tokens_details else 0


def answer_text(response) -> tuple[str, list]:
    for item in response.output:
        if item.type == "message":
            for part in item.content:
                if part.type == "output_text":
                    return part.text, part.annotations
    return response.output_text, []


def split_recommended(text: str) -> tuple[list[str], str]:
    m = RECOMMENDED_RE.search(text)
    if not m:
        return re.findall(r"L\d{4}", text), text
    return re.findall(r"L\d{4}", m.group(1)), text[:m.start()].rstrip()


def map_citations(text: str, annotations: list, search_results: list, message: str) -> list[dict]:
    """file_citation annotations carry only file_id + index. Map each to its listing, then pick
    the retrieved sentence that best supports the cited claim and find its PDF page."""
    out, seen = [], set()
    for a in annotations:
        lid = FILE_TO_LISTING.get(a.file_id) if a.type == "file_citation" else None
        if not lid or lid in seen:
            continue
        seen.add(lid)
        claim = text[text.rfind("\n", 0, a.index) + 1:a.index]  # the line the citation is attached to
        out.append(citation(lid, claim + " " + message, search_results))
    return out


def fallback_citations(text, listing_ids, citations, search_results, message) -> list[dict]:
    """If the model used a listing's PDF but returned no annotation for it, cite the retrieved chunk."""
    cited = {c["listing_id"] for c in citations}
    retrieved = {FILE_TO_LISTING.get(r.file_id) for r in search_results}
    return [citation(lid, text + " " + message, search_results)
            for lid in dict.fromkeys(listing_ids) if lid and lid in retrieved and lid not in cited]


def citation(lid: str, claim: str, search_results: list) -> dict:
    title = connect().execute("SELECT title FROM listings WHERE listing_id=?", (lid,)).fetchone()[0]
    chunks = [r.text for r in search_results if FILE_TO_LISTING.get(r.file_id) == lid] or PDF_PAGES[lid]
    quote = best_sentence(claim, chunks, title)
    page = next((i + 1 for i, p in enumerate(PDF_PAGES[lid]) if squash(quote)[:40] in squash(p)), 1)
    return {"listing_id": lid, "title": title, "file": f"{lid}.pdf", "page": page, "quote": quote}


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", s.lower()))


def best_sentence(claim: str, chunks: list[str], title: str) -> str:
    """Pick the spec line or sentence sharing the most words with the claim (ignoring the product title)."""
    wanted = words(claim) - words(title)
    # Join PDF line-wraps (a line starting lowercase continues the previous one), then split sentences.
    joined = [re.sub(r"\n\s*(?=[a-z])", " ", c) for c in chunks]
    lines = [squash(x) for c in joined for x in re.split(r"(?<=[.!?])\s+|\n", c)]
    lines = [x for x in lines if len(x) > 8 and not BOILERPLATE_RE.search(x)]
    return max(lines, key=lambda x: len(wanted & words(x)), default="")


def ground(ids: list[str], citations: list[dict], tool_ids: set, page_listing: str | None) -> list[dict]:
    """Grounding check: keep only recommendations backed by a citation or a tool result."""
    allowed = {c["listing_id"] for c in citations} | tool_ids | ({page_listing} if page_listing else set())
    kept = []
    for lid in dict.fromkeys(ids):
        if lid not in allowed:
            log.warning("grounding check dropped %s: not in citations or tool results", lid)
            continue
        row = catalog.get_listing(lid)
        if row:
            kept.append({"listing_id": lid, "title": row["title"], "price_usd": row["price_usd"]})
    return kept
