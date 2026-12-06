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

The demo uses **frying pans and kettles** (the two categories with product photos).

## 1. Natural-language search (EN) · ~60s
**Click:** in Tab 1, type in the highlighted bar at the bottom (**✦ Not sure what to pick? Ask the assistant**):
`Looking for a non-stick frying pan that works on induction.` and press **Ask**.
The assistant panel opens with 2–3 non-stick pans as result cards with photos (in testing: Aurelia pans, $9–$16).
**Click:** tap the **From merchant spec · p.1** chip on the first card. The sheet shows the quote ("Induction compatible Yes").
**Click:** **Open PDF page** to show the merchant's spec sheet.
> **Say:** "The assistant reads the merchant's own spec sheet, so shoppers can ask about details like induction in plain language, and every claim is cited back to the source."

## 2. Product question: 28cm pan · ~45s
**Click:** close the panel (×), tap the **Frying pans** filter, scroll to **Panvera Everyday Non-Stick Frying Pan ($18.90)** and tap it.
(Shortcut: http://localhost:8000/#/p/L0001)
The product page shows the photo, the details, and the **Ask about this product** assistant card below.
**Click:** in the assistant card, tap **Does it work on induction?** (or type "Does this 28cm frying pan work on induction?").
Answer: yes, with a chip **From merchant spec · p.2**. Tap it: "Works on gas, electric, ceramic and induction cooktops alike."
> **Say:** "On a product page, file_search is filtered to that one PDF. The answer is on page 2, in prose: not in the specs table."

## 3. Missing detail: kettle · ~40s
**Click:** **Back**, tap the **Kettles** filter, then the **Tidewell Morning Electric Kettle ($14.50)** (cream kettle).
(Shortcut: http://localhost:8000/#/p/L0041)
**Click:** in the assistant card, tap **Does it have auto shut-off?**
Answer: the merchant hasn't stated whether it has auto shut-off.
> **Say:** "The PDF never mentions auto shut-off, so the assistant says so instead of guessing. That gap becomes a task for the merchant."

## 4. Unmet demand · ~40s
**Click:** close the panel (×), tap **All**, and type in the bottom bar: `28cm carbon-steel wok under $15`.
Answer starts "No listing matches…", then the closest alternatives and how each differs (in testing: the Tidewell Urban carbon-steel wok at $24.72, and/or a cheaper aluminium wok).
> **Say:** "No product matches, and the assistant says so plainly. Every request like this is logged as unmet demand."

## 5. Bahasa query · ~25s
**Click:** close the panel, switch the toggle to **BM**, type in the bottom bar: `Cari cerek elektrik bawah $20 yang ada fungsi tutup automatik` (also a suggested question in the panel).
Answer in Bahasa with kettles and citation chips (in testing: Pelangi, Saffra and Orvik kettles, $11–$19; all correct).
> **Say:** "Same pipeline, same citations; it replies in the shopper's language: English and Bahasa Indonesia/Malay."

## 6. Behind the scenes · ~30s
**Click:** close the panel, scroll to the bottom of the page and tap **Di sebalik tabir / Behind the scenes**.
Show the structured tag JSON (`intent`, `category`, `attributes`, `price_band`, `outcome`, `language`) and the `request_tags` rows with hashed shopper IDs (your rows in bold).
> **Say:** "After every answer, a small model tags the request with a strict JSON schema. We store a salted hash, never the shopper's identity. In production this runs on the Batch API."

## 7. Merchant portal · ~60s
**Click:** Tab 2 (**Rumah Store · M002**). (Or the **For merchants: weekly demand digest** link at the bottom of the shopper page.) Show the **rising wok** card: 4,600 shoppers this week (↑ 338%), bars for 5 weeks, **0 matching listings**, ~$4,234 estimated lost sales this week (≈ $18k a month), example requests (one in Bahasa), and **Add product** (clicking it logs the click: that's how merchant action is measured).
Then the second card: **non-stick, dishwasher-safe wok under $15**, unmet for 3+ weeks: 2,900 shoppers, 0 matching listings, ~$2,669 a week. Rumah Store already sells non-stick woks, just not dishwasher-safe ones.
**Click:** open **ⓘ How trends are defined** and point to the thresholds.
**Click:** in the merchant dropdown pick **Casa Living**. Show the **Complete your listing** card for the Tidewell kettle: 2,400 shoppers asked about auto shut-off this week.
> **Say:** "Trends go only to the 20 best-fit merchants, missing details only to the listing's owner, at most 5 per week. It's plain SQL over the tags, so every number is explainable. Button clicks are how we measure merchant action."

## 8. Close: evals · ~30s
**Click:** Tab 3, run `make evals` (≈80s; run it just before this step or show the last output).
Show the table: answer accuracy, citation rate, tagging accuracy, p95 latency, cost per 1,000 sessions.
> **Say:** "These map to the success metrics: accuracy, citations and tagging pass; latency on searches is the open item, with streaming and caching as the fixes."
