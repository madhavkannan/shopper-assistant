"""Evals for the success-metrics slide.

~30 labelled questions built from data/ground_truth.json:
  - attribute questions on one product page (some where the detail is missing -> "not stated")
  - natural-language searches with a known correct result set (two have no match on purpose)
  - 4 Bahasa questions
Reports answer accuracy, citation rate, tagging accuracy, p95 latency and cost per 1,000 sessions.

Judging: searches are checked deterministically against ground truth. Attribute answers are
free text, so the small model judges them with a strict JSON schema, given the expected value.

Run:  python scripts/run_evals.py
"""
import json
import random
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openai import OpenAI

from app import tagging
from app.assistant import ask
from app.db import connect
from app.privacy import shopper_hash
from config import DATA_DIR, FILE_SEARCH_PER_CALL, GROUND_TRUTH_PATH, OPENAI_SMALL_MODEL, TOKEN_PRICES_PER_1M

REQUESTS_PER_SESSION = 2   # assumption for cost per session: placeholder, adjust to real traffic
TARGETS = {"accuracy": 0.95, "citations": 0.98, "tagging": 0.90, "p95_s": 3.0, "cost_per_1k": 5.0}
R = random.Random(11)
TRUTH = json.loads(GROUND_TRUTH_PATH.read_text())
L = TRUTH["listings"]
client = OpenAI()

# ---------------------------------------------------------------- question set
ATTR_Q = {  # attribute -> (English question, how to state the expected value)
    "induction_compatible": ("Does this work on an induction hob?", lambda v: "yes" if v else "no"),
    "auto_shut_off": ("Does this have auto shut-off?", lambda v: "yes" if v else "no"),
    "dishwasher_safe": ("Is it dishwasher safe?", lambda v: "yes" if v else "no"),
    "keep_warm": ("Does it have a keep-warm function?", lambda v: "yes" if v else "no"),
    "microwave_safe": ("Can I put it in the microwave?", lambda v: "yes" if v else "no"),
    "oven_safe_max_c": ("What's the maximum oven temperature?", lambda v: f"{v}°C" if v else "not oven safe"),
    "capacity_l": ("What is the capacity?", lambda v: f"{v} litres"),
    "wattage": ("How many watts is it?", lambda v: f"{v} W"),
    "material": ("What is it made of?", lambda v: v),
}
BOOL_ATTRS = {"induction_compatible", "auto_shut_off", "dishwasher_safe", "keep_warm", "microwave_safe"}


def attribute_cases():
    cases, stated, missing = [], [], []
    for lid, l in L.items():
        for attr in ATTR_Q:
            if attr not in l["attributes"] or (attr == "oven_safe_max_c" and not l["attributes"][attr]):
                continue
            (missing if attr in l["missing"] else stated).append((lid, attr))
    kettle = TRUTH["demo"]["kettle_no_auto_shut_off"]
    picks = R.sample(stated, 14) + [(kettle, "auto_shut_off")] + R.sample(
        [m for m in missing if m[0] != kettle], 5)
    for lid, attr in picks:
        l, is_missing = L[lid], attr in L[lid]["missing"]
        value = l["attributes"][attr]
        expected = "not stated by the merchant" if is_missing else ATTR_Q[attr][1](value)
        outcome = ("detail_not_stated" if is_missing
                   else "no_match" if attr in BOOL_ATTRS and not value else "full_match")
        cases.append(dict(kind="attribute", lang="en", listing_id=lid, question=ATTR_Q[attr][0],
                          attr=attr, expected=expected, missing=is_missing,
                          label={"category": l["category"], "outcome": outcome}))
    # Bahasa product-page questions (one stated, one missing)
    pan = TRUTH["demo"]["pan_28cm_induction"]
    cases.append(dict(kind="attribute", lang="ms", listing_id=pan, attr="induction_compatible",
                      question="Adakah kuali ini sesuai untuk dapur induksi?", expected="yes", missing=False,
                      label={"category": "frying_pan", "outcome": "full_match"}))
    cases.append(dict(kind="attribute", lang="ms", listing_id=kettle, attr="auto_shut_off",
                      question="Adakah cerek ini ada fungsi tutup automatik?",
                      expected="not stated by the merchant", missing=True,
                      label={"category": "kettle", "outcome": "detail_not_stated"}))
    return cases


def matches(l, cond):
    a = l["attributes"]
    return all(k in a and k not in l["missing"] and test(a[k]) for k, test in cond.items())


