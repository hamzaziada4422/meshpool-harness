/* Several files as one result: "Download all" under a reply, in the Artifacts panel and on a project's page, one card for
   a folder of files or a website, and what is in a zip. The server decides which files belong (ui/bundle_api.py); the page
   only says of what. Loaded before app.js; everything here runs when a card is drawn or clicked. */
const BD_CODE = /\.(css|m?js|woff2?|ttf|otf|ico)$/i, BD_WEB = /\.(css|m?js|json|woff2?|ttf|otf|ico|png|jpe?g|gif|webp|svg|html?)$/i;
const BD_DOC = /\.(pptx?|pptm|docx?|docm|xlsx?|xlsm|pdf|odt|ods|odp|rtf)$/i, BD_PAGE = /\.html?$/i;
const bdDir = p => p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "";
const bdBase = p => p.split("/").pop();
const bdFiles = n => T(n === 1 ? "bundle.one_file" : n === 2 ? "bundle.two_files" : n < 11 ? "bundle.few_files" : "bundle.many_files", {n});
const bdBody = b => esc(JSON.stringify(b));

// The reply's "files" event: what its zips hold and which files a page uses, kept for its cards. No zip where one was
// wanted is said here, with a button for the one thing the app can do about it.
function bdEvent(cur, ev, add) {
  const z = ev.bundle || {}, zips = z.zips || [];
  cur.bd = {turn: cur.turn, at: ev.i, t: ev.t, uses: ev.uses || null, zips, not: [...(ev.shared?.theirs || []), ...(zips.length && ev.shared?.unsure || [])], theirs: ev.shared?.theirs || []};
  zips.forEach(x => (cur.bdz ||= new Map()).set(x.path, x));
  if (z.left_out?.length) add(esc(T("bundle.not_in_zip", {files: bdLeft(z.left_out)})) + (bdUnsure(z.left_out) ? ` <button type="button" class="linkbtn" data-bd="${bdBody({unsure: true})}"><span>${T("bundle.include")}</span></button>` : ""), "note warn");
  if (z.error) add(esc(z.error), "note warn");
  else if (z.none != null) add(T(z.none ? "bundle.none" : "bundle.none_no_files") + (z.none ? " " + bdChatAll() : ""), "note bdnone");
}
const bdChatAll = () => `<button type="button" class="linkbtn" data-bd="{}"><span>${T("bundle.chat_all")}</span></button>`;
function bdLeft(list) {
  const why = {gone: "bundle.why_gone", locked: "bundle.why_locked", link: "bundle.why_link", hidden: "bundle.why_hidden", other: "bundle.why_other", shared: "bundle.why_shared", unsure: "bundle.why_unsure"};
  return list.slice(0, 3).map(x => `${ltr(bdBase(String(x.name)))} (${T(why[x.why] || why.locked)})`).join(T("bundle.comma")) + (list.length > 3 ? " " + T("bundle.and_more", {n: list.length - 3}) : "");
}

const bdUnsure = list => (list || []).some(x => /^(shared|unsure)$/.test(x.why));

// A file that another chat in this folder wrote while the reply was running is no card of this reply.
const bdTheirs = (cur, foot, p) => (foot._bd || (cur.bd?.turn === foot._ct ? cur.bd : null))?.theirs?.includes(p);

