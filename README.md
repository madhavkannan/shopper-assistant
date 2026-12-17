# Meridian Marketplace: shopping assistant demo

A working demo of a shopping assistant for **Meridian Marketplace**, a fictional Southeast Asian e-commerce marketplace
(8M shoppers, 50M sessions/month, ~$10 average order value).

Merchants upload a **spec PDF** per product and fill in only a few fields (price, colour). Most technical details
(induction compatibility, oven-safe temperature, materials, size) exist **only in the PDF**, so keyword search and
product pages can't surface them. The assistant:

1. answers natural-language searches and product questions from listings **and** spec PDFs (RAG), always with citations;
2. says clearly when a detail isn't stated, instead of guessing;
3. tags every request with structured outputs; the tags roll up into a **weekly demand digest for merchants**.

Built on one OpenAI product surface: the **Responses API**, with the built-in `file_search` tool, vector stores,
function tools and structured outputs. Everything is fictional: invented brands, merchants and data.

![Landing page](docs/screenshots/1-landing.png)

## Setup and run

Requires Python 3.11+ and an OpenAI API key. macOS's built-in `python3` is 3.9, which is too old
(pip reports `No matching distribution found for openai`): install a newer one first, e.g. `brew install python@3.12`.
`make setup` picks python3.13/3.12/3.11 automatically and rebuilds `.venv` if it was made with an older Python.

```bash
cp .env.example .env      # set OPENAI_API_KEY, OPENAI_MODEL (answers), OPENAI_SMALL_MODEL (tagging), SHOPPER_ID_SALT
```
```bash
make setup                # venv + deps, mock data + PDFs, vector store indexing, 5 weeks of demand history
```
```bash
make run                  # http://localhost:8000  ·  merchant portal: http://localhost:8000/merchant/M002
```
```bash
make evals                # metrics table for the success-metrics slide
```

Other targets: `make data` (regenerate catalog + PDFs), `make index` (index PDFs; safe to re-run), `make seed`
(reset the demand history). The click-by-click demo is in [DEMO.md](DEMO.md).

## Architecture

```
ON UPLOAD (once per PDF; again only if it changes)
  merchant spec PDF ──► OpenAI vector store  (file attributes: listing_id, category, merchant_id)

AT QUESTION TIME
  shopper request ──► Responses API ─┬─ file_search over spec PDFs (filtered to one listing on a product page)
   (discovery bar,                   └─ function tools: search_catalog, get_listing  (SQLite = Meridian's catalog APIs)
    product page)                            │
                                             ▼
                                   cited answer ──► grounding check ──► shopper
                                         │           (drop recommendations not in citations/tool results)
                                         ▼
                        tagging: small model + strict JSON schema ──► request_tags (salted-hash shopper ID)
                                                                              │
WEEKLY                                                                        ▼
                        digest: plain SQL/Python over tags ──► merchant portal (≤ 5 opportunities per merchant)
```

| Part | File | What it does |
|---|---|---|
| Mock data | `scripts/generate_data.py` | 200 listings, 50 merchants, spec PDFs in 4 supplier layouts, ~15% with missing attributes, `ground_truth.json` |
| Indexing | `scripts/index_specs.py` | One vector store; uploads new/changed PDFs only (content hash), sets file attributes |
| Assistant | `app/assistant.py` | Responses API (streamed) + `file_search` + function tools; citations mapped to listing, page and quote; grounding check; token logging |
| Catalog tools | `app/catalog.py` | `search_catalog`, `get_listing` (strict function schemas) |
| Tagging | `app/tagging.py` | Small model, strict JSON schema; anonymised storage, emails/phones redacted |
| Digest | `app/digest.py`, `scripts/seed_history.py` | Clusters, thresholds, routing, cap; synthetic history with planted trends and decoys |
| Web app | `app/main.py`, `app/static/` | Shopper view (landing page + discovery assistant, product page + product assistant) and merchant portal |
| Keyword search | `app/catalog.py` (`keyword_search`) | The "before": a typical marketplace search over titles and descriptions. Spec-only words (e.g. "induction") match nothing and are dropped |
| Product photos | `scripts/generate_images.py` | Photos for frying pans and kettles via the OpenAI Images API, built from each listing's real attributes; committed in `app/static/images/` |
| Evals | `scripts/run_evals.py` | Accuracy, citation rate, tagging accuracy, p95 latency, cost per 1,000 sessions |
| Settings | `config.py` | Paths, price bands, trend thresholds, token prices |

