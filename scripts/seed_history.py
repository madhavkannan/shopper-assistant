"""Seed ~5 weeks of synthetic tagged requests (this week + 4 prior weeks) for the demand digest.

Planted clusters:
  RISING     wok / 28cm, carbon steel, induction / under $15 - no listing matches
  UNMET      wok / non-stick, dishwasher-safe / under $15 - unmet every week (no non-stick wok is dishwasher-safe)
  LISTING    kettle L0041: "auto shut-off?" - detail not stated by the merchant (+ a few other gap listings)
Decoys that must NOT qualify:
  popular but satisfied, rising but too few shoppers, unmet for only 2 weeks, low value
Plus background noise.

Volumes are sized for Meridian's scale (8M shoppers): the weekly patterns are written at 1/100 and
multiplied by SCALE, and the thresholds in config.TREND are sized to match.

Run:  python scripts/seed_history.py
"""
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.catalog import CATEGORIES
from app.db import connect
from app.tagging import INSERT_SQL, tag_row
from config import GROUND_TRUTH_PATH

R = random.Random(7)
SCALE = 100          # weekly shopper counts below are written at 1/100 of Meridian's traffic
ROWS = []            # inserted in one batch at the end
NOW = datetime.now(timezone.utc)
shopper_counter = 0


def new_session():
    global shopper_counter
    shopper_counter += 1
    return f"seed-session-{shopper_counter}"


def when(week: int) -> str:
    """A random time in week `week` (0 = last 7 days, 1 = 7-14 days ago, ...)."""
    return (NOW - timedelta(days=7 * week + R.uniform(0.01, 6.99))).isoformat()


def a(**kw):
    return [{"name": k, "value": str(v)} for k, v in kw.items()]


def plant(name, texts, category, attrs, band, per_week, unmet_share, matched=(), listing_id=None,
          intent="search"):
    """per_week: distinct shoppers for weeks [4,3,2,1,0]; unmet_share: share of no_match per week."""
    rows = 0
    for week, (n, share) in enumerate(zip(reversed(per_week), reversed(unmet_share))):
        for _ in range(n * SCALE):
            sid = new_session()
            for _ in range(1 if R.random() < 0.85 else 2):  # some shoppers ask twice: counted once
                unmet = R.random() < share
                outcome = ("detail_not_stated" if listing_id else "no_match") if unmet else "full_match"
                text = R.choice(texts)
                lang = "ms" if any(w in text for w in ("bawah", "yang", "ada", "untuk")) else "en"
                ROWS.append(tag_row(sid, text, dict(intent=intent, category=category, attributes=attrs,
                                                    price_band=band, outcome=outcome,
                                                    matched_listing_ids=[] if unmet else list(matched),
                                                    language=lang), listing_id, created_at=when(week)))
                rows += 1
    print(f"  {name:38s} shoppers/week {[n * SCALE for n in per_week]}  rows {rows}")


def noise(n):
    attr_pool = {
        "frying_pan": [a(coating="non-stick"), a(diameter_cm=24), a(dishwasher_safe="true"), []],
        "wok": [a(diameter_cm=32), a(coating="non-stick"), []],
        "kettle": [a(capacity_l=1.7), a(material="borosilicate glass"), []],
        "rice_cooker": [a(capacity_l=1.0), a(keep_warm="true"), []],
        "air_fryer": [a(capacity_l=4.5), []],
        "knife": [a(blade_length_cm=20), []],
        "storage_container": [a(microwave_safe="true"), a(material="borosilicate glass"), []],
        "blender": [a(wattage=600), []],
        "saucepan": [a(capacity_l=2.0), []],
        "baking_tray": [a(oven_safe_max_c=230), []],
    }
    for _ in range(n):
        cat = R.choice(CATEGORIES)
        outcome = R.choices(["full_match", "partial_match", "no_match", "detail_not_stated"], [80, 10, 5, 5])[0]
        ROWS.append(tag_row(new_session(), f"{cat.replace('_', ' ')} recommendation",
                            dict(intent=R.choice(["search", "search", "product_question"]), category=cat,
                                 attributes=R.choice(attr_pool[cat]),
                                 price_band=R.choice(["budget", "mid", "premium", "unspecified"]),
                                 outcome=outcome, matched_listing_ids=[], language=R.choice(["en", "en", "ms"])),
                            None, created_at=when(R.randint(0, 4))))
    print(f"  {'background noise':38s} rows {n}")


