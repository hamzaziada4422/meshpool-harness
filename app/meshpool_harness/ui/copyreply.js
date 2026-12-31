/* Copy under a reply (0.0.52): what is on the page goes to Word, Outlook, Google Docs or a sheet as headings, bold, lists
   and tables, with a clean plain text beside it for programs that take text only. It reads the reply as it is drawn, not
   its Markdown, and builds a new small document from the tags below, so nothing that only works in the app goes along:
   buttons, icons, a code block's header, and the address of a picture (it holds this session's key). Whatever draws the
   reply can mark a control of its own with data-nocopy. */
const CR_KEEP = new Set("p h1 h2 h3 h4 h5 h6 ul ol li blockquote pre code table caption thead tbody tfoot tr th td strong b em i s del ins u sup sub kbd br hr dl dt dd div".toUpperCase().split(" "));
const CR_SKIP = "button:not(.flink), svg, style, script, template, select, textarea, video, audio, iframe, canvas, .codehd, .mm-err, .footnote-backref, .turnfoot, .macts, [data-nocopy], [hidden], [aria-hidden='true']";
const CR_BLOCK = /^(P|H[1-6]|UL|OL|LI|BLOCKQUOTE|PRE|TABLE|CAPTION|TR|HR|DL|DT|DD|DIV)$/;
const CR_SIGN = /^[=+\-\u2212\u00b1\u00d7\u00f7\u2264\u2265\u2260\u2248<>\u2192]$/;       // signs with a space on each side
const CR_PIC_SIDE = 1600, CR_PIC_WAIT = 3000;
// Word does not work a text's direction out by itself: the first letter that has one decides, as dir="auto" does.
function crDir(t) { const m = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]|\p{L}/u.exec(t || ""); return !m ? "" : /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]/.test(m[0]) ? "rtl" : "ltr"; }

// The picture itself as a data: address, or "" when it is not there. Same origin, so the canvas may be read.
function crPicture(img) {
  if (!img || !img.complete || !img.naturalWidth) return "";
  try {
    const k = Math.min(1, CR_PIC_SIDE / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k));
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    return /\.jpe?g(&|$)/i.test(img.src) ? c.toDataURL("image/jpeg", 0.9) : c.toDataURL("image/png");        // a photo stays small
  } catch (e) { return ""; }
}
// A formula in letters any program shows: powers and indices raised and lowered, fractions as (a)/(b). null for a layout
// this cannot say (a matrix, limits over a sign): its source is copied then, never a formula that reads differently.
function crMath(n) {
  const all = () => { const out = []; for (const c of n.childNodes) { const x = crMath(c); if (x === null) return null; out.push(...x); } return out; };
  if (n.nodeType === 3) return [document.createTextNode(n.data.replace(/[\u2061-\u2064\u200b]/g, "").replace(/\s+/g, " "))];
  if (n.nodeType !== 1) return [];
  const el = (tag, kids) => { const e = document.createElement(tag); e.append(...kids); return e; }, kid = i => n.children[i] ? crMath(n.children[i]) : null;
  const said = kids => kids.map(k => k.textContent ?? k).join("").trim(), lone = t => /^(\p{N}[\p{N}.,%]*|\p{L}\p{N}*)?$/u.test(t);
  const wrap = kids => lone(said(kids)) || kids.length === 1 && /^[\p{L}\p{N}]+$/u.test(said(kids)) ? kids : ["(", ...kids, ")"];      // x/(2a), not x/2a
  switch (n.localName) {
    case "annotation": return [];
    case "mspace": return [" "];
    case "mtext": case "mn": case "mstyle": case "mrow": case "semantics": case "math": case "mpadded": return all();
    case "mi": { const k = all(); return k && n.textContent.length === 1 && n.getAttribute("mathvariant") !== "normal" ? [el("em", k)] : k; }
    case "mo": { const k = all(); return k && CR_SIGN.test(n.textContent.trim()) && n.previousElementSibling ? [" ", ...k, " "] : k; }
    case "msup": case "msub": case "msubsup": {
      const base = kid(0), a = kid(1), b = n.localName === "msubsup" ? kid(2) : []; if (!base || !a || !b) return null;
      return n.localName === "msup" ? [...base, el("sup", a)] : n.localName === "msub" ? [...base, el("sub", a)] : [...base, el("sub", a), el("sup", b)];
    }
    case "mfrac": {
      const a = kid(0), b = kid(1); if (!a || !b || n.getAttribute("linethickness") === "0px") return null;
      let p = n; while (p.parentElement?.children.length === 1 && /^(mrow|mstyle)$/.test(p.parentElement.localName)) p = p.parentElement;
      const free = (x, edge) => !x || x.localName === "annotation" || x.localName === "mo" && (CR_SIGN.test(x.textContent.trim()) || x.textContent.trim() === edge);
      const alone = /^(mfrac|msqrt)$/.test(p.parentElement?.localName) || free(p.previousElementSibling, "(") && free(p.nextElementSibling, ")");
      return alone ? [...wrap(a), "/", ...wrap(b)] : ["(", ...wrap(a), "/", ...wrap(b), ")"];      // (a/b)c, not a/bc
    }
    case "msqrt": { const k = all(); return k && ["\u221a", ...wrap(k)]; }
    default: return null;
  }
}
// The number a step of a numbered list shows.
const crNum = li => li.hasAttribute("value") ? li.value : li.parentNode.start + [...li.parentNode.children].filter(x => x.nodeName === "LI").indexOf(li);
/* {box, plain}: the clean copy of `src`, and what the plain text says where it differs from the box (a formula's source).
   pics: the drawn picture for each <img> when `src` is itself a copy (a selection). */