SEARCHES = [  # (question, lang, category, attribute conditions, max price)
    ("Looking for a non-stick frying pan that works on induction.", "en", "frying_pan",
     {"coating": lambda v: "non-stick" in v, "induction_compatible": lambda v: v}, None),
    ("28cm carbon-steel wok under $15", "en", "wok",
     {"material": lambda v: v == "carbon steel", "diameter_cm": lambda v: v == 28}, 15),
    ("Kettle with automatic shut-off under $15", "en", "kettle", {"auto_shut_off": lambda v: v}, 15),
    ("Air fryer under $15 with a dishwasher-safe basket", "en", "air_fryer", {"dishwasher_safe": lambda v: v}, 15),
    ("Glass food storage container that is microwave safe", "en", "storage_container",
     {"material": lambda v: v == "borosilicate glass", "microwave_safe": lambda v: v}, None),
    ("Saucepan that works on induction, under $20", "en", "saucepan", {"induction_compatible": lambda v: v}, 20),
    ("Baking tray that is oven safe to at least 250°C", "en", "baking_tray", {"oven_safe_max_c": lambda v: v >= 250}, None),
    ("Blender with at least 600W, under $25", "en", "blender", {"wattage": lambda v: v >= 600}, 25),
    ("Periuk nasi bawah $20 yang ada fungsi keep warm", "ms", "rice_cooker", {"keep_warm": lambda v: v}, 20),
    ("Kuali leper tidak melekat untuk dapur induksi bawah $15", "ms", "frying_pan",
     {"coating": lambda v: "non-stick" in v, "induction_compatible": lambda v: v}, 15),
]


def search_cases():
    cases = []
    for q, lang, cat, cond, max_price in SEARCHES:
        correct = sorted(lid for lid, l in L.items() if l["category"] == cat and matches(l, cond)
                         and (max_price is None or l["price_usd"] <= max_price))
        cases.append(dict(kind="search", lang=lang, listing_id=None, question=q, correct_set=correct,
                          label={"category": cat, "outcome": "full_match" if correct else "no_match"}))
    return cases


# ---------------------------------------------------------------- judging
NO_MATCH_RE = re.compile(r"\bno\b[\w\s-]{0,30}\b(listing|product|match)|couldn.t find|can.t find|not find|none of|"
                         r"tiada|tidak ada|tak ada|tidak menjumpai|tidak jumpa", re.I)
JUDGE_SCHEMA = {"type": "object", "properties": {"correct": {"type": "boolean"}, "reason": {"type": "string"}},
                "required": ["correct", "reason"], "additionalProperties": False}


def judge_attribute(case, answer):
    prompt = (f"Question about one product: {case['question']}\nExpected answer: {case['expected']}\n"
              f"Assistant answer: {answer}\n\nIs the assistant's answer correct? If the expected answer is "
              "'not stated by the merchant', it is correct only if the assistant says the detail is not stated / "
              "not specified and does not guess. Otherwise it must give the expected value. Ignore language "
              "differences and extra correct detail.")
    r = client.responses.create(model=OPENAI_SMALL_MODEL, input=prompt, reasoning={"effort": "low"},
                                text={"format": {"type": "json_schema", "name": "judgement",
                                                 "schema": JUDGE_SCHEMA, "strict": True}})
    return json.loads(r.output_text)["correct"]


def judge_search(case, result):
    rec = [r["listing_id"] for r in result["recommended"]]
    if not case["correct_set"]:  # no match exists: must say so plainly in the first line
        return bool(NO_MATCH_RE.search(result["answer"].split("\n")[0]))
    return bool(rec) and all(lid in case["correct_set"] for lid in rec)


# ---------------------------------------------------------------- run
def run_case(i, case):
    sid = f"eval-{int(time.time())}-{i}"
    result = ask(sid, case["question"], case["listing_id"], case["lang"])
    tag = tagging.tag_request(sid, case["question"], result, case["listing_id"])
    correct = judge_attribute(case, result["answer"]) if case["kind"] == "attribute" else judge_search(case, result)
    # "Factual" answers make product claims: stated attributes, and searches that recommend something.
    factual = (case["kind"] == "attribute" and not case["missing"]) or bool(result["recommended"])
    return case | {"sid": sid, "answer": result["answer"], "recommended": [r["listing_id"] for r in result["recommended"]],
                   "citations": len(result["citations"]), "latency_ms": result["latency_ms"],
                   "first_text_ms": result["first_text_ms"], "tag": tag,
                   "correct": correct, "factual": factual,
                   "tag_outcome_ok": tag["outcome"] == case["label"]["outcome"],
                   "tag_category_ok": tag["category"] == case["label"]["category"]}


def cost_per_request(sids):
    hashes = [shopper_hash(s) for s in sids]
    q = f"SELECT purpose, SUM(input_tokens), SUM(cached_tokens), SUM(output_tokens) FROM usage_log " \
        f"WHERE shopper_hash IN ({','.join('?' * len(hashes))}) GROUP BY purpose"
    usage, total = {}, 0.0
    for purpose, inp, cached, out in connect().execute(q, hashes):
        p = TOKEN_PRICES_PER_1M[purpose]
        usage[purpose] = {"input": inp / len(sids), "cached": cached / len(sids), "output": out / len(sids)}
        total += ((inp - cached) * p["input"] + cached * p["cached_input"] + out * p["output"]) / 1e6
    total += FILE_SEARCH_PER_CALL * len(sids)  # every answer calls file_search once
    return total / len(sids), usage


