// Merchant portal: weekly demand digest cards, thresholds panel, click logging.
const $ = (id) => document.getElementById(id);
const merchantId = location.pathname.split("/").pop();
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => `$${Math.round(Number(n)).toLocaleString("en-US")}`;
const num = (n) => Number(n).toLocaleString("en-US");
const perMonth = (weekly) => `≈ ${money(weekly * 52 / 12)} a month`;
const pretty = (s) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

const ATTR = {
  diameter_cm: (v) => `${v} cm`, capacity_l: (v) => `${v} L`, wattage: (v) => `${v} W`,
  blade_length_cm: (v) => `${v} cm blade`, oven_safe_max_c: (v) => `Oven-safe ${v}°C`,
  material: (v) => pretty(v), coating: (v) => pretty(v),
};
const attrLabel = ([name, value]) =>
  value === "true" ? pretty(name).replace(" compatible", "").replace(" safe", "-safe")
    : ATTR[name] ? ATTR[name](value) : `${pretty(name)}: ${value}`;
const askedAbout = (name) => ({ auto_shut_off: "auto shut-off", oven_safe_max_c: "a maximum oven temperature" }[name]
  || name.replace(/_/g, " "));

function bars(weeks, warn) {
  const max = Math.max(...weeks, 1);
  return `<div class="bars ${warn ? "warn" : ""}" title="Shoppers per week, oldest to newest">${weeks
    .map((n, i) => `<div class="${i === weeks.length - 1 ? "now" : ""}" style="height:${Math.max(8, (n / max) * 100)}%"></div>`)
    .join("")}</div>`;
}

function trendCard(o) {
  const rising = o.rising;
  const arrow = !rising ? "→ steady" : o.growth_pct === null ? "↑ new" : `↑ ${o.growth_pct}%`;
  const badge = rising ? `<span class="badge badge-good">Rising demand</span>` : "";
  const unmet = o.persistently_unmet ? `<span class="badge badge-warn">Unmet for ${3}+ weeks</span>` : "";
  return `
    <div class="glass p-4 ${o.persistently_unmet && !rising ? "card-warn" : ""}">
      <div class="flex flex-wrap items-center gap-1.5">${badge}${unmet}<span class="badge badge-neutral">${esc(pretty(o.category))}</span></div>
      <div class="mt-2 text-lg font-semibold">${o.attributes.map(attrLabel).map(esc).join(" · ")} · ${esc(o.band_label)}</div>
      <div class="mt-3 grid grid-cols-3 gap-3">
        <div><div class="stat">${num(o.shoppers_7d)}</div><div class="muted text-xs">shoppers this week <b class="${rising ? "text-[var(--accent)]" : ""}">${arrow}</b></div></div>
        <div><div class="stat">${o.supply_matching}</div><div class="muted text-xs">matching listings on Meridian (${o.supply_in_band} in category &amp; band)</div></div>
        <div><div class="stat">${money(o.est_lost_sales_usd)}</div><div class="muted text-xs">est. lost sales this week<br>${perMonth(o.est_lost_sales_usd)}</div></div>
      </div>
      <div class="mt-3 flex items-end gap-3">${bars(o.shoppers_by_week, !rising)}<div class="muted text-xs">last 5 weeks</div></div>
      ${examples(o.examples)}
      ${button(o, "add_product", "Add product")}
    </div>`;
}

function listingCard(o) {
  return `
    <div class="glass card-warn p-4">
      <div class="flex flex-wrap items-center gap-1.5"><span class="badge badge-warn">Complete your listing</span>
        <span class="badge badge-neutral">${esc(o.listing_id)}</span></div>
      <div class="mt-2 text-lg font-semibold">${esc(o.title)}</div>
      <div class="mt-1 text-sm">Shoppers asked whether it has <b>${esc(askedAbout(o.attribute))}</b>. Your spec sheet doesn't say, so the assistant had to answer “not stated”.</div>
      <div class="mt-3 grid grid-cols-2 gap-3">
        <div><div class="stat">${num(o.shoppers_7d)}</div><div class="muted text-xs">shoppers asked this week</div></div>
        <div><div class="stat">${money(o.est_lost_sales_usd)}</div><div class="muted text-xs">est. lost sales this week<br>${perMonth(o.est_lost_sales_usd)}</div></div>
      </div>
      <div class="mt-3 flex items-end gap-3">${bars(o.shoppers_by_week, true)}<div class="muted text-xs">last 5 weeks</div></div>
      ${examples(o.examples)}
      ${button(o, "complete_listing", "Complete listing")}
    </div>`;
}

