// Shopper view.
// Landing page: every item; the bar at the bottom is the discovery assistant (whole catalog).
// Product page: a large photo, the details, and the assistant component for that product.
// Both use the same assistant component: header, starting questions, thread and its own input.
const $ = (id) => document.getElementById(id);
const sessionId = localStorage.sid || (localStorage.sid = crypto.randomUUID());
let lang = localStorage.lang || "en";
let currentListing = null;  // product page open
let listings = [];
let category = "all";
let kwResult = null;        // keyword search: null, or {query, showing_for, ignored_terms, results:Set}
let discovery = null;       // the discovery assistant, kept so reopening the panel keeps its history

const T = {
  en: {
    subtitle: "Home & Kitchen", hello: "Find the right thing for your kitchen",
    helloSub: "Browse everything below, or tell the assistant what you need: it checks every merchant's spec sheet for you.",
    all: "All", items: "items", back: "Back", specSheet: "Spec sheet (PDF)", askAbout: "Ask about this product",
    ask: "Ask", behind: "Behind the scenes", searchPlaceholder: "Search Meridian",
    resultsFor: (n, q) => `${n} result${n === 1 ? "" : "s"} for “${q}”`,
    noResultsFor: (w) => `No results for “${w}”. Showing results without it.`,
    nothingFound: (q) => `No results for “${q}”.`, askInstead: "Ask the assistant instead", forMerchants: "For merchants: weekly demand digest",
    discoverLabel: "Not sure what to pick? Ask the assistant",
    placeholder: "e.g. non-stick pan for induction", placeholderProduct: "Ask anything about this product…",
    discoverTitle: "Meridian assistant", discoverSub: "Searches every listing and merchant spec sheet",
    productSub: "Answers from the merchant's spec sheet",
    tryAsking: "Try asking", readingSpecs: "Reading merchant spec sheets…", searchingListings: "Searching listings…", fromSpec: "From merchant spec", page: "p.", inStock: "in stock",
    outOfStock: "Out of stock", sourceTitle: "From the merchant's spec sheet", openPdf: "Open PDF page",
    you: "You", assistant: "Meridian assistant", error: "Sorry, something went wrong. Please try again.",
    starters: ["Looking for a non-stick frying pan that works on induction.", "Cordless kettle under $15 with boil-dry protection",
               "28cm carbon-steel wok under $15"],
  },
  ms: {
    subtitle: "Rumah & Dapur", hello: "Cari barang dapur yang sesuai",
    helloSub: "Lihat semua barang di bawah, atau beritahu pembantu apa yang anda perlukan: ia menyemak helaian spesifikasi setiap penjual.",
    all: "Semua", items: "barang", back: "Kembali", specSheet: "Helaian spesifikasi (PDF)",
    askAbout: "Tanya tentang produk ini", ask: "Tanya", behind: "Di sebalik tabir", searchPlaceholder: "Cari di Meridian",
    resultsFor: (n, q) => `${n} hasil untuk “${q}”`,
    noResultsFor: (w) => `Tiada hasil untuk “${w}”. Menunjukkan hasil tanpanya.`,
    nothingFound: (q) => `Tiada hasil untuk “${q}”.`, askInstead: "Tanya pembantu",
    forMerchants: "Untuk penjual: ringkasan permintaan mingguan", discoverLabel: "Tak pasti nak pilih apa? Tanya pembantu",
    placeholder: "cth. kuali tidak melekat untuk induksi", placeholderProduct: "Tanya apa sahaja tentang produk ini…",
    discoverTitle: "Pembantu Meridian", discoverSub: "Mencari semua senarai dan helaian spesifikasi penjual",
    productSub: "Jawapan daripada helaian spesifikasi penjual",
    tryAsking: "Cuba tanya", readingSpecs: "Membaca helaian spesifikasi penjual…", searchingListings: "Mencari senarai…", fromSpec: "Dari spesifikasi penjual", page: "hlm.", inStock: "dalam stok",
    outOfStock: "Kehabisan stok", sourceTitle: "Daripada helaian spesifikasi penjual", openPdf: "Buka halaman PDF",
    you: "Anda", assistant: "Pembantu Meridian", error: "Maaf, ada masalah. Sila cuba lagi.",
    starters: ["Cari cerek elektrik bawah $20 yang ada fungsi tutup automatik",
               "Kuali leper tidak melekat untuk dapur induksi"],
  },
};
const t = (k) => T[lang][k];

