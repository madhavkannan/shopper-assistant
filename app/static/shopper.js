// Shopper view: natural-language search, chat thread, product pages, citation sheet.
const $ = (id) => document.getElementById(id);
const sessionId = localStorage.sid || (localStorage.sid = crypto.randomUUID());
let lang = localStorage.lang || "en";
let currentListing = null; // set on a product page

const T = {
  en: {
    subtitle: "Home & Kitchen assistant", hello: "What are you cooking up?",
    helloSub: "Describe what you need. I check the merchants' spec sheets, not just the titles.",
    tryAsking: "Try asking", recent: "Recently viewed", back: "Back", specSheet: "Spec sheet (PDF)",
    askAbout: "Ask about this product", ask: "Ask", behind: "Behind the scenes",
    placeholder: "Search or ask about products…", placeholderProduct: "Ask about this product…",
    fromSpec: "From merchant spec", page: "p.", inStock: "in stock", outOfStock: "Out of stock",
    sourceTitle: "From the merchant's spec sheet", openPdf: "Open PDF page",
    notOnPage: "This detail is in the merchant's spec PDF, not on the product page.",
    you: "You", assistant: "Meridian assistant", error: "Sorry, something went wrong. Please try again.",
    starters: ["Looking for a non-stick frying pan that works on induction.", "28cm carbon-steel wok under $15"],
  },
  ms: {
    subtitle: "Pembantu Rumah & Dapur", hello: "Nak masak apa hari ini?",
    helloSub: "Terangkan apa yang anda perlukan. Saya semak helaian spesifikasi penjual, bukan tajuk sahaja.",
    tryAsking: "Cuba tanya", recent: "Baru dilihat", back: "Kembali", specSheet: "Helaian spesifikasi (PDF)",
    askAbout: "Tanya tentang produk ini", ask: "Tanya", behind: "Di sebalik tabir",
    placeholder: "Cari atau tanya tentang produk…", placeholderProduct: "Tanya tentang produk ini…",
    fromSpec: "Dari spesifikasi penjual", page: "hlm.", inStock: "dalam stok", outOfStock: "Kehabisan stok",
    sourceTitle: "Daripada helaian spesifikasi penjual", openPdf: "Buka halaman PDF",
    notOnPage: "Butiran ini ada dalam PDF spesifikasi penjual, bukan di halaman produk.",
    you: "Anda", assistant: "Pembantu Meridian", error: "Maaf, ada masalah. Sila cuba lagi.",
    starters: ["Cari periuk nasi bawah $20 yang ada fungsi keep warm", "Kuali leper tidak melekat untuk dapur induksi"],
  },
};
const t = (k) => T[lang][k];

// ---------------------------------------------------------------- helpers
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => `$${Number(n).toFixed(2)}`;
const pretty = (cat) => cat.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function formatAnswer(text) {
  // Escape first, then allow **bold** and "- " bullet lines only.
  const lines = esc(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\*([^*\s][^*]*)\*/g, "<em>$1</em>").split("\n").filter((l) => l.trim());
  let html = "", inList = false;
  for (const line of lines) {
    const m = line.match(/^\s*(?:[-•*]|\d+\.)\s+(.*)/);
    if (m && !inList) { html += "<ul>"; inList = true; }
    if (!m && inList) { html += "</ul>"; inList = false; }
    html += m ? `<li>${m[1]}</li>` : `<div>${line}</div>`;
  }
  return html + (inList ? "</ul>" : "");
}

function msg(thread, role, html) {
  const el = document.createElement("div");
  el.className = `msg ${role}`;
  const label = role === "user" ? t("you") : t("assistant");
  el.innerHTML = `<div class="label"><span class="avatar"></span>${label}</div><div class="bubble">${html}</div>`;
  thread.appendChild(el);
  el.scrollIntoView({ behavior: "smooth", block: "end" });
  return el;
}

function citeChip(c) {
  const b = document.createElement("button");
  b.className = "cite-chip";
  b.innerHTML = `📄 ${t("fromSpec")} · ${t("page")}${c.page}`;
  b.onclick = (e) => { e.stopPropagation(); openCitation(c); };
  return b;
}