function crBuild(src, pics) {
  const plain = new Map(), side = new Map(), box = document.createElement("div");
  const say = (html, text) => { plain.set(html, text); return html; };
  const span = t => { const s = document.createElement("span"); s.textContent = t; return s; };
  const kids = (n, to) => { for (const c of n.childNodes) { const x = one(c); if (x) to.append(x); } return to; };
  const picture = (img, alt) => {
    const shown = pics ? pics.get(img) : img, at = crPicture(shown); if (!at) return null;
    return Object.assign(document.createElement("img"), {src: at, alt, width: Math.min(shown.naturalWidth, 620)});         // no wider than a page
  };
  // A picture on a web site: its name (or the picture, once the person has loaded it) as a link to it. Its pixels cannot be read.
  const webPicture = (n, at, inside) => { if (n.parentElement?.closest("a")) return inside; const a = document.createElement("a"); a.href = at; a.append(inside.nodeName === "IMG" || inside.textContent ? inside : at); return a; };
  function one(n) {
    if (n.nodeType === 3) return document.createTextNode(n.data);
    if (n.nodeType !== 1) return null;
    if (n.matches(".katex-display, .katex")) {
      const tex = (n.querySelector("annotation")?.textContent || "").trim(), m = n.querySelector("math"), k = m && crMath(m), s = document.createElement("span");
      if (k) s.append(...k); else s.textContent = tex || n.textContent;
      return say(s, tex || s.textContent);
    }
    if (n.matches(".mathsrc[data-tex]") && !n.firstChild) { try { return span(unb64(n.dataset.tex)); } catch (e) { return null; } }      // not drawn yet
    if (n.matches(".mermaid-box[data-mermaid]")) { const p = document.createElement("pre"); p.textContent = n.dataset.mermaid.replace(/\n+$/, ""); return p; }
    if (n.localName === "input") return n.type === "checkbox" ? document.createTextNode(n.checked || n.hasAttribute("checked") ? "\u2611 " : "\u2610 ") : null;
    if (n.matches("button.fnref")) { const no = n.dataset.fn || n.textContent.trim(); return say(span(no), `[${no}]`); }                        // a note's number: 8% and note 1 is not 8%1
    if (n.matches("a.mdweb")) return webPicture(n, n.href, span(n.querySelector("span")?.textContent.trim() || ""));             // not its "Open on" words
    if (n.matches(CR_SKIP)) return null;
    if (n.matches(".rimgb")) { const i = n.querySelector("img"), p = i && picture(i, baseName(n.dataset.open || "")); return p ? say(p, "") : null; }   // its name is in the button before it
    if (n.localName === "button") return span(n.textContent);                    // a file's name
    if (n.localName === "span" && n.dir) { const s = document.createElement("span"); s.dir = n.dir; return kids(n, s); }      // a figure with its sign (markdown.js mdSigns)
    if (n.localName === "img" && /^https?:/i.test(n.getAttribute("src") || "") && new URL(n.src).origin !== location.origin) {
      const shown = pics ? pics.get(n) : n, alt = n.alt.trim();
      return webPicture(n, n.src, shown?.naturalWidth ? Object.assign(document.createElement("img"), {src: n.src, alt, width: Math.min(shown.naturalWidth, 620)}) : span(alt));
    }
    if (n.localName === "img") { const alt = n.alt || baseName(n.dataset.p || ""); return picture(n, alt) || span(alt); }
    if (n.localName === "a") {
      const href = n.getAttribute("href") || "", a = document.createElement(/^(https?|mailto|tel):/i.test(href) ? "a" : "span");
      if (a.localName === "a") a.href = href;
      return kids(n, a);
    }
    if (n.localName === "details") { const d = document.createElement("div"); if (n.matches(".work") && !n.open) return null; return kids(n, d); }
    if (n.localName === "summary") { const p = document.createElement("p"); p.append(kids(n, document.createElement("strong"))); return p; }
    if (n.localName === "pre") { const p = document.createElement("pre"), c = document.createElement("code"); c.textContent = n.textContent.replace(/\n+$/, ""); p.append(c); return p; }
    if (!CR_KEEP.has(n.nodeName) || n.matches(".mdh, .tblw, .codewrap")) return kids(n, document.createDocumentFragment());
    const e = kids(n, document.createElement(n.nodeName));
    for (const k of ["start", "value", "colspan", "rowspan", "reversed"]) if (n.hasAttribute(k)) e.setAttribute(k, n.getAttribute(k));
    if (n.dir) side.set(e, n.dir);
    if (/^T[HD]$/.test(n.nodeName)) {
      const al = n.style.textAlign || n.getAttribute("align") || (n.isConnected ? getComputedStyle(n).textAlign : "");
      e.dataset.al = /^(left|right|center)$/.test(al) ? al : "";
    }
    return e;
  }
  kids(src, box);
  // directions, as the page has them: a mail program finds none by itself, and in a cell without one -180 is pasted as 180-. And lines round
  // the cells: a table without them reads as loose words in Word
  const root = crDir(box.textContent) || "ltr"; box.dir = root;
  for (const b of box.querySelectorAll("ul, ol, p, h1, h2, h3, h4, h5, h6, li, blockquote, dt, dd")) { const d = side.get(b) || crDir(b.textContent); if (d && d !== b.parentElement.closest("[dir]").dir) b.dir = d; }
  for (const p of box.querySelectorAll("pre")) p.dir = "ltr";
  for (const t of box.querySelectorAll("table")) { t.setAttribute("border", "1"); t.setAttribute("cellspacing", "0"); t.style.borderCollapse = "collapse"; t.dir = side.get(t) || root; }
  for (const c of box.querySelectorAll("th, td")) {
    const over = c.closest("table").dir, d = side.get(c) || crDir(c.textContent) || "ltr"; if (d !== over) c.dir = d;
    c.style.cssText = `border:1px solid #bfbfbf;padding:4px 8px;vertical-align:top;text-align:${c.dataset.al || (over === "rtl" ? "right" : "left")}`; delete c.dataset.al;
  }
  for (const b of [...box.querySelectorAll("div, p")].reverse()) if (!b.textContent.trim() && !b.querySelector("img, br, hr")) b.remove();
  return {box, plain};
}
/* The same in plain text: a list item or a table row on its own line, cells parted by tabs (a sheet splits them), code as it is. */
function crPlain({box, plain}) {
  let out = "", gap = 0, sp = false, lead = "";
  const put = t => { if (out && gap) out += "\n".repeat(gap); if (gap || !out) { out += lead; lead = lead.replace(/\S/g, " "); } else if (sp) out += " "; gap = 0; sp = false; out += t; };
  const brk = n => { gap = Math.max(gap, n); sp = false; };
  const cell = c => crPlain({box: c, plain}).replace(/\s+/g, " ").trim();
  const each = (n, d) => { for (const c of n.childNodes) walk(c, d); };
  function walk(n, d) {
    if (plain.has(n)) { const t = plain.get(n); if (t) put(t); return; }
    if (n.nodeType === 3) {
      const t = n.data.replace(/[ \t\n\r\f]+/g, " "), w = t.trim() === "" ? "" : t.replace(/^ | $/g, "");
      if (t[0] === " ") sp = true; if (w) { put(w); if (t.endsWith(" ")) sp = true; } return;
    }
    const tag = n.nodeName, g = d ? 1 : 2;
    if (tag === "BR") { gap++; sp = false; return; }
    if (tag === "IMG") { if (n.alt) put(n.alt); return; }
    if (tag === "A") { each(n, d); const t = n.textContent.trim() || n.querySelector("img")?.alt, h = n.getAttribute("href").replace(/^mailto:|^tel:/i, ""), bare = x => x.replace(/^https?:\/\/|\/$/gi, ""); if (!t) put(h); else if (bare(h) !== bare(t)) { sp = true; put(`(${h})`); } return; }
    if (!CR_BLOCK.test(tag)) return each(n, d);
    if (n.localName === "table") {
      const was = lead; lead = ""; brk(g);
      for (const r of n.querySelectorAll("caption, tr")) { put(r.cells ? [...r.cells].map(cell).join("\t") : cell(r)); brk(1); }
      lead = was; return brk(g);
    }
    if (tag === "PRE") { brk(g); const was = lead; if (!/\S/.test(lead)) lead = ""; put(n.textContent); lead = was.replace(/\S/g, " "); return brk(g); }
    if (tag === "LI") {
      const was = lead;
      brk(1); lead = was.replace(/\S/g, " ") + (n.parentNode?.nodeName === "OL" ? `${crNum(n)}. ` : "\u2022 ");
      each(n, d + 1); lead = was.replace(/\S/g, " "); return brk(1);
    }
    const b = /^(UL|OL)$/.test(tag) ? g : /^(DT|DD)$/.test(tag) ? 1 : g;
    brk(b); each(n, d); brk(b);
  }
  each(box, 0);
  return out;
}
const crHTML = b => `<meta charset="utf-8">${b.box.outerHTML}`;