def main():
    conn = connect()
    conn.execute("DELETE FROM request_tags")
    conn.commit()
    truth = json.loads(GROUND_TRUTH_PATH.read_text())
    kettle = truth["demo"]["kettle_no_auto_shut_off"]

    print("Planted clusters:")
    plant("RISING carbon-steel wok, budget",
          ["28cm carbon steel wok under $15", "carbon-steel wok 28cm induction cheap",
           "wok besi karbon 28cm untuk induksi bawah $15", "flat bottom carbon steel wok for induction under 15"],
          "wok", a(diameter_cm=28, induction_compatible="true", material="carbon steel"), "budget",
          per_week=[9, 11, 10, 12, 46], unmet_share=[1, 1, 1, 1, 1])
    plant("UNMET dishwasher-safe non-stick wok, budget",
          ["non-stick wok I can put in the dishwasher, under $15", "dishwasher safe non stick wok cheap",
           "kuali tidak melekat yang boleh masuk mesin basuh pinggan bawah $15"],
          "wok", a(coating="non-stick", dishwasher_safe="true"), "budget",
          per_week=[26, 28, 25, 27, 29], unmet_share=[0.8, 0.75, 0.8, 0.85, 0.8])
    plant(f"LISTING {kettle} auto shut-off",
          ["Does this kettle have auto shut-off?", "will it switch off by itself when boiled?",
           "ada auto off tak kettle ni?"],
          "kettle", a(auto_shut_off="true"), "unspecified", per_week=[3, 4, 5, 6, 24],
          unmet_share=[1] * 5, listing_id=kettle, intent="product_question")
    gaps = [lid for lid, l in truth["listings"].items() if l["missing"] and lid != kettle]
    for lid, n in zip(R.sample(gaps, 3), [12, 7, 2]):  # the last one stays under min_askers_detail
        attr = truth["listings"][lid]["missing"][0]
        plant(f"LISTING {lid} {attr}", [f"does this have {attr.replace('_', ' ')}?"],
              truth["listings"][lid]["category"], [{"name": attr, "value": "true"}], "unspecified",
              per_week=[2, 2, 3, 3, n], unmet_share=[1] * 5, listing_id=lid, intent="product_question")

    print("Decoys (must not qualify):")
    plant("popular + satisfied (induction pans)", ["non-stick frying pan for induction"],
          "frying_pan", a(coating="non-stick", induction_compatible="true"), "unspecified",
          per_week=[52, 49, 55, 50, 54], unmet_share=[0.05] * 5, matched=["L0002"])
    plant("rising, too few shoppers (blender)", ["powerful 1000W blender under $15"],
          "blender", a(wattage=1000), "budget", per_week=[3, 3, 4, 3, 14], unmet_share=[1] * 5)
    plant("unmet only 2 weeks (saucepan)", ["induction saucepan under $15"],
          "saucepan", a(induction_compatible="true"), "budget",
          per_week=[24, 25, 23, 24, 25], unmet_share=[0.1, 0.1, 0.1, 0.6, 0.6])
    plant("rising but low value (storage)", ["small glass lunch box under $15"],
          "storage_container", a(material="borosilicate glass", capacity_l=0.4), "budget",
          per_week=[8, 9, 8, 9, 21], unmet_share=[1] * 5)
    noise(260 * SCALE)
    conn.executemany(INSERT_SQL, ROWS)
    conn.commit()

    total = conn.execute("SELECT COUNT(*), COUNT(DISTINCT shopper_hash) FROM request_tags").fetchone()
    print(f"request_tags: {total[0]} rows, {total[1]} distinct anonymised shoppers")


if __name__ == "__main__":
    main()
