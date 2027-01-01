/* The memory page, "What meshpool knows": portrait, the "meshpool thinks" tray, facts filed by category with their
   scope, source and use, search and filters, projects, history, a review queue, conflicts and health. Loaded after
   app.js; draws into #col through drawPage("memory"). All data comes from /api/memory (memory_api.py). Rows are
   virtualised past 150 so 1,000 facts stay smooth; every change has an Undo toast. */
"use strict";

PAGE_TITLE.memory = T("pages.memory");
const MEM = {tab: "memory", q: "", cat: "", scope: "", kind: "", unused: false, d: null, hl: new Set(), editing: "", sel: "", drag: ""};
const MEM_KIND = {stated: "You said it", learned: "Learned", noticed: "Noticed"};
const MEM_ROW_H = 84, MEM_HEAD_H = 40, MEM_VIRTUAL = 150;
let memT = 0;

async function memLoad(keep) {
  const p = new URLSearchParams({q: MEM.q, category: MEM.cat, scope: MEM.scope, kind: MEM.kind, unused: MEM.unused ? "1" : ""});
  try { MEM.d = await api("/api/memory?" + p); } catch (e) { MEM.err = e.message; }
  if (!keep) MEM.portrait = null;
  if (S.view === "page" && S.page === "memory") pageMemory(true);
}
async function memAct(body, undo) {
  try {
    const r = await post("/api/memory", body);
    await memLoad(true);
    if (undo) toast(undo.text, 7000, {label: "Undo", fn: async () => { await post("/api/memory", undo.body(r)); memLoad(true); }});
    return r;
  } catch (e) { toast(e.message); }
}
const memDate = t => t ? new Date(t * 1000).toLocaleDateString("en", {month: "short", day: "numeric"}) : "";

function memPortraitHTML(d) {
  if (!d.counts.active) return `<div class="mem-empty"><b>Nothing here yet.</b><span>Facts about you show up here as you work, or add one with Add memory above.</span></div>`;
  const p = MEM.portrait;
  if (!p) return `<div class="mem-portrait sk"><span></span><span></span><span></span></div>`;
  if (!p.sentences.length) return "";
  return `<div class="mem-portrait" aria-label="What meshpool has understood about you"><h2>The short version</h2><p>${p.sentences.map((s, i) => `<button class="mem-sent" data-sent="${i}">${esc(s.text)}</button>`).join(" ")}</p><small>Click a sentence to see why.</small></div>`;
}
function memTrayHTML(d) {
  if (!d.pending.length) return "";
  return `<section class="mem-tray" aria-label="meshpool thinks"><h2>meshpool thinks <span class="cnt">${d.pending.length}</span></h2><p class="mem-sub">Not used until you say yes.</p>${d.pending.map(f => `<div class="mem-card" data-id="${esc(f.id)}"><div class="mem-ct"><b class="mem-text">${esc(f.text)}</b><span class="mem-src">${esc(f.source.text)}${f.source.chat_id ? ` <button class="linkbtn" data-chat="${esc(f.source.chat_id)}">Open</button>` : ""}</span></div><div class="mem-btns"><button class="btn primary" data-confirm="${esc(f.id)}">Yes</button><button class="btn" data-editpend="${esc(f.id)}">Edit</button><button class="btn" data-reject="${esc(f.id)}">No</button></div></div>`).join("")}</section>`;
}
function memConflictsHTML(d) {
  if (!d.conflicts.length) return "";
  return d.conflicts.map(c => `<section class="mem-conf" role="group" aria-label="Two memories disagree"><h2>These two disagree</h2><p class="mem-sub">${esc(c.reason)} The newer one is used for now.</p><div class="mem-pair">${[["a_fact", "b"], ["b_fact", "a"]].map(([k, o]) => `<div class="mem-card"><b class="mem-text">${esc(c[k].text)}</b><span class="mem-src">${esc(c[k].source.text)}</span><button class="btn ${c.winner === c[k].id ? "primary" : ""}" data-win="${esc(c[k].id)}" data-lose="${esc(c[o])}">Use this one</button></div>`).join("")}</div><button class="linkbtn" data-keepboth="${esc(c.a)}|${esc(c.b)}">Keep both</button></section>`).join("");
}
function memHealthHTML(d) {
  const h = d.health, pct = Math.min(100, Math.round(h.share * 100));
  const prop = h.proposal && (h.proposal.merges.length || h.proposal.archive.length)
    ? `<div class="mem-prop"><span>${h.proposal.merges.length ? `${h.proposal.merges.length} duplicate${h.proposal.merges.length > 1 ? "s" : ""}` : ""}${h.proposal.merges.length && h.proposal.archive.length ? ", " : ""}${h.proposal.archive.length ? `${h.proposal.archive.length} unused` : ""}</span><button class="btn" id="memConsolidate">Tidy up</button></div>` : "";
  return `<div class="mem-health" title="Memory shared with every chat uses ${h.used} of ${h.budget} characters"><span class="bar"><i style="width:${pct}%" class="${h.near ? "hot" : ""}"></i></span><small>${pct}% full${h.near ? ". Nothing is dropped." : ""}</small>${prop}</div>`;
}
function memRowHTML(f) {
  const ed = MEM.editing === f.id;
  const hl = MEM.hl.has(f.id) ? " hl" : "";
  return `<div class="mem-row${hl}${f.kind !== "stated" ? " " + esc(f.kind) : ""}${f.status === "archived" ? " arch" : ""}" role="listitem" tabindex="${MEM.sel === f.id ? 0 : -1}" data-id="${esc(f.id)}" draggable="true" style="height:${rowH()}px">
    <div class="mem-main">${ed ? `<input class="mem-edit" value="${esc(f.text)}" aria-label="Edit this memory" maxlength="400">` : `<span class="mem-text" data-edit="${esc(f.id)}" title="Click to edit">${f.pinned ? `<i class="mem-pin" title="Pinned: always given to agents">${ICON.pin}</i>` : ""}${esc(f.text)}</span>`}
      <span class="mem-meta"><button class="chip mem-scope" data-scope="${esc(f.id)}" title="Where this applies">${esc(f.scope_label)}</button><span class="mem-kind k-${esc(f.kind)}">${esc(MEM_KIND[f.kind])}</span><span class="mem-src">${esc(f.source.text)}${f.source.chat_id ? ` <button class="linkbtn" data-chat="${esc(f.source.chat_id)}">Open</button>` : ""}${f.valid_until ? ` · ${f.expired ? "Expired" : "Until"} ${memDate(f.valid_until)}` : ""}</span><span class="mem-use">${esc(f.given_line)}</span></span></div>
    ${NARROW() ? `<div class="mem-acts"><button class="iconbtn" data-pin="${esc(f.id)}" aria-label="${f.pinned ? "Unpin" : "Pin"}">${ICON.pin}</button><button class="iconbtn" data-rowmenu="${esc(f.id)}" aria-label="More for this memory" aria-haspopup="menu">${ICON.more}</button></div>` : `<div class="mem-acts"><button class="iconbtn" data-pin="${esc(f.id)}" data-tip="${f.pinned ? "Unpin" : "Pin"}" aria-label="${f.pinned ? "Unpin" : "Pin"}">${ICON.pin}</button><button class="iconbtn" data-edit="${esc(f.id)}" data-tip="Edit" aria-label="Edit">${ICON.pencil}</button><button class="iconbtn" data-expiry="${esc(f.id)}" data-tip="Set an expiry" aria-label="Set an expiry">${ICON.clock}</button><button class="iconbtn" data-arch="${esc(f.id)}" data-tip="${f.status === "archived" ? "Restore" : "Archive"}" aria-label="${f.status === "archived" ? "Restore" : "Archive"}">${f.status === "archived" ? ICON.undo : ICON.archive}</button><button class="iconbtn" data-del="${esc(f.id)}" data-tip="Delete" aria-label="Delete">${ICON.trash}</button></div>`}</div>`;
}
const NARROW = () => matchMedia("(max-width:640px)").matches;
const rowH = () => (NARROW() ? 96 : MEM_ROW_H) + (document.documentElement.dataset.size === "large" ? 8 : 0);
function memItems(d) {
  const items = [];
  let last = "";
  for (const f of d.facts) {
    if (f.category !== last) { last = f.category; items.push({head: d.labels[f.category] || f.category, n: d.facts.filter(x => x.category === f.category).length}); }
    items.push({f});
  }
  return items;
}
function memListHTML(d) {
  const items = memItems(d);
  if (!items.length) return `<div class="mem-empty"><b>${MEM.q || MEM.cat || MEM.scope || MEM.kind || MEM.unused ? "No memories match." : "No memories yet."}</b><span>${MEM.q ? "Try fewer words." : "Add one, or keep working."}</span></div>`;
  if (d.facts.length <= MEM_VIRTUAL) return `<div class="mem-list" role="list" id="memList">${items.map(i => i.head ? `<h3 class="mem-h">${esc(i.head)} <span class="cnt">${i.n}</span></h3>` : memRowHTML(i.f)).join("")}</div>`;
  return `<div class="mem-list virt" role="list" id="memList" data-virt="1"></div>`;
}
/* A long list keeps only the rows near the view in the page. Each row sits at its own place, and a scroll adds and drops
   rows at the edges and leaves the others alone: repainting every row on each scroll event threw away the row being
   edited (one wheel notch lost the typed text) and the row with the keyboard focus (Arrow down lost its place after a few
   rows). The focused row and the one being edited stay while they are scrolled away. The scroll listener is removed
   when the list is redrawn or left: it was set as #conv.onscroll and kept painting a list that was gone, in every chat. */
