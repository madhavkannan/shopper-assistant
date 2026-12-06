// Shopper view.
// Landing page: every item, each with an "✦ Ask" button that opens the assistant for that item.
// The bottom bar asks the general assistant (discovery across the whole catalog).
// Product page: "Ask about this product" inline.
const $ = (id) => document.getElementById(id);
const sessionId = localStorage.sid || (localStorage.sid = crypto.randomUUID());
let lang = localStorage.lang || "en";
let currentListing = null;  // product page open
let chatListing = null;     // assistant panel target: a listing, or null for discovery
let listings = [];
let category = "all";
const threads = {};         // assistant panel threads, kept per target so reopening keeps history

const T = {
  en: {
    subtitle: "Home & Kitchen", hello: "Find the right thing for your kitchen",
    helloSub: "Tap ✦ Ask on any item to check its specs, or ask the assistant below to find something for you.",
    all: "All", items: "items", back: "Back", specSheet: "Spec sheet (PDF)", askAbout: "Ask about this product",
    ask: "Ask", askPill: "Ask", behind: "Behind the scenes",
    placeholder: "Ask the assistant to find something…", placeholderProduct: "Ask about this product…",
    placeholderItem: "Ask about this item…", discoverTitle: "Meridian assistant",
    discoverSub: "Searches listings and merchants' spec sheets", itemSub: "Answers from this item's spec sheet",
    tryAsking: "Try asking", fromSpec: "From merchant spec", page: "p.", inStock: "in stock",
    outOfStock: "Out of stock", sourceTitle: "From the merchant's spec sheet", openPdf: "Open PDF page",
    notOnPage: "This detail is in the merchant's spec PDF, not on the product page.",
    you: "You", assistant: "Meridian assistant", error: "Sorry, something went wrong. Please try again.",
    starters: ["Looking for a non-stick frying pan that works on induction.", "28cm carbon-steel wok under $15",
               "Glass food container that's microwave safe"],
  },
  ms: {
    subtitle: "Rumah & Dapur", hello: "Cari barang dapur yang sesuai",
    helloSub: "Tekan ✦ Tanya pada mana-mana barang untuk semak spesifikasinya, atau minta pembantu di bawah carikan untuk anda.",
    all: "Semua", items: "barang", back: "Kembali", specSheet: "Helaian spesifikasi (PDF)",
    askAbout: "Tanya tentang produk ini", ask: "Tanya", askPill: "Tanya", behind: "Di sebalik tabir",
    placeholder: "Minta pembantu carikan sesuatu…", placeholderProduct: "Tanya tentang produk ini…",
    placeholderItem: "Tanya tentang barang ini…", discoverTitle: "Pembantu Meridian",
    discoverSub: "Mencari senarai dan helaian spesifikasi penjual", itemSub: "Jawapan daripada helaian spesifikasi barang ini",
    tryAsking: "Cuba tanya", fromSpec: "Dari spesifikasi penjual", page: "hlm.", inStock: "dalam stok",
    outOfStock: "Kehabisan stok", sourceTitle: "Daripada helaian spesifikasi penjual", openPdf: "Buka halaman PDF",
    notOnPage: "Butiran ini ada dalam PDF spesifikasi penjual, bukan di halaman produk.",
    you: "Anda", assistant: "Pembantu Meridian", error: "Maaf, ada masalah. Sila cuba lagi.",
    starters: ["Cari periuk nasi bawah $20 yang ada fungsi keep warm",
               "Kuali leper tidak melekat untuk dapur induksi"],
  },
};
const t = (k) => T[lang][k];

const CATS = {
  frying_pan: ["🍳", "Frying pans", "Kuali leper"], wok: ["🥘", "Woks", "Kuali"], saucepan: ["🍲", "Saucepans", "Periuk"],
  kettle: ["🫖", "Kettles", "Cerek"], rice_cooker: ["🍚", "Rice cookers", "Periuk nasi"],
  air_fryer: ["🍟", "Air fryers", "Penggoreng udara"], blender: ["🥤", "Blenders", "Pengisar"],
  knife: ["🔪", "Knives", "Pisau"], storage_container: ["🥡", "Storage", "Bekas makanan"],
  baking_tray: ["🍪", "Baking trays", "Dulang pembakar"],
};
const catName = (c) => CATS[c][lang === "ms" ? 2 : 1];

// Suggested questions per category: the details shoppers ask about that only the spec PDF has.
const COOKWARE = { en: ["Does it work on induction?", "Is it oven safe? Up to what temperature?", "Is it dishwasher safe?"],
                   ms: ["Adakah ia sesuai untuk dapur induksi?", "Boleh masuk ketuhar? Sehingga suhu berapa?", "Boleh dicuci dalam mesin basuh pinggan?"] };
