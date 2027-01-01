/* In-app previews: the viewer pane beside the chat, the file cards under a reply, and the Preview button on code blocks.
   Server side: ui/previews.py (GET /api/preview). Loaded before app.js (its helpers are only called later); uses app.js helpers ($, esc, md, api, post, toast, ICON).
   Page images and tables come from the server; HTML runs in a sandboxed frame (scripts and forms yes, same origin no);
   SVG is only ever an <img> from a blob, never markup in the page. */
const PVX = {open: false, id: 0, root: "", path: "", m: null, page: 0, code: false, sheet: 0, urls: [], opener: null, snippet: null, poll: 0, back: null, backNext: null, site: null};

const PV_GROUPS = [
  [/^(pptx|ppt|pptm|ppsx|pps|potx|odp|key)$/, "deck", "PowerPoint"],
  [/^(docx|doc|docm|dotx|odt|rtf|pages)$/, "document", "Word"],
  [/^(xlsx|xlsm|xls|xlsb|ods|numbers|csv|tsv)$/, "sheet", "Excel"],
  [/^pdf$/, "PDF", null],
  [/^html?$/, "web", "browser"],
  [/^(md|markdown)$/, "Markdown", "editor"],
  [/^(png|jpe?g|gif|webp|svg|bmp|hei[cf]|tiff?)$/, "image", null],
];
// what a file of another kind is called on its card; not a preview of its own
const PV_WORDS = [
  [/^(ics)$/, "invite"],
  [/^(vcf)$/, "contact"],
  [/^(eml|msg)$/, "email"],
  [/^(srt|vtt)$/, "subtitles"],
  [/^(py|js|ts|tsx|jsx|sh|ps1|bat|sql|r|bas|vba)$/, "script"],
  [/^(ipynb)$/, "notebook"],
  [/^(txt|log|tex|bib)$/, "text"],
  [/^(json|xml|ya?ml|toml|ini|parquet|geojson|kml)$/, "data"],
  [/^(zip|gz|tgz|tar|7z|rar)$/, "archive"],
  [/^(mp3|wav|m4a|ogg|aac|flac)$/, "audio"],
  [/^(mp4|mov|webm|avi|mkv)$/, "video"],
  [/^(stl|obj|dxf|step|3mf)$/, "model3d"],
];
const pvExt = p => (String(p).match(/\.([^./\\]+)$/) || [, ""])[1].toLowerCase();
// The Office app a made file belongs to: its badge on the card, "Open in Excel" (PowerPoint, Word) under it, and one line
// saying meshpool works inside that app too. The badges are drawn here (a coloured tile and its letter), not Microsoft's artwork.
const PV_OFFICE = {Excel: [/^(xlsx|xlsm|xls|xlsb|csv)$/, "#107C41", "X"], Word: [/^(docx|docm|doc|dotx|rtf)$/, "#185ABD", "W"],
  PowerPoint: [/^(pptx|pptm|ppt|ppsx|pps|potx)$/, "#C43E1C", "P"]};
const pvOfficeApp = p => Object.keys(PV_OFFICE).find(k => PV_OFFICE[k][0].test(pvExt(p))) || "";
function pvOfficeLogo(app, px = 18) {
  const o = PV_OFFICE[app]; if (!o) return "";
  return `<svg class="pvlogo" viewBox="0 0 24 24" width="${px}" height="${px}" role="img" aria-label="${app}"><rect x="1" y="1" width="22" height="22" rx="5" fill="${o[1]}"/><text x="12" y="16.5" text-anchor="middle" font-family="Segoe UI,Helvetica,Arial,sans-serif" font-size="13" font-weight="700" fill="#fff">${o[2]}</text></svg>`;
}
let PV_OFFICE_ON = null;          // meshpool is added to Office (Settings, Excel, PowerPoint and Word); null until known
const PV_OFFICE_WAIT = [];        // the notes drawn before the answer came, redrawn once it does
function pvOfficeAdded(then) {
  if (PV_OFFICE_ON !== null) return PV_OFFICE_ON;
  PV_OFFICE_WAIT.push(then);
  if (PV_OFFICE_WAIT.length === 1) api("/api/office").then(r => { PV_OFFICE_ON = !!(r.manifest && r.certificate && !r.needs_trust); },
    () => { PV_OFFICE_ON = false; }).finally(() => PV_OFFICE_WAIT.splice(0).forEach(f => { try { f(); } catch (e) { /* a row gone */ } }));
  return false;
}
// "meshpool works in Excel": under a row with Office files. Added to Office: how to edit the file there; not yet: where to add it.
function pvOfficeNote(row, apps, redraw) {
  row.querySelector(".pvoffice")?.remove();
  if (!apps.length) return;
  // Said once: under the first file it is true for, not under every file of every chat.
  const on = pvOfficeAdded(redraw), told = on ? "office_told_on" : "office_told";
  if (store(told) && S.officeRow !== row) return;
  store(told, true); S.officeRow = row;
  const names = apps.map(ltr), list = names.length === 1 ? names[0] : names.slice(0, -1).join(MP_LANG === "ar" ? "\u060c " : ", ") + ` ${T("say.and")}${MP_LANG === "ar" ? "" : " "}` + names[names.length - 1];
  const p = document.createElement("p");
  p.className = "pvoffice";
  p.innerHTML = `<span class="pvlogos">${apps.map(a => pvOfficeLogo(a, 16)).join("")}</span><span>${T("preview.works_in", {apps: esc(list)})} ${on ? T("preview.works_on", {meshpool: "<b>meshpool</b>"})
    : T(apps.length === 1 ? "preview.works_off_one" : "preview.works_off_all", {add: `<button type="button" class="linkbtn" data-pvoffice="add">${T("preview.add_to_office")}</button>`, app: esc(names[0])})}</span>`;
  row.appendChild(p);
  p.querySelector("[data-pvoffice]")?.addEventListener("click", () => { if (typeof openSettings === "function") openSettings("office"); });
}
async function pvOpenInOffice(root, path, btn) {
  const app = pvOfficeApp(path);
  if (btn) btn.disabled = true;
  try { await post("/api/fs/open_in_office", {root, path}); toast(T("preview.opening_in", {name: ltr(path.split("/").pop()), app: ltr(app)})); }
  catch (e) { toast(errWords(e.message) || T("preview.not_opened_in", {app: ltr(app)})); }
  finally { if (btn) setTimeout(() => { btn.disabled = false; }, 1500); }
}
// The icon of a kind of file (a spreadsheet looks like a sheet, a deck like a screen), not one page for everything.
function pvIcon(ext) {
  return /^html?$/.test(ext) ? ICON.webpage : PV_GROUPS[2][0].test(ext) ? ICON.fsheet : PV_GROUPS[1][0].test(ext) ? ICON.fdoc
    : PV_GROUPS[0][0].test(ext) ? ICON.fdeck : PV_GROUPS[6][0].test(ext) ? ICON.fimg : ICON.files;
}
// A long name is kept in two lines and ends in an ellipsis, with the end of the name and its extension still showing:
// "Quarterly bouquet price list for the sp…List.xlsx".
function pvShortName(nm, max = 40) {
  if (nm.length <= max) return nm;
  const m = nm.match(/^(.*?)(\.[^.]{1,5})?$/), stem = m[1], ext = m[2] || "";
  const tail = Math.min(8, Math.max(0, stem.length - 4)), head = max - ext.length - tail - 1;
  return stem.slice(0, Math.max(8, head)).trimEnd() + "\u2026" + stem.slice(stem.length - tail) + ext;
}
function pvType(path) {
  const ext = pvExt(path), g = PV_GROUPS.find(x => x[0].test(ext));
  const k = g?.[1], w = PV_WORDS.find(x => x[0].test(ext)), label = !g ? (w ? T("preview.type_" + w[1]) : ext ? ext.toUpperCase() : T("preview.type_file")) : k === "image" ? T("preview.image") : /^[a-z]/.test(k) ? T("preview.type_" + k) : k;
  return {label, ext};
}
// chat=: the chat on screen, for a file dropped into it (runs/_uploads/chat-<id>), which only that chat may open; an <img>
// cannot send the x-meshpool-chat header.
const pvQuery = (root, path) => `root=${encodeURIComponent(root)}&path=${encodeURIComponent(path)}` +
  (typeof S !== "undefined" && S.cur && S.cur.id ? `&chat=${encodeURIComponent(S.cur.id)}` : "");
// The turn, for the address of a picture under a reply: a chart saved again under the same name showed the old
// picture under the new reply (the browser reuses a picture it has drawn by its address).
const pvImgVer = () => (typeof S !== "undefined" && S.cur ? Number(S.cur.turn) || 0 : 0);
const pvPage = (root, path, n, w, v) => `/api/preview?${pvQuery(root, path)}&page=${n}&w=${w}&v=${v || 0}&t=${encodeURIComponent(MP.token)}`;