/* Puts the drawn reply on the clipboard, formatted and as plain text. clipboard.write is called in the click itself, with
   nothing awaited before it: WebKit refuses it later. A picture that has not loaded yet is waited for inside the item. */
function copyDrawn(node) {
  let b = crBuild(node); const text = crPlain(b), late = $$("img", node).filter(i => !i.closest("[hidden]") && !i.complete);
  const words = () => navigator.clipboard.writeText(text);
  const page = () => new Blob([crHTML(b)], {type: "text/html"});
  let html = null;
  if (late.length) {
    late.forEach(i => { i.loading = "eager"; });
    html = Promise.race([Promise.all(late.map(i => new Promise(ok => { i.addEventListener("load", ok, {once: true}); i.addEventListener("error", ok, {once: true}); }))), new Promise(ok => setTimeout(ok, CR_PIC_WAIT))])
      .then(() => { b = crBuild(node); return page(); });
  }
  try { return navigator.clipboard.write([new ClipboardItem({"text/html": html || page(), "text/plain": new Blob([text], {type: "text/plain"})})]).catch(words); }
  catch (e) { try { return words(); } catch (e2) { return Promise.reject(e2); } }                // an older web view: no formatted copy, or no clipboard at all
}
const copySaid = p => p.then(() => toast(T("chat.copied")), () => toast(T("chat.not_copied")));
function copyReply(node, source) { return copySaid(node ? copyDrawn(node) : navigator.clipboard.writeText(source || "")); }
function copyMarkdown(source) { return copySaid(navigator.clipboard.writeText(source || "")); }