const SUGGEST = {
  frying_pan: COOKWARE, wok: COOKWARE, saucepan: COOKWARE,
  kettle: { en: ["Does it have auto shut-off?", "What's the capacity?", "Does it have boil-dry protection?"],
            ms: ["Ada fungsi tutup automatik?", "Berapa kapasitinya?"] },
  rice_cooker: { en: ["Does it have a keep-warm function?", "What's the capacity?"],
                 ms: ["Ada fungsi keep warm?", "Berapa kapasitinya?"] },
  air_fryer: { en: ["Is the basket dishwasher safe?", "What's the capacity?", "Does it have auto shut-off?"],
               ms: ["Bakul boleh masuk mesin basuh pinggan?", "Berapa kapasitinya?"] },
  blender: { en: ["How many watts is it?", "What is the jar made of?"], ms: ["Berapa watt?", "Jag diperbuat daripada apa?"] },
  knife: { en: ["What steel is the blade?", "Is it dishwasher safe?"], ms: ["Bilah daripada keluli apa?"] },
  storage_container: { en: ["Is it microwave safe?", "Is it BPA free?"], ms: ["Boleh masuk ketuhar gelombang mikro?"] },
  baking_tray: { en: ["What's the maximum oven temperature?", "Is it dishwasher safe?"], ms: ["Suhu ketuhar maksimum berapa?"] },
};

// ---------------------------------------------------------------- helpers
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n) => `$${Number(n).toFixed(2)}`;

function formatAnswer(text) {
  // Escape first, then allow **bold**, *italic* and "- " bullet lines only.
  const lines = esc(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\*([^*\s][^*]*)\*/g, "<em>$1</em>")
    .split("\n").filter((l) => l.trim());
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

function suggestions(container, items, onPick) {
  container.innerHTML = "";
  for (const s of items) {
    const b = document.createElement("button");
    b.className = "chip";
    b.textContent = s;
    b.onclick = () => onPick(s);
    container.appendChild(b);
  }
}

// ---------------------------------------------------------------- asking
async function send(message, listingId, thread, sendBtn) {
  thread.querySelector(".suggest")?.remove();
  msg(thread, "user", esc(message));
  const typing = msg(thread, "bot", `<span class="dots"><span></span><span></span><span></span></span>`);
  sendBtn.disabled = true;
  try {
    const res = await fetch("/api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message, listing_id: listingId, language: lang }),
    });
    const data = await res.json();
    typing.remove();
    if (!res.ok) throw new Error(data.error || t("error"));
    renderAnswer(thread, data, listingId);
  } catch (err) {
    typing.remove();
    msg(thread, "error", esc(err.message && !err.message.startsWith("Failed") ? err.message : t("error")));
  } finally {
    sendBtn.disabled = false;
  }
}

function renderAnswer(thread, data, listingId) {
  const el = msg(thread, "bot", formatAnswer(data.answer));
  const bubble = el.querySelector(".bubble");
  const byListing = data.citations.reduce((a, c) => ((a[c.listing_id] ||= []).push(c), a), {});

  // Recommended listings as result cards (not the item the question was about)
  const cards = data.recommended.filter((r) => r.listing_id !== listingId);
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
      card.onclick = () => { closeChat(); location.hash = `#/p/${r.listing_id}`; };
      list.appendChild(card);
    }
    bubble.appendChild(list);
  }
  // Citations not attached to a card (e.g. answers about one item)
  const shown = new Set(cards.map((r) => r.listing_id));
  const rest = data.citations.filter((c) => !shown.has(c.listing_id));
  if (rest.length) {
    const row = document.createElement("div");
    row.className = "mt-2 flex flex-wrap gap-1.5";
    rest.forEach((c) => row.appendChild(citeChip(c)));
    bubble.appendChild(row);
  }
}

// ---------------------------------------------------------------- assistant panel
function openChat(listing) {
  chatListing = listing ? listing.listing_id : null;
  const key = chatListing || "discover";
  $("chat-title").textContent = listing ? listing.title : t("discoverTitle");
  $("chat-sub").textContent = listing ? `${money(listing.price_usd)} · ${t("itemSub")}` : t("discoverSub");
  $("chat-input").placeholder = listing ? t("placeholderItem") : t("placeholder");
  if (!threads[key]) {
    const thread = document.createElement("div");
    thread.className = "flex flex-col gap-4";
    const box = document.createElement("div");
    box.className = "suggest";
    box.innerHTML = `<div class="muted mb-2 text-xs font-semibold uppercase tracking-wide">${t("tryAsking")}</div>
                     <div class="flex flex-col items-start gap-2"></div>`;
    const qs = listing ? SUGGEST[listing.category][lang] : t("starters");
    suggestions(box.lastElementChild, qs, (q) => send(q, chatListing, thread, $("chat-send")));
    thread.appendChild(box);
    threads[key] = thread;
  }
  $("chat-body").replaceChildren(threads[key]);
  $("chat").classList.remove("hidden");
  $("chat-bg").classList.remove("hidden");
  $("chat-input").focus();
}
function closeChat() { $("chat").classList.add("hidden"); $("chat-bg").classList.add("hidden"); }
$("chat-close").onclick = closeChat;
$("chat-bg").onclick = closeChat;
$("chat-form").onsubmit = (e) => {
  e.preventDefault();
  const v = $("chat-input").value.trim();
  if (!v) return;
  $("chat-input").value = "";
  send(v, chatListing, threads[chatListing || "discover"], $("chat-send"));
};

