/* From a figure to its cell: a figure of the figure book is marked in the reply and on the pages of a file; a press says what it is, where it comes
   from and where else it stands (figure_api.py; docs/plan/finance/shape.md section 2). A chat without a figure book has none of this. */
const FG_RX = /[-\u2212(]?[$\u20ac\u00a3\u00a5]?\d[\d,]*(?:\.\d+)?(?: ?(?:%|x\b|\u00d7|bps?\b|[bB]n?\b|[mMkK]\b|million\b|billion\b|thousand\b))?\)?/g;
const FG_BLOCK = "p, li, td, th, h1, h2, h3, h4, blockquote, dd";
const FG_END = /[.!?\u061f]["')\u201d]?(?=\s)/g;
const FG_CODES = new Set(Intl.supportedValuesOf?.("currency") || []);      // SAR 4.2m is one figure, ICR 4.2x is not
const figBook = cur => cur?.view?.book?.k || "";
const figAsk = (cur, body) => post(`/api/agent/${cur.id}/figures`, body);

// ---- in the reply
function figNodes(root) {                          // the text nodes that may hold a figure, not those of code, a link or a mark
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {acceptNode: n => /\d/.test(n.data) && !n.parentElement.closest("code, pre, a, button, .fg-n, .katex") ? 1 : 2}), out = [];
  while (w.nextNode()) out.push(w.currentNode);
  return out;
}
async function figSync(cur) {
  const k = figBook(cur); if (!k && !cur.figK) return;
  if (cur.figK !== k) { cur.figK = k; PVX.figs = null; figPages(); }
  if (JOB_BUSY.has(cur.view.state)) return;
  for (const el of $$("#col .msg-ai")) {
    const key = k + el.textContent.length; if (el._figK === key || !el.textContent.trim()) continue;
    el._figK = key;
    const said = [];
    for (const n of figNodes(el)) {
      const box = n.parentElement.closest(FG_BLOCK) || n.parentElement, row = n.parentElement.closest("tr");
      for (const m of n.data.matchAll(FG_RX)) {
        const code = /\b([A-Z]{3})[ \u00a0]?$/.exec(n.data.slice(0, m.index)), at = code && FG_CODES.has(code[1]) ? code.index : m.index, text = n.data.slice(at, m.index + m[0].length).trimEnd();
        if (!/^\d{1,2}$|^(?:19|20)\d\d$/.test(text)) said.push({n, at, text, near: (row || box).textContent.slice(0, 400)});
      }
    }
    if (!said.length || !k) continue;
    let ids; try { ids = (await figAsk(cur, {op: "find", said: said.slice(0, 80).map(({text, near}) => ({text, near}))})).ids; } catch (e) { el._figK = ""; return; }
    if (S.cur !== cur || !el.isConnected) return;
    said.slice(0, 80).map((x, i) => ({...x, id: ids[i]})).filter(x => x.id && x.n.isConnected).reverse().forEach(x => {      // from the end, so a place before stays right
      if (x.n.data.substr(x.at, x.text.length) !== x.text) return;
      const r = document.createRange(), b = document.createElement("span"); r.setStart(x.n, x.at); r.setEnd(x.n, x.at + x.text.length);
      figMark(b, x.id, x.text); r.surroundContents(b);
    });
    el._figK = k + el.textContent.length;
  }
}
function figMark(b, id, text) {
  b.classList.add("fg-n"); b.dataset.fig = id; b.setAttribute("role", "button"); b.tabIndex = 0; b.setAttribute("aria-haspopup", "dialog"); b.title = T("fig.where", {text: ltr(text)});
}
const figHit = e => e.target.closest?.(".fg-n, .fg-spot");
document.addEventListener("click", e => { const b = figHit(e); if (b) { e.preventDefault(); e.stopPropagation(); figPop(b); } else if (!e.target.closest?.(".fg-pop")) figShut(); }, true);
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && $(".fg-pop")) { e.preventDefault(); e.stopPropagation(); figShut(true); return; }
  if ((e.key === "Enter" || e.key === " ") && figHit(e)?.matches(".fg-n")) { e.preventDefault(); e.stopPropagation(); figPop(e.target); }
}, true);
addEventListener("resize", () => figShut());