const CATS = {
  frying_pan: ["🍳", "Frying pans", "Kuali leper"], kettle: ["🫖", "Kettles", "Cerek"], wok: ["🥘", "Woks", "Kuali"],
  saucepan: ["🍲", "Saucepans", "Periuk"], rice_cooker: ["🍚", "Rice cookers", "Periuk nasi"],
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

// ---------------------------------------------------------------- asking
// Streamed answer: status while tools run, then the text as it is written, then the final answer with
// result cards and citation chips (those need the whole answer, so they arrive with "done").
const DOTS = `<span class="dots"><span></span><span></span><span></span></span>`;
const visible = (raw) => raw.replace(/\s*\S*filecite\S*/g, "").replace(/\n?\s*RECOMMENDED:[\s\S]*$/i, "")
  .replace(/\n\s*R(E(C(O(M(M(E(N(D(E(D)?)?)?)?)?)?)?)?)?)?$/, "");  // hide a RECOMMENDED line still arriving

async function send(message, listingId, thread, sendBtn) {
  thread.querySelector(".suggest")?.remove();
  msg(thread, "user", esc(message));
  const el = msg(thread, "bot", DOTS);
  el.classList.add("streaming");
  const bubble = el.querySelector(".bubble");
  sendBtn.disabled = true;
  let raw = "", done = null;
  try {
    const res = await fetch("/api/ask/stream", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, message, listing_id: listingId, language: lang }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || t("error"));
    const reader = res.body.getReader(), decoder = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done: end } = await reader.read();
      if (end) break;
      buf += decoder.decode(value, { stream: true });
      const lines = buf.split("\n");
      buf = lines.pop();
      for (const line of lines.filter(Boolean)) {
        const ev = JSON.parse(line);
        if (ev.type === "status" && !raw) {
          bubble.innerHTML = `${DOTS}<span class="muted ml-2 text-[13px]">${t(ev.status === "specs" ? "readingSpecs" : "searchingListings")}</span>`;
        } else if (ev.type === "delta") {
          const first = !raw;
          raw += ev.text;
          bubble.innerHTML = formatAnswer(visible(raw)) || DOTS;
          if (first) el.scrollIntoView({ behavior: "smooth", block: "end" });
        } else if (ev.type === "done") {
          done = ev;
        } else if (ev.type === "error") {
          throw new Error(ev.error);
        }
      }
    }
    if (!done) throw new Error(t("error"));
    renderAnswer(thread, done, listingId, el);
  } catch (err) {
    el.remove();
    msg(thread, "error", esc(err.message && !err.message.startsWith("Failed") ? err.message : t("error")));
  } finally {
    el.classList.remove("streaming");
    sendBtn.disabled = false;
  }
}

function renderAnswer(thread, data, listingId, el) {
  if (el) el.querySelector(".bubble").innerHTML = formatAnswer(data.answer);
  else el = msg(thread, "bot", formatAnswer(data.answer));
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
      const img = listings.find((l) => l.listing_id === r.listing_id)?.image;
      card.innerHTML = `<div class="flex gap-3">
          ${img ? `<img src="${img}" alt="" class="h-14 w-14 shrink-0 rounded-[10px] object-cover">` : ""}
          <div class="min-w-0 flex-1">
            <div class="flex items-start justify-between gap-3">
              <div class="text-[13.5px] font-semibold leading-snug">${esc(r.title)}</div>
              <div class="text-[13.5px] font-bold">${money(r.price_usd)}</div></div>
            <div class="chips mt-2 flex flex-wrap gap-1.5"></div>
          </div></div>`;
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

// ---------------------------------------------------------------- assistant component
// One card: header (avatar, title, subtitle), starting questions, the thread, and its own input.
function createAssistant({ title, sub, questions, listingId, placeholder, onClose }) {
  const el = document.createElement("div");
  el.className = "assist";
  el.innerHTML = `
    <div class="a-head">
      <div class="mark !h-9 !w-9 shrink-0 text-sm">✦</div>
      <div class="min-w-0 flex-1 leading-tight">
        <div class="truncate text-[14.5px] font-semibold"></div>
        <div class="muted truncate text-xs"></div>
      </div>
      ${onClose ? `<button class="icon-btn" aria-label="Close">×</button>` : ""}
    </div>
    <div class="a-body">
      <div class="thread">
        <div class="suggest">
          <div class="muted mb-2 text-[11px] font-semibold uppercase tracking-wide">${t("tryAsking")}</div>
          <div class="row"></div>
        </div>
      </div>
    </div>
    <form class="a-foot"><div class="composer"><input autocomplete="off"><button class="btn btn-primary">${t("ask")}</button></div></form>`;
  el.querySelector(".a-head .font-semibold").textContent = title;
  el.querySelector(".a-head .muted").textContent = sub;
  const thread = el.querySelector(".thread"), input = el.querySelector("input"), btn = el.querySelector("form .btn");
  input.placeholder = placeholder;
  const ask = (q) => send(q, listingId, thread, btn);
  for (const q of questions) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip";
    b.textContent = q;
    b.onclick = () => ask(q);
    el.querySelector(".suggest .row").appendChild(b);
  }
  el.querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    const v = input.value.trim();
    if (!v) return;
    input.value = "";
    ask(v);
  };
  if (onClose) el.querySelector(".icon-btn").onclick = onClose;
  return { el, ask, thread, focus: () => input.focus() };
}

// Discovery assistant: opens as a panel from the bottom bar on the landing page.
function openChat() {
  if (!discovery) {
    discovery = createAssistant({ title: t("discoverTitle"), sub: t("discoverSub"), questions: t("starters"),
                                  listingId: null, placeholder: t("placeholder"), onClose: closeChat });
  }
  $("chat").replaceChildren(discovery.el);
  $("chat").classList.remove("hidden");
  $("chat-bg").classList.remove("hidden");
  return discovery;
}
function closeChat() { $("chat").classList.add("hidden"); $("chat-bg").classList.add("hidden"); }
$("chat-bg").onclick = closeChat;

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