function pvEnsure() {
  let el = $("#pvp"); if (el) return el;
  el = document.createElement("aside"); el.id = "pvp"; el.className = "pvp"; el.hidden = true; el.tabIndex = -1;
  el.setAttribute("aria-label", T("preview.preview"));
  const ic = (id, icon, key, tip, more = "") => `<button class="iconbtn${more}" id="${id}" aria-label="${T(key)}" title="${T(tip)}">${icon}</button>`;
  el.innerHTML = `<div class="pv-bar">${ic("pvBack", ICON.chev, "preview.back", "preview.back", " pv-back")}<span class="pv-ic">${ICON.files}</span><b class="pv-name" id="pvName"></b><span class="pv-type" id="pvType"></span><span class="sp"></span>
    <span class="pv-seg" id="pvSeg" role="group" aria-label="${T("preview.view")}" hidden><button data-v="view" aria-pressed="true">${T("preview.preview")}</button><button data-v="code" aria-pressed="false">${T("preview.code")}</button></span>
    <button class="btn plain" id="pvAlt" hidden></button><button class="btn plain" id="pvAsk" hidden>${T("preview.ask")}</button><button class="btn primary pv-nat" id="pvNat" hidden></button>${ic("pvDl", ICON.dl, "file.download", "file.download")}${ic("pvMore", ICON.more, "preview.more_file", "preview.more")}${ic("pvClose", ICON.x, "preview.close", "preview.close_esc")}</div>
    <div class="pv-tabs" id="pvTabs" role="tablist" aria-label="${T("preview.sheets")}" hidden></div>
    <div class="pv-stage" id="pvStage"></div>
    <div class="pv-strip" id="pvStrip" hidden><div class="pv-thumbs" id="pvThumbs"></div></div>`;
  $("#app").appendChild(el);
  $("#pvClose").onclick = () => closePreview();
  $("#pvDl").onclick = () => { if (PVX.root && PVX.path) pvDownload(PVX.root, PVX.path); };
  $("#pvNat").onclick = e => { if (PVX.root && PVX.path) pvOpenInOffice(PVX.root, PVX.path, e.currentTarget); };
  $("#pvAsk").onclick = () => dvChange(0);
  $$("#pvSeg button").forEach(b => b.onclick = () => { if (PVX.m?.kind === "editor") return edMode(b.dataset.v === "code" ? "src" : "view"); PVX.code = b.dataset.v === "code"; pvBody(); });
  $("#pvBack").onclick = async () => { const b = PVX.back; if (b && await edGuard()) edFolderPane(b.root, b.rel, b.file); };
  // The only route to the system file manager: a menu item a person picks on purpose, never a click on the file itself.
  $("#pvMore").onclick = e => {
    if (!PVX.root || (PVX.m?.kind !== "folder" && !PVX.path)) return;
    const root = PVX.root, path = PVX.path;
    ctxMenu(e, [...(PVX.m?.kind !== "folder" && path ? [{label: T("file.download"), icon: ICON.dl, fn: () => pvDownload(root, path)}] : []),
      {label: T("preview.copy_path"), icon: ICON.copy, fn: () => { try { navigator.clipboard.writeText(root.replace(/[\\/]$/, "") + (path ? "/" + path : "")); toast(T("preview.path_copied"), 2000); } catch (err) { toast(T("preview.path_not_copied")); } }},
      {sep: true}, {label: edRevealLabel(), icon: ICON.ext, fn: () => edReveal(root, path)}]);
  };
  el.addEventListener("keydown", e => {
    if (PVX.m?.kind !== "pages" || e.altKey || e.ctrlKey || e.metaKey || e.target.closest?.("input, textarea, select")) return;
    if (typeof DV !== "undefined" && DV.on) { dvKey(e); return; }
    const k = pvKeyName(e), z = {"+": 1, "=": 1, "-": -1, "_": -1, "0": 0}[k];
    if (k === "ArrowLeft" || k === "PageUp") { e.preventDefault(); pvGo(PVX.page - 1); }
    else if (k === "ArrowRight" || k === "PageDown") { e.preventDefault(); pvGo(PVX.page + 1); }
    else if (k === "Home") { e.preventDefault(); pvGo(0); } else if (k === "End") { e.preventDefault(); pvGo(1e9); }
    else if (z !== undefined) { e.preventDefault(); pvZoom(z); }
    else if (k === "Enter" && !e.target.closest?.("button")) { e.preventDefault(); fvOpen(PVX.page); }
  });
  return el;
}
// The key as the reader means it: in Arabic the pages run from right to left, so the left arrow goes on and the right one back.
const pvKeyName = e => document.documentElement.dir === "rtl" ? {ArrowLeft: "ArrowRight", ArrowRight: "ArrowLeft"}[e.key] || e.key : e.key;
// Download: the browser's own download of the file, through the app's checked file route (/raw with dl=1, which sends
// it as an attachment). Nothing else is opened or started.
// Download = copy the file into the Downloads folder (the server checks the copy and says where it went), then a
// toast with "Show". The window's own download was the only way before and macOS sometimes ignored it; it stays as the
// fallback, and the reason is shown when the server could not save (a privacy block, a full disk).
async function pvDownload(root, path, abs) {
  if (bdHeld(path || abs)) return;                                   // a zip with a key in it: without the key (bundle.js)
  const name = String(path || abs).split(/[\\/]/).pop();
  const fallback = () => { if (abs) return; const a = document.createElement("a");
    a.href = `/raw?t=${encodeURIComponent(MP.token)}&${pvQuery(root, path)}&dl=1`; a.download = name;
    a.rel = "noopener"; a.hidden = true; document.body.appendChild(a); a.click(); a.remove(); };
  try {
    const r = await post("/api/fs/save_downloads", abs ? {abs} : {root, path});
    if (typeof toast === "function") toast(T("preview.saved", {name: ltr(r.name)}), 6000, {label: T("preview.show"), fn: () => post("/api/fs/reveal", {abs: r.path, root, path: ""}).catch(() => post("/api/fs/reveal", {abs}).catch(() => {}))});
  } catch (e) {
    if (typeof toast === "function") toast(errWords(e.message) || T("preview.not_saved"), 8000);
    if (e.data?.gone !== "file") fallback();
  }
}
// A file a turn made outside the chat's folder (the person asked for it on the Desktop, say): a card that saves it to
// Downloads or shows it in Finder. It cannot be previewed here; the file is where the reply said.
function pvExternalCards(add, files) {
  for (const f of files) {
    const el = add(`<span class="pvwrap ext"><span class="pvcard"><span class="pvth"><span class="pvi">${pvIcon(pvExt(f.name))}</span></span><span class="pvcm"><b title="${esc(f.abs)}">${esc(pvShortName(f.name))}</b><small class="pvwhere">${esc(f.abs.split(/[\\/]/).slice(-2, -1)[0] || "")}</small></span></span><span class="pvacts"><button class="btn sm" data-xshow="1">${T("preview.show")}</button><button class="btn sm" data-xdl="1">${T("preview.save_downloads")}</button></span></span>` + bdZipNotes(S.cur?.bd?.zips, [f.abs]), "pvcards");
    const root = typeof curRoot === "function" ? curRoot() : "";
    $("[data-xshow]", el)?.addEventListener("click", () => post("/api/fs/reveal", {abs: f.abs}).catch(e => toast(e.message)));
    $("[data-xdl]", el)?.addEventListener("click", () => pvDownload(root, "", f.abs));
  }
}
function pvFree() { PVX.urls.forEach(u => { try { URL.revokeObjectURL(u); } catch (e) {} }); PVX.urls = []; }
function pvShell(name, type, altLabel) {
  const el = pvEnsure(), app = $("#app");
  if (typeof edStop === "function") edStop();
  PVX.opener = document.activeElement && document.activeElement !== document.body ? document.activeElement : PVX.opener;
  pvFree(); fvClose(); if (typeof dvFree === "function") dvFree(); PVX.open = true; PVX.id++; PVX.m = null; PVX.page = 0; PVX.code = false; PVX.sheet = 0;
  PVX.back = PVX.backNext; PVX.backNext = null; $("#pvBack").hidden = !PVX.back;
  const sb = $$("#pvSeg button"); sb[0].textContent = T("preview.preview"); sb[1].textContent = T("preview.code");
  // the chat glides to its new place, as it does for the side panel (a measured one-frame snap of 300 to 460 px before)
  const show = () => { el.hidden = false; app.classList.add("pvopen"); if (typeof fitPanel === "function") fitPanel(); };
  if (el.hidden && typeof flipLayout === "function") flipLayout(show);
  else { const keep = readerAnchor(); show(); keep(); }     // the reader keeps their place when the panel takes room
  $("#pvName").textContent = name; $("#pvName").title = PVX.path || name; $("#pvType").textContent = type === "Folder" ? T("preview.type_folder") : type;
  const file = !!(PVX.root && PVX.path) && type !== "Folder";
  $("#pvDl").hidden = $("#pvAsk").hidden = !file;
  const nat = $("#pvNat"), app1 = file ? pvOfficeApp(PVX.path) : "", said = T("file.open_in", {app: ltr(app1)});       // the same button as under the file's card
  nat.hidden = !app1; nat.disabled = false; nat.title = said; nat.setAttribute("aria-label", T("file.open_named_in", {name: ltr(name), app: ltr(app1)}));
  nat.innerHTML = app1 ? `${pvOfficeLogo(app1, 16)}<span>${said}</span>` : "";
  const ob = $("#pvAlt"); ob.hidden = !altLabel; ob.textContent = altLabel || "";
  $("#pvSeg").hidden = true; $("#pvTabs").hidden = true; $("#pvStrip").hidden = true;
  if (typeof renderTop === "function") renderTop();
  if (!PVX.quiet) el.focus({preventScroll: true});         // a deck that opens by itself leaves the cursor in the message box
  return PVX.id;
}
function pvNote(text, busy) {
  $("#pvStage").innerHTML = `<div class="pv-note${busy ? " busy" : ""}">${busy ? `<span class="pv-spin" aria-hidden="true"></span>` : ""}<span></span></div>`;
  $("#pvStage .pv-note span:last-child").textContent = text;
}
function closePreview(quiet) {
  if (!PVX.open) return;
  if (typeof EDX !== "undefined" && EDX.dirty) { edGuard().then(ok => ok && closePreview(quiet)); return; }
  if (typeof edStop === "function") edStop();
  PVX.open = false; PVX.id++; pvFree(); fvClose(); if (typeof dvFree === "function") dvFree();
  const hide = () => {
    if (PVX.open) return;             // a preview opened again before this close was drawn: it stays
    const el = $("#pvp"); if (el) { el.hidden = true; $("#pvStage").innerHTML = ""; $("#pvThumbs").innerHTML = ""; }
    $("#app")?.classList.remove("pvopen");
    window.syncOver?.();              // the chat takes the keyboard again, before it goes back to what opened this
    if (typeof fitPanel === "function") fitPanel();
  };
  if (typeof flipLayout === "function") flipLayout(hide);       // a glide back, not a snap
  else { const keep = readerAnchor(); hide(); keep(); }
  if (typeof renderTop === "function") renderTop();
  if (!quiet && PVX.opener?.isConnected) try { PVX.opener.focus({preventScroll: true}); } catch (e) {}
  PVX.opener = null;
}