function memVirtualize(d) {
  MEM.vOff?.(); MEM.vtop = null;
  const sc = $("#conv"), box = $("#memList"); if (!d || !sc || !box || !box.dataset.virt) return;
  const items = memItems(d), rh = rowH(), h = it => it.head ? MEM_HEAD_H : rh;
  const tops = []; let y = 0; for (const it of items) { tops.push(y); y += h(it); }
  box.style.height = y + "px"; box.style.position = "relative";
  MEM.vtop = id => { const i = items.findIndex(it => it.f && it.f.id === id); return i < 0 ? -1 : box.offsetTop + tops[i]; };
  const shown = new Map();                       // item index -> its element, in the page
  const make = i => {
    const it = items[i], t = document.createElement("div");
    t.innerHTML = it.head ? `<h3 class="mem-h" style="height:${MEM_HEAD_H}px">${esc(it.head)} <span class="cnt">${it.n}</span></h3>` : memRowHTML(it.f);
    const el = t.firstElementChild; Object.assign(el.style, {position: "absolute", left: "0", right: "0", top: tops[i] + "px"});
    return el;
  };
  const kept = (i, el) => el.contains(document.activeElement) || (!!MEM.editing && items[i].f?.id === MEM.editing);
  let raf = 0;
  const paint = () => {
    if (!box.isConnected) return off();
    if (rowH() !== rh) return memVirtualize(d);              // the window crossed the narrow width: rows changed height
    const at = sc.scrollTop - box.offsetTop, top = at - 200, bot = at + sc.clientHeight + 200;
    let a = 0; while (a < items.length - 1 && tops[a] + h(items[a]) < top) a++;
    let b = a; while (b < items.length && tops[b] < bot) b++;
    for (const [i, el] of shown) if ((i < a || i >= b) && !kept(i, el)) { el.remove(); shown.delete(i); }
    for (let i = a; i < b; i++) {
      if (shown.has(i)) continue;
      let next = null, nj = Infinity;                       // in index order, so Arrow up and down follow the list
      for (const [j, e] of shown) if (j > i && j < nj) { nj = j; next = e; }
      const el = make(i); box.insertBefore(el, next); shown.set(i, el);
    }
  };
  const onScroll = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; paint(); }); };
  const off = () => { sc.removeEventListener("scroll", onScroll); removeEventListener("resize", onScroll); cancelAnimationFrame(raf); if (MEM.vOff === off) MEM.vOff = MEM.vpaint = null; };
  sc.addEventListener("scroll", onScroll, {passive: true}); addEventListener("resize", onScroll);
  MEM.vOff = off; MEM.vpaint = paint;
  paint();
}
function memFiltersHTML(d) {
  const sc = [["", "Everywhere and projects"], ["everywhere", "Everywhere"], ...d.projects.map(p => ["project:" + p.id, p.name])];
  return `<div class="mem-filters"><div class="mem-chips" role="group" aria-label="Category"><button class="chip ${MEM.cat ? "" : "on"}" data-cat="">All</button>${d.categories.map(c => `<button class="chip ${MEM.cat === c ? "on" : ""}" data-cat="${c}">${esc(d.labels[c])}</button>`).join("")}</div>
    <div class="mem-sel"><select id="memScope" aria-label="Scope">${sc.map(([v, l]) => `<option value="${esc(v)}" ${MEM.scope === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select><select id="memKind" aria-label="How it was learned">${[["", "Any source"], ["stated", "You said it"], ["learned", "Learned"], ["noticed", "Noticed"]].map(([v, l]) => `<option value="${v}" ${MEM.kind === v ? "selected" : ""}>${l}</option>`).join("")}</select><label class="mem-chk"><input type="checkbox" id="memUnused" ${MEM.unused ? "checked" : ""}> Not used in 60 days</label></div></div>`;
}
function memProjectsHTML(d) {
  if (!d.projects.length) return `<div class="mem-empty"><b>No projects yet.</b><span>Each project keeps its own memory.</span></div>`;
  const bare = p => !d.facts.some(f => f.scope === "project:" + p.id) && !p.instructions && !p.knowledge;
  const empties = d.projects.filter(bare);
  return `<div class="mem-projects">${empties.length > 1 ? `<section class="mem-proj"><h3>${ICON.stack} ${empties.length} projects with nothing yet</h3><small>${empties.map(p => esc(p.name)).join(" · ")}</small><span class="mem-hint">Drop a memory here to put it in the first one, or open a project to add instructions and files.</span></section>` : ""}${d.projects.filter(p => empties.length < 2 || !bare(p)).map(p => { const fs = d.facts.filter(f => f.scope === "project:" + p.id);
    return `<section class="mem-proj" data-drop="project:${esc(p.id)}"><h3>${ICON.stack} ${esc(p.name)}</h3><small>${fs.length} memor${fs.length === 1 ? "y" : "ies"}</small>${p.instructions ? `<p class="mem-ins" title="This project's instructions">${esc(p.instructions_text)}</p>` : `<small>No instructions</small>`}${p.files.length ? `<small class="mem-files">${p.files.map(esc).join(" · ")}${p.knowledge > p.files.length ? ` · +${p.knowledge - p.files.length}` : ""}</small>` : `<small>No files</small>`}${fs.map(f => `<div class="mem-mini" draggable="true" data-id="${esc(f.id)}">${esc(f.text)}</div>`).join("") || `<span class="mem-hint">Drop a memory here to keep it in this project only.</span>`}</section>`; }).join("")}
    <section class="mem-proj" data-drop="everywhere"><h3>${ICON.globe} Everywhere</h3><small>Applies in every chat</small><span class="mem-hint">Drop a memory here to use it everywhere.</span></section></div>`;
}
async function memHistoryHTML() {
  const h = (await api("/api/memory/history")).history;
  if (!h.length) return `<div class="mem-empty"><b>No changes yet.</b><span>Edits show up here.</span></div>`;
  const verb = {added: "Added", edited: "Edited", archived: "Archived", deleted: "Deleted", restored: "Restored", migrated: "Moved from earlier memory", changed: "Changed", reviewed: "Confirmed"};
  return `<ol class="mem-hist">${h.map(r => `<li><span class="when">${esc(memDate(r.ts))}</span><span class="what"><b>${verb[r.action] || r.action}</b> ${esc(r.text || "")}<small>${r.by === "you" ? "You" : "meshpool"}: ${esc(r.reason || "")}${r.before_text && r.action === "edited" ? ` · was “${esc(r.before_text)}”` : ""}</small></span>${["archived", "deleted", "edited"].includes(r.action) ? `<button class="btn" data-restore="${r.action}|${esc(r.id)}" data-before="${esc(r.before_text || "")}">Restore</button>` : ""}</li>`).join("")}</ol>`;
}
/* The Learned tab: what meshpool taught itself from your work (the idea is Hermes Agent's learning loop, MIT, Nous
   Research): skills it wrote or improved, why, and an Undo. Facts it learned are in the Memory tab, kind "Learned". */
async function memLearnedHTML() {
  let d; try { d = await api("/api/memory/learned"); } catch (e) { return `<div class="mem-empty"><b>Could not load this.</b><span>${esc(e.message)}</span></div>`; }
  if (!d.on) return `<div class="mem-empty"><b>Learning is off.</b><span>Turn memory on to let meshpool learn how you like work done.</span></div>`;
  const arch = (d.archived || []).length ? `<p class="mem-sub">Archived: not used for a month, or set aside to make room. Restore brings one back.</p><div class="mem-list" role="list">${d.archived.map(s => `<div class="mem-row" role="listitem"><div class="mem-main"><span class="mem-text"><b>${esc(s.id)}</b></span><span class="mem-meta">${s.at ? esc(memDate(s.at)) : ""} ${esc(s.why || "")}</span></div><button class="btn" data-lundo="${esc(s.id)}">Restore</button></div>`).join("")}</div>` : "";
  if (!d.skills.length && arch) return arch;
  if (!d.skills.length) return `<div class="mem-empty"><b>Nothing learned yet.</b><span>After a long task, or when you correct how something is done, meshpool writes the steps down as a skill so the next chat starts knowing them. They show up here, and you can undo any of them.</span></div>`;
  return `<p class="mem-sub">Skills meshpool wrote or improved from your work. Agents load them when a task matches.</p><div class="mem-list" role="list">${d.skills.map(s => `<div class="mem-row" role="listitem"><div class="mem-main"><span class="mem-text"><b>${esc(s.id)}</b> ${esc(s.description)}</span><span class="mem-meta">${s.at ? esc(memDate(s.at)) : ""} ${esc(s.why || "")}</span><details><summary>Steps</summary><pre class="mem-pre">${esc(s.preview)}</pre></details></div>${s.can_undo ? `<button class="btn" data-lundo="${esc(s.id)}">Undo last change</button>` : ""}</div>`).join("")}</div>` + arch;
}
function memReviewHTML(d) {
  if (!d.review.length) return `<div class="mem-empty"><b>Nothing to review.</b><span>Facts no chat has used for 60 days, and facts that expired, wait here for a yes or no.</span></div>`;
  const f = d.review[0];
  return `<div class="mem-rev"><p class="mem-sub">${d.review.length} to check. Y keeps it, N archives.</p><div class="mem-card big" data-id="${esc(f.id)}"><b class="mem-text">${esc(f.text)}</b><span class="mem-src">${f.review_reason === "expired" ? "This expired on " + memDate(f.valid_until) : "No chat has used it in 60 days"} · ${esc(f.source.text)}</span><div class="mem-btns"><button class="btn primary" data-still="${esc(f.id)}">Still true <kbd>Y</kbd></button><button class="btn" data-arch="${esc(f.id)}">No, archive <kbd>N</kbd></button></div></div></div>`;
}
async function pageMemory(redraw) {
  if (!MEM.d) { shell0(`<header class="gh"><h1>${PAGE_TITLE.memory}</h1></header><div class="gskel"><div class="gcard sk"><div class="gm"></div></div></div>`); await memLoad(true); if (!MEM.d && S.view === "page" && S.page === "memory") shell0(`<header class="gh"><h1>${PAGE_TITLE.memory}</h1></header><div class="gempty"><b>Could not load memory.</b><span>${esc(MEM.err || "")}</span></div>`); return; }
  const d = MEM.d, tab = MEM.tab;
  const focusQ = document.activeElement?.id === "memQ", caret = focusQ ? document.activeElement.selectionStart : 0;
  // The place in the page is kept across a redraw of the same tab (an edit, a pin, a search), not into another tab:
  // History opened at the depth the Memory list had been scrolled to, past most of its rows.
  const scrollY = MEM.drawn === tab ? $("#conv")?.scrollTop || 0 : 0;
  MEM.drawn = tab;
  const tabs = [["memory", "Memory"], ["projects", "Projects"], ["learned", "Learned"], ["history", "History"], ["review", `Review${d.review.length ? " (" + d.review.length + ")" : ""}`]];
  let body = "";
  // No memory yet and no filter: one empty state and the one Add button in the bar, not a second empty list, filters
  // over nothing and a health line about nothing.
  const bare = !d.counts.active && !MEM.q && !MEM.cat && !MEM.scope && !MEM.kind && !MEM.unused;
  const tidy = !!(d.health?.proposal && (d.health.proposal.merges?.length || d.health.proposal.archive?.length));
  if (tab === "memory") body = memImportHTML(bare) + (bare ? memPortraitHTML(d) + memTrayHTML(d) + (tidy ? memHealthHTML(d) : "") :memPortraitHTML(d) + memConflictsHTML(d) + memTrayHTML(d) + memFiltersHTML(d) + memListHTML(d) + memHealthHTML(d));
  else if (tab === "projects") body = memProjectsHTML(d);
  else if (tab === "learned") body = await memLearnedHTML();
  else if (tab === "history") body = await memHistoryHTML();
  else body = memReviewHTML(d);
  if (S.view !== "page" || S.page !== "memory") return;      // another page or a chat was opened while this one waited for its data
  const off = !d.settings.memory_on ? `<div class="gbanner"><div><b>Memory is off</b><span>Nothing is read or saved.</span></div><button class="btn" id="memOn">Turn on</button></div>` : "";
  shell0(`<header class="gh"><h1>${PAGE_TITLE.memory}</h1><button class="iconbtn gbtn" id="memMore" data-tip="Import and export" data-tip-pos="below" aria-label="Import and export">${ICON.more}</button><input type="file" id="memImpFile" accept=".md,.markdown,.txt,.json" hidden><button class="btn primary" id="memAdd">${T("pages.add_memory")}</button></header>
    <div class="gbar mem-bar"><div class="gtabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" data-mtab="${k}" aria-selected="${tab === k}">${esc(l)}</button>`).join("")}</div><span class="sp"></span>
      <div class="mem-search"><input id="memQ" placeholder="Search memory" aria-label="Search memory" value="${esc(MEM.q)}" autocomplete="off"></div></div>${off}<div class="mem-body">${body}</div>`);
  const q = $("#memQ"); if (focusQ) { q.focus({preventScroll: true}); q.setSelectionRange(caret, caret); }
  bindMemory(d);
  // The long list gets its full height first, then the place is put back. Put back before, the place was cut to the
  // end of the short page drawn without the list, and WebKit (the Mac app) keeps the cut: every pin, edit or search in a
  // list of more than 150 facts threw the reader back near the top.
  memVirtualize(tab === "memory" ? d : null);
  if ($("#conv")) $("#conv").scrollTop = scrollY;
  MEM.vpaint?.();
  if (tab === "memory") {
    if (!MEM.portrait && d.counts.active) api("/api/memory/portrait").then(p => { MEM.portrait = p; if (S.view === "page" && S.page === "memory" && MEM.tab === "memory") { memSwapKeepPlace($(".mem-portrait"), memPortraitHTML(MEM.d) || "<span></span>"); bindPortrait(); } }).catch(() => {});
    else bindPortrait();
  }
}
/* The short version arrives after the page is drawn and is taller than its placeholder. A reader already scrolled past
   it stays on the rows they were reading: Chromium does that by itself (scroll anchoring), WebKit does not, so there the
   difference is added to the scroll. */