const thumb = (l) => (l.image ? `<img src="${l.image}" alt="" loading="lazy">` : CATS[l.category][0]);

function renderGrid() {
  const items = listings.filter((l) => (category === "all" || l.category === category)
                                      && (!kwResult || kwResult.results.has(l.listing_id)));
  $("count").textContent = `${items.length} ${t("items")}`;
  $("grid").innerHTML = items.map((l) => `
    <div class="item" data-id="${l.listing_id}">
      <div class="thumb">${thumb(l)}</div>
      <div class="muted mt-1 text-[10px] font-semibold uppercase tracking-wide">${esc(catName(l.category))}</div>
      <div class="text-[13px] font-semibold leading-snug">${esc(l.title)}</div>
      <div class="desc">${esc(l.short_description)}</div>
      <div class="mt-auto pt-1 text-[14px] font-bold">${money(l.price_usd)}</div>
    </div>`).join("");
  $("grid").querySelectorAll(".item").forEach((el) => (el.onclick = () => (location.hash = `#/p/${el.dataset.id}`)));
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
  $("p-assistant").innerHTML = "";
  $("p-hero").innerHTML = "";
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
    $("p-hero").innerHTML = p.image ? `<img src="${p.image}" alt="">` : CATS[p.category][0];
    $("p-hero").querySelector("img")?.setAttribute("alt", p.title);
    const a = createAssistant({ title: t("askAbout"), sub: t("productSub"), questions: SUGGEST[p.category][lang],
                                listingId: id, placeholder: t("placeholderProduct") });
    $("p-assistant").replaceChildren(a.el);
  } catch (err) {
    $("p-assistant").innerHTML = `<div class="msg error"><div class="bubble">${esc(err.message || t("error"))}</div></div>`;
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
  // The discovery bar belongs to the landing page; a product page has its own assistant.
  $("discover-bar").classList.toggle("hidden", !!m);
  $("main").style.paddingBottom = m ? "0" : "140px";
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
$("back").onclick = () => (location.hash = "");

// ---------------------------------------------------------------- keyword search (the "before")
// Matches titles and descriptions only. Spec details live in the PDFs, so words like "induction"
// match nothing and get dropped, as most marketplace search engines do.
function renderKwInfo() {
  const box = $("kw-info");
  $("kw-clear").classList.toggle("hidden", !kwResult);
  if (!kwResult) { box.classList.add("hidden"); return; }
  const r = kwResult;
  box.innerHTML = (r.results.size
    ? `<div class="font-semibold">${esc(t("resultsFor")(r.results.size, r.showing_for || r.query))}</div>`
    : `<div class="font-semibold">${esc(t("nothingFound")(r.query))}</div>`)
    + (r.ignored_terms.length && r.results.size ? `<div class="warn mt-0.5">${esc(t("noResultsFor")(r.ignored_words))}</div>` : "")
    + `<button type="button" class="ask-instead">✦ ${t("askInstead")}</button>`;
  box.querySelector(".ask-instead").onclick = () => openChat().ask(r.query);
  box.classList.remove("hidden");
}

$("kw-form").onsubmit = async (e) => {
  e.preventDefault();
  const q = $("kw").value.trim();
  if (!q) return clearKw();
  $("kw").blur();
  try {
    const d = await (await fetch(`/api/search?q=${encodeURIComponent(q)}`)).json();
    const ignoredWords = q.split(/\s+/).filter((w) => d.ignored_terms.some((t) => w.toLowerCase().replace(/[^a-z0-9]/g, "").startsWith(t)));
    kwResult = { ...d, results: new Set(d.results), ignored_words: ignoredWords.join(" ") };
    category = "all";
    renderCats(); renderGrid(); renderKwInfo();
  } catch {
    $("kw-info").innerHTML = `<div class="msg error"><div class="bubble">${t("error")}</div></div>`;
    $("kw-info").classList.remove("hidden");
  }
};
function clearKw() {
  kwResult = null;
  $("kw").value = "";
  renderGrid(); renderKwInfo();
}
$("kw-clear").onclick = clearKw;

// Discovery bar: opens the discovery assistant with the question.
$("composer").onsubmit = (e) => {
  e.preventDefault();
  const v = $("input").value.trim();
  if (!v) return;
  $("input").value = "";
  openChat().ask(v);
};

function applyLang() {
  document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
  document.querySelectorAll("#lang button").forEach((b) => b.classList.toggle("on", b.dataset.lang === lang));
  $("input").placeholder = t("placeholder");
  $("kw").placeholder = t("searchPlaceholder");
  renderKwInfo();
  if (listings.length) { renderCats(); renderGrid(); }
}
document.querySelectorAll("#lang button").forEach((b) => (b.onclick = () => {
  lang = localStorage.lang = b.dataset.lang;
  if (discovery && !discovery.thread.querySelector(".msg")) discovery = null;  // rebuild in the new language if unused
  route();
}));

loadListings();
route();