// A file: ask the server what it is, then draw it.
async function openPreview(root, path, quiet, at) {
  PVX.quiet = !!quiet; PVX.at = Number.isInteger(at) ? at : null; PVX.cell = at?.cell ? at : null;       // at: the slide a deck opens on
  root = root || (typeof curRoot === "function" ? curRoot() : "");
  if (!root || !path) return;
  if (typeof edGuard === "function" && !await edGuard()) return;
  PVX.root = root; PVX.path = path; PVX.snippet = null;
  const t = pvType(path), name = path.split("/").pop();
  const id = pvShell(name, t.label, null); PVX.quiet = false;
  pvNote(T("read.wait"), true);
  let tries = 0;
  const load = async () => {
    let m;
    try { m = await api(`/api/preview?${pvQuery(root, path)}`); }
    catch (e) { if (id === PVX.id) { if (pvIsGone(e)) pvGone(root, path, e.message); else pvNote(errWords(e.message)); } return; }
    if (id !== PVX.id) return;
    if (m.state === "working") {
      if (++tries > 150) { pvNote(T("read.wait_long")); return; }
      pvNote(T(tries > 3 ? "read.wait_pages" : "read.wait"), true);
      PVX.poll = setTimeout(load, 1000); return;
    }
    if (m.kind === "text" || (m.kind === "md" && !m.read)) return edLoad(root, path, id);      // text and code open in the editor; words read from a document are only shown
    PVX.m = m; PVX.page = 0;
    if (m.sheets && Number.isInteger(m.active)) PVX.sheet = Math.min(m.active, m.sheets.length - 1);   // the tab Excel opens on
    if (m.sheets && PVX.cell) { const n = m.sheets.findIndex(s => s.name === PVX.cell.sheet); if (n >= 0) PVX.sheet = n; else PVX.cell = null; PVX.view = null; }
    pvBody();
  };
  load();
}
// The file is not where it was: what happened to it, the way to look for it, and Undo when meshpool deleted it here.
const pvIsGone = e => !!e.data?.error_say?.some(p => p[0] === "read.gone");   // by its key: the words are in the person's language
function pvGone(root, path, text) {
  pvNote(errWords(text));
  $("#pvNat").hidden = $("#pvDl").hidden = $("#pvAsk").hidden = true;
  const box = $("#pvStage .pv-note"), last = (S.cur?.view?.turns || []).filter(t => typeof curRoot === "function" && curRoot() === root && (t.changed || []).some(c => c.path === path)).pop();
  box.classList.add("gone");
  if ((last?.changed || []).some(c => c.path === path && c.status === "deleted")) { const p = document.createElement("span"); p.textContent = T("preview.gone_undo"); box.appendChild(p); }
  const b = document.createElement("button"); b.type = "button"; b.className = "btn"; b.textContent = T("preview.open_folder");
  b.onclick = () => edFolderPane(root, path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "");
  box.appendChild(b);
}
// A file a turn changed while its preview is open: its pages are read again, on the same page (a deck that grew from
// 6 to 7 slides kept "2 / 6" until it was reopened: Daniel, 0.0.19). app.js calls this with the turn's changed files.
async function pvRefresh(root, paths) {
  if (!PVX.open || PVX.snippet || !PVX.path || PVX.root !== root) return;
  if (pvSiteOn(PVX.site)) return pvSiteCheck(PVX.site);      // a web page: any file it uses may be the one that changed
  if (!PVX.m || !(paths || []).includes(PVX.path)) return;
  const sheet = PVX.m.kind === "sheet" || !!PVX.m.sheets;
  if (PVX.m.kind !== "pages" && !sheet && PVX.m.kind !== "md" && PVX.m.kind !== "image") return;
  const id = PVX.id, keep = PVX.page || 0, was = PVX.m.kind;
  const sc = $(".pv-sheet"), top = sc ? sc.scrollTop : 0, left = sc ? sc.scrollLeft : 0, tab = PVX.sheet;
  let m; try { m = await api(`/api/preview?${pvQuery(root, PVX.path)}&fresh=${Date.now()}`); } catch (e) { return; }
  if (id !== PVX.id) return;
  if (m.state === "working") { clearTimeout(PVX.poll); PVX.poll = setTimeout(() => pvRefresh(root, paths), 1000); return; }
  if (m.state === "error" || PVX.m.state === "error") {         // it can no longer be drawn, or it can again: the pane starts over
    pvFree(); fvClose(); if (typeof dvFree === "function") dvFree();
    $("#pvDl").hidden = false; $("#pvType").textContent = pvType(PVX.path).label;
    PVX.m = m; PVX.page = 0; pvBody(); return;
  }
  if (m.kind === "pages" && was === "pages") {
    if (typeof DV !== "undefined" && DV.on) { PVX.m = m; dvRefresh(m, id); return; }      // only the slides that changed are drawn again
    // The new page is there before it takes the old one's place, and its box keeps the old height until it is drawn: the reader stays on the line, and the page
    // is never empty in between. Where the reader is, is read at that moment: they may have turned the page or scrolled while it was loading.
    const mine = PVX.again = {}, next = new Image(); next.src = pvPage(root, PVX.path, Math.min(keep, m.pages - 1), 1600, m.mtime);
    await Promise.race([next.decode().catch(() => {}), new Promise(f => setTimeout(f, 8000))]);
    if (id !== PVX.id || PVX.again !== mine || PVX.m?.kind !== "pages") return;      // closed, or made once more meanwhile
    const at = $(".pv-pagewrap"), t = at?.scrollTop || 0, l = at?.scrollLeft || 0, tall = $(".pv-pg")?.offsetHeight || 0, page = PVX.page || 0;
    const strip = $("#pvStrip"); if (strip && !strip.hidden) { strip.style.minHeight = strip.offsetHeight + "px"; setTimeout(() => { strip.style.minHeight = ""; }, 5000); }      // refilled with small pages: without its height the page above it moved
    PVX.m = m; pvPages(m, page);
    const w = $(".pv-pagewrap"), box = $(".pv-pgbox"), img = $(".pv-pg");
    if (w && box && img && page < m.pages) {
      if (tall) { box.style.minHeight = tall + "px"; for (const ev of ["load", "error"]) img.addEventListener(ev, () => { box.style.minHeight = ""; }, {once: true}); }
      w.scrollTop = t; w.scrollLeft = l;
    }
    if (FV.el) fvShow(FV.i); return;
  }
  if (sheet && (m.kind === "sheet" || m.sheets)) {              // a spreadsheet: the same sheet tab and the same place on it (the sort and filter stay in PVX.view)
    PVX.m = m; PVX.sheet = Math.min(tab, (m.sheets || []).length - 1); pvBody();
    const w = $(".pv-sheet"); if (w) { w.scrollTop = top; w.scrollLeft = left; }
    return;
  }
  if (m.kind === was) { const at = $(".pv-md")?.scrollTop; PVX.m = m; pvBody(); if (at) $(".pv-md").scrollTop = at; }      // a note or a picture: drawn again
}
// Back in the window: a file saved in its own program meanwhile is read again, where the reader is. Only its time and size are asked for, so nothing
// is drawn when it is the same one. Half written, or away for a moment while it is saved: looked at again. (A web page and the editor look by themselves.)
async function pvLook(tries = 0) {
  const {id, root, path, m} = PVX;
  if (!PVX.open || document.hidden || PVX.snippet || !path || PVX.looking || /^(editor|html|folder)$/.test(m?.kind) || $("#pvStage > .pv-note.busy")) return;
  clearTimeout(PVX.lookT); PVX.looking = true;
  let s; try { s = await api(`/api/fs/stat?${pvQuery(root, path)}`); } catch (e) { return; } finally { PVX.looking = false; }
  const now = s.gone ? "gone" : `${s.mtime_ns} ${s.size}`;
  if (id !== PVX.id || PVX.m !== m || (m ? !s.gone && Math.abs(s.mtime_ns / 1e9 - m.mtime) < 1e-4 && s.size === m.size : PVX.seen === now)) return;
  const anew = async () => { const o = PVX.opener; PVX.seen = now; PVX.backNext = PVX.back; await openPreview(root, path, true); PVX.opener = o; };
  if (!m || !/^(pages|sheet|md|image)$/.test(m.kind)) return anew();      // it could not be shown, and is another one now
  if (!s.gone) await pvRefresh(root, [path]);
  if (id !== PVX.id || PVX.m !== m) return;
  if (tries < 4) { PVX.lookT = setTimeout(() => { if (id === PVX.id) pvLook(tries + 1); }, 1000); return; }
  try { const r = await api(`/api/preview?${pvQuery(root, path)}`); if (r.state !== "working" && id === PVX.id && PVX.m === m) await anew(); }
  catch (e) {
    if (id !== PVX.id || PVX.m !== m || e.down) return;
    pvFree(); fvClose(); if (typeof dvFree === "function") dvFree();
    PVX.m = null; PVX.seen = now; $("#pvTabs").hidden = $("#pvStrip").hidden = true;
    if (pvIsGone(e)) pvGone(root, path, e.message); else pvNote(errWords(e.message));
  }
}
addEventListener("focus", () => pvLook()); document.addEventListener("visibilitychange", () => pvLook());
// Code from a reply (no file): html or svg, shown the same way.
async function openPreviewCode(lang, code) {
  if (typeof edGuard === "function" && !await edGuard()) return;
  PVX.root = ""; PVX.path = ""; PVX.snippet = code;
  pvShell(T(lang === "svg" ? "preview.svg_preview" : "preview.html_preview"), lang.toUpperCase(), null);
  PVX.m = {kind: lang === "svg" ? "image" : "html", ext: lang, name: "snippet", text: code, state: "ready", snippet: true};
  pvBody();
}

function pvBody() {
  const m = PVX.m, st = $("#pvStage"), id = PVX.id;
  if (!m) return;
  $("#pvTabs").hidden = true; $("#pvStrip").hidden = true;
  const textual = m.kind === "html" || (m.kind === "md" && !m.read) || (m.kind === "image" && m.snippet);
  $("#pvSeg").hidden = !textual;
  const alt = $("#pvAlt"), editable = !m.snippet && /^(html?|svg|csv|tsv)$/.test(m.ext || "");   // these open as a preview; Edit shows their text
  alt.hidden = !editable; alt.textContent = T("preview.edit"); alt.onclick = () => edLoad(PVX.root, PVX.path, PVX.id, "src");
  if (textual) { $$("#pvSeg button").forEach(b => b.setAttribute("aria-pressed", String((b.dataset.v === "code") === PVX.code))); $("#pvSeg [data-v=code]").textContent = T(m.kind === "md" ? "preview.source" : "preview.code"); }
  st.innerHTML = "";
  if (m.state === "error") return pvNote(m.error);         // LibreOffice could not draw it, or is not there: the server's own reason
  if (m.kind === "pages") return pvPages(m);
  if (m.kind === "sheet" || m.sheets) return pvSheets(m);
  if (m.kind === "html") {
    if (PVX.code) return pvCode(m.text);
    const f = document.createElement("iframe");
    f.className = "pv-frame"; f.title = m.name || T("preview.html_preview");
    f.setAttribute("sandbox", "allow-scripts allow-forms");   // scripts and forms work (a sign-up form can be tried); never allow-same-origin with scripts; no popups, no top navigation
    st.appendChild(f);
    if (!m.snippet) return pvSiteOpen(f);
    // The page keeps the HTML on the server and frames the address it gets back: a frame made from srcdoc would take
    // on this page's security policy, which allows no inline script, and the preview's own scripts would stop.
    post("/api/preview/frame", {html: m.text}).then(r => { if (id === PVX.id && f.isConnected) f.src = r.url; }, () => { f.srcdoc = m.text; });
    return;
  }
  if (m.kind === "md") {
    if (PVX.code && !m.read) return pvCode(m.text);
    st.innerHTML = `<div class="pv-md md"></div>`; $(".pv-md", st).innerHTML = md(m.text); return;
  }
  if (m.kind === "image") {
    if (m.snippet && PVX.code) return pvCode(m.text);
    const wrap = document.createElement("div"); wrap.className = "pv-img"; st.appendChild(wrap);
    const show = blob => {
      if (id !== PVX.id) return;
      const url = URL.createObjectURL(blob); PVX.urls.push(url);
      const img = new Image(); img.alt = m.name || T("preview.image"); img.src = url; img.onerror = () => { if (id === PVX.id) pvNote(T("preview.image_not_drawn")); };
      wrap.appendChild(img);
    };
    if (m.snippet) { show(new Blob([m.text], {type: "image/svg+xml"})); return; }
    pvNote(T("preview.loading_image"), true);
    fetch(`/raw?t=${encodeURIComponent(MP.token)}&${pvQuery(PVX.root, PVX.path)}`).then(async r => {
      if (!r.ok) { let m = ""; try { m = SAID(await r.json()).error || ""; } catch (e) { /* not JSON */ } throw new Error(m ? errWords(m) : T("preview.image_not_read")); }
      const b = await r.blob(); if (id !== PVX.id) return;
      st.innerHTML = ""; st.appendChild(wrap);
      show(m.ext === "svg" ? new Blob([b], {type: "image/svg+xml"}) : b);
    }).catch(e => id === PVX.id && pvNote(e.message));
    return;
  }
  if (m.kind === "text") return pvCode(m.text);
  if (m.kind === "audio" || m.kind === "video") {           // B3: played straight from /raw; the file manager is one button away
    const wrap = document.createElement("div"); wrap.className = "pv-img pv-media";
    const el = document.createElement(m.kind); el.controls = true; el.preload = "metadata";
    el.setAttribute("aria-label", m.name || m.kind);
    el.src = `/raw?t=${encodeURIComponent(MP.token)}&${pvQuery(PVX.root, PVX.path)}`;
    el.onerror = () => { if (id === PVX.id) { const n = document.createElement("div"); n.className = "pv-more"; n.textContent = T("preview.not_played"); wrap.appendChild(n); } };
    wrap.appendChild(el);
    const b = document.createElement("button"); b.type = "button"; b.className = "btn"; b.textContent = T("file.show_in_folder");
    b.setAttribute("data-reveal", "1"); b.onclick = () => edReveal(PVX.root, PVX.path);
    wrap.appendChild(b); st.appendChild(wrap); return;
  }
  if (m.files) return bdZipList(m, PVX.path);
  pvNote(m.note ? errWords(m.note) : T("preview.no_kind"));
}
// A web page from a file: the server gives the frame the page's own folder (ui/preview_site.py), so its stylesheets,
// scripts, pictures and links work. While it is open, the server is asked whether a file the page uses has changed.
// Each page of the site says its address when it opens. Only the preview's own frame counts, not a frame inside its page, and
// only an address of this site.
addEventListener("message", e => {
  const s = PVX.site, at = e.data && e.data.mpPage;
  if (typeof at !== "string" || !pvSiteOn(s) || !at.startsWith(`/preview-frame/${s.key}/`) || e.source !== $("#pvStage .pv-frame")?.contentWindow) return;
  const u = new URL(at, location.href);                         // not one that climbs out with ..
  if (u.pathname + u.search === at) s.url = at;
});
const pvSiteOn = s => !!s && s.id === PVX.id && !!PVX.m && PVX.m.kind === "html";      // still the page on screen (Edit puts the editor there)
async function pvSiteOpen(f) {
  const id = PVX.id;
  try {
    if (!PVX.site || PVX.site.id !== id) {
      const r = await post("/api/preview/site", {root: PVX.root, path: PVX.path});
      if (id !== PVX.id) return;
      const s = PVX.site = {id, key: r.id, url: r.url};
      s.timer = setInterval(() => { if (!pvSiteOn(s)) clearInterval(s.timer); else if (!document.hidden) pvSiteCheck(s); }, 2000);
    }
    if (f.isConnected) f.src = PVX.site.url;
  } catch (e) { if (id === PVX.id && f.isConnected) pvNote(e.message); }
}
async function pvSiteCheck(s) {
  let r; try { r = await api(`/api/preview/site?id=${encodeURIComponent(s.key)}&page=${encodeURIComponent(s.url)}`); } catch (e) { return; }
  if (!pvSiteOn(s)) return;
  pvSiteKept(r.changed ? [] : r.kept);
  if (!r.changed) return;
  const f = $("#pvStage .pv-frame"); if (f) f.src = s.url;
  let m; try { m = await api(`/api/preview?${pvQuery(PVX.root, PVX.path)}&fresh=${Date.now()}`); } catch (e) { return; }
  if (!pvSiteOn(s)) return;
  PVX.m = m;                                                    // the text under Code
  if (m.kind !== "html") return pvBody();
  const c = PVX.code && $("#pvStage .pv-code"); if (c && c.textContent !== m.text) c.textContent = m.text;
}
// Files with a password or a key inside do not reach the page: without a word the page only looked broken.
function pvSiteKept(names) {
  const f = $("#pvStage .pv-frame"), was = $("#pvStage .pv-more");
  if (!f || !names.length) return was?.remove();
  const el = was || f.parentNode.appendChild(Object.assign(document.createElement("div"), {className: "pv-more"}));
  const text = T("preview.site_kept", {names: names.slice(0, 3).map(n => ltr(n)).join(", ") + (names.length > 3 ? " …" : "")});
  if (el.textContent !== text) el.textContent = text;
}
function pvCode(text) {
  const pre = document.createElement("pre"); pre.className = "pv-code"; pre.tabIndex = 0; pre.textContent = text;
  $("#pvStage").innerHTML = ""; $("#pvStage").appendChild(pre);
}