### Design notes
- **Production indexing:** a merchant's PDF is indexed **once, on upload**, and re-indexed only when it changes.
  There is no per-question indexing cost. `index_specs.py` does the same in bulk and skips unchanged files.
- **Citations with pages:** `file_citation` annotations carry only a file ID. The app maps the file to its listing,
  picks the retrieved line that best supports the cited claim, and finds its page in the PDF.
- **"Not stated" over guessing:** the instructions forbid inferring attributes; the evals check it on listings
  whose PDFs omit the detail.
- **Grounding check:** a recommended listing must appear in a citation or a tool result, or it is dropped and logged.
- **Privacy:** shopper IDs are salted SHA-256 hashes of the session ID; request text is stored only after redacting
  emails and phone numbers.
- **What counts as a trend** (all in `config.TREND`): ≥ 2,000 distinct shoppers in 7 days; rising (≥ +50% vs the
  prior 4-week weekly average) or persistently unmet (> 40% `no_match`/`detail_not_stated` 3 weeks running);
  estimated lost sales (shoppers × 10% × median band price) ≥ $2,500 a week. The seeded history is sized for
  Meridian's traffic (~115k tagged requests over 5 weeks); "complete your listing" needs ≥ 500 askers. Trends go to the 20 best-fit merchants;
  "complete your listing" goes only to the listing's owner; at most 5 per merchant.

## Evals

`make evals` runs 32 labelled questions built from `data/ground_truth.json` (22 product-page attribute questions,
7 of them about missing details; 10 searches, 2 with no match by design; 4 in Bahasa). Attribute answers are judged
by the small model against the known value; searches are checked against ground truth.

| Metric | Target | Last run |
|---|---|---|
| Answer accuracy | ≥ 95% | 100% (32/32) |
| Citation rate (factual answers) | ≥ 98% | 100% |
| Tagging accuracy (outcome + category) | ≥ 90% | 100% |
| p95 latency (full answer) | < 3 s | 7.3 s (product questions ~3.4 s median, searches ~6.2 s). Answers stream: text starts at ~2.8 s / ~5.1 s, with a status line from ~1.4 s |
| Cost per 1,000 sessions | ≤ $5 | ~$17 (2 assistant requests per session, Standard tier): ~$0.006 per product question, ~$0.013 per search, incl. $0.0025 per file_search call |

The prompts were refined on this same set, so treat these as optimistic until checked on fresh questions.

## Production differences

- **Batch API for tagging.** The digest is weekly, so tagging leaves the request path: requests are queued and
  tagged through the OpenAI Batch API (asynchronous, lower cost). The demo tags in a background task so the
  tag JSON can be shown live.
- **Caching.** Product questions repeat ("does this work on induction?"): cache answers per listing + normalised
  question, invalidated when the merchant's PDF changes. Keep the static instructions and tool definitions first
  in each request so prompt caching applies (the logs already show about half of input tokens cached).
- **Only call the model for natural-language queries.** Plain keyword searches and filter clicks go straight to
  Meridian's existing search; the assistant handles questions keyword search can't answer.
- **Latency.** Answers already stream (`/api/ask/stream`), with a status line while tools run. Next steps: route
  simple single-product questions to a faster path, and cut searches from two model rounds (catalog lookup, then
  retrieval and answer) to one.

## Notes
- The front end loads Tailwind and the Inter font from CDNs; no build step.
- `data/` is generated and not committed. `data/index_state.json` holds the vector store ID and the
  `file_id → listing_id` map.