function memSwapKeepPlace(el, html) {
  const c = $("#conv"); if (!el) return;
  const fix = c && !(window.CSS && CSS.supports && CSS.supports("overflow-anchor", "auto")) && el.getBoundingClientRect().bottom <= c.getBoundingClientRect().top;
  const h0 = el.offsetHeight, next = el.nextElementSibling, parent = el.parentNode;
  el.outerHTML = html;
  if (fix) { const now = next ? next.previousElementSibling : parent.lastElementChild; c.scrollTop += (now ? now.offsetHeight : 0) - h0; }
  MEM.vpaint?.();
}
function bindPortrait() {
  $$("[data-sent]").forEach(b => b.onclick = () => {
    const ids = (MEM.portrait.sentences[+b.dataset.sent] || {}).ids || [];
    MEM.hl = new Set(ids); $$("[data-sent]").forEach(x => x.classList.toggle("on", x === b && ids.length));
    $$(".mem-row").forEach(r => r.classList.toggle("hl", MEM.hl.has(r.dataset.id)));
    const first = $(".mem-row.hl"); if (first) first.scrollIntoView({block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
    else if (ids.length) memScrollTo(ids[0]);
  });
}
// A row of the long list that is not drawn yet: scrolled to by its own place, which counts the category headings above
// it (row number times the row height landed rows away from it, further for each heading).
function memScrollTo(id) { const y = MEM.vtop ? MEM.vtop(id) : -1, c = $("#conv"); if (y < 0 || !c) return; c.scrollTop = Math.max(0, y - (c.clientHeight - rowH()) / 2); }
function memScopeMenu(e, id) {
  const d = MEM.d, f = d.facts.find(x => x.id === id) || d.pending.find(x => x.id === id);
  ctxMenu(e, [{head: "Where this applies"}, {label: "Everywhere", checked: f.scope === "everywhere" ? true : undefined, fn: () => memAct({action: "scope", id, scope: "everywhere"}, {text: "Moved to Everywhere.", body: () => ({action: "scope", id, scope: f.scope})})},
    ...d.projects.map(p => ({label: p.name, checked: f.scope === "project:" + p.id ? true : undefined, fn: () => memAct({action: "scope", id, scope: "project:" + p.id}, {text: `Moved to ${p.name}.`, body: () => ({action: "scope", id, scope: f.scope})})}))]);
}
async function memExpiry(id) {
  const v = await ask({title: "Forget on", text: "Date as YYYY-MM-DD. Empty removes it.", value: "", ok: "Set", allowEmpty: true});
  if (v === null) return;
  if (v && isNaN(Date.parse(v))) return toast("Use a date like 2026-12-31.");
  memAct({action: "expiry", id, until: v || null});
}
function memArchive(id) {
  const f = MEM.d.facts.find(x => x.id === id) || (MEM.d.review || []).find(x => x.id === id);
  const arch = f && f.status === "archived";
  memAct({action: arch ? "unarchive" : "archive", id}, {text: arch ? "Restored." : "Archived.", body: () => ({action: arch ? "archive" : "unarchive", id})});
}
function bindMemory(d) {
  const col = $("#col");
  $$("[data-lundo]").forEach(b => b.onclick = async () => { try { await post("/api/memory/learned/undo", {skill: b.dataset.lundo}); toast("Undone."); pageMemory(true); } catch (e) { toast(e.message); } });
  $$("[data-mtab]").forEach(b => b.onclick = () => { MEM.tab = b.dataset.mtab; pageMemory(true); });
  $("#memQ")?.addEventListener("input", e => { MEM.q = e.target.value; clearTimeout(memT); memT = setTimeout(() => memLoad(true), 120); });
  $("#memAdd")?.addEventListener("click", memAddFlow);
  mimpBind();
  $("#memOn")?.addEventListener("click", async () => { await post("/api/memory", {action: "settings", memory_on: true}); memLoad(true); });
  // One menu for the rarely used actions: import chats (the card), import a memory file, and the two exports.
  $("#memMore")?.addEventListener("click", e => ctxMenu({type: "click", currentTarget: e.currentTarget}, [
    ...($("#memImpCard") ? [] : [{label: T('memimp.button'), icon: ICON.attach, fn: () => { MIMP.open = true; pageMemory(true).then(() => $("#memImpCard")?.scrollIntoView({block: "start"})); }}]),
    {label: "Import a memory file", icon: ICON.attach, fn: memImpAsk},
    {label: "Export all", icon: ICON.dl, fn: () => memExport("md")}, {label: "Export how I work (1 page)", icon: ICON.dl, fn: () => memExport("onepager")}]));
  async function memImpAsk() {
    const go = await ask({title: "Import memory", ok: "Choose file", text: "Choose a .md, .txt or .json file. Where to get one: another meshpool (Export all, then copy the file over, for example through a cloud drive); ChatGPT (Settings, Personalization, Manage memories: copy the list into a .txt file); Claude (Settings, Capabilities, View memory: copy it into a file). No model reads it. A meshpool export goes straight into your memory; any other file waits in the tray for you to confirm."});
    if (go) $("#memImpFile").click();
  }
  $("#memImpFile")?.addEventListener("change", e => { const f = e.target.files[0]; e.target.value = ""; memImport(f); });
  $("#memConsolidate")?.addEventListener("click", async () => { const r = await memAct({action: "consolidate"}); toast(`Tidied up: ${r?.archived || 0} archived. They stay in History, where you can restore them.`); });
  $$("[data-cat]").forEach(b => b.onclick = () => { MEM.cat = b.dataset.cat; memLoad(true); });
  $("#memScope")?.addEventListener("change", e => { MEM.scope = e.target.value; memLoad(true); });
  $("#memKind")?.addEventListener("change", e => { MEM.kind = e.target.value; memLoad(true); });
  $("#memUnused")?.addEventListener("change", e => { MEM.unused = e.target.checked; memLoad(true); });
  col.onclick = e => {
    const t = e.target.closest("button, .mem-text[data-edit]"); if (!t) return;
    const D = t.dataset;
    if (D.confirm) return memAct({action: "confirm", id: D.confirm}, {text: "Added to memory.", body: () => ({action: "archive", id: D.confirm})});
    if (D.reject) return memAct({action: "reject", id: D.reject});
    if (D.editpend) { const f = d.pending.find(x => x.id === D.editpend); return ask({title: "Edit this memory", value: f.text, ok: "Save and add"}).then(v => v && memAct({action: "confirm_edit", id: f.id, text: v})); }
    if (D.win) return memAct({action: "resolve", winner: D.win, loser: D.lose}, {text: "Kept one, archived the other.", body: () => ({action: "unarchive", id: D.lose})});
    if (D.keepboth) { const [a, b] = D.keepboth.split("|"); return memAct({action: "keep_both", a, b}); }
    if (D.edit) { MEM.editing = D.edit; MEM.sel = D.edit; return pageMemory(true).then(() => { const i = $(".mem-edit"); i?.focus(); i?.select(); }); }
    if (D.rowmenu) { const id = D.rowmenu; return ctxMenu({type: "click", currentTarget: t}, [
      {label: "Edit", fn: () => { MEM.editing = id; MEM.sel = id; pageMemory(true).then(() => { const i = $(".mem-edit"); i?.focus(); i?.select(); }); }},
      {label: "Set an expiry", fn: () => memExpiry(id)},
      ...(d.org_memory ? [{label: "Share with my organization", fn: () => ask({title: "Share with my organization", text: "Everyone in your organization will be able to see this fact.", ok: "Share"}).then(v => v && memAct({action: "share_org", id}, {text: "Shared with your organization."}))}] : []),
      {label: "Archive", fn: () => memArchive(id)},
      {label: "Delete", danger: true, fn: () => memAct({action: "delete", id}, {text: "Deleted.", body: () => ({action: "undelete", id})})}]); }
    if (D.pin) { const f = d.facts.find(x => x.id === D.pin); return memAct({action: "pin", id: D.pin, on: !f.pinned}); }
    if (D.expiry) return memExpiry(D.expiry);
    if (D.arch) return memArchive(D.arch);
    if (D.del) { const f = d.facts.find(x => x.id === D.del); return memAct({action: "delete", id: D.del}, {text: "Deleted.", body: () => ({action: "undelete", id: D.del})}); }
    if (D.scope) return memScopeMenu({type: "click", currentTarget: t}, D.scope);
    if (D.chat) return openThread?.(D.chat);
    if (D.still) return memAct({action: "still_true", id: D.still});
    if (D.restore) { const [act, id] = D.restore.split("|"), text = D.before || ""; return memAct(act === "edited" ? {action: "restore_text", id, text} : {action: "unarchive", id}).then(() => act === "deleted" && post("/api/memory", {action: "undelete", id}).then(() => memLoad(true))); }
  };
  col.onkeydown = e => {
    if (e.target.classList.contains("mem-edit")) {
      if (e.key === "Enter") { e.preventDefault(); const id = e.target.closest(".mem-row").dataset.id, v = e.target.value.trim(); MEM.editing = ""; const old = d.facts.find(x => x.id === id).text; return v && v !== old ? memAct({action: "edit", id, text: v}, {text: "Saved.", body: () => ({action: "edit", id, text: old})}) : pageMemory(true); }
      if (e.key === "Escape") { MEM.editing = ""; return pageMemory(true); }
      return;
    }
    if (e.target.matches("input, select, textarea")) { if (e.key === "Escape") e.target.blur(); return; }
    if (MEM.tab === "review" && !e.metaKey && !e.ctrlKey) { const f = d.review[0]; if (f && e.key.toLowerCase() === "y") return memAct({action: "still_true", id: f.id}); if (f && e.key.toLowerCase() === "n") return memArchive(f.id); }
    const row = e.target.closest?.(".mem-row"); if (!row) { if (e.key === "/") { e.preventDefault(); $("#memQ")?.focus(); } return; }
    const rows = $$(".mem-row"), i = rows.indexOf(row), id = row.dataset.id;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const n = rows[i + (e.key === "ArrowDown" ? 1 : -1)]; if (n) { MEM.sel = n.dataset.id; rows.forEach(r => r.tabIndex = -1); n.tabIndex = 0; n.focus(); } }
    else if (e.key === "Enter") { e.preventDefault(); MEM.editing = id; pageMemory(true).then(() => { const x = $(".mem-edit"); x?.focus(); x?.select(); }); }
    else if (e.key.toLowerCase() === "p") { const f = d.facts.find(x => x.id === id); memAct({action: "pin", id, on: !f.pinned}); }
    else if (e.key === "Backspace" || e.key === "Delete") { e.preventDefault(); const n = rows[i + 1] || rows[i - 1]; if (n) MEM.sel = n.dataset.id; memArchive(id); }
  };
  col.ondragstart = e => { const r = e.target.closest("[data-id]"); if (r) { MEM.drag = r.dataset.id; e.dataTransfer.setData("text/plain", MEM.drag); e.dataTransfer.effectAllowed = "move"; } };
  col.ondragover = e => { if (mimpFiles(e)) { e.preventDefault(); $("#memZip")?.classList.add("over"); return; } const z = e.target.closest("[data-drop]"); if (z && MEM.drag) { e.preventDefault(); z.classList.add("over"); } };
  col.ondragleave = e => { $("#memZip")?.classList.remove("over"); e.target.closest?.("[data-drop]")?.classList.remove("over"); };
  col.ondrop = e => { if (mimpFiles(e)) { e.preventDefault(); $("#memZip")?.classList.remove("over"); const f = [...e.dataTransfer.files].find(x => /\.zip$/i.test(x.name)); return f ? mimpUpload(f) : toast(T('memimp.not_zip')); } const z = e.target.closest("[data-drop]"); if (!z || !MEM.drag) return; e.preventDefault(); const id = MEM.drag, was = d.facts.find(x => x.id === id)?.scope; MEM.drag = ""; memAct({action: "scope", id, scope: z.dataset.drop}, {text: "Moved.", body: () => ({action: "scope", id, scope: was})}); };
}
async function memAddFlow() {
  const v = await ask({title: "Add a memory", text: "For example: Prefers sentence case.", value: "", ok: "Add"});
  if (v) memAct({action: "add", text: v});
}
async function memImport(file) {
  if (!file) return;
  if (file.size > 512 * 1024) { toast("That file is over 512 KB, too big for a memory file."); return; }
  try {
    const buf = new Uint8Array(await file.arrayBuffer());
    let bin = ""; for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    const r = await post("/api/memory/import", {name: file.name, data: btoa(bin)});
    await memLoad(true);
    const why = (r.refused_items || []).slice(0, 3).map(x => `"${x.text}": ${x.reason}`).join("; ");
    toast(r.message + (why ? " Refused: " + why : ""), 9000);
  } catch (e) { toast(e.message); }
}
async function memExport(kind) {
  let r;
  try { r = await fetch("/api/memory/export?type=" + kind, {headers: {"X-Meshpool-Token": MP.token}}); }
  catch (e) { toast("meshpool isn't responding, so nothing was exported. Try again; if it keeps happening, quit and reopen meshpool."); return; }
  if (!r.ok) {                                  // never save an error reply as the exported file
    let m = ""; try { m = (await r.json()).error || ""; } catch (e) { /* not JSON */ }
    toast(m || `The export did not work: meshpool gave no reason (status ${r.status}). Try again.`); return;
  }
  const blob = await r.blob(), a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = kind === "md" ? "what-meshpool-knows.md" : "how-i-work.md"; document.body.appendChild(a); a.click(); a.remove();
}

/* "Your work" page: the module is yourwork.js; this is the shell glue. */
window.pageYourWork = function () {
  // the module draws its own page frame (.gal mw) straight into the column, like the other pages: not inside a second one
  if (window.MeshYourWork && $("#col")) window.MeshYourWork.render($("#col"));
};
/* A suggestion on the "Your work" page (or a card) acts here: the same actions the insight cards use. */
document.addEventListener("meshpool:work-action", e => { const a = e.detail && e.detail.action; if (a && window.runInsightAction) window.runInsightAction(a, e.detail); });


/* Bring your history: the .zip ChatGPT or Claude gives you, dropped on this page or chosen. It is read in the background
   (chats saved and searchable, projects kept as skills, facts about you sent to the review tray) with a progress bar, and
   each import can be undone. /api/import-file?job=1, /api/import-status, /api/import-history, /api/import-undo. */
const MIMP = {st: null, hist: null, open: false, busy: false, links: null};
const MIMP_W = {reading: [0, 5], chats: [5, 70], projects: [70, 75], memory: [75, 98]};
const mimpN = x => Number(x || 0).toLocaleString();
const mimpFiles = e => !!e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files") && !MEM.drag;
function mimpPct(st) {
  const w = MIMP_W[st.phase]; if (st.state === "done") return 100; if (!w) return 3;
  return Math.round(w[0] + (w[1] - w[0]) * (st.total ? Math.min(1, (st.done || 0) / st.total) : 0));
}
function mimpProgressHTML() {
  const st = MIMP.st; if (!st) return "";
  if (st.state === "failed") return `<div class="mimp-res bad" role="alert">${esc(st.error || T('memimp.failed'))}</div>`;
  if (st.state === "done") {
    const c = st.counts || {};
    return `<div class="mimp-res ok" role="status"><b>${T('memimp.done', {chats: mimpN(c.imported), facts: mimpN(c.memory)})}</b>
      <span>${c.skipped ? T('memimp.already', {n: mimpN(c.skipped)}) + " " : ""}${(st.skills || []).length ? T('memimp.skills', {n: mimpN(st.skills.length)}) + " " : ""}${T('memimp.next')}</span>
      <div class="mimp-acts"><button class="btn primary" id="mimpReview">${T('memimp.review')}</button>${st.first ? `<button class="btn" id="mimpOpenChat">${T('memimp.open_chats')}</button>` : ""}${st.job ? `<button class="btn" data-mimp-undo="${esc(st.job)}">${T('memimp.undo')}</button>` : ""}</div></div>`;
  }
  const label = st.phase === "upload" ? T('memimp.ph_upload') : T('memimp.ph_' + (st.phase || "reading"), {done: mimpN(st.done), total: mimpN(st.total)});
  return `<div class="mimp-prog" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${mimpPct(st)}" aria-label="${esc(label)}"><span class="mimp-bar"><i style="width:${mimpPct(st)}%"></i></span><small>${esc(label)}</small></div>`;
}
function mimpHistoryHTML() {
  const h = (MIMP.hist || []).filter(x => !(MIMP.st && MIMP.st.state === "done" && MIMP.st.job === x.id));
  if (!h.length) return "";
  return `<div class="mimp-hist"><small>${T('memimp.earlier')}</small>${h.map(x => `<div class="mimp-row"><span>${esc(x.kind === "claude" ? "Claude" : "ChatGPT")} · ${new Date((x.at || 0) * 1000).toLocaleDateString("en", {month: "short", day: "numeric"})} · ${T('memimp.row', {chats: mimpN(x.counts?.imported), facts: mimpN(x.counts?.memory)})}</span><button class="linkbtn" data-mimp-undo="${esc(x.id)}">${T('memimp.undo')}</button></div>`).join("")}</div>`;
}
function memImportHTML(bare) {
  if (!(bare || MIMP.open || MIMP.busy || MIMP.st || (MIMP.hist || []).length)) return "";
  const links = (MIMP.links || [{name: "ChatGPT", url: "https://chatgpt.com/#settings/DataControls"}, {name: "Claude", url: "https://claude.ai/settings/data-privacy-controls"}]);
  const working = MIMP.busy || (MIMP.st && MIMP.st.state === "working");
  return `<section class="mimp" id="memImpCard" aria-label="${esc(T('memimp.title'))}"><div class="mimp-head"><b>${T('memimp.title')}</b><span>${T('memimp.lede')}</span></div>
    ${working ? "" : `<div class="dropzone mimp-drop" id="memZip" tabindex="0" role="button" aria-label="${esc(T('memimp.drop'))}"><b>${T('memimp.drop')}</b><span>${T('memimp.drop_sub')}</span><input type="file" id="memZipFile" accept=".zip" hidden></div>
    <div class="mimp-get"><span>${T('memimp.get')}</span>${links.map(l => `<button class="btn" data-mimp-ext="${esc(l.url)}">${esc(l.name)}</button>`).join("")}</div>
    <label class="mimp-opt"><input type="checkbox" id="mimpModel" ${MIMP.model === false ? "" : "checked"}> ${T('memimp.model')}</label>`}
    <div id="mimpProg">${mimpProgressHTML()}</div>${working ? "" : `<div id="mimpHist">${mimpHistoryHTML()}</div>`}</section>`;
}
function mimpPaint(full) {
  if (!(S.view === "page" && S.page === "memory")) return;
  if (full || !$("#mimpProg")) return pageMemory(true);
  $("#mimpProg").innerHTML = mimpProgressHTML();
  mimpBindActs();
}
function mimpBindActs() {
  $("#mimpReview")?.addEventListener("click", () => { MEM.tab = "memory"; pageMemory(true).then(() => ($(".mem-tray") || $(".mem-portrait"))?.scrollIntoView({block: "start", behavior: "smooth"})); });
  $("#mimpOpenChat")?.addEventListener("click", () => { try { openThread(MIMP.st.first); } catch (e) { /* the list refreshes later */ } });
}
function mimpBind() {
  if (!MIMP.hist && !MIMP.loading) {
    MIMP.loading = true;
    Promise.all([api("/api/import-history").catch(() => ({imports: []})), api("/api/import-status").catch(() => ({})),
                 api("/api/import-context").catch(() => ({}))]).then(([h, st, ic]) => {
      MIMP.loading = false; MIMP.hist = h.imports || []; MIMP.links = ic.links || null;
      if (st.state === "working" && !MIMP.busy && st.phase) { MIMP.busy = true; MIMP.st = st; mimpPoll(); }
      pageMemory(true);
    });
  }
  $("#mimpOpen")?.addEventListener("click", () => { MIMP.open = true; pageMemory(true).then(() => $("#memImpCard")?.scrollIntoView({block: "start"})); });
  const dz = $("#memZip"), fin = $("#memZipFile");
  if (dz && fin) {
    dz.onclick = () => fin.click();
    dz.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fin.click(); } };
    fin.onchange = () => { const f = fin.files[0]; fin.value = ""; mimpUpload(f); };
  }
  $("#mimpModel")?.addEventListener("change", e => { MIMP.model = e.target.checked; });
  $$("[data-mimp-ext]").forEach(b => b.onclick = () => { try { openExternal(b.dataset.mimpExt); } catch (e) { window.open(b.dataset.mimpExt, "_blank", "noopener"); } });
  $$("[data-mimp-undo]").forEach(b => b.onclick = async () => {
    if (!await ask({title: T('memimp.undo_title'), text: T('memimp.undo_text'), ok: T('memimp.undo')})) return;
    try {
      const r = await post("/api/import-undo", {id: b.dataset.mimpUndo});
      MIMP.st = null; MIMP.hist = (MIMP.hist || []).filter(x => x.id !== b.dataset.mimpUndo);
      try { if (typeof loadThreads === "function") await loadThreads(); } catch (e) { /* refreshes later */ }
      await memLoad(true);
      toast(T('memimp.undone', {chats: mimpN(r.chats), facts: mimpN(r.memory)}), 7000);
    } catch (e) { toast(e.message); }
  });
  mimpBindActs();
}
async function mimpUpload(file) {
  if (!file) return;
  if (!/\.zip$/i.test(file.name)) return toast(T('memimp.not_zip'));
  if (MIMP.busy) return toast(T('memimp.busy'));
  MIMP.busy = true; MIMP.open = true; MIMP.st = {state: "working", phase: "upload"}; mimpPaint(true);
  try {
    await api(`/api/import-file?job=1&model=${MIMP.model === false ? 0 : 1}`, {method: "POST", body: file, headers: {"Content-Type": "application/zip"}});
  } catch (e) { MIMP.busy = false; MIMP.st = {state: "failed", error: e.message}; return mimpPaint(true); }
  mimpPoll();
}
async function mimpPoll() {
  let st;
  try { st = await api("/api/import-status"); } catch (e) { st = null; }
  if (st && st.state) MIMP.st = st;
  if (!st || st.state === "working") { MIMP.tries = (MIMP.tries || 0) + 1; if (MIMP.tries < 3000) setTimeout(mimpPoll, 700); else MIMP.busy = false; return mimpPaint(false); }
  MIMP.busy = false; MIMP.tries = 0;
  try { MIMP.hist = (await api("/api/import-history")).imports || []; } catch (e) { /* the list stays as it was */ }
  try { if (typeof loadThreads === "function") { await loadThreads(); setTimeout(() => loadThreads().catch(() => {}), 2500); } } catch (e) { /* refreshes later */ }   // a list asked for mid-import can answer late
  await memLoad(true);
  mimpPaint(true);
}