// ---- pages (decks, documents, PDFs)
// The words of a slide or a page (ui/page_words.py), for a screen reader: the picture's name says its title, and the text
// follows it out of sight. File text is only ever set with textContent.
const pvPageName = (i, deck) => { const n = PVX.m?.pages || 0, title = PVX.m?.words?.[i]?.title;
  return !deck ? T("preview.page_of", {n: i + 1, total: n}) : title ? T("preview.slide_titled", {n: i + 1, title}) : T("preview.slide", {n: i + 1}); };
function pvSayPage(box, img, i, deck) {
  img.alt = pvPageName(i, deck);
  let w = $(".pv-words", box); if (!w) { w = document.createElement("div"); w.className = "sr pv-words"; img.after(w); }
  w.replaceChildren(...String(PVX.m?.words?.[i]?.text || "").split("\n").filter(Boolean).map(x => { const p = document.createElement("p"); p.dir = "auto"; p.textContent = x; return p; }));
}
function pvPages(m, at = 0) {
  const n = m.pages || 0, st = $("#pvStage");
  if (!n) return pvNote(T("read.no_pages"));
  const deck = PV_GROUPS[0][0].test(m.ext), name = String(PVX.path || m.name || "").split("/").pop();
  if (deck) { $("#pvType").textContent = n === 1 ? T("preview.deck_slide") : T("preview.deck_slides", {n}); return dvOpen(m); }   // the slides, one under the other (deckview.js)
  st.innerHTML = `<div class="dv pv-doc"><div class="dv-main"><div class="pv-pagewrap" tabindex="0" role="region"><div class="pv-pgbox"><img class="pv-pg" alt="" title="${T("preview.full")}"></div></div></div></div>${m.total > n ? `<div class="pv-more">${esc(T("read.first_pages", {n, total: m.total}))}</div>` : ""}`;
  $(".pv-pagewrap", st).setAttribute("aria-label", T("preview.pages_region", {name}));
  const img = $(".pv-pg", st);
  img.onload = img.onerror = () => img.classList.remove("loading");
  img.ondblclick = () => fvOpen(PVX.page);
  // the same small bar as a deck's: which page, and the zoom
  const {hud, prev, next, count, out, into, fit} = dvHud("page");
  prev.id = "pvPrev"; next.id = "pvNext"; count.id = "pvCount";
  prev.onclick = () => pvGo(PVX.page - 1); next.onclick = () => pvGo(PVX.page + 1);
  out.onclick = () => pvZoom(-1); into.onclick = () => pvZoom(1); fit.onclick = () => pvZoom(0);
  $(".dv-main", st).appendChild(hud);
  PVX.zoom = DV_ZOOMS.includes(Number(store("pvz"))) ? Number(store("pvz")) : 1; pvZoomDraw();
  const strip = $("#pvStrip"), th = $("#pvThumbs"); strip.hidden = n < 4; th.innerHTML = "";      // up to three pages, the two arrows are enough
  for (let i = 0; i < n && n > 3; i++) {
    const b = document.createElement("button"); b.className = "pv-th"; b.dataset.i = i; b.setAttribute("aria-label", T("preview.page", {n: i + 1}));
    const im = new Image(); im.loading = "lazy"; im.alt = ""; im.src = pvPage(PVX.root, PVX.path, i, 200, m.mtime);
    b.appendChild(im); const s = document.createElement("span"); s.textContent = i + 1; b.appendChild(s);
    b.onclick = () => pvGo(i); th.appendChild(b);
  }
  pvGo(at); figPages();
}
function pvGo(i) {
  const m = PVX.m; if (!m || m.kind !== "pages") return;
  if (DV.on) return dvGo(i);
  const n = m.pages; i = Math.max(0, Math.min(n - 1, i)); PVX.page = i;
  const img = $("#pvStage .pv-pg"); if (!img) return;
  const src = pvPage(PVX.root, PVX.path, i, 1600, m.mtime);
  if (img.getAttribute("src") !== src) { img.classList.add("loading"); img.src = src; $("#pvStage .pv-pagewrap").scrollTop = 0; }
  pvSayPage(img.parentElement, img, i, false); figSpots(img.parentElement, i);
  $$("#pvThumbs .pv-th").forEach(b => { const on = +b.dataset.i === i; b.classList.toggle("on", on); b.setAttribute("aria-current", on ? "true" : "false"); if (on) b.scrollIntoView({block: "nearest", inline: "center"}); });
  $("#pvPrev").disabled = i === 0; $("#pvNext").disabled = i === n - 1;
  $("#pvCount").textContent = `${i + 1} / ${n}`;
}
function pvZoom(d) {
  const at = DV_ZOOMS.indexOf(PVX.zoom), z = d === 0 ? 1 : DV_ZOOMS[Math.max(0, Math.min(DV_ZOOMS.length - 1, at + d))], w = $(".pv-pagewrap");
  if (z === PVX.zoom || !w) return;
  const y = (w.scrollTop + w.clientHeight / 2) / w.scrollHeight;      // the line in the middle stays in the middle
  PVX.zoom = z; store("pvz", String(z)); pvZoomDraw();
  w.scrollTop = y * w.scrollHeight - w.clientHeight / 2; w.scrollLeft = (w.scrollWidth - w.clientWidth) / 2 * (document.documentElement.dir === "rtl" ? -1 : 1);
}
const pvZoomDraw = () => dvZoomMarks($(".pv-doc"), PVX.zoom);