const examples = (xs) => xs.length ? `
  <div class="mt-3"><div class="muted mb-1 text-xs font-semibold uppercase tracking-wide">What shoppers asked (anonymised)</div>
  ${xs.map((x) => `<div class="quote mb-1.5 text-sm">“${esc(x)}”</div>`).join("")}</div>` : "";

const button = (o, action, label) =>
  `<button class="btn btn-primary mt-4" data-key="${esc(o.key)}" data-action="${action}">${label}</button>`;

async function logClick(btn) {
  btn.disabled = true;
  try {
    const res = await fetch(`/api/merchant/${merchantId}/click`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ opportunity_key: btn.dataset.key, action: btn.dataset.action }),
    });
    if (!res.ok) throw new Error();
    btn.textContent = "✓ Logged — we'll open the listing editor";
  } catch {
    btn.disabled = false;
    btn.textContent = "Couldn't save, try again";
  }
}

function thresholds(th) {
  $("thresholds").innerHTML = `
    <p>An opportunity is a group of shopper requests with the same <b>category, key attributes and price band</b>. It appears here only if all of these hold:</p>
    <ul class="mt-2 list-disc space-y-1 pl-5">
      <li>At least <b>${num(th.min_shoppers_7d)} different shoppers</b> asked in the last 7 days (anonymised IDs).</li>
      <li>It is <b>rising</b> (≥ +${th.rising_pct * 100}% vs the previous ${th.history_weeks}-week weekly average)
          <b>or persistently unmet</b> (over ${th.unmet_share * 100}% of requests found no match or a missing detail, ${th.unmet_weeks} weeks running).</li>
      <li>Estimated lost sales are at least <b>${money(th.min_lost_sales_usd)}</b> a week: shoppers × ${th.expected_conversion * 100}% expected conversion × median price in the band.</li>
    </ul>
    <p class="mt-2">“Complete your listing” cards go only to the listing's owner, once ${th.min_askers_detail}+ shoppers ask about a detail your spec sheet doesn't state.
       Trends go to the ${th.top_merchants} best-fit merchants (same category, similar price band), never to everyone.
       You get at most ${th.max_per_merchant} opportunities per week.</p>
    <p class="mt-2">These numbers are plain counts over tagged requests, not AI guesses.</p>`;
}

async function load() {
  try {
    const [res, merchants] = await Promise.all([fetch(`/api/merchant/${merchantId}/digest`), fetch("/api/merchants").then((r) => r.json())]);
    const d = await res.json();
    if (!res.ok) throw new Error(d.error);
    $("switch").innerHTML = merchants.map((m) =>
      `<option value="${m.merchant_id}" ${m.merchant_id === merchantId ? "selected" : ""}>${esc(m.name)}${m.opportunities ? ` (${m.opportunities})` : ""}</option>`).join("");
    $("switch").onchange = (e) => (location.href = `/merchant/${e.target.value}`);
    $("m-name").textContent = `${d.name} · ${d.merchant_id}`;
    $("m-sub").textContent = `${d.opportunities.length} opportunit${d.opportunities.length === 1 ? "y" : "ies"} · week ending ${new Date(d.generated_at).toLocaleDateString()}`;
    $("cards").innerHTML = d.opportunities.length
      ? d.opportunities.map((o) => (o.type === "trend" ? trendCard(o) : listingCard(o))).join("")
      : `<div class="glass p-5 text-sm muted">No opportunities this week. Your listings are answering shoppers' questions well.</div>`;
    document.querySelectorAll("[data-action]").forEach((b) => (b.onclick = () => logClick(b)));
    thresholds(d.thresholds);
  } catch (err) {
    $("cards").innerHTML = `<div class="msg error"><div class="bubble">${esc(err.message || "Sorry, we couldn't load your digest. Please try again.")}</div></div>`;
  }
}
load();
