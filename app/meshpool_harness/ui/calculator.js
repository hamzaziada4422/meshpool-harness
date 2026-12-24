/* A small calculator in a reply (G4): sliders for a few numbers and the results that follow from them. A ```calculator
   block is data: {"title", "inputs": [{"name", "label", "value", "min", "max", "step", "unit"}], "results": [{"label",
   "formula", "unit"}]}. A formula is read here, sign by sign, and never given to the browser to run: numbers, the names
   of the inputs, + - * / ^ ( ) and min, max, round. Number formats and the reading of clumsy JSON are the charts'. */
const calcFence = info => /^(calculator|calc)$/i.test(info.trim());
// formula, {name: number} -> a number; throws "formula" when it cannot be read.
function calcRun(src, vars) {
  const toks = String(src).match(/\d+\.?\d*(?:e[+-]?\d+)?|\.\d+|[\p{L}_][\p{L}\p{N}_]*|\S/gu) || []; let i = 0, deep = 0;
  const no = () => { throw new Error("formula"); }, eat = t => toks[i] === t && ++i > 0, fns = {min: Math.min, max: Math.max, round: (x, d = 0) => { const p = 10 ** d; return Math.round(x * p) / p; }};
  const atom = () => {
    const t = toks[i++]; if (t === undefined || ++deep > 500) no();
    if (/^[\d.]/.test(t)) return /\d/.test(t) ? +t : no();
    if (t === "(") { const v = sum(); return eat(")") ? v : no(); }
    if (Object.hasOwn(fns, t) && eat("(")) { const a = [sum()]; while (eat(",")) a.push(sum()); return eat(")") ? fns[t](...a) : no(); }
    return Object.hasOwn(vars, t) ? vars[t] : no();
  };
  const sign = () => eat("-") ? -sign() : eat("+") ? sign() : pow();
  const pow = () => { const a = atom(); return eat("^") || toks[i] === "*" && toks[i + 1] === "*" && (i += 2) ? a ** sign() : a; };
  const times = () => { let a = sign(); for (;;) { if (eat("*") || eat("\u00d7")) a *= sign(); else if (eat("/") || eat("\u00f7")) a /= sign(); else if (eat("%")) a /= 100; else return a; } };
  const sum = () => { let a = times(); for (;;) { if (eat("+")) a += times(); else if (eat("-") || eat("\u2212")) a -= times(); else return a; } };
  const v = sum(); return i === toks.length ? v : no();
}
const calcTidy = n => +n.toPrecision(12), calcShow = (n, unit) => chVal(chFmt(Math.abs(n) >= 1 || !n ? Math.round(n * 100) / 100 : +n.toPrecision(3), unit));
function calcRead(source) {
  const r = chJSON(String(source || "").trim()), o = r.v, num = v => { const x = chNum(v); return "n" in x ? x.n : null; };
  if (r.cut || !chObj(o) || !Array.isArray(o.inputs) || !Array.isArray(o.results)) return {bad: r.cut ? "calc.cut" : "calc.bad", title: chObj(o) ? chText(o.title) : ""};
  const ins = o.inputs.filter(chObj).slice(0, 8).map((x, i) => {
    const v = num(x.value ?? x.default) ?? num(x.min) ?? 0; let lo = num(x.min) ?? Math.min(0, v), hi = num(x.max) ?? (v > 0 ? v * 3 : lo + 100); lo = Math.min(lo, v); hi = Math.max(hi, v); if (lo === hi) hi = lo + 1;
    const st = num(x.step); return {name: chText(x.name).trim() || "x" + (i + 1), label: chText(x.label || x.name), v, lo, hi, step: st > 0 ? st : Math.min([v, lo, hi].every(Number.isInteger) ? 1 : .01, chStep((hi - lo) / 100)), unit: chUnit(x.unit)};
  });
  const outs = o.results.filter(chObj).slice(0, 8).map(x => ({label: chText(x.label || x.name), formula: chText(x.formula ?? x.value), unit: chUnit(x.unit)}));
  return ins.length && outs.length ? {title: chText(o.title), ins, outs} : {bad: "calc.bad", title: chText(o.title)};
}
function calcMount(b, live) {
  const wait = b.dataset.open === "1" && live, key = (wait ? 1 : 0) + b.dataset.calc; if (wait && b._key) return; if (b._key === key) return; b._key = key;
  if (wait) return b.replaceChildren(chEl("div", "ch-wait", T("calc.loading")));
  const c = calcRead(b.dataset.calc), rtl = MP_LANG === "ar" || crDir(c.title || c.ins?.[0].label) === "rtl", list = [], vars = {}; b.dir = rtl ? "rtl" : "ltr"; if (c.title) list.push(chEl("div", "ch-title", c.title));
  if (c.bad) return b.replaceChildren(...list, chEl("div", "ch-note", T(c.bad)));
  const outs = [], work = () => { let why = ""; for (const o of outs) { let v = null; try { v = calcRun(o.formula, vars); } catch (e) { why ||= T("calc.formula", {name: o.label}); } if (v !== null && !Number.isFinite(v)) { v = null; why ||= T("calc.zero", {name: o.label}); } o.el.textContent = v === null ? T("chart.none") : calcShow(v, o.unit); } if (note.textContent !== why) note.textContent = why; }, note = chEl("div", "ch-note");
  for (const x of c.ins) {
    const l = chEl("label", "calc-in"), nm = chEl("span", "", x.label), r = chEl("input"), v = chEl("b"); nm.dir = "auto"; vars[x.name] = x.v;
    Object.assign(r, {type: "range", min: x.lo, max: x.hi, step: "any", value: x.v}); r.setAttribute("aria-label", x.label);
    const fill = n => r.style.setProperty("--at", `${(n - x.lo) / (x.hi - x.lo) * 100}%`);
    const set = n => { n = calcTidy(Math.min(x.hi, Math.max(x.lo, n))); vars[x.name] = n; r.value = n; fill(n); v.textContent = chVal(chFmt(n, x.unit)); r.setAttribute("aria-valuetext", chFmt(n, x.unit)); work(); };
    r.oninput = () => set(x.lo + Math.round((+r.value - x.lo) / x.step) * x.step);
    r.onkeydown = e => { const up = e.key === "ArrowUp" || e.key === (rtl ? "ArrowLeft" : "ArrowRight") ? 1 : e.key === "ArrowDown" || e.key === (rtl ? "ArrowRight" : "ArrowLeft") ? -1 : e.key === "PageUp" ? 10 : e.key === "PageDown" ? -10 : 0; if (up) { e.preventDefault(); set(vars[x.name] + up * x.step); } else if (e.key === "Home" || e.key === "End") { e.preventDefault(); set(e.key === "Home" ? x.lo : x.hi); } };
    fill(x.v); v.textContent = chVal(chFmt(x.v, x.unit)); r.setAttribute("aria-valuetext", chFmt(x.v, x.unit)); l.append(nm, r, v); list.push(l);
  }
  const box = chEl("div", "calc-outs"); c.outs.forEach((o, i) => { const d = chEl("div"), nm = chEl("span", "", o.label), el = chEl("output"); nm.dir = "auto"; el.dataset.r = i; d.append(nm, " ", el); box.append(d); outs.push({...o, el}); });
  b.replaceChildren(...list, box, note); work();
}
// Copy: the numbers as they stand now.
function calcCopy(b) {
  const out = document.createDocumentFragment(), t = chEl("table"), row = (a, v) => { const r = chEl("tr"); r.append(chEl("td", "", a), chEl("td", "", v)); t.append(r); };
  const h = $(".ch-title", b); if (h) out.append(chEl("p")), out.lastChild.append(chEl("strong", "", h.textContent));
  $$(".calc-in", b).forEach(l => row($("span", l).textContent, $("b", l).textContent)); $$(".calc-outs > div", b).forEach(d => row($("span", d).textContent, $("output", d).textContent));
  const n = $(".ch-note", b)?.textContent; if (t.rows.length) out.append(t); if (n) out.append(chEl("p", "", n)); return out;
}