// ---- sheets (tables are built with textContent: file text is never HTML)
function pvSheets(m) {
  const sheets = m.sheets || [], st = $("#pvStage"), tabs = $("#pvTabs");
  if (!sheets.length) return pvNote(T("preview.file_empty"));
  sheets.forEach(SAID);
  tabs.hidden = sheets.length < 2;
  if (sheets.length > 1) {
    tabs.innerHTML = "";
    sheets.forEach((s, i) => { const b = document.createElement("button"); b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(i === PVX.sheet)); b.textContent = s.hidden ? T("preview.sheet_hidden", {name: s.name}) : s.name; b.dir = "auto"; b.title = s.hidden ? T("preview.sheet_hidden_tip", {name: s.name}) : s.name; if (s.hidden) b.classList.add("pv-hid"); b.onclick = () => { PVX.sheet = i; pvSheets(m); }; tabs.appendChild(b); });
  }
  const s = sheets[Math.min(PVX.sheet, sheets.length - 1)];
  st.innerHTML = "";
  if (!s.rows.length) return pvNote(T("preview.sheet_empty"));
  const key = PVX.path + "#" + PVX.sheet;
  if (!PVX.view || PVX.view.key !== key) PVX.view = {key, col: -1, dir: 0, q: ""};
  const V = PVX.view;
  // numbers as the cell's format shows them: 1,234  -1,234.50  (1,234)  $1,234  3.1%
  const isNum = v => v !== "" && /^\(?-?[$\u20ac\u00a3\u00a5]?-?[\d,]*\.?\d+%?\)?$/.test(String(v).trim());
  const num = v => { const t = String(v).trim(), n = parseFloat(t.replace(/[^\d.-]/g, "")); return /^\(.*\)$/.test(t) ? -n : n; };
  const days = s.days || {}, by = (r, c) => days[r + ":" + c] ?? s.rows[r][c] ?? "";     // a date sorts by its day, however it is shown
  const fx = s.formulas || {}, unc = new Set(s.uncalc || []);
  // a first row of labels stays on top when sorting or filtering
  const headRow = s.rows.length > 1 && s.rows[0].some(v => v !== "") && s.rows[0].every(v => v === "" || !isNum(v));
  const bar = document.createElement("div"); bar.className = "pv-tools";
  const q = document.createElement("input"); q.type = "search"; q.className = "pv-filter"; q.placeholder = T("preview.filter");
  q.setAttribute("aria-label", T("preview.filter")); q.value = V.q;
  const count = document.createElement("span"); count.className = "pv-count";
  bar.append(q, count);
  const fbar = document.createElement("div"); fbar.className = "pv-fxbar"; fbar.setAttribute("aria-live", "polite");
  const wrap = document.createElement("div"); wrap.className = "pv-sheet"; wrap.tabIndex = -1; wrap.dir = s.rtl ? "rtl" : "ltr";   // the sheet's own direction, not the app's
  const t = document.createElement("table"), tb = document.createElement("tbody"), rtl = !!s.rtl;
  t.setAttribute("role", "grid"); t.tabIndex = 0; t.setAttribute("aria-label", T("preview.sheet_named", {name: s.name}));
  const colName = i => { let n = "", k = i + 1; while (k > 0) { n = String.fromCharCode(65 + (k - 1) % 26) + n; k = Math.floor((k - 1) / 26); } return n; };
  const head = document.createElement("thead"), hr = document.createElement("tr");
  hr.appendChild(document.createElement("th")).className = "rn";
  const ths = [], grips = [];
  if (!V.w) V.w = {};
  for (let c = 0; c < s.cols; c++) {
    const th = document.createElement("th"); th.className = "sortable"; th.dataset.r = -1; th.dataset.c = c;
    th.title = T("preview.sort"); th.setAttribute("aria-label", T("preview.column", {name: colName(c)})); ths.push(th); hr.appendChild(th);
    const grip = document.createElement("span"); grip.className = "pv-grip"; grip.title = T("preview.widen"); grip.setAttribute("aria-hidden", "true"); grips.push(grip);
    grip.onclick = e => e.stopPropagation();
    grip.onpointerdown = e => { e.preventDefault(); e.stopPropagation();
      const x0 = e.clientX, w0 = th.getBoundingClientRect().width; grip.setPointerCapture(e.pointerId);
      const mv = ev => { V.w[c] = Math.max(48, Math.round(w0 + (ev.clientX - x0) * (rtl ? -1 : 1))); pvSetWidths(t, V, s.cols); };
      const up = () => { grip.removeEventListener("pointermove", mv); grip.removeEventListener("pointerup", up); };
      grip.addEventListener("pointermove", mv); grip.addEventListener("pointerup", up); };
    grip.ondblclick = e => { e.stopPropagation(); V.w[c] = Math.min(480, Math.ceil((t._pvNat || [])[c] || 0)) || undefined; if (!V.w[c]) delete V.w[c]; pvSetWidths(t, V, s.cols); };
    const go = () => { if (V.col !== c) { V.col = c; V.dir = 1; } else { V.dir = V.dir === 1 ? -1 : V.dir === -1 ? 0 : 1; } draw(); };
    th.onclick = go;
  }
  head.appendChild(hr); t.appendChild(head);
  // One cell is the selected one: a click picks it, and with the sheet focused the arrows move it. A sort or a filter keeps it.
  const cellOf = (ri, ci) => ri < 0 ? ths[ci] : tb.querySelector(`td[data-r="${ri}"][data-c="${ci}"]`);
  const mark = () => {
    t.querySelectorAll(".pv-at").forEach(x => { x.classList.remove("pv-at"); x.removeAttribute("aria-selected"); x.removeAttribute("id"); });
    const at = V.sel && cellOf(...V.sel);
    if (!at) return t.removeAttribute("aria-activedescendant");
    at.classList.add("pv-at"); at.setAttribute("aria-selected", "true"); at.id = `pvc_${V.sel[0] + 1}_${V.sel[1]}`; t.setAttribute("aria-activedescendant", at.id);
    return at;
  };
  const pick = (ri, ci) => { V.sel = [ri, ci]; mark(); say(); };
  const draw = () => {
    ths.forEach((th, c) => { const on = V.col === c && V.dir; th.textContent = colName(c) + (on ? (V.dir === 1 ? " \u25b2" : " \u25bc") : ""); th.appendChild(grips[c]);
      th.setAttribute("aria-sort", on ? (V.dir === 1 ? "ascending" : "descending") : "none"); });
    let idx = s.rows.map((_, i) => i).filter(i => !(headRow && i === 0));
    const needle = V.q.trim().toLowerCase();
    if (needle) idx = idx.filter(i => s.rows[i].some(v => String(v).toLowerCase().includes(needle)));
    if (V.col >= 0 && V.dir) {
      const c = V.col;
      idx.sort((a, b) => { const x = by(a, c), y = by(b, c);
        if (x === "" || y === "") return x === y ? a - b : x === "" ? 1 : -1;                       // blanks last
        const r = isNum(x) && isNum(y) ? num(x) - num(y) : String(x).localeCompare(String(y), undefined, {numeric: true, sensitivity: "base"});
        return (r * V.dir) || a - b; });
    }
    if (headRow) idx.unshift(0);
    tb.innerHTML = "";
    idx.forEach(ri => {
      const r = s.rows[ri];
      const tr = document.createElement("tr"); if (headRow && ri === 0) tr.className = "hd";
      const rn = document.createElement("th"); rn.className = "rn"; rn.textContent = ri + 1; tr.appendChild(rn);
      r.forEach((v, ci) => { const td = document.createElement("td"); td.textContent = v; if (isNum(v) || days[ri + ":" + ci]) td.className = "num"; else td.dir = "auto";
        td.dataset.r = ri; td.dataset.c = ci;
        const f = fx[ri + ":" + ci];
        if (unc.has(ri + ":" + ci)) { td.classList.add("unc"); td.title = T("preview.not_worked_out"); }
        else if (f) { td.title = f; td.classList.add("fx"); } else if (String(v).length > 12) td.title = v;
        tr.appendChild(td); });
      // Words with only empty cells to their right run on over them, as in Excel: a sheet's title is read whole.
      const last = r.reduce((n, v, i) => v !== "" ? i : n, -1), td = tr.children[last + 1];
      if (td && last < s.cols - 1 && !isNum(r[last]) && td.tagName === "TD" && !unc.has(ri + ":" + last)) {
        const sp = document.createElement("span"); sp.textContent = r[last]; sp.dir = "auto"; td.removeAttribute("dir"); td.replaceChildren(sp); td.classList.add("spill"); td.dataset.c0 = last; tr.classList.add("run"); }
      tb.appendChild(tr);
    });
    const shown = idx.length - (headRow ? 1 : 0), all = s.rows.length - (headRow ? 1 : 0);
    count.textContent = needle ? T("preview.rows_of", {n: shown, total: all}) : "";
    if (t._pvBase) pvSetWidths(t, V, s.cols);
    mark();
  };
  const say = () => {                                              // the formula bar: "C2: =C2*D2+E2 = 12,582"
    fbar.removeAttribute("dir");
    if (!V.sel || V.sel[0] < 0) { fbar.textContent = V.sel ? T("preview.column", {name: colName(V.sel[1])}) : T("preview.click_cell"); fbar.classList.add("idle"); return; }
    fbar.dir = "ltr";                                              // an address and a formula, in any language
    const [ri, ci] = V.sel, addr = colName(ci) + (ri + 1), v = (s.rows[ri] || [])[ci] ?? "", f = fx[ri + ":" + ci];
    fbar.classList.remove("idle");
    fbar.textContent = unc.has(ri + ":" + ci) ? `${addr}: ${f || ""}  ${T("preview.not_worked_out_short")}` : f ? `${addr}: ${f} = ${v === "" ? T("preview.cell_empty") : v}` : `${addr}: ${v === "" ? T("preview.cell_empty") : v}`;
  };
  tb.onclick = e => { const td = e.target.closest("td"); if (td) pick(+td.dataset.r, +td.dataset.c); };
  t.onfocus = () => { if (!mark() && t.matches(":focus-visible")) pick(+(tb.querySelector("td")?.dataset.r ?? -1), 0); };   // Tab lands on a cell that shows it
  t.onkeydown = e => {
    if (e.altKey || (e.metaKey && !/^(Home|End|Arrow)/.test(e.key))) return;
    const k = pvKeyName(e), far = e.ctrlKey || e.metaKey, rows = [-1, ...[...tb.children].map(tr => +tr.children[1]?.dataset.r)], last = s.cols - 1;
    let [ri, ci] = V.sel || [rows[1] ?? -1, 0], n = Math.max(0, rows.indexOf(ri));
    const page = Math.max(1, Math.floor(wrap.clientHeight / 30) - 2);
    if (k === "ArrowDown") n = far ? rows.length - 1 : n + 1; else if (k === "ArrowUp") n = far ? 0 : n - 1;
    else if (k === "ArrowRight") ci = far ? last : ci + 1; else if (k === "ArrowLeft") ci = far ? 0 : ci - 1;
    else if (k === "PageDown") n += page; else if (k === "PageUp") n -= page;
    else if (k === "Home") { ci = 0; if (far) n = Math.min(1, rows.length - 1); } else if (k === "End") { ci = last; if (far) n = rows.length - 1; }
    else if ((k === "Enter" || k === " ") && ri < 0) { e.preventDefault(); ths[ci].click(); return; }
    else return;
    e.preventDefault(); e.stopPropagation();
    pick(rows[Math.max(0, Math.min(rows.length - 1, n))], Math.max(0, Math.min(last, ci))); reach();
  };
  const reach = () => {
    const at = cellOf(...V.sel); if (!at) return;                 // kept in view, clear of the headings that stay on top and beside
    const a = at.getBoundingClientRect(), w = wrap.getBoundingClientRect(), top = w.top + head.offsetHeight, side = hr.firstChild.offsetWidth;
    const lo = w.left + (rtl ? 0 : side), hi = w.left + wrap.clientWidth - (rtl ? side : 0);
    if (V.sel[0] >= 0) { if (a.top < top) wrap.scrollTop += a.top - top; else if (a.bottom > w.top + wrap.clientHeight) wrap.scrollTop += a.bottom - w.top - wrap.clientHeight; }
    if (a.left < lo) wrap.scrollLeft += a.left - lo; else if (a.right > hi) wrap.scrollLeft += Math.min(a.right - hi, a.left - lo);
  };
  say();
  let qt = 0;
  q.oninput = () => { clearTimeout(qt); qt = setTimeout(() => { V.q = q.value; draw(); }, 120); };
  draw();
  const grid = document.createElement("div"); grid.className = "pv-grid"; grid.appendChild(wrap);
  t.appendChild(tb); wrap.appendChild(t); st.append(bar, fbar, grid);
  // The sheet's charts, under its rows: a budget "with a chart" opened with none in it, and was taken for wrong.
  if (s.charts?.length) {
    const box = document.createElement("div"); box.className = "pv-charts"; wrap.appendChild(box);
    s.charts.forEach(n => { const im = new Image(); im.alt = T("preview.chart_on", {name: s.name}); im.onerror = () => im.remove();
      im.src = `/api/preview?${pvQuery(PVX.root, PVX.path)}&chart=${n}&v=${m.mtime || 0}&t=${encodeURIComponent(MP.token)}`; box.appendChild(im); });
  }
  pvFitCols(wrap, t, s.cols, V);
  if (PVX.cell) {                                               // opened on one cell (figure.js)
    const [, L, r] = /^([A-Z]+)(\d+)$/.exec(PVX.cell.cell) || [], c = [...(L || "")].reduce((n, x) => n * 26 + x.charCodeAt(0) - 64, 0) - 1; PVX.cell = null;
    pick(r - 1, c); if (cellOf(r - 1, c)) { reach(); t.focus({preventScroll: true}); } else { V.sel = null; say(); toast(T("fig.far")); }
  }
  // More columns past the edge: a soft shade on that side says so (a scroll bar shows only while it moves)
  const edge = () => grid.classList.toggle("more", wrap.scrollWidth - wrap.clientWidth - Math.abs(wrap.scrollLeft) > 8);
  wrap.addEventListener("scroll", edge, {passive: true}); new ResizeObserver(edge).observe(wrap); new ResizeObserver(edge).observe(t);
  const notes = [s.more && SAY([["read.first_rows", {n: s.rows.length}]]), s.wide && T("read.first_columns", {n: 50})].filter(Boolean).join(" ");
  if (notes) st.insertAdjacentHTML("beforeend", `<div class="pv-more">${esc(notes)}${pvOfficeApp(PVX.path) ? " " + T("preview.rest_in_excel") : ""}</div>`);
}