// ---------------------------------------------------------------- citation / behind-the-scenes sheet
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

// ---------------------------------------------------------------- landing page
function renderCats() {
  const counts = listings.reduce((a, l) => ((a[l.category] = (a[l.category] || 0) + 1), a), {});
  $("cats").innerHTML = [["all", t("all")], ...Object.keys(CATS).filter((c) => counts[c]).map((c) => [c, `${CATS[c][0]} ${catName(c)}`])]
    .map(([k, label]) => `<button class="chip ${k === category ? "on" : ""}" data-cat="${k}">${esc(label)}</button>`).join("");
  $("cats").querySelectorAll("button").forEach((b) => (b.onclick = () => { category = b.dataset.cat; renderCats(); renderGrid(); }));
}

function renderGrid() {
  const items = listings.filter((l) => category === "all" || l.category === category);
  $("count").textContent = `${items.length} ${t("items")}`;
  $("grid").innerHTML = items.map((l) => `
    <div class="item" data-id="${l.listing_id}">
      <div class="thumb">${CATS[l.category][0]}</div>
      <div class="muted mt-1 text-[10px] font-semibold uppercase tracking-wide">${esc(catName(l.category))}</div>
      <div class="text-[13px] font-semibold leading-snug">${esc(l.title)}</div>
      <div class="mt-auto flex items-center justify-between pt-1">
        <span class="text-[13.5px] font-bold">${money(l.price_usd)}</span>
        <button class="ask-pill" data-ask="${l.listing_id}">✦ ${t("askPill")}</button>
      </div>
    </div>`).join("");
  $("grid").querySelectorAll(".item").forEach((el) => (el.onclick = () => (location.hash = `#/p/${el.dataset.id}`)));
  $("grid").querySelectorAll("[data-ask]").forEach((b) => (b.onclick = (e) => {
    e.stopPropagation();
    openChat(listings.find((l) => l.listing_id === b.dataset.ask));
  }));
}

async function loadListings() {
  try {
    const order = Object.keys(CATS);
    listings = (await (await fetch("/api/listings")).json())
      .sort((x, y) => order.indexOf(x.category) - order.indexOf(y.category) || x.price_usd - y.price_usd);
    renderCats();
    renderGrid();
  } catch {
    $("grid").innerHTML = `<div class="msg error col-span-2"><div class="bubble">${t("error")}</div></div>`;
  }
}

// ---------------------------------------------------------------- product page
async function showProduct(id) {
  currentListing = id;
  $("home").classList.add("hidden");
  $("product").classList.remove("hidden");
  $("product").classList.add("flex");
  $("pthread").innerHTML = "";
  applyLang();
  try {
    const res = await fetch(`/api/listings/${id}`);
    const p = await res.json();
    if (!res.ok) throw new Error(p.error);
    $("p-category").textContent = catName(p.category);
    $("p-title").textContent = p.title;
    $("p-price").textContent = money(p.price_usd);
    $("p-colour").textContent = p.colour;
    $("p-stock").textContent = p.stock_qty > 0 ? `${p.stock_qty} ${t("inStock")}` : t("outOfStock");
    $("p-desc").textContent = p.short_description;
    $("p-pdf").href = p.spec_pdf;
    suggestions($("p-suggest"), SUGGEST[p.category][lang], (q) => { $("p-suggest").innerHTML = ""; send(q, id, $("pthread"), $("send")); });
  } catch (err) {
    msg($("pthread"), "error", esc(err.message || t("error")));
  }
}

function showHome() {
  currentListing = null;
  $("product").classList.add("hidden");
  $("product").classList.remove("flex");
  $("home").classList.remove("hidden");
  applyLang();
}

function route() {
  closeSheet();
  closeChat();
  const m = location.hash.match(/^#\/p\/(L\d{4})/);
  m ? showProduct(m[1]) : showHome();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
$("back").onclick = () => (location.hash = "");

// Bottom bar: on the landing page it opens the general assistant; on a product page it asks about that product.
$("composer").onsubmit = (e) => {
  e.preventDefault();
  const v = $("input").value.trim();
  if (!v) return;
  $("input").value = "";
  if (currentListing) {
    $("p-suggest").innerHTML = "";
    send(v, currentListing, $("pthread"), $("send"));
  } else {
    openChat(null);
    send(v, null, threads.discover, $("chat-send"));
  }
};

function applyLang() {
  document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
  document.querySelectorAll("#lang button").forEach((b) => b.classList.toggle("on", b.dataset.lang === lang));
  $("input").placeholder = currentListing ? t("placeholderProduct") : t("placeholder");
  if (listings.length) { renderCats(); renderGrid(); }
}
document.querySelectorAll("#lang button").forEach((b) => (b.onclick = () => {
  lang = localStorage.lang = b.dataset.lang;
  for (const k in threads) if (!threads[k].querySelector(".msg")) delete threads[k];  // refresh unused suggestions
  route();
}));

loadListings();
route();