// ---------------------------------------------------------------- asking
async function send(message) {
  const thread = currentListing ? $("pthread") : $("thread");
  $("intro").classList.add("hidden");
  msg(thread, "user", esc(message));
  const typing = msg(thread, "bot", `<span class="dots"><span></span><span></span><span></span></span>`);
  $("send").disabled = true;
  try {
    const res = await fetch("/api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message, listing_id: currentListing, language: lang }),
    });
    const data = await res.json();
    typing.remove();
    if (!res.ok) throw new Error(data.error || t("error"));
    renderAnswer(thread, data);
  } catch (err) {
    typing.remove();
    msg(thread, "error", esc(err.message && !err.message.startsWith("Failed") ? err.message : t("error")));
  } finally {
    $("send").disabled = false;
  }
}

function renderAnswer(thread, data) {
  const el = msg(thread, "bot", formatAnswer(data.answer));
  const bubble = el.querySelector(".bubble");
  const byListing = Object.groupBy ? Object.groupBy(data.citations, (c) => c.listing_id)
    : data.citations.reduce((a, c) => ((a[c.listing_id] ||= []).push(c), a), {});

  // Recommended listings as result cards (skipped on the product page itself)
  const cards = data.recommended.filter((r) => r.listing_id !== currentListing);
  if (cards.length) {
    const list = document.createElement("div");
    list.className = "mt-3 flex flex-col gap-2";
    for (const r of cards) {
      const card = document.createElement("div");
      card.className = "card link";
      card.innerHTML = `<div class="flex items-start justify-between gap-3">
          <div class="text-[13.5px] font-semibold leading-snug">${esc(r.title)}</div>
          <div class="text-[13.5px] font-bold">${money(r.price_usd)}</div></div>
        <div class="chips mt-2 flex flex-wrap gap-1.5"></div>`;
      (byListing[r.listing_id] || []).forEach((c) => card.querySelector(".chips").appendChild(citeChip(c)));
      card.onclick = () => (location.hash = `#/p/${r.listing_id}`);
      list.appendChild(card);
    }
    bubble.appendChild(list);
  }
  // Citations not attached to a card (e.g. product-page answers)
  const shown = new Set(cards.map((r) => r.listing_id));
  const rest = data.citations.filter((c) => !shown.has(c.listing_id));
  if (rest.length) {
    const row = document.createElement("div");
    row.className = "mt-2 flex flex-wrap gap-1.5";
    rest.forEach((c) => row.appendChild(citeChip(c)));
    bubble.appendChild(row);
  }
}

// ---------------------------------------------------------------- sheets
function openSheet(html) {
  $("sheet").innerHTML = `<div class="mx-auto mb-3 h-1 w-10 rounded-full bg-black/10"></div>${html}`;
  $("sheet").classList.remove("hidden");
  $("sheet-bg").classList.remove("hidden");
}
function closeSheet() { $("sheet").classList.add("hidden"); $("sheet-bg").classList.add("hidden"); }
$("sheet-bg").onclick = closeSheet;

function openCitation(c) {
  openSheet(`
    <div class="muted text-xs font-semibold uppercase tracking-wide">${t("sourceTitle")}</div>
    <div class="mt-1 font-semibold">${esc(c.title)}</div>
    <div class="muted text-xs">${esc(c.file)} · ${t("page")} ${c.page}</div>
    <div class="quote mt-3 text-sm">“${esc(c.quote)}”</div>
    <div class="muted mt-3 text-xs">${t("notOnPage")}</div>
    <a class="btn btn-primary mt-4 inline-block" target="_blank" href="/specs/${encodeURIComponent(c.file)}#page=${c.page}">${t("openPdf")}</a>`);
}