// Column widths: each column is as wide as its content (up to 280 px) while the sheet fits the pane; a sheet too wide for
// the pane gives the widest columns back first, words not under 72 px and a number never cut. A column the user dragged wider (the grip on its heading)
// keeps that width, and a double-click on the grip fits it to its content, so "Comp..." is one drag away from "Comparable Company".
// Cut text ends in an ellipsis and shows in full on hover. Measured once per sheet; a resize of the pane fits it again.
function pvSetWidths(t, V, cols) {
  const cg = t.querySelector("colgroup"); if (!cg) return;
  const ws = (t._pvBase || []).map((w, i) => (i > 0 && V.w && V.w[i - 1]) ? V.w[i - 1] : w);
  cg.replaceChildren(...ws.map(w => { const c = document.createElement("col"); c.style.width = w + "px"; return c; }));
  t.style.tableLayout = "fixed"; t.style.width = ws.reduce((a, w) => a + w, 0) + "px";
  t.querySelectorAll("td.spill").forEach(td => { td.firstElementChild.style.maxWidth = ws.slice(+td.dataset.c0 + 1).reduce((a, w) => a + w, 0) - 16 + "px"; });
}
function pvFitCols(wrap, t, cols, V) {
  if (!cols) return;
  const ths = [...t.querySelectorAll("thead th")];
  const nat = ths.slice(1).map(th => th.getBoundingClientRect().width), rn = ths[0]?.getBoundingClientRect().width || 0;
  if (!nat.length || nat.some(w => !w)) return;
  const FLOOR = 72, WHOLE = 200, CAP = 280, PAD = 17;       // words up to WHOLE wide are never cut: the sheet scrolls instead
  // What is written takes this much, as drawn: numbers are never cut, and the spare room of a table stretched over the
  // pane goes before any word is cut.
  const nums = nat.map(() => 0), words = nat.map(() => 0), pen = document.createRange();
  t.querySelectorAll("tbody td:not(.spill)").forEach(td => {
    if (!td.textContent) return;
    pen.selectNodeContents(td);
    const c = +td.dataset.c, w = pen.getBoundingClientRect().width + PAD + 1;
    words[c] = Math.max(words[c], w); if (td.classList.contains("num")) nums[c] = Math.max(nums[c], w);
  });
  const fit = () => {
    const room = wrap.clientWidth - rn - 1;
    if (room <= 0) return;
    const at = less => {                                     // widths and the least each column can do with, with that much less space in a cell
      const z = x => x ? Math.ceil(x - less) : 0;
      return {w: nat.map((x, i) => Math.max(FLOOR, Math.min(CAP, z(x)), z(nums[i]))), low: nat.map((x, i) => Math.max(z(nums[i]), Math.min(Math.max(FLOOR, Math.min(WHOLE, z(words[i]))), z(x))))};
    };
    const sum = l => l.reduce((a, x) => a + x, 0), need = less => sum(words.map(x => Math.ceil(x - less)));
    // a sheet a little too wide fits with less space in its cells: 8, then 4, then 2 px beside the words
    const less = [0, 8, 12].find(l => need(l) <= room) ?? (sum(at(0).low) > room && sum(at(8).low) <= room ? 8 : 0);
    const {w, low} = at(less);
    t.style.setProperty("--cell", (16 - less) / 2 + "px");
    let over = sum(w) - room;                                // too wide for the pane: empty room goes first, then the widest columns give way
    for (const least of [words.map((x, i) => Math.max(low[i], Math.ceil(x - less))), low])
      while (over > 0) { let k = -1; w.forEach((x, i) => { if (x > least[i] && (k < 0 || x > w[k])) k = i; }); if (k < 0) break; w[k]--; over--; }
    t._pvBase = [Math.ceil(rn), ...w]; t._pvNat = nat;
    if (!t.querySelector("colgroup")) t.prepend(document.createElement("colgroup"));
    pvSetWidths(t, V || {}, cols);
  };
  fit();
  if (typeof ResizeObserver === "function") {
    let last = wrap.clientWidth;
    const ro = new ResizeObserver(() => { if (!wrap.isConnected) return ro.disconnect(); if (wrap.clientWidth !== last) { last = wrap.clientWidth; fit(); } });
    ro.observe(wrap);
  }
}