// A reply's files, as cards: {packs: [a website or a folder], rest: paths that keep a card of their own, all: the button}.
function bdGroup(cur, foot, t, base, cards) {
  const mine = foot._bd ||= cur.bd && cur.bd.turn === foot._ct ? {...cur.bd, read: [...(cur.read || [])], out: (cur.xmade || []).length} : {read: [], out: 0};
  const raw = new Set(cards); t = foot._cp || t;
  for (const x of [...(foot._tp || []), ...(t?.changed || []).filter(c => c.status !== "deleted").map(c => c.path)]) {
    let p = String(x || "").replace(/\\/g, "/"); if (base.length > 1 && p.startsWith(base)) p = p.slice(base.length);
    if (p && !pvBuildFile(p) && !/^(\/|[A-Za-z]:)/.test(p) && !p.split("/").some(s => s.startsWith("."))) raw.add(p);
  }
  const files = [...raw], zips = mine.zips || [], isZip = p => /\.zip$/i.test(p), done = new Set(), packs = [];
  const at = t?.n ? {turn: t.n} : mine.at != null ? {at: mine.at, ...(mine.t ? {t: mine.t} : {})} : null;
  if (!at) return {packs, rest: cards, all: "", key: ""};            // no record to download from
  const pages = cards.filter(p => BD_PAGE.test(p)).sort((a, z) => a.split("/").length - z.split("/").length || !/^index\./i.test(bdBase(a)) - !/^index\./i.test(bdBase(z)) || (a < z ? -1 : 1));
  for (const p of pages) {
    if (done.has(p)) continue;
    const top = bdDir(p);
    const with_ = (mine.uses?.[p] || files.filter(x => x !== p && !done.has(x) && (top ? x.startsWith(top + "/") && BD_WEB.test(x)
      : BD_CODE.test(x) && !pages.some(q => bdDir(q) && x.startsWith(bdDir(q) + "/"))))).filter(x => x !== p);
    if (!with_.length) continue;
    [p, ...with_].forEach(x => { if (!BD_DOC.test(x)) done.add(x); });           // a document a page links to keeps its own card
    packs.push({kind: "site", id: p, name: top ? bdBase(top) : bdBase(p), n: with_.length + 1, body: {...at, page: p}});
  }
  // A folder of letters is one thing; two files in a folder, or a report with its data and chart, stay what they are.
  const dirs = new Map();
  for (const p of cards) if (!done.has(p) && !isZip(p) && p.includes("/")) { const d = p.split("/")[0]; dirs.set(d, [...(dirs.get(d) || []), p]); }
  for (const [d, list] of dirs) {
    const kinds = {}; let most = 0;
    for (const p of list) most = Math.max(most, kinds[pvExt(p)] = (kinds[pvExt(p)] || 0) + 1);
    if (/^meshpool outputs$/i.test(d) || (list.length <= 6 && most < 3)) continue;
    list.forEach(p => done.add(p));
    packs.push({kind: "folder", id: d, name: d, n: files.filter(p => p.startsWith(d + "/")).length, body: {...at, folder: d}});
  }
  const rest = cards.filter(p => !done.has(p));
  const own = files.filter(p => !isZip(p) && !mine.read.includes(p) && !mine.not?.includes(p)).length + mine.out;
  // One card that is everything, or a whole zip of these files, has its own Download.
  const all = own > 1 && !zips.some(z => !z.state && !z.lacks && !z.differs && z.count - (z.hiddens || 0) >= own) && !(packs.length === 1 && !rest.length && !mine.out)
    ? `<span class="bdall"><button type="button" class="linkbtn" data-dlall data-bd="${bdBody(at)}">${ICON.dl}<span>${T("bundle.download_all")}</span></button></span>` : "";
  return {packs, rest, all, key: packs.map(k => k.id + k.n).join("|") + all + JSON.stringify(zips)};
}
function bdCard(k, where) {
  const nm = ltr(k.name), page = k.kind === "site";
  return `<span class="pvwrap" data-bundle="${esc(k.id)}"><button class="pvcard" data-pv="${esc(k.id)}"${page ? "" : ` data-pvdir="1"`} title="${esc(k.id)}"><span class="pvth"><span class="pvi${page ? " html" : ""}">${page ? ICON.globe : ICON.folder}</span></span><span class="pvcm"><b title="${esc(k.name)}">${esc(pvShortName(k.name))}</b><small>${T(page ? "bundle.website" : "bundle.folder")} · ${bdFiles(k.n)}</small>${where ? `<small class="pvwhere">${esc(where)}</small>` : ""}</span></button><button class="iconbtn pvdl" data-pvdl="${esc(k.id)}" data-bd="${bdBody(k.body)}" aria-label="${esc(T("bundle.download_zip", {name: nm}))}" data-tip="${T("bundle.as_zip")}" data-tip-pos="above">${ICON.dl}</button><button class="iconbtn pvshow" data-pvshow="${esc(k.id)}" aria-label="${esc(T("file.show_named", {name: nm}))}" data-tip="${T("file.show_in_folder")}" data-tip-pos="above">${ICON.dir}</button></span>`;
}
// "Zip · 2 files" on the card of a zip; "" for any other file. The number is what its Download gives.
function bdZipLabel(foot, p) {
  if (!/\.zip$/i.test(p)) return "";
  const z = (foot._bd?.zips || []).find(z => z.path === p), n = z ? z.count - (z.hiddens || 0) : 0;
  return T("bundle.zip") + (n ? " · " + bdFiles(n) : "");
}
const bdDead = (foot, p) => /^(broken|empty)$/.test((foot._bd?.zips || []).find(z => z.path === p)?.state || "");      // nothing to download
// What the person should know before they send a zip on, under its card: facts from its list of contents.
function bdZipNotes(all, shown) {
  const zips = (all || []).filter(z => shown.includes(z.path));
  return zips.map(z => {
    const say = [], names = (l, n, full) => bdNames(full ? l : l.map(bdBase), n);
    if (z.state === "broken" || z.state === "empty") say.push(T("bundle.zip_" + z.state) + " " + bdChatAll());
    if (z.lacks) say.push(esc(T("bundle.not_in_zip", {files: names(z.lacks)})));
    if (z.other) say.push(esc(z.known && z.others < z.count - (z.hiddens || 0) ? T("bundle.zip_also", {n: bdFiles(z.others), files: names(z.other, z.others)}) : T("bundle.zip_other", {files: names(z.other, z.others)})));
    if (z.maybe) say.push(esc(T("bundle.zip_maybe", {files: names(z.maybe)})));
    if (z.differs) say.push(esc(T("bundle.zip_differs", {files: names(z.differs)})));
    if (z.hidden) say.push(esc(T("bundle.zip_hidden", {files: names(z.hidden, z.hiddens, true)})) + ` <button type="button" class="linkbtn" data-bd="${bdBody({zip: z.path, whole: true})}"><span>${T("bundle.include")}</span></button>`);
    return say.length ? `<div class="bdnotes" role="note">${zips.length > 1 ? `<b><bdi>${esc(bdBase(z.path))}</bdi></b>` : ""}${say.map(s => `<p>${s}</p>`).join("")}</div>` : "";
  }).join("");
}
const bdNames = (l, n = l.length) => l.slice(0, 3).map(ltr).join(T("bundle.comma")) + (n > 3 ? " " + T("bundle.and_more", {n: n - 3}) : "");
// The Download of a zip that holds hidden files or keys, wherever it is pressed: the same zip without them (preview.js).
function bdHeld(path) {
  if (!S.cur?.bdz?.get(path)?.hidden) return false;
  bdSave(null, {chat: S.cur.id, zip: path}); return true;
}
// The preview of a zip: what is in it.
function bdZipList(m, path) {
  const el = document.createElement("div"), z = S.cur?.bdz?.get(path) || {}; el.className = "bdlist"; el.tabIndex = 0;
  const tag = n => z.hidden?.includes(n) ? T("bundle.tag_hidden") : z.other?.includes(n) ? T("bundle.tag_other") : "";
  el.innerHTML = `<p>${bdFiles(m.total)}</p><ul>${m.files.map(f => { const t = tag(f.name); return `<li><span class="fi">${pvIcon(pvExt(f.name))}</span><span class="nm"><bdi>${esc(f.name)}</bdi>${t ? `<em>${t}</em>` : ""}</span><small>${bdSize(f.size)}</small></li>`; }).join("")}</ul>${m.total > m.files.length ? `<p>${T("bundle.and_more", {n: m.total - m.files.length})}</p>` : ""}`;
  $("#pvStage").replaceChildren(el);
}
const bdSize = n => ltr(n < 1024 ? n + " B" : n < 1048576 ? Math.round(n / 1024) + " KB" : (n / 1048576).toFixed(1) + " MB");

