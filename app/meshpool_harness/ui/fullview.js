/* Full size: a slide or a page of the preview, over the whole window. A double-click on it opens this, or Enter in the
   preview; the arrow keys move, and Esc (or a double-click, or a click beside the page) goes back to the same slide.
   Loaded before every script that listens for Esc on the window: while this is open its keys are the only ones that count.
   Used by preview.js and deckview.js; the pictures come from GET /api/preview, larger than the pane asks for. */
const FV = {el: null, i: 0, tok: 0, quiet: 0};
const FV_BUCKETS = [1600, 2400, 3200];               // widths the server draws at (previews.py MAX_WIDTH): few, so each is drawn once and kept
const fvDeck = () => DV.on;
const fvSrc = (i, w) => pvPage(PVX.root, PVX.path, i, w, fvDeck() ? dvSig(i) : PVX.m.mtime);
const fvCount = () => PVX.m?.pages || 0;

function fvOpen(i) {
  if (FV.el || !PVX.open || PVX.m?.kind !== "pages" || !fvCount()) return;
  const el = FV.el = document.createElement("div"), rtl = document.documentElement.dir === "rtl";
  el.className = "scrim pvfull";                     // a window over the app like the others: the app behind it is inert, Tab stays here
  el.innerHTML = `<div class="fv" role="dialog" aria-modal="true" tabindex="-1"><div class="fv-page"><img class="fv-img" alt="" draggable="false"></div></div>
    <div class="fv-say"><b dir="ltr"></b><span>${T("preview.full_hint", {left: rtl ? "\u2192" : "\u2190", right: rtl ? "\u2190" : "\u2192"})}</span></div>`;
  el.addEventListener("click", e => { if (e.detail < 2 && !e.target.closest(".fv-page, .fv-say")) fvClose(true); });
  el.addEventListener("dblclick", () => fvClose(true));
  el.addEventListener("mousemove", fvHint);
  document.body.appendChild(el);
  $(".fv", el).focus({preventScroll: true});
  fvShow(i);
}
// The picture that is on the screen already comes first, at once; the sharp one takes its place when it is drawn.
function fvShow(i) {
  if (!FV.el) return;
  const n = fvCount(), tok = ++FV.tok, box = $(".fv", FV.el), img = $(".fv-img", FV.el);
  FV.i = i = Math.max(0, Math.min(n - 1, i));
  const near = fvDeck() ? $(`.dv-s[data-i="${i}"] img.dv-img`) : PVX.page === i ? $("#pvStage .pv-pg") : null;
  const shape = p => { FV.el.classList.toggle("tall", p.naturalWidth < p.naturalHeight); FV.el.style.setProperty("--ar", String(p.naturalWidth / p.naturalHeight)); };
  const put = p => { if (tok !== FV.tok || !FV.el) return; shape(p); img.src = p.getAttribute("src"); img.classList.remove("loading"); };
  if (near?.complete && near.naturalWidth) put(near); else img.classList.add("loading");
  const wide = FV.el.classList.contains("tall") ? box.clientWidth : Math.max(box.clientWidth, 1), px = wide * Math.min(3, devicePixelRatio || 1);
  const w = FV_BUCKETS.find(b => b >= px) || FV_BUCKETS[FV_BUCKETS.length - 1];
  const sharp = new Image();
  sharp.onload = () => { put(sharp); if (tok === FV.tok && i + 1 < n) new Image().src = fvSrc(i + 1, w); };      // and the next one, so that moving on is instant
  sharp.onerror = () => { if (tok === FV.tok) img.classList.remove("loading"); };
  sharp.src = fvSrc(i, w);
  box.scrollTop = 0;
  box.setAttribute("aria-label", pvPageName(i, fvDeck()));
  pvSayPage(img.parentElement, img, i, fvDeck());
  $(".fv-say b", FV.el).textContent = `${i + 1} / ${n}`;
  fvHint();
}
function fvHint() { FV.el?.classList.remove("still"); clearTimeout(FV.quiet); FV.quiet = setTimeout(() => FV.el?.classList.add("still"), 3000); }
function fvClose(back) {
  const el = FV.el, i = FV.i; if (!el) return;
  FV.el = null; FV.tok++; clearTimeout(FV.quiet); el.remove();
  if (!back) return;                                 // the preview itself closed, or shows another file
  if (fvDeck()) dvGo(i, false, true); else if (PVX.page !== i) pvGo(i);
  requestAnimationFrame(() => (fvDeck() ? $(".dv-scroll") : $(".pv-pagewrap"))?.focus({preventScroll: true}));
}
window.addEventListener("keydown", e => {
  if (!FV.el) return;
  e.stopImmediatePropagation();                      // Esc closes this and nothing behind it; the app's own shortcuts wait
  const box = $(".fv", FV.el), k = pvKeyName(e), left = box.scrollHeight - box.clientHeight - box.scrollTop, tall = box.scrollHeight > box.clientHeight + 2;
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const go = i => { e.preventDefault(); if (i !== FV.i && i >= 0 && i < fvCount()) fvShow(i); else fvHint(); };
  const page = (d, room) => { if (tall && room > 2) { e.preventDefault(); box.scrollBy({top: d * box.clientHeight * .9, behavior: dvReduced() ? "auto" : "smooth"}); } else go(FV.i + d); };
  if (k === "Escape") { e.preventDefault(); fvClose(true); }
  else if (k === "ArrowRight") go(FV.i + 1); else if (k === "ArrowLeft") go(FV.i - 1);
  else if (k === "ArrowDown") { if (!tall) go(FV.i + 1); } else if (k === "ArrowUp") { if (!tall) go(FV.i - 1); }
  else if (k === "PageDown" || (k === " " && !e.shiftKey)) page(1, left); else if (k === "PageUp" || k === " ") page(-1, box.scrollTop);
  else if (k === "Home") go(0); else if (k === "End") go(fvCount() - 1);
  else if (k === "Tab") e.preventDefault();
}, true);