// ---- cards under a reply
const PV_CARD_RX = /\.(pptx?|pptm|ppsx|odp|docx?|odt|rtf|xlsx?|xlsm|ods|csv|tsv|pdf|html?|md|markdown|svg|png|jpe?g|gif|webp|hei[cf]|tiff?|zip)$/i;
// Workbooks too: the card asks for thumb=1, and the server draws the first sheet as a page (previews.meta).
const PV_THUMB_RX = /\.(pptx?|pptm|ppsx|odp|docx?|odt|rtf|pdf|xlsx|xlsm|xls|ods|hei[cf]|tiff?)$/i;
// One card per file for the turn, newest version (the thumbnail carries the file's modified time). Idempotent: called again
// when the turn's file list arrives (checkpoint), it fills the same row.
// A file an engine keeps for its build and checks (qa.json, slides.json, deck.provenance.json...), not the user's
// deliverable: left out of the cards and the "files changed" count (server side: workbench.is_build_file).
// A file in a "tmp" folder is a scratch copy of the work (new.pptx had a card beside the deck it was made for), unless the
// server sent it as a result: then the reply or the user named it.
const pvScratch = (cur, p) => { p = String(p || "").replace(/\\/g, "/"); return /^te?mp\//i.test(p) && !cur?.sent?.has(p); };
const pvBuildFile = p => { p = String(p || "").replace(/\\/g, "/"); return /\.provenance\.json$/i.test(p) || /(^|\/)meshpool outputs\/(.+\/)?[^/]+\.(json|jsonl|log|run|py)$/i.test(p); };
// The same picture in two formats (Maya, round 4: "Bouquet price chart.pdf" and "Bouquet price chart.png" were two cards):
// one card, shown by its picture, with the other format beside it. {main: path, alts: [paths]} per card, in order.
const PV_SAME_RX = /\.(png|jpe?g|gif|webp|svg|pdf)$/i;
function pvGroupFormats(paths) {
  const out = [], by = new Map();
  for (const p of paths) {
    const m = p.match(PV_SAME_RX), k = m ? p.slice(0, -m[0].length).toLowerCase() : null;
    const g = k !== null ? by.get(k) : null;
    if (g) { g.all.push(p); continue; }
    const n = {all: [p]}; out.push(n); if (k !== null) by.set(k, n);
  }
  return out.flatMap(g => {
    const main = g.all.find(p => PV_IMG_RX.test(p));
    return main ? [{main, alts: g.all.filter(p => p !== main)}] : g.all.map(p => ({main: p, alts: []}));
  });
}
/* M33 / M32: a turn that was asked for a spreadsheet or a slide must not end looking finished on some other file, or on
   none. Said once under the turn, in words, when the turn's files are known and none is the kind asked for. */
const PV_EXPECT = [
  {ask: /\b(dcf|discounted cash flow|excel|spreadsheet|workbook|\.xlsx)\b/i, have: /\.(xlsx|xlsm|xls)$/i, key: "turn.no_excel"},
  {ask: /\b(slides?|pitch deck|slide deck|presentation|\.pptx)\b|\bdeck\b/i, have: /\.(pptx|ppt)$/i, key: "turn.no_slide"},
];
// The request without the files it works from: "a deck from this workbook" asks for a deck only, and so does a deck asked
// for with a workbook attached. What is left asks for a file to be made.
const PV_SOURCE = (() => {
  const w = "(?:(?!(?:and|then|into|in|to|as|make|build|create|write|draft)\\b)[\\w'-]+\\s+)", kind = "[\\w.-]*(?:excel|spreadsheet|workbook|\\.xlsx|dcf|slides?|presentation|\\.pptx|deck)\\b";
  return new RegExp(`\\b(?:(?:from|based on|out of)\\s+${w}{0,4}?|(?:using|with|in|of)\\s+(?:the|this|that|these|those|my|our|attached)\\s+${w}{0,3}?|(?:this|that|these|those|attached|uploaded)\\s+${w}{0,2}?`
    + `|(?:summari[sz]e|read|analy[sz]e|review|explain|check|compare|turn|convert|open|look at)\\s+${w}{0,3}?)${kind}`, "gi");
})();
// `there`: files that are there already. Their names say nothing about the kind of file wished for ("Make a PDF of Prices.xlsx").
const pvAskText = (s, there = []) => {
  const names = [...new Set(there.flatMap(p => [String(p), String(p).split(/[\\/]/).pop()]))].filter(Boolean).sort((a, z) => z.length - a.length);
  let text = splitAtt(s).text.normalize("NFC");
  for (const n of names) text = text.replace(new RegExp(n.normalize("NFC").replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), " . ");
  return text.replace(PV_SOURCE, " ");
};
// Attached, read, changed before or by this turn, or in the folder and named (`there`, workbench.own_changes). Not what this turn made.
const pvThere = (cur, t) => [...pvAttached(cur), ...(cur.read || []), ...(t?.there || []),
  ...(cur.view?.turns || []).flatMap(x => (x.changed || []).filter(c => x !== t || c.status !== "added").map(c => c.path))];
// What the chat had before this turn: sent with an earlier message, or made or changed by an earlier turn and not deleted since.
const pvHad = (cur, t) => {
  const now = splitAtt(cur.ask).files, had = new Set([...pvAttached(cur)].filter(p => !now.includes(p)));
  for (const x of [...(cur.view?.turns || [])].sort((a, z) => a.n - z.n)) if (t && x.n < t.n) for (const c of x.changed || []) had[c.status === "deleted" ? "delete" : "add"](c.path);
  return [...had];
};
// `paths` are the row's cards. A deck with its own result card and a file saved outside the chat's folder have their card
// elsewhere, and count as made. A reply that named such a file and has none (cur.lost) says so without a checkpoint, and
// then a deck the turn only read (cur.read) is not the one that was made.
function pvExpectNote(cur, foot, turn, paths) {
  let n = null;
  for (let e = foot.nextElementSibling; e && !e.classList.contains("turnfoot"); e = e.nextElementSibling) if (e.classList.contains("pvmiss")) { n = e; break; }
  const t = (cur.view?.turns || []).find(x => x.n === (turn ?? cur.turn));
  const lost = x => (cur.lost || []).some(p => x.have.test(p));
  const asked = pvAskText(cur.ask, pvThere(cur, t));
  const want = PV_EXPECT.find(x => x.ask.test(asked) && (t || lost(x)));       // only once the turn's files are known (its checkpoint)
  const made = [...paths.filter(p => !(want && lost(want) && (cur.read || []).includes(p))), ...(cur.xmade || []), ...(typeof deckResults010 === "function" ? deckResults010(foot) : [])];
  // "bring the slides in line with the model": the chat has its workbook, and the turn did change files. Only a chat without one, or a turn
  // that changed nothing, is told. A second workbook that was wished for and not made isn't noticed here: no fact tells the two apart.
  const has = want && !lost(want) && ((t?.changed || []).length || (cur.xmade || []).length) && pvHad(cur, t).some(p => want.have.test(p));
  const missing = want && !has && !made.some(p => want.have.test(p)) && (lost(want) || (cur.view?.state || "") !== "working");
  if (!missing || (t?.changed || []).some(c => c.status === "deleted")) { n?.remove(); return; }       // a reply that deleted files was not asked for a new one
  if (!n) { n = document.createElement("div"); n.className = "pvmiss note"; n.setAttribute("role", "status"); foot.after(n); }
  n.dataset.k = want.key; n.textContent = T(want.key);
}
// A reply's file cards: they belong to the answer, so they stand over its row of icons, with the large pictures under them.
function pvRowOf(foot) {
  for (let n = foot?.previousElementSibling; n?.matches(".pvcards, .pvbigs"); n = n.previousElementSibling) if (n.classList.contains("pvcards")) return n;
  return null;
}
function pvTurnCards(cur, foot, turn) {
  if (!foot || !cur) return;
  const root = typeof curRoot === "function" ? curRoot() : "";
  const seen = new Set(), base = String(root).replace(/\\/g, "/").replace(/\/+$/, "") + "/";
  const add = p => { p = String(p || "").replace(/\\/g, "/");
    if (base.length > 1 && p.startsWith(base)) p = p.slice(base.length);   // a full path inside the chat's folder is a file of this chat
    if (typeof deckHasResult010 === "function" && deckHasResult010(foot, p.split("/").pop())) return;     // a deck with its own result card: one card
    if (bdTheirs(cur, foot, p)) return;
    if (p && (PV_CARD_RX.test(p) || foot._nm?.has(p)) && !pvBuildFile(p) && !pvScratch(cur, p) && !p.startsWith("/") && !/^[A-Za-z]:/.test(p) && !p.split("/").some(x => x.startsWith("."))) seen.add(p); };
  // Drawn again later (a note, a picture that failed) the row keeps its own reply's files: the first reply showed the zip of the second.
  foot._ct ??= cur.turn; const now = foot._ct === cur.turn;
  if (now) { foot._tp = cur.tpaths || []; foot._nm = cur.named || null; }      // _nm: a calendar invite, a script the reply names
  foot._tp.forEach(add);
  const t = (cur.view?.turns || []).find(x => x.n === (turn ?? cur.turn));
  for (const c of t?.changed || []) if (c.status !== "deleted") add(c.path);
  // Always the same order, live and after a reload: a zip (its card says what is in it), the document, then pages and data, then pictures, each by name.
  const rank = p => /\.zip$/i.test(p) ? -1 : /\.(pptx?|docx?|xlsx?|pdf)$/i.test(p) ? 0 : /\.(png|jpe?g|gif|webp|svg)$/i.test(p) ? 2 : 1;
  const inOrder = [...seen].sort((a, z) => jobRank(cur, a) - jobRank(cur, z) || rank(a) - rank(z) || a.localeCompare(z, undefined, {numeric: true}));
  const pack = bdGroup(cur, foot, t, base, inOrder), {packs} = pack;         // a folder or a website is one card (bundle.js)
  const groups = pvGroupFormats(pack.rest), alts = new Map(groups.map(g => [g.main, g.alts]));
  const paths = groups.map(g => g.main);
  if (now) pvExpectNote(cur, foot, turn, inOrder);
  let row = pvRowOf(foot);                       // one turn, one row (Sara: the PDF card twice)
  const last = now && foot === cur.lastFoot, gone = last ? jobMissing(cur) : [];       // asked for and not made: a card in its place
  if (!(paths.length || packs.length || pack.all || gone.length) || !root) {      // code and settings have no card, but they are downloaded too
    if (row?.nextElementSibling?.classList.contains("pvbigs")) row.nextElementSibling.remove(); if (row) jobAbove(cur, row, false); row?.remove(); return; }
  if (!row) { row = document.createElement("div"); row.className = "pvcards"; foot.before(row); }
  row._redraw = () => { if (row.isConnected) pvTurnCards(cur, foot, turn); };   // a large picture that did not load: its card
  // A picture shown large in the reply is not also a card in the row under it (the chart was there twice).
  const bigs = pvBigImages(row, root, paths, cur.pics || {});
  const shown = paths.filter(p => !bigs.has(p)).slice(0, Math.max(0, 6 - packs.length)), key = shown.join("|") + "#" + [...bigs].join("|") + "#" + pack.key + "#" + jobKey(cur) + figKey(cur) + last;
  row.hidden = !(shown.length || packs.length || pack.all || gone.length);
  jobAbove(cur, row, last);
  if (row.dataset.k === key) return;
  row.dataset.k = key; row.dataset.root = root;
  // In a chat with its own folder, every file is in that folder, and a file you attached is a copy of yours there:
  // the card says so, so "I fixed Budget.xlsx" is not read as a change to your own file. Download gets it back.
  const own = !!cur.view?.scratch, att = pvAttached(cur);
  const cards = shown.map(p => { const ty = pvType(p), thumb = PV_THUMB_RX.test(p), img = /\.(png|jpe?g|gif|webp|svg)$/i.test(p), nm = p.split("/").pop(), app = pvOfficeApp(p), says = figOld(cur, p) ? [T("job.stale"), "stale"] : jobSays(jobFile(cur, p));
    const also = alts.get(p) || [], exts = [ty.ext, ...also.map(pvExt)].filter(Boolean);
    const where = own ? (att.has(p) || att.has(nm) ? T("file.copy_in_this_chat") : T("file.in_this_chat")) : "";
    return `<span class="pvwrap${app ? " office" : ""}"><button class="pvcard" data-pv="${esc(p)}" title="${esc(p)}"><span class="pvth${thumb ? " wait" : ""}"${app ? ` data-app="${app}"` : ""}>${img ? `<img alt="" loading="lazy" src="/raw?t=${encodeURIComponent(MP.token)}&${pvQuery(root, p)}&v=${pvImgVer()}">` : app ? `<span class="pvi">${pvOfficeLogo(app, 30)}</span>` : `<span class="pvi ${ty.ext && /^html?$/.test(ty.ext) ? "html" : ""}">${pvIcon(ty.ext)}</span>`}</span><span class="pvcm"><b title="${esc(nm)}">${esc(pvShortName(nm))}</b>${says ? `<small class="${says[1]}">${esc(says[0])}</small>` : `<small>${bdZipLabel(foot, p) || esc(ty.label) + (exts.length ? " · " + exts.map(x => "." + esc(x)).join(" and ") : "")}</small>`}${where ? `<small class="pvwhere">${esc(where)}</small>` : ""}</span></button>${bdDead(foot, p) ? "" : `<button class="iconbtn pvdl" data-pvdl="${esc(p)}" aria-label="${esc(T("file.download_named", {name: ltr(nm)}))}" data-tip="${T("file.download")}" data-tip-pos="above">${ICON.dl}</button>`}<button class="iconbtn pvshow" data-pvshow="${esc(p)}" aria-label="${esc(T("file.show_named", {name: ltr(nm)}))}" data-tip="${T("file.show_in_folder")}" data-tip-pos="above">${ICON.dir}</button>${also.map(a => `<button class="pvalt" data-pvdl="${esc(a)}" aria-label="Download ${esc(a.split("/").pop())}" data-tip="Download the ${esc(pvExt(a).toUpperCase())}" data-tip-pos="above">${esc(pvExt(a).toUpperCase())}</button>`).join("")}${app ? `<button type="button" class="pvnative" data-pvnative="${esc(p)}" aria-label="${esc(T("file.open_named_in", {name: ltr(nm), app: ltr(app)}))}">${pvOfficeLogo(app, 16)}<span>${T("file.open_in", {app: ltr(app)})}</span></button>` : ""}</span>`; });
  cards.splice(shown.filter(p => rank(p) <= 0).length, 0, ...packs.map(k => bdCard(k, own ? T("file.in_this_chat") : "")));      // after the documents
  const order = shown.map(p => jobRank(cur, p));
  for (const f of gone) { const mine = jobOf(cur).files.indexOf(f), at = order.findIndex(r => r > mine), i = at < 0 ? cards.length : at; cards.splice(i, 0, jobNoCard(f)); order.splice(i, 0, mine); }
  row.innerHTML = cards.join("")
    + (paths.length - bigs.size > shown.length ? `<span class="pvmore">+${paths.length - bigs.size - shown.length} more under Artifacts</span>` : "") + bdZipNotes(foot._bd?.zips, shown) + pack.all;
  $$(".pvcard", row).forEach(b => {
    // opening is delegated (the click listener below), so a card whose handlers were lost in a rebuild still opens
    if (PV_THUMB_RX.test(b.dataset.pv)) pvThumb(root, b.dataset.pv, $(".pvth", b));
  });
  $$("[data-pvdl]:not([data-bd])", row).forEach(b => b.onclick = e => { e.stopPropagation(); pvDownload(root, b.dataset.pvdl); });
  $$("[data-pvshow]", row).forEach(b => b.onclick = e => { e.stopPropagation(); post("/api/fs/reveal", {root, path: b.dataset.pvshow}).catch(err => toast(err.message || "Could not open the folder.")); });
  $$("[data-pvnative]", row).forEach(b => b.onclick = e => { e.stopPropagation(); pvOpenInOffice(root, b.dataset.pvnative, b); });
  pvOfficeNote(row, [...new Set(shown.map(pvOfficeApp).filter(Boolean))], () => { row.dataset.k = ""; row._redraw(); });
}
// A picture the turn made, shown large in the reply when the person asked to see it ("show me the chart here") or when
// pictures are all the turn made. The file card stays; the picture is capped at the column's width, loads lazily and
// opens the preview on a click. A picture the reply text already shows (linkFiles) is not drawn twice.
const PV_IMG_RX = /\.(png|jpe?g|gif|webp|svg)$/i;
const PV_BAD = new Set();       // root + "\n" + path of each large picture that did not load: shown as a file card instead
const PV_ASKED_RX = /\b(show|display|see|view|put|include|embed|attach|let me see)\b[^.?!]*\b(chat|here|inline|reply|below|me|this)\b|\b(in|into|inside) (the |this )?(chat|reply|conversation)\b|\bright here\b|\binline\b/i;
function pvBigImages(row, root, paths, pics) {       // pics: the ones make_image made, each with its own buttons (pictures.js)
  const old = row.nextElementSibling?.classList.contains("pvbigs") ? row.nextElementSibling : null;
  const imgs = paths.filter(p => PV_IMG_RX.test(p) && !PV_BAD.has(root + "\n" + p));
  let mu = row.previousElementSibling; while (mu && !mu.classList?.contains("msg-user")) mu = mu.previousElementSibling;
  const asked = mu && typeof userText === "function" ? PV_ASKED_RX.test(userText(mu)) : false;
  const main = imgs.length > 0 && imgs.length === paths.length;
  // A picture this turn's reply already shows, as a bare path (.rimg) or as ![alt](path) (.mdimg), is not drawn again.
  // Only this turn's replies count: an earlier reply that showed chart.png hid the new chart.png this turn saved.
  const named = new Set();
  for (let n = mu ? mu.nextElementSibling : row.parentElement?.firstElementChild; n && n !== row; n = n.nextElementSibling) {
    for (const i of $$(".rimg, img.mdimg", n)) { const p = i.dataset.p || i.getAttribute("alt"); named.add(p); if (pics[p]) picInReply(i, p); }
  }
  const rest = imgs.filter(p => !named.has(p)), made = rest.filter(p => pics[p]);
  const list = [...made, ...(asked || main ? rest.filter(p => !pics[p]).slice(0, 3) : [])];   // a made picture is what was asked for: always shown
  const big = new Set(imgs.filter(p => named.has(p)));                    // drawn large by the reply's own text
  if (!list.length) { if (old) old.remove(); return big; }
  list.forEach(p => big.add(p));
  const k = list.map(p => p + (pics[p] ? "*" : "")).join("|");
  if (old && old.dataset.k === k) return big;                             // already drawn: leave the loaded pictures alone
  const box = old || document.createElement("div"); box.className = "pvbigs" + (made.length > 1 ? " many" : ""); box.dataset.root = root; box.dataset.k = k;
  box.innerHTML = list.map(p => `<div class="picbox"><button type="button" class="pvbig wait${pics[p]?.background ? " clear" : ""}" data-pvbig="${esc(p)}" title="${esc(T("preview.open_named", {name: ltr(p.split("/").pop())}))}"><img alt="${esc(p.split("/").pop())}" loading="lazy" decoding="async" src="/raw?t=${encodeURIComponent(MP.token)}&${pvQuery(root, p)}&v=${pvImgVer()}"></button>${pics[p] ? picActs(p) : ""}</div>`).join("");
  $$("img", box).forEach(im => { const b = im.parentNode; im.onload = () => b.classList.remove("wait"); im.onerror = () => { PV_BAD.add(root + "\n" + b.dataset.pvbig); b.parentNode.remove(); if (row._redraw) row._redraw(); }; });   // its card comes back
  if (!old) row.after(box);
  return big;
}
document.addEventListener("click", e => {
  const b = e.target.closest?.(".pvbig[data-pvbig]"); if (!b) return;
  openPreview(b.closest(".pvbigs")?.dataset.root || (typeof curRoot === "function" ? curRoot() : ""), b.dataset.pvbig);
});
// The files the person attached in this chat (the server adds "Attached files (in ...): a, b" to the message).
function pvAttached(cur) {
  const out = new Set();
  for (const e of cur?.log || []) if (e.type === "user") for (const m of String(e.text || "").matchAll(/Attached files \(in [^)]*\): ([^\n]+)/g)) m[1].split(", ").forEach(x => out.add(x.trim()));
  return out;
}
async function pvThumb(root, path, box) {
  // A chat is rebuilt off-screen and swapped in whole (Undo, a reload, switching chats): wait a moment for the card to
  // be on the page instead of giving up at once, which left every card without its thumbnail after Undo.
  for (let w = 0; w < 50 && !box.isConnected; w++) await new Promise(r => setTimeout(r, 100));
  for (let i = 0; i < 90 && box.isConnected; i++) {
    let m; try { m = await api(`/api/preview?${pvQuery(root, path)}&thumb=1`); } catch (e) { box.classList.remove("wait"); return; }
    if (m.state === "ready" && m.pages) {
      const im = new Image(); im.alt = ""; im.onload = () => { if (box.isConnected) { box.innerHTML = ""; box.appendChild(im); box.classList.remove("wait"); box.classList.add("page"); box.classList.toggle("wide", im.naturalWidth > im.naturalHeight);
        if (box.dataset.app) box.insertAdjacentHTML("beforeend", `<span class="pvbadge">${pvOfficeLogo(box.dataset.app, 18)}</span>`); } };
      box.dataset.mt = m.mtime || ""; im.src = pvPage(root, path, 0, 320, m.mtime); return;
    }
    if (m.state !== "working") { box.classList.remove("wait"); return; }
    await new Promise(r => setTimeout(r, 1500));
  }
  box.classList.remove("wait");
}