async function openBehindTheScenes() {
  openSheet(`<div class="muted text-sm">…</div>`);
  try {
    const d = await (await fetch(`/api/behind-the-scenes?session_id=${sessionId}`)).json();
    const rows = d.recent_rows.map((r) => `<tr class="${r.shopper_hash === d.your_shopper_hash ? "font-semibold" : ""}">
        <td>${r.shopper_hash.slice(0, 8)}…</td><td>${r.created_at.slice(5, 16).replace("T", " ")}</td>
        <td>${esc(r.category)}</td><td>${esc(r.price_band)}</td><td>${esc(r.outcome)}</td></tr>`).join("");
    openSheet(`
      <div class="font-semibold">Structured tag — last request</div>
      <div class="muted mb-2 text-xs">Small model + strict JSON schema. Feeds the weekly merchant digest.</div>
      <pre class="json">${d.last_tag ? esc(JSON.stringify(d.last_tag, null, 2)) : "Tagging runs right after the answer is sent. Ask something, then reopen."}</pre>
      <div class="mt-4 font-semibold">request_tags (latest rows)</div>
      <div class="muted mb-2 text-xs">Shopper IDs are salted hashes of the session. No personal data is stored. Yours: ${d.your_shopper_hash.slice(0, 8)}…</div>
      <table class="mini"><tr><th>shopper</th><th>time (UTC)</th><th>category</th><th>band</th><th>outcome</th></tr>${rows}</table>`);
  } catch { openSheet(`<div class="msg error"><div class="bubble">${t("error")}</div></div>`); }
}
$("bts-open").onclick = openBehindTheScenes;

// ---------------------------------------------------------------- views
async function showProduct(id) {
  currentListing = id;
  $("home").classList.add("hidden");
  $("product").classList.remove("hidden");
  $("pthread").innerHTML = "";
  applyLang();
  try {
    const res = await fetch(`/api/listings/${id}`);
    const p = await res.json();
    if (!res.ok) throw new Error(p.error);
    $("p-category").textContent = pretty(p.category);
    $("p-title").textContent = p.title;
    $("p-price").textContent = money(p.price_usd);
    $("p-colour").textContent = p.colour;
    $("p-stock").textContent = p.stock_qty > 0 ? `${p.stock_qty} ${t("inStock")}` : t("outOfStock");
    $("p-desc").textContent = p.short_description;
    $("p-pdf").href = p.spec_pdf;
  } catch (err) {
    msg($("pthread"), "error", esc(err.message || t("error")));
  }
}

function showHome() {
  currentListing = null;
  $("product").classList.add("hidden");
  $("home").classList.remove("hidden");
  applyLang();
}

function route() {
  closeSheet();
  const m = location.hash.match(/^#\/p\/(L\d{4})/);
  m ? showProduct(m[1]) : showHome();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
$("back").onclick = () => (location.hash = "");

function applyLang() {
  document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
  document.querySelectorAll("#lang button").forEach((b) => b.classList.toggle("on", b.dataset.lang === lang));
  $("input").placeholder = currentListing ? t("placeholderProduct") : t("placeholder");
  $("starters").innerHTML = "";
  for (const s of t("starters")) {
    const b = document.createElement("button");
    b.className = "chip";
    b.textContent = s;
    b.onclick = () => send(s);
    $("starters").appendChild(b);
  }
}
document.querySelectorAll("#lang button").forEach((b) =>
  (b.onclick = () => { lang = localStorage.lang = b.dataset.lang; applyLang(); }));

$("composer").onsubmit = (e) => {
  e.preventDefault();
  const v = $("input").value.trim();
  if (!v) return;
  $("input").value = "";
  send(v);
};

async function loadRecent() {
  try {
    const items = await (await fetch("/api/recently-viewed")).json();
    $("recent").innerHTML = items.map((p) => `
      <div class="card link" onclick="location.hash='#/p/${p.listing_id}'">
        <div class="muted text-[10px] font-semibold uppercase tracking-wide">${esc(pretty(p.category))}</div>
        <div class="mt-0.5 text-[13px] font-semibold leading-snug">${esc(p.title)}</div>
        <div class="mt-1 text-[13px] font-bold">${money(p.price_usd)}</div>
      </div>`).join("");
  } catch { /* optional section */ }
}

loadRecent();
route();