// ---- the card. It never covers the sentence it explains: under it, over it, or beside it, whichever has the room.
let FG_FROM = null;
function figShut(back) {
  const d = $(".fg-pop"); if (!d) return;
  d.remove(); $$(".fg-on").forEach(x => { x.classList.remove("fg-on"); x.setAttribute("aria-expanded", "false"); });
  if (back && FG_FROM?.isConnected) FG_FROM.focus({preventScroll: true});
  FG_FROM = null;
}
function figSentence(b) {                          // the place of the whole sentence on the screen
  if (b.matches(".fg-spot")) { const r = b.parentElement.getBoundingClientRect(); return {left: b.getBoundingClientRect().left, right: b.getBoundingClientRect().right, top: r.top + r.height * b.dataset.top, bottom: r.top + r.height * b.dataset.bottom, page: r}; }
  const box = b.closest(FG_BLOCK) || b.parentElement, w = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), nodes = []; let at = 0, text = "", len = 0;
  while (w.nextNode()) { const n = w.currentNode; if (b.contains(n)) { if (!len) at = text.length; len += n.data.length; } nodes.push([n, text.length]); text += n.data; }
  let lo = 0, hi = text.length;
  for (const m of text.matchAll(FG_END)) { const z = m.index + m[0].length; if (z <= at) lo = z; else if (m.index >= at + len) { hi = z; break; } }
  const r = document.createRange(), put = (p, set) => { const [n, s] = nodes.filter(x => x[1] <= p).pop() || nodes[0]; set.call(r, n, Math.min(n.data.length, p - s)); };
  put(lo, r.setStart); put(hi, r.setEnd);
  return r.getBoundingClientRect();
}
async function figPop(b) {
  const cur = S.cur, again = b.classList.contains("fg-on"); figShut(); if (again || !cur) return;
  let f; try { f = await figAsk(cur, {op: "card", id: b.dataset.fig}); } catch (e) { return toast(e.message, 4000); }
  if (S.cur !== cur || !b.isConnected) return;
  const d = document.createElement("div"), bdi = v => v ? `<bdi>${esc(v)}</bdi>` : "", row = (k, v, cls = "") => v ? `<dt>${T(k)}</dt><dd class="${cls}">${v}</dd>` : "";
  const from = f.from === "assumed" ? row("fig.source", T("fig.assumed"), "warn") + row("fig.basis", bdi(f.source))
    : f.from === "worked out" ? row("fig.from", f.made_from.length ? f.made_from.map(m => bdi(`${m.name}${m.value ? " " + ltr(m.value) : ""}`)).join("<br>") : bdi(f.source) || T("fig.worked"))
    : row("fig.source", bdi(f.source) || T("fig.no_source"));
  d.className = "fg-pop"; d.setAttribute("role", "dialog"); d.setAttribute("aria-label", T("fig.about", {name: f.name}));
  d.innerHTML = `<div class="fg-v" dir="ltr">${esc(f.text)}</div><div class="fg-t">${bdi([f.name, f.date].filter(Boolean).join(", "))}</div><dl>${row("fig.case", bdi(f.case))}${row("fig.cell", esc(T("fig.cell_in", {cell: ltr(f.id), file: ltr(f.file.split("/").pop())})))}${from}${row("fig.used", f.used.map(bdi).join("<br>"))}</dl>
    <div class="fg-a"><button class="btn">${T("fig.show")}</button><button class="btn">${T(f.from === "worked out" ? "fig.ask" : f.from === "assumed" ? "fig.other" : "fig.what_if")}</button></div>`;
  document.body.appendChild(d); FG_FROM = b; b.classList.add("fg-on"); b.setAttribute("aria-expanded", "true");
  const [show, ask] = $$("button", d);
  show.onclick = () => { figShut(); openPreview(curRoot(), f.file, false, {sheet: f.sheet, cell: f.cell}); };
  ask.onclick = () => { figShut(); figWrite(T(f.from === "worked out" ? "fig.ask_text" : "fig.change_text", {name: f.name, value: ltr(f.text), cell: ltr(f.id)})); };
  figPlace(d, b); show.focus({preventScroll: true});
}
function figPlace(d, b) {
  const s = figSentence(b), r = b.getBoundingClientRect(), h = d.offsetHeight, w = d.offsetWidth, top = Math.max(8, $("#topbar")?.getBoundingClientRect().bottom || 0), low = innerHeight - 8;
  let y = s.bottom + 8, x = Math.max(8, Math.min(innerWidth - w - 8, document.documentElement.dir === "rtl" ? r.right + 16 - w : r.left - 16));
  if (y + h > low) {
    if (s.top - 8 - h >= top) y = s.top - 8 - h;
    else {                                         // no room over or under: beside the text, or the taller of the two with a scroll of its own
      const side = [(s.page || s).right + 8, (s.page || s).left - 8 - w].find(v => v >= 8 && v + w <= innerWidth - 8);
      if (side != null) { x = side; y = Math.max(top, Math.min(low - h, r.top - 16)); }
      else { const over = s.top - 8 - top, under = low - y; d.style.maxHeight = Math.max(over, under) + "px"; if (over > under) y = top; }
    }
  }
  d.style.left = x + "px"; d.style.top = y + "px";
}
// The words go into the message box, with the cursor behind them; what was typed stays above.
function figWrite(text) {
  const inp = $("#input"), had = inp.value.replace(/\s+$/, ""); if (innerWidth <= 980) closePreview(true);
  inp.value = had ? had + "\n" + text : text; inp.dispatchEvent(new Event("input", {bubbles: true})); inp.focus();
  inp.setSelectionRange(inp.value.length, inp.value.length); inp.scrollTop = inp.scrollHeight;
}