/* Selecting in a reply and pressing Copy: the browser's own copy takes the code header's words and each picture's address
   with the session's key in it. Only a selection that holds such a part is cleaned; every other one stays the browser's. */
document.addEventListener("copy", e => {
  const s = getSelection(); if (!s || s.isCollapsed || !s.rangeCount || e.defaultPrevented || !e.clipboardData) return;
  if (e.target?.closest?.("input, textarea, [contenteditable=true]")) return;
  const r = s.getRangeAt(0), up = r.commonAncestorContainer, at = up.nodeType === 1 ? up : up.parentElement, col = at?.closest(".msg-ai") || at;
  if (!col || at.closest("pre") || !(at.closest(".msg-ai") || at.querySelector(".msg-ai"))) return;
  let part = document.createElement("div"); part.append(r.cloneContents());
  if (!part.querySelector("img, button, a.mdweb, .codehd, .katex, .mathsrc, .mermaid-box")) return;
  const real = tag => $$(tag, at).filter(i => r.intersectsNode(i)), drawn = real("img"), pics = new Map($$("img", part).map((c, i) => [c, drawn[i]]));
  // a list cut at its top keeps its numbers: step 3 is not pasted as step 1
  const count = (c, ol) => { const li = c && [...ol.children].find(x => x.nodeName === "LI" && r.intersectsNode(x)); if (li && crNum(li) !== c.start) c.start = crNum(li); }, lists = $$("ol", part);
  real("ol").forEach((ol, i) => count(lists[i], ol));
  for (let n = at; n && n !== col && /^(UL|OL|TABLE|THEAD|TBODY|TR)$/.test(n.nodeName); n = n.parentElement) { const w = n.cloneNode(false); w.append(...part.childNodes); part.append(w); if (n.nodeName === "OL") count(w, n); }   // rows stay in a table
  part = $("#col", part) || part;                                              // everything was selected: the chat, not the sidebar
  $$(".msg-user .b", part).forEach(b => { const p = document.createElement("div"); b.textContent.split("\n").forEach((x, i) => p.append(...(i ? [document.createElement("br")] : []), x)); b.replaceWith(p); });
  const b = crBuild(part, pics), text = crPlain(b); if (!text) return;
  e.clipboardData.setData("text/html", crHTML(b)); e.clipboardData.setData("text/plain", text); e.preventDefault();
});