// One zip in Downloads. The button stays where it is and keeps the focus; a second press while it works does nothing.
async function bdSave(b, body) {
  b ||= document.createElement("button");                             // pressed somewhere without a button of ours
  if (b.getAttribute("aria-disabled") === "true") return;
  const word = b.classList.contains("iconbtn") ? null : b.querySelector("span") || b, was = word?.textContent;
  b.style.minWidth = b.offsetWidth + "px"; b.setAttribute("aria-disabled", "true"); b.setAttribute("aria-busy", "true");
  const slow = setTimeout(() => { if (word) word.textContent = T("bundle.saving"); }, 250);      // a quick save does not flicker
  try {
    const r = await post("/api/bundle/save", body), ask = bdUnsure(r.left_out);
    const left = r.left_out?.length ? T(r.ok ? "bundle.left_out" : "bundle.nothing_sure", {files: bdLeft(r.left_out)}) : "";
    const t = toast((r.ok ? T("bundle.saved", {name: ltr(r.name)}) + (left && " ") : "") + left, ask ? 20000 : left ? 12000 : 6000,
      r.ok ? {label: T("bundle.show"), fn: () => post("/api/fs/reveal", {abs: r.path}).catch(e => toast(e.message))} : null);
    if (t && ask) {
      const w = document.createElement("button"); w.className = "tact"; w.textContent = T("bundle.include");
      w.onclick = () => { t.remove(); b.isConnected && b.focus(); bdSave(b, {...body, unsure: true}); }; t.appendChild(w);
    }
  } catch (e) {
    const all = e.data?.gone === "reply" && {label: T("bundle.chat_all"), fn: () => bdSave(null, {chat: body.chat})};
    toast(errWords(e.message) || T("bundle.failed"), all ? 20000 : 9000, all || null);
  }
  finally { clearTimeout(slow); if (word) word.textContent = was; b.style.minWidth = ""; b.removeAttribute("aria-disabled"); b.removeAttribute("aria-busy"); }
}
document.addEventListener("click", e => {
  const b = e.target.closest?.("[data-bd]"); if (!b) return;
  e.preventDefault(); e.stopPropagation();
  const body = JSON.parse(b.dataset.bd || "{}");
  bdSave(b, body.project ? body : {chat: S.cur?.id || "", ...body});
});