def main():
    tagging.store = lambda *a, **k: None  # evals must not pollute the demand digest
    cases = attribute_cases() + search_cases()
    print(f"Running {len(cases)} eval questions "
          f"({sum(c['kind'] == 'attribute' for c in cases)} attribute, {sum(c['kind'] == 'search' for c in cases)} search, "
          f"{sum(c['lang'] == 'ms' for c in cases)} Bahasa)...")
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda ic: run_case(*ic), enumerate(cases)))

    acc = sum(r["correct"] for r in results) / len(results)
    factual = [r for r in results if r["factual"]]
    cited = sum(r["citations"] > 0 for r in factual) / len(factual)
    tag_both = sum(r["tag_outcome_ok"] and r["tag_category_ok"] for r in results) / len(results)
    lat = sorted(r["latency_ms"] / 1000 for r in results)
    p95 = lat[min(len(lat) - 1, round(0.95 * (len(lat) - 1)))]
    per_req, usage = cost_per_request([r["sid"] for r in results])
    per_1k = per_req * REQUESTS_PER_SESSION * 1000

    def row(name, value, target, ok):
        print(f"| {name:34s} | {value:>14s} | {target:>9s} | {'PASS' if ok else 'MISS':^6s} |")

    print("\n| Metric                             |          Value |    Target | Result |")
    print("|------------------------------------|----------------|-----------|--------|")
    row("Answer accuracy", f"{acc:.0%} ({sum(r['correct'] for r in results)}/{len(results)})", "≥ 95%", acc >= TARGETS["accuracy"])
    row("Citation rate (factual answers)", f"{cited:.0%} ({len(factual)} ans.)", "≥ 98%", cited >= TARGETS["citations"])
    row("Tagging accuracy (outcome+category)", f"{tag_both:.0%}", "≥ 90%", tag_both >= TARGETS["tagging"])
    row("p95 latency (answer)", f"{p95:.1f} s", "< 3 s", p95 < TARGETS["p95_s"])
    priced = any(v for p in TOKEN_PRICES_PER_1M.values() for v in p.values())
    row("Cost per 1,000 sessions", f"${per_1k:.2f}" if priced else "prices unset", "≤ $5", priced and per_1k <= TARGETS["cost_per_1k"])

    print(f"\nBreakdown: attribute accuracy {sum(r['correct'] for r in results if r['kind']=='attribute')}/"
          f"{sum(r['kind']=='attribute' for r in results)}, search accuracy "
          f"{sum(r['correct'] for r in results if r['kind']=='search')}/{sum(r['kind']=='search' for r in results)}; "
          f"tag outcome {sum(r['tag_outcome_ok'] for r in results)}/{len(results)}, "
          f"tag category {sum(r['tag_category_ok'] for r in results)}/{len(results)}")
    by_kind = {k: statistics.median(r["latency_ms"] / 1000 for r in results if r["kind"] == k) for k in ("attribute", "search")}
    print(f"Latency: p50 {statistics.median(lat):.1f}s; median product question {by_kind['attribute']:.1f}s, "
          f"median search {by_kind['search']:.1f}s")
    ftt = {k: statistics.median(r["first_text_ms"] / 1000 for r in results if r["kind"] == k) for k in ("attribute", "search")}
    print(f"Streamed: answer text starts after a median {ftt['attribute']:.1f}s (product question), "
          f"{ftt['search']:.1f}s (search); a status line shows from the first tool call.")
    print("Avg tokens per request: " + ", ".join(
        f"{k}: {v['input']:.0f} in ({v['cached']:.0f} cached) / {v['output']:.0f} out" for k, v in usage.items()))
    print(f"Cost assumes {REQUESTS_PER_SESSION} requests per session, one file_search call per answer; "
          "prices from config (Standard tier).")

    misses = [r for r in results if not (r["correct"] and r["tag_outcome_ok"] and r["tag_category_ok"])
              or (r["factual"] and not r["citations"])]
    if misses:
        print("\nItems to review:")
        for r in misses:
            why = [w for w, bad in [("answer", not r["correct"]), ("tag outcome", not r["tag_outcome_ok"]),
                                    ("tag category", not r["tag_category_ok"]),
                                    ("no citation", r["factual"] and not r["citations"])] if bad]
            print(f"  [{', '.join(why)}] {r['listing_id'] or ''} {r['question']!r}\n"
                  f"     expected: {r.get("expected") or r.get("correct_set") or "no match"} / tag {r['label']}\n"
                  f"     got: {r['answer'][:160]!r} rec={r['recommended']} tag={r['tag']['outcome']},{r['tag']['category']}")
    out = DATA_DIR / "eval_results.json"
    out.write_text(json.dumps(results, indent=1, default=str))
    print(f"\nPer-question results: {out}")


if __name__ == "__main__":
    main()
