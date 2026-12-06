# Demo script: Meridian Marketplace shopping assistant (5–6 min)

## Before you record
1. `make seed`: resets the demand history so the merchant numbers match this script.
2. `make run`, then open these tabs:
   - **Tab 1:** http://localhost:8000/ (shopper view; narrow the window or use the browser's phone view, ~400px wide)
   - **Tab 2:** http://localhost:8000/merchant/M002 (merchant portal)
   - **Tab 3:** a terminal in the project folder (for `make evals`)
3. Warm up once: ask any question in Tab 1, then reload. The first call is slower.
4. The shopper view should be in **EN**.

Answers come from a live model: the exact wording and the order of recommendations can vary between takes.
The facts and citations below are what the seeded data guarantees.

---

## 1. Natural-language search (EN) · ~60s
**Click:** in Tab 1, type in the bottom bar: `Looking for a non-stick frying pan that works on induction.` and press **Ask**.
The assistant panel opens with 2–3 non-stick pans as result cards (in testing: Aurelia pans, $9–$16).
**Click:** tap the **From merchant spec · p.1** chip on the first card. The sheet shows the quote ("Induction compatible Yes").
**Click:** **Open PDF page** to show the merchant's spec sheet. Close it, then tap the card to open its product page and point at the page: no induction detail anywhere.
> **Say:** "Induction compatibility isn't in any title or product field. It only exists in the merchant's PDF, and every claim is cited back to it."

## 2. Product question: 28cm pan · ~45s
**Click:** **Back**, tap the **Frying pans** filter, scroll to **Panvera Everyday Non-Stick Frying Pan ($18.90)** and tap it.
(Shortcut: http://localhost:8000/#/p/L0001)
**Click:** tap the suggestion **Does it work on induction?** (or type "Does this 28cm frying pan work on induction?").
Answer: yes, with a chip **From merchant spec · p.2**. Tap it: "Works on gas, electric, ceramic and induction cooktops alike."
> **Say:** "On a product page, file_search is filtered to that one PDF. The answer is on page 2, in prose: not in the specs table."

## 3. Missing detail: kettle · ~40s
**Click:** **Back**, tap the **Kettles** filter, then **✦ Ask** on the **Tidewell Morning Electric Kettle ($14.50)** card.
The assistant opens for that item without leaving the page.
**Click:** the suggestion **Does it have auto shut-off?**
Answer: the merchant hasn't stated whether it has auto shut-off.
> **Say:** "The PDF never mentions auto shut-off, so the assistant says so instead of guessing. That gap becomes a task for the merchant."

## 4. Unmet demand · ~40s
**Click:** close the panel (×), tap **All**, and type in the bottom bar: `28cm carbon-steel wok under $15`.
Answer starts "No listing matches…", then the closest alternatives and how each differs (in testing: the Tidewell Urban carbon-steel wok at $24.72, and/or a cheaper aluminium wok).
> **Say:** "No product matches, and the assistant says so plainly. Every request like this is logged as unmet demand."

## 5. Bahasa query · ~25s
**Click:** close the panel, switch the toggle to **BM**, type in the bottom bar: `Cari periuk nasi bawah $20 yang ada fungsi keep warm` (also a suggested question).
Answer in Bahasa with rice cookers and citation chips.
> **Say:** "Same pipeline, same citations; it replies in the shopper's language: English and Bahasa Indonesia/Malay."

## 6. Behind the scenes · ~30s
**Click:** close the panel, scroll down and tap **Di sebalik tabir / Behind the scenes**.
Show the structured tag JSON (`intent`, `category`, `attributes`, `price_band`, `outcome`, `language`) and the `request_tags` rows with hashed shopper IDs (your rows in bold).
> **Say:** "After every answer, a small model tags the request with a strict JSON schema. We store a salted hash, never the shopper's identity. In production this runs on the Batch API."

## 7. Merchant portal · ~60s
**Click:** Tab 2 (**Rumah Store · M002**). Show the **rising wok** card: 46 shoppers this week (↑ 338%), bars for 5 weeks, **0 matching listings**, ~$42 estimated lost sales, example requests (one in Bahasa), and **Add product**. Click it: "✓ Logged".
**Click:** open **ⓘ How trends are defined** and point to the thresholds.
**Click:** in the merchant dropdown pick **Casa Living**. Show the **Complete your listing** card for the Tidewell kettle: ~24 shoppers asked about auto shut-off.
> **Say:** "Trends go only to the 20 best-fit merchants, missing details only to the listing's owner, at most 5 per week. It's plain SQL over the tags, so every number is explainable. Button clicks are how we measure merchant action."

## 8. Close: evals · ~30s
**Click:** Tab 3, run `make evals` (≈80s; run it just before this step or show the last output).
Show the table: answer accuracy, citation rate, tagging accuracy, p95 latency, cost per 1,000 sessions.
> **Say:** "These map to the success metrics: accuracy, citations and tagging pass; latency on searches is the open item, with streaming and caching as the fixes."