// The cards' pictures of a file that was written again after they were drawn: a deck finished in its last checks opened with
// other titles than its card showed.
async function pvFreshThumbs() {
  const cards = [...document.querySelectorAll(".pvcards .pvcard")].filter(b => $(".pvth", b)?.dataset.mt).slice(-8);
  for (const b of cards) {
    const box = $(".pvth", b), root = b.closest(".pvcards")?.dataset.root || "";
    let m; try { m = await api(`/api/preview?${pvQuery(root, b.dataset.pv)}&thumb=1`); } catch (e) { continue; }
    if (box.isConnected && m.mtime && String(m.mtime) !== box.dataset.mt) pvThumb(root, b.dataset.pv, box);
  }
}

// ---- global hooks
// A file card opens its file whatever happened to the row that holds it (priya018: the "Open house.html" card did
// nothing when clicked, three times; cards of a chat rebuilt off-screen lose handlers set on the buttons).
document.addEventListener("click", e => {
  const b = e.target.closest?.(".pvcards .pvcard"); if (!b || e.target.closest("[data-pvdl]")) return;
  const row = b.closest(".pvcards");
  const root = row?.dataset.root || (typeof curRoot === "function" ? curRoot() : "");
  if (b.dataset.pvdir) return edFolderPane(root, b.dataset.pv);
  openPreview(root, b.dataset.pv);
});
document.addEventListener("click", e => {
  const b = e.target.closest?.(".pvbtn[data-pvcode]"); if (!b) return;
  e.preventDefault();
  const code = $("pre code", b.closest(".codewrap"))?.textContent || "";
  PVX.opener = b; openPreviewCode(b.dataset.pvcode, code);
});
window.addEventListener("keydown", e => {            // Esc closes the pane first, unless a menu or dialog is open over it
  if (e.key !== "Escape" || !PVX.open || $("#pop, #ctx, .mem-pop, .scrim, #srch, #onb, .app.sideopen") || e.target.closest?.("#edTa, #edFq, .fs-q")) return;
  e.preventDefault(); e.stopPropagation(); closePreview();
}, true);

/* ---------- The Browser panel: what the agent's browser shows, inside Meshpool ----------
   The browser itself is hidden (agent/browser_mcp_server.py). This panel shows it as pictures (a JPEG about once a second,
   faster for a moment after you act, and not at all while the window is hidden), and passes your clicks, scrolls and typing
   on, so you can sign in or solve a captcha without any other window. Server side: ui/browser_api.py.
   src "chat": the browser of the open chat. src "signin": the app's own browser for sign-in pages. */
const BRW = {back: "", src: "chat", tok: 0, timer: 0, known: "", info: null, fast: 0, opened: {}, img: "", buf: "", bufT: 0, wheel: 0, wheelT: 0, wp: null};
function brwQuery() { return `src=${BRW.src}&chat=${encodeURIComponent(S.cur?.id || "")}`; }
function brwStop() { BRW.tok++; clearTimeout(BRW.timer); BRW.timer = 0; if (BRW.img) { try { URL.revokeObjectURL(BRW.img); } catch (e) {} BRW.img = ""; } }
// A sign-in page opened inside Meshpool. Settings covers the panel, so it steps aside and comes back on Done.
// `who`: the connector it signs in to, when it is one; its mark and name stand in the panel.
function showSignIn(who) {
  const settings = $(".scrim:not(.dlg-scrim):not(.srch-scrim)");
  if (settings) { BRW.back = $("#cnl") ? "connectors" : ""; closeSettings(); }
  BRW.src = "signin"; BRW.known = ""; BRW.who = who; if (who) loadMarks().then(() => { const l = $("#bWho .clogo"); if (l) l.outerHTML = connLogo(who); });
  togglePanel("browser", true);
}
// The sign-in panel is closed, with Done or with its X: its browser closes too, and the next chat does not bring it back.
function endSignIn() { post("/api/browser/close", {src: "signin"}).catch(() => {}); BRW.src = "chat"; brwStop(); S.connCache = null; S.panelWas = null; }
// The agent opened its first page in this chat: show the panel, once, without a toast or taking the keyboard.
function browserAutoOpen(chat) {
  if (!chat || BRW.opened[chat.id]) return;
  BRW.opened[chat.id] = true;
  if (S.cur !== chat || S.panel === "browser") return;
  BRW.src = "chat"; BRW.known = ""; togglePanel("browser", true, true);
}
async function brwSend(body) {
  BRW.fast = Date.now() + 4000;
  try { await post("/api/browser/input", {src: BRW.src, chat: S.cur?.id || "", ...body}); }
  catch (e) { toast(e.message, 3500); }
  clearTimeout(BRW.timer); BRW.timer = setTimeout(() => brwTick(BRW.tok), 120);
}
async function brwTick(id) {
  if (id !== BRW.tok || !$("#bImg")) return;
  const again = ms => { if (id === BRW.tok) BRW.timer = setTimeout(() => brwTick(id), ms); };
  if (document.hidden) return again(2000);
  const note = $("#bNote"), img = $("#bImg");
  try {
    const r = await fetch(`/api/browser/frame?${brwQuery()}&known=${encodeURIComponent(BRW.known)}`, {headers: {"X-Meshpool-Token": MP.token}});
    if (id !== BRW.tok) return;
    const why = r.headers.get("X-Frame-State") || "";
    if (why === "busy") return again(700);                // busy with the agent's own step
    if (r.status === 200 || (r.status === 204 && why === "same")) {
      let info = {}; try { info = JSON.parse(r.headers.get("X-Frame-Info") || "{}"); } catch (e) {}
      if (r.status === 200) {
        const url = URL.createObjectURL(await r.blob()); if (id !== BRW.tok) { URL.revokeObjectURL(url); return; }
        const old = BRW.img; BRW.img = url; img.src = url; if (old) URL.revokeObjectURL(old);
      }
      BRW.known = info.id || BRW.known; BRW.info = info; img.hidden = false; note.hidden = true;
      const u = $("#bUrl"); if (u && document.activeElement !== u && info.url !== undefined) u.value = info.url || "";
      const t = $("#bTitle"); if (t) t.textContent = info.title || "";
      return again(BRW.fast > Date.now() ? 250 : S.cur?.state === "working" ? 600 : 1000);
    }
    img.hidden = true; note.hidden = false; BRW.known = "";
    let msg = BRW.src === "signin" ? "Loading the page..." : "Nothing is open yet. When the agent opens a web page, it shows here. You can click and type in it.";
    try { const st = await api(`/api/browser/state?${brwQuery()}`); if (st.error) msg = st.error; } catch (e) {}
    note.textContent = msg;
  } catch (e) { /* the app is busy: try again */ }
  again(1500);
}
function brwPoint(e) {
  const img = $("#bImg"), r = img.getBoundingClientRect(), w = BRW.info?.width || 1280, h = BRW.info?.height || 720;
  return {x: Math.round((e.clientX - r.left) / Math.max(1, r.width) * w), y: Math.round((e.clientY - r.top) / Math.max(1, r.height) * h)};
}
const BRW_KEYS = {Enter: 1, Tab: 1, Escape: 1, Backspace: 1, Delete: 1, ArrowUp: 1, ArrowDown: 1, ArrowLeft: 1, ArrowRight: 1, Home: 1, End: 1, PageUp: 1, PageDown: 1};
function brwFlush() { clearTimeout(BRW.bufT); if (BRW.buf) { const t = BRW.buf; BRW.buf = ""; brwSend({type: "text", text: t}); } }
function panelBrowser(body) {
  brwStop(); const id = BRW.tok;
  const signin = BRW.src === "signin";
  body.innerHTML = `<div class="pbar brw-bar"><button class="btn" id="bBack" aria-label="Back">Back</button><button class="btn" id="bReload" aria-label="Reload">Reload</button><input id="bUrl" aria-label="Address" placeholder="Address" spellcheck="false" autocomplete="off"><button class="btn" id="bGo">Go</button>${signin ? `<button class="btn primary" id="bDone">Done</button>` : ""}</div>
    ${signin && BRW.who ? `<div class="brw-who" id="bWho">${connLogo(BRW.who)}<b>${esc(BRW.who.name)}</b></div>` : ""}<div class="brw-title" id="bTitle"></div>
    <div class="brw-stage" id="bStage" tabindex="0" role="application" aria-label="Browser view. Click it, then type to enter text."><img id="bImg" alt="The page the browser shows" draggable="false" hidden><div class="pnote" id="bNote">Loading...</div></div>
    <div class="brw-foot">${signin ? "Sign in here, then press Done." : "This is the browser the agent uses. Sign in here, or solve a check, and the agent carries on."}${signin ? ` <button class="linkbtn" id="bSystem" title="Opens this page in your own browser, for sites that will not sign you in here">This site refuses? Open it in my browser</button>` : ""}${signin && S.cur ? ` <button class="linkbtn" id="bAgent">Show the agent's browser</button>` : ""}</div>`;
  const stage = $("#bStage"), img = $("#bImg");
  $("#bBack").onclick = () => brwSend({type: "back"});
  $("#bReload").onclick = () => brwSend({type: "reload"});
  const go = () => { const v = $("#bUrl").value.trim(); if (v) brwSend({type: "goto", url: v}); };
  $("#bGo").onclick = go; $("#bUrl").onkeydown = e => { if (e.key === "Enter") go(); };
  if ($("#bDone")) $("#bDone").onclick = () => { togglePanel("browser"); if (BRW.back) { const s = BRW.back; BRW.back = ""; openSettings(s); } else toast("Done. If you signed in to an app, check it under Settings."); };
  $("#bSystem")?.addEventListener("click", () => post("/api/browser/system-open", {}).then(() => toast("Opened in your browser. Come back and press Done."), e => toast(e.message)));
  $("#bAgent")?.addEventListener("click", () => { BRW.src = "chat"; BRW.known = ""; renderPanel(); });
  img.addEventListener("click", e => { stage.focus({preventScroll: true}); brwSend({type: "click", count: Math.min(3, e.detail || 1), ...brwPoint(e)}); });
  img.addEventListener("contextmenu", e => { e.preventDefault(); brwSend({type: "click", button: "right", ...brwPoint(e)}); });
  stage.addEventListener("wheel", e => {
    if (e.target !== img) return; e.preventDefault();
    BRW.wheel += e.deltaY * (e.deltaMode === 1 ? 16 : 1); BRW.wp = brwPoint(e);
    if (!BRW.wheelT) BRW.wheelT = setTimeout(() => { const dy = Math.round(BRW.wheel); BRW.wheel = 0; BRW.wheelT = 0; if (dy) brwSend({type: "scroll", dx: 0, dy, ...BRW.wp}); }, 90);
  }, {passive: false});
  stage.addEventListener("keydown", e => {
    if (e.isComposing) return;
    const mod = (e.ctrlKey ? "Control+" : "") + (e.altKey ? "Alt+" : "") + (e.metaKey ? "Meta+" : "");
    if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); BRW.buf += e.key; clearTimeout(BRW.bufT); BRW.bufT = setTimeout(brwFlush, 60); return; }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "v") return;           // the paste event carries the text
    if (BRW_KEYS[e.key] || ((e.ctrlKey || e.metaKey) && /^[a-z]$/i.test(e.key))) { e.preventDefault(); brwFlush(); brwSend({type: "key", key: mod + (e.key.length === 1 ? e.key.toUpperCase() : e.key)}); }
  });
  stage.addEventListener("paste", e => { const t = e.clipboardData?.getData("text") || ""; if (t) { e.preventDefault(); brwFlush(); brwSend({type: "text", text: t}); } });
  BRW.known = ""; BRW.info = null; BRW.timer = setTimeout(() => brwTick(id), 0);
}