// ---- on the pages of a file: asked for once, when the pages are on the screen
async function figPages() {
  const cur = S.cur, id = PVX.id; if (!PVX.open || PVX.m?.kind !== "pages" || !PVX.path || S.view !== "chat" || !figBook(cur) || PVX.root !== curRoot()) return;
  let got; try { got = await figAsk(cur, {op: "page", root: PVX.root, path: PVX.path}); } catch (e) { return; }
  if (id !== PVX.id || S.cur !== cur) return;
  PVX.figs = got.pages; $$("#pvStage .pv-pgbox").forEach(x => figSpots(x, PVX.page)); $$("#pvStage .dv-s").forEach(x => figSpots($(".dv-fr", x), +x.dataset.i));
}
function figSpots(box, i) {
  const im = $("img", box); $$(".fg-spot", box).forEach(x => x.remove());
  if (!PVX.figs?.[i]?.length) return;
  if (!im?.complete || !im.naturalWidth) { im?.addEventListener("load", () => figSpots(box, box.matches(".pv-pgbox") ? PVX.page : i), {once: true}); return; }      // the page has its size only with its picture
  for (const f of PVX.figs[i]) {
    const b = document.createElement("button"); b.type = "button"; b.className = "fg-spot"; b.dataset.fig = f.id; b.dataset.top = f.top; b.dataset.bottom = f.bottom; b.setAttribute("aria-haspopup", "dialog");
    b.setAttribute("aria-label", T("fig.where", {text: ltr(f.text)})); b.title = b.getAttribute("aria-label");
    b.style.cssText = `left:${f.x * 100}%;top:${f.y * 100}%;width:${f.w * 100}%;height:${f.h * 100}%`; box.appendChild(b);
  }
}
