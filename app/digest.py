"""Weekly demand digest for merchants.

EXPLAINABILITY: this is plain SQL + Python over the request_tags table. No model and no
retrieval is involved here, so every number on a card can be traced to counted tags and
the thresholds in config.TREND.

Two kinds of opportunity:
  complete_listing  shoppers asked about a detail the listing's PDF doesn't state.
                    Goes ONLY to the merchant who owns that listing.
  trend             a cluster (category + key attributes + price band) that is busy AND
                    (rising OR persistently unmet) AND worth enough in estimated lost sales.
                    Goes to the top 20 best-fit merchants (same category, similar price
                    band), never to everyone.
Each merchant gets at most 5 opportunities, highest estimated value first.

Run:  python -m app.digest   (prints clusters, decisions and sample digests)
"""
import json
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median

from app.db import connect
from config import PRICE_BANDS, TREND

UNMET = {"no_match", "detail_not_stated"}
BANDS = list(PRICE_BANDS)  # budget, mid, premium (ordered)
BAND_LABEL = {"budget": "Under $15", "mid": "$15–25", "premium": "$25+", "unspecified": "Any price"}


def week_of(created_at: str, now: datetime) -> int:
    """0 = last 7 days, 1 = 7-14 days ago, ..."""
    return int((now - datetime.fromisoformat(created_at)).total_seconds() // (7 * 86400))


def cluster_key(row) -> tuple:
    attrs = tuple(sorted(f"{a['name']}={a['value']}" for a in json.loads(row["attributes"]) if a["name"] != "other"))
    return row["category"], attrs, row["price_band"]


def load_rows(conn, now):
    since = (now - timedelta(weeks=TREND["history_weeks"] + 1)).isoformat()
    return conn.execute("SELECT * FROM request_tags WHERE created_at >= ?", (since,)).fetchall()


def band_median_price(conn, category: str, band: str) -> float:
    """Median listing price in the cluster's category and band; if Meridian has none there,
    the median of all listings in that band. 'unspecified' uses the category median."""
    lo, hi = PRICE_BANDS.get(band, (0, 10_000))
    for sql, args in [("category=? AND price_usd>=? AND price_usd<?", (category, lo, hi)),
                      ("price_usd>=? AND price_usd<?", (lo, hi))]:
        prices = [r[0] for r in conn.execute(f"SELECT price_usd FROM listings WHERE {sql}", args)]
        if prices:
            return median(prices)
    return 0.0


def summarise(rows, now) -> dict:
    """Per group: distinct shoppers per week, unmet share per week, examples, matched listings."""
    weeks = TREND["history_weeks"] + 1
    s = {"shoppers": [set() for _ in range(weeks)], "requests": [0] * weeks, "unmet": [0] * weeks,
         "examples": [], "matched": set()}
    for r in rows:
        w = week_of(r["created_at"], now)
        if w >= weeks:
            continue
        s["shoppers"][w].add(r["shopper_hash"])
        s["requests"][w] += 1
        s["unmet"][w] += r["outcome"] in UNMET
        if w == 0:
            s["matched"] |= set(json.loads(r["matched_listing_ids"]))
            if r["request_text"] not in s["examples"]:
                s["examples"].append(r["request_text"])
    s["shoppers_by_week"] = [len(x) for x in s["shoppers"]]  # index 0 = this week
    s["unmet_share_by_week"] = [u / n if n else 0 for u, n in zip(s["unmet"], s["requests"])]
    return s


def evaluate_trend(key, s, conn) -> dict:
    """Apply the thresholds. Returns the decision with the reasons, for the info panel and debugging."""
    category, attrs, band = key
    now_shoppers = s["shoppers_by_week"][0]
    baseline = sum(s["shoppers_by_week"][1:]) / TREND["history_weeks"]
    growth = (now_shoppers - baseline) / baseline if baseline else None  # None = new this week
    rising = growth is None or growth >= TREND["rising_pct"]
    unmet_weeks = s["unmet_share_by_week"][:TREND["unmet_weeks"]]
    persistently_unmet = all(x > TREND["unmet_share"] for x in unmet_weeks)
    price = band_median_price(conn, category, band)
    lost_sales = now_shoppers * TREND["expected_conversion"] * price
    checks = {
        "enough_shoppers": now_shoppers >= TREND["min_shoppers_7d"],
        "rising_or_unmet": rising or persistently_unmet,
        "worth_it": lost_sales >= TREND["min_lost_sales_usd"],
    }
    return {
        "type": "trend", "key": f"{category}|{','.join(attrs)}|{band}", "category": category,
        "attributes": [a.split("=", 1) for a in attrs], "price_band": band, "band_label": BAND_LABEL[band],
        "shoppers_7d": now_shoppers, "baseline_weekly": round(baseline, 1), "growth_pct": None if growth is None else round(growth * 100),
        "rising": rising, "persistently_unmet": persistently_unmet,
        "unmet_share_this_week": round(s["unmet_share_by_week"][0] * 100),
        "supply_matching": len(s["matched"]),
        "supply_in_band": conn.execute(
            "SELECT COUNT(*) FROM listings WHERE category=? AND price_usd>=? AND price_usd<?",
            (category, *PRICE_BANDS.get(band, (0, 10_000)))).fetchone()[0],
        "median_price": round(price, 2), "est_lost_sales_usd": round(lost_sales, 2),
        "examples": s["examples"][:3], "shoppers_by_week": s["shoppers_by_week"][::-1],  # oldest -> newest
        "checks": checks, "qualifies": all(checks.values()),
    }


def best_fit_merchants(conn, category: str, band: str) -> list[str]:
    """Merchants selling this category, ranked by price-band closeness, then by how many
    listings they have in the category. Capped at TREND['top_merchants']."""
    target = BANDS.index(band) if band in BANDS else None
    scored = []
    for m in conn.execute("SELECT * FROM merchants"):
        if category not in m["categories"].split(","):
            continue
        distance = abs(BANDS.index(m["avg_price_band"]) - target) if target is not None else 0
        n = conn.execute("SELECT COUNT(*) FROM listings WHERE merchant_id=? AND category=?",
                         (m["merchant_id"], category)).fetchone()[0]
        scored.append((distance, -n, m["merchant_id"]))
    return [mid for *_, mid in sorted(scored)][:TREND["top_merchants"]]


def build_digest(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    conn = connect()
    rows = load_rows(conn, now)

    # 1) complete_listing: detail_not_stated on a product page -> that listing's owner only
    by_detail = defaultdict(list)
    for r in rows:
        if r["listing_id"] and r["outcome"] == "detail_not_stated":
            for a in json.loads(r["attributes"]):
                by_detail[(r["listing_id"], a["name"])].append(r)
    listing_opps = []
    for (lid, attr), rs in by_detail.items():
        s = summarise(rs, now)
        if s["shoppers_by_week"][0] < TREND["min_askers_detail"]:
            continue
        listing = conn.execute("SELECT * FROM listings WHERE listing_id=?", (lid,)).fetchone()
        listing_opps.append({
            "type": "complete_listing", "key": f"{lid}|{attr}", "merchant_id": listing["merchant_id"],
            "listing_id": lid, "title": listing["title"], "category": listing["category"],
            "attribute": attr, "attributes": [[attr, "?"]], "shoppers_7d": s["shoppers_by_week"][0],
            "shoppers_by_week": s["shoppers_by_week"][::-1], "examples": s["examples"][:3],
            "price_band": "unspecified", "band_label": BAND_LABEL["unspecified"],
            # asked-about detail missing: assume the same conversion loss at this listing's price
            "est_lost_sales_usd": round(s["shoppers_by_week"][0] * TREND["expected_conversion"]
                                        * listing["price_usd"], 2),
        })

    # 2) trends: cluster search tags by category + attributes + price band
    clusters = defaultdict(list)
    for r in rows:
        if r["intent"] == "search" and r["category"] != "other":
            clusters[cluster_key(r)].append(r)
    evaluated = [evaluate_trend(k, summarise(rs, now), conn) for k, rs in clusters.items()]
    trends = [t for t in evaluated if t["qualifies"]]

    # 3) route: listing owner for complete_listing; top best-fit merchants for trends
    per_merchant = defaultdict(list)
    for o in listing_opps:
        per_merchant[o["merchant_id"]].append(o)
    for t in trends:
        for mid in best_fit_merchants(conn, t["category"], t["price_band"]):
            per_merchant[mid].append(t)

    # 4) cap: at most N opportunities per merchant, highest estimated value first
    digest = {mid: sorted(opps, key=lambda o: -o["est_lost_sales_usd"])[:TREND["max_per_merchant"]]
              for mid, opps in per_merchant.items()}
    return {"generated_at": now.isoformat(), "by_merchant": digest, "trends": trends,
            "evaluated": evaluated, "listing_opportunities": listing_opps}


_CACHE = {"at": 0.0, "digest": None}


def cached_digest(max_age_s: float = 60) -> dict:
    """The digest is weekly; the portal reuses one build for a minute instead of rescanning the tags per page."""
    if _CACHE["digest"] is None or time.monotonic() - _CACHE["at"] > max_age_s:
        _CACHE.update(at=time.monotonic(), digest=build_digest())
    return _CACHE["digest"]


def merchant_digest(merchant_id: str) -> dict:
    d = cached_digest()
    return {"generated_at": d["generated_at"], "opportunities": d["by_merchant"].get(merchant_id, []),
            "thresholds": TREND}


if __name__ == "__main__":
    d = build_digest()
    big = sorted((e for e in d["evaluated"] if e["shoppers_7d"] >= 10), key=lambda e: -e["shoppers_7d"])
    print(f"{len(d['evaluated'])} search clusters evaluated; busiest (>=10 shoppers this week):")
    print(f"{'cluster':72s} {'7d':>4} {'base':>5} {'grow':>6} {'unmet3w':>8} {'lost$':>7}  result")
    for e in big:
        failed = [k for k, v in e["checks"].items() if not v]
        print(f"{e['key'][:72]:72s} {e['shoppers_7d']:>4} {e['baseline_weekly']:>5} {str(e['growth_pct']):>5}% "
              f"{'yes' if e['persistently_unmet'] else 'no':>8} {e['est_lost_sales_usd']:>7}  "
              f"{'QUALIFIES' if e['qualifies'] else 'no: ' + ', '.join(failed)}")
    print("\nComplete-your-listing opportunities (owner only):")
    for o in d["listing_opportunities"]:
        print(f"  {o['listing_id']} {o['title']}: {o['shoppers_7d']} shoppers asked about {o['attribute']}"
              f" -> merchant {o['merchant_id']}")
    print("\nRouting:")
    for t in d["trends"]:
        n = sum(t in v for v in d["by_merchant"].values())
        print(f"  {t['key']} -> {n} merchants")
    sizes = [len(v) for v in d["by_merchant"].values()]
    print(f"  merchants with a digest: {len(sizes)}, max opportunities per merchant: {max(sizes)}")
