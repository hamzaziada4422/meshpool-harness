/* Charts in a reply (G4), second half: drawing. chartread.js turns a block into data; here the data becomes a list of
   simple shapes (chPlot), which are put on the page as SVG, on a canvas for the picture (page fonts, no loading), or in
   a file as SVG text. Nothing from a reply is ever HTML or script: every word goes in with textContent.
   For Copy, export and files there is one function: chartParts(source). */
const CH = {on: false, parts: new Map(), low: 340};
const CH_LIGHT = {1: "#257de0", 2: "#f47230", 3: "#00b894", 4: "#f2a600", 5: "#ee7fac", 6: "#008a17", 7: "#6a4ce2", 8: "#ec4647", ink: "#171717", ink2: "#5c5c5c", grid: "#e3e3e3", zero: "#9a9a9a", bg: "#ffffff"};
const CH_ONPAGE = Object.fromEntries(Object.keys(CH_LIGHT).map(k => [k, `var(--ch-${k})`]));
const CH_FONT = '"IBM Plex Sans","Segoe UI",system-ui,sans-serif';
let chPen = null;
const chW = (s, size = 12, bold) => { chPen ||= document.createElement("canvas").getContext("2d"); chPen.font = `${bold ? 600 : 400} ${size}px ${CH_FONT}`; return chPen.measureText(s).width * 1.03; };
const chClip = (s, w, size) => { if (chW(s, size) <= w) return s; let a = 0, b = s.length; while (a < b) { const m = (a + b + 1) >> 1; if (chW(s.slice(0, m).trimEnd() + "\u2026", size) <= w) a = m; else b = m - 1; } return s.slice(0, a).trimEnd() + "\u2026"; };
// A word of the other direction inside a picture keeps its own order.
const chBidi = s => crDir(s) === "rtl" ? "\u2067" + s + "\u2069" : s;

/* ---------- numbers ---------- */
const chVal = s => crDir(s) === "rtl" ? s : ltr(s);
// "$1,234.5", "12%", "5 kg", "$120k": exactly the number that was sent. year: 2024, not 2,024.
function chFmt(n, unit, year) { return chWith(year ? String(n) : n.toLocaleString("en-US", {maximumFractionDigits: 20}), unit); }
function chWith(t, unit) {
  const m = /^((?:[A-Z]{0,3}[$\u00a2-\u00a5\u20a0-\u20cf\ufdfc]))\s?(.*)$/.exec(unit || "");
  if (m) return (t[0] === "-" ? "-" : "") + m[1] + t.replace("-", "") + m[2];
  return !unit ? t : /^[%\u2030\u00b0]/.test(unit) || /^(k|M|bn)$/.test(unit) ? t + unit : crDir(unit) === "rtl" ? `\u2066${t}\u2069 ${unit}` : `${t} ${unit}`;
}
// Beside an axis there is little room: $2M. A unit that is a word stands once, over the axis.
const chShort = unit => !unit || unit.length <= 3 || /^[A-Z]{0,3}[$\u00a2-\u00a5\u20a0-\u20cf]/.test(unit);
function chTick(n, unit, step) {
  const big = Math.abs(n) >= 1e4 && !/(k|K|M|m|bn|B)$/.test(unit || "") && step >= 100, dp = Math.max(0, Math.min(10, -Math.floor(Math.log10(step) + 1e-9) + (Math.abs(step / 10 ** Math.floor(Math.log10(step) + 1e-9) - 2.5) < .01 ? 1 : 0)));
  const t = Math.abs(n) >= 1e15 || step < 1e-9 ? n.toExponential(1) : big ? n.toLocaleString("en-US", {notation: "compact", maximumFractionDigits: 2}) : n.toLocaleString("en-US", {maximumFractionDigits: dp});
  return chWith(t, chShort(unit) ? n ? unit : unit.replace(/(.)(k|K|M|bn|B)$/, "$1") : "");
}
const chName = (d, k) => d.series?.[k].name || (d.series?.length > 1 ? T("chart.series", {n: k + 1}) : d.y || d.title || T("chart.value"));
const chYears = ns => ns.length > 0 && ns.every(n => Number.isInteger(n) && n >= 1500 && n <= 2200);
function chLabel(d, i) {
  if (!d.bins) return d.labels[i];
  const {from, step, whole, unit} = d.bins, a = +(from + i * step).toPrecision(12), b = +(from + (i + 1) * step - (whole ? 1 : 0)).toPrecision(12);
  return whole && a === b ? chFmt(a, unit) : T("chart.range", {a: chFmt(a, unit), b: chFmt(b, unit)});
}
// The table: what a screen reader, a copy and "Show the numbers" have. null in a cell is a missing value.
function chTable(d) {
  if (d.why) return {head: d.head.map((h, i) => h || (i ? T("chart.value") : "")), rows: d.rows.map(r => r.map(x => x === null ? T("chart.none") : typeof x === "number" ? chFmt(x, "") : x))};
  if (d.points) {
    const many = d.names.length > 1, yx = chYears(d.points.map(p => p.x));
    return {head: [...(many ? [""] : []), d.x || "x", d.y || "y"], rows: d.points.map(p => [...(many ? [d.names[p.s] || T("chart.series", {n: p.s + 1})] : []), chFmt(p.x, d.xunit, yx), chFmt(p.y, d.unit)])};
  }
  const head = d.bins ? [d.x, T("chart.count")] : [d.x, ...d.series.map((s, k) => d.series.length < 2 && !s.name && !d.y ? T("chart.value") : chName(d, k))];
  return {head, rows: d.labels.map((_, i) => [chLabel(d, i), ...d.series.map(s => s.values[i] === null ? T("chart.none") : chFmt(s.values[i], s.unit))])};
}

/* ---------- the shapes ---------- */
// Round steps that hold every value. zero: bars and areas are lengths, so their axis always starts at zero.
function chScale(vals, zero, want) {
  let lo = Math.min(...vals), hi = Math.max(...vals); if (zero || lo > 0 && lo < hi * .4) lo = Math.min(0, lo); if (zero || hi < 0 && hi > lo * .4) hi = Math.max(0, hi);
  if (lo === hi) { if (!lo) hi = 1; else if (zero) { if (lo > 0) lo = 0; else hi = 0; } else { const p = Math.abs(lo) * .1; lo -= p; hi += p; } }
  const step = chStep((hi - lo) / Math.max(1, want)), a = Math.floor(lo / step + 1e-9), b = Math.ceil(hi / step - 1e-9);
  return {lo: a * step, hi: b * step, step, ticks: Array.from({length: b - a + 1}, (_, i) => +((a + i) * step).toPrecision(12))};
}
// A label in at most three lines, or null when a word of it is wider than its place.
function chWrap(s, w) {
  const out = []; let cur = "";
  for (const x of s.split(/\s+/)) { if (chW(x) > w) return null; const t = cur ? cur + " " + x : x; if (chW(t) <= w) cur = t; else { out.push(cur); cur = x; } }
  out.push(cur); return out.length > 3 ? null : out;
}
const chCol = (d, k) => k % 8 + 1;
const chUnits = d => [...new Set(d.series.map(s => s.unit))];

// How the chart lies at this width, and how high the whole of it is: lying bars are as many lines as there are labels.
function chPlan(d, w) {
  if (d.points || /^(pie|ring|line|area)$/.test(d.kind)) return {flat: false, high: CH.low + (d.points || !d.series || d.kind === "pie" || d.kind === "ring" ? 0 : (chUnits(d).length - 1) * 150)};
  const units = chUnits(d), n = d.labels.length, bars = u => d.kind === "stacked" ? 1 : Math.max(1, d.series.filter(s => s.unit === u && s.type !== "line").length), most = Math.max(...units.map(bars)), slot = (w - 56) / n;
  const flat = !!d.flat || d.kind !== "combined" && !d.bins && (slot < most * 7 + 6 || d.labels.some(l => !chWrap(l, slot - 6)));
  return {flat, high: flat ? Math.max(CH.low, units.reduce((h, u) => h + n * chRow(bars(u)) + 44, 0) + 104) : CH.low + (units.length - 1) * 150};
}
const chRow = bars => bars < 2 ? 22 : bars * 13 + 9;

/* One plot -> {list, at: [{x, y, w, h}], w, h}: shapes in the order they are painted, and where label i is. */
function chPlot(d, w, h, o) {
  const list = [], put = (t, a) => { list.push({t, ...a}); return list[list.length - 1]; };
  const text = (s, x, y, a = {}) => put("text", {s: chBidi(s), x, y, size: 12, fill: "ink2", anchor: "start", cls: "ch-tick", ...a});
  const line = (x1, y1, x2, y2, stroke = "grid") => put("path", {d: `M${x1} ${y1}L${x2} ${y2}`, stroke, sw: 1});
  if (d.kind === "pie" || d.kind === "ring") return chPie(d, w, h, o, {list, put, text});
  const rtl = o.rtl, flat = o.flat, set = d.points ? null : d.series.map((s, k) => ({...s, k})).filter(s => s.unit === o.unit), n = d.points ? d.points.length : d.labels.length;
  const isBar = s => !/^(line|area)$/.test(d.kind) && s.type !== "line" && s.type !== "area", stacked = d.kind === "stacked" && !!set && set.length > 1, bars = set ? set.filter(isBar) : [];
  const vals = d.points ? d.points.map(p => p.y) : stacked ? d.labels.map((_, i) => set.reduce((a, s) => a + (s.values[i] || 0), 0)) : set.flatMap(s => s.values).filter(v => v !== null); if (!vals.length) vals.push(0);
  const unit = d.points ? d.unit : o.unit, zero = !d.points && (d.kind === "area" || bars.length > 0 || set.some(s => s.type === "area"));
  const at = [], sides = set ? bars.length === 1 || stacked ? 1 : bars.length : 0, per = stacked ? 1 : Math.max(1, bars.length);
  const over = [chShort(unit) ? "" : unit, d.points || d.bins || d.series.length === 1 && d.title !== d.y ? d.y : ""].filter(Boolean).join(", ");      // what the numbers are, once, over the axis
  let top = (over ? 26 : 8) + (o.gap || 0);
  if (over) text(chClip(over, w - 8), rtl ? w - 2 : 2, 13 + (o.gap || 0), {anchor: rtl ? "end" : "start"});
  const said = i => { const v = bars[0]?.values[i]; return v == null ? "" : chFmt(v, chShort(unit) ? unit : "").length <= 8 ? chFmt(v, chShort(unit) ? unit : "") : chTick(v, unit, Math.abs(v) >= 100 ? 100 : .01); };
  const labelled = !stacked && bars.length === 1 && set.length === 1;
  // rounded only at the end that says the value
  const slab = (x, y, bw, bh, r, end) => { r = Math.min(r, bw / 2, bh / 2); const [a, b, c, e] = {top: [r, r, 0, 0], bottom: [0, 0, r, r], right: [0, r, r, 0], left: [r, 0, 0, r]}[end] || [0, 0, 0, 0];
    return `M${x + a} ${y}H${x + bw - b}${b ? `Q${x + bw} ${y} ${x + bw} ${y + b}` : ""}V${y + bh - c}${c ? `Q${x + bw} ${y + bh} ${x + bw - c} ${y + bh}` : ""}H${x + e}${e ? `Q${x} ${y + bh} ${x} ${y + bh - e}` : ""}V${y + a}${a ? `Q${x} ${y} ${x + a} ${y}` : ""}Z`; };

  if (flat) {
    const full = d.labels.map((_, i) => chLabel(d, i)), gut = Math.min(w * .42, Math.max(...full.map(l => chW(l))) + 4), room = labelled ? Math.max(...full.map((_, i) => chW(said(i)))) + 10 : 12;
    const sc = chScale(vals, true, Math.max(2, Math.min(5, Math.floor((w - gut) / 80)))), below = sc.lo < 0, a0 = gut + 8 + (below && labelled ? room : 0), a1 = w - (labelled ? room : Math.max(12, chW(chTick(sc.hi, unit, sc.step)) / 2 + 2)), X = v => { const p = a0 + (v - sc.lo) / (sc.hi - sc.lo) * (a1 - a0); return rtl ? w - p : p; };
    const y0 = top, y1 = h - 22, rh = (y1 - y0) / n; let end = -1e9;
    for (const t of rtl ? [...sc.ticks].reverse() : sc.ticks) { const s = chTick(t, unit, sc.step), tw = chW(s), x = Math.min(w - tw / 2 - 1, Math.max(tw / 2 + 1, X(t))); line(X(t), y0, X(t), y1); if (x - tw / 2 > end + 8) { text(s, x, h - 6, {anchor: "middle"}); end = x + tw / 2; } }
    for (let i = 0; i < n; i++) {
      const y = y0 + i * rh, bh = Math.min(28, Math.max(2, (rh - Math.min(8, rh * .3)) / per - (per > 1 ? 2 : 0))), all = per * bh + (per > 1 ? (per - 1) * 2 : 0);
      at.push({x: 0, y, w, h: rh, cx: w / 2, cy: y + rh / 2}); text(chClip(full[i], gut), rtl ? w - gut : gut, y + rh / 2 + 4, {anchor: rtl ? "start" : "end"});
      let sum = 0;
      (stacked ? set : bars).forEach((s, j) => {
        const v = s.values[i]; if (v === null) return;
        const a = X(stacked ? sum : 0), b = X((stacked ? sum : 0) + v); sum += v; const yy = y + (rh - all) / 2 + (stacked ? 0 : j * (bh + 2)), x = Math.min(a, b), gap = stacked && Math.abs(b - a) > 3 ? 1 : 0;
        put("path", {d: slab(x + (gap && rtl ? 0 : gap), yy, Math.abs(b - a) - gap, bh, 3, stacked && j < set.length - 1 ? "" : b >= a ? "right" : "left"), fill: chCol(d, s.k), mark: "bar", s: s.k, i});
        if (labelled) text(said(i), b + (b < a || v < 0 && !rtl || v === 0 && rtl ? -5 : 5), y + rh / 2 + 4, {anchor: b < a || v === 0 && rtl ? "end" : "start", cls: "ch-val", fill: "ink", halo: true});
      });
    }
    line(X(0), y0, X(0), y1, "zero");
    return {list, at, w, h, down: true};
  }

  const tall = Math.max(2, Math.min(6, Math.floor((h - 60) / 42))), sc = chScale(vals, zero, tall), ticks = sc.ticks.map(t => chTick(t, unit, sc.step)), side = Math.max(...ticks.map(t => chW(t))) + 10;
  const left = rtl ? 8 : side, right = rtl ? w - side : w - 8;
  let xs = null, foot = 28, wrapped = null;
  if (d.points) { xs = chScale(d.points.map(p => p.x), false, Math.max(2, Math.floor((right - left) / 90))); const nm = [chShort(d.xunit) ? "" : d.xunit, d.x].filter(Boolean).join(", "); if (nm) { foot = 46; text(chClip(nm, right - left), (left + right) / 2, h - 5, {anchor: "middle"}); } }
  const slot = (right - left) / n, centre = d.points || !bars.length ? null : i => rtl ? right - slot * (i + .5) : left + slot * (i + .5);
  const full = d.points ? [] : d.labels.map((_, i) => chLabel(d, i));
  if (centre) { wrapped = full.map(l => chWrap(l, slot - 6)); if (wrapped.some(x => !x)) wrapped = null; else foot = 14 + 15 * Math.max(...wrapped.map(x => x.length)); }
  const named = d.bins && d.x ? 18 : 0; if (named) { text(chClip(d.x, right - left), (left + right) / 2, h - 5, {anchor: "middle"}); foot += named; }
  if (labelled) top += 14;
  const y1 = h - foot - (labelled && sc.lo < 0 ? 14 : 0), Y = v => y1 - (v - sc.lo) / (sc.hi - sc.lo) * (y1 - top), edge = Math.min(14, (right - left) / 8);
  const X = d.points ? v => { const p = (v - xs.lo) / (xs.hi - xs.lo); return rtl ? right - p * (right - left) : left + p * (right - left); }
    : centre || (i => { const p = n < 2 ? .5 : i / (n - 1); return rtl ? right - edge - p * (right - left - 2 * edge) : left + edge + p * (right - left - 2 * edge); });
  sc.ticks.forEach((t, i) => { line(left, Y(t), right, Y(t)); text(ticks[i], rtl ? w - 2 : side - 8, Y(t) + 4, {anchor: "end"}); });
  // the names under the axis: all of them in lines, or every second, third ... one where they would run into each other
  if (wrapped) wrapped.forEach((ls, i) => text(ls.join(" "), X(i), h - foot + 20, {anchor: "middle", lines: ls.map(chBidi)}));
  else {
    const names = d.points ? xs.ticks.map(t => [X(t), chTick(t, d.xunit, xs.step)]) : full.map((l, i) => [X(i), chClip(l, Math.min(180, w * .45))]), yy = h - foot + 20;
    if (d.points && chYears(xs.ticks)) names.forEach((x, i) => { x[1] = chWith(String(xs.ticks[i]), chShort(d.xunit) ? d.xunit : ""); });
    const boxes = names.map(([x, s]) => { const tw = chW(s); return {s, w: tw, x: Math.min(w - tw / 2 - 1, Math.max(tw / 2 + 1, x))}; });
    let by = 1; const fits = k => { let last = null; for (let i = 0; i < boxes.length; i += k) { const b = boxes[i]; if (last && Math.abs(b.x - last.x) < (b.w + last.w) / 2 + 10) return false; last = b; } return true; };
    while (by < boxes.length && !fits(by)) by++;
    boxes.forEach((b, i) => { if (i % by === 0) text(b.s, b.x, yy, {anchor: "middle"}); });
  }
  if (sc.lo <= 0 && sc.hi >= 0) line(left, Y(0), right, Y(0), "zero");
  if (d.points) {
    d.points.forEach((p, i) => { const x = X(p.x), y = Y(p.y); at.push({x: x - 5, y: y - 5, w: 10, h: 10, cx: x, cy: y, near: true}); put("circle", {x, y, r: d.points.length > 400 ? 2.5 : 4.5, fill: chCol(d, p.s), stroke: "bg", sw: 1, mark: "point", s: p.s, i}); });
    return {list, at, w, h};
  }
  for (let i = 0; i < n; i++) { const a = centre ? X(i) - slot / 2 : Math.max(left, X(i) - slot / 2); at.push({x: a, y: top - (labelled ? 14 : 0), w: slot, h: y1 - top + (labelled ? 14 : 0), cx: X(i), cy: 0, line: !centre}); }
  if (bars.length) {
    const wide = d.bins ? slot - 2 : Math.min(56, slot * .72 / sides), gap = sides > 1 ? 2 : 0;
    const show = labelled && full.every((_, i) => chW(said(i)) <= slot - 2);
    for (let i = 0; i < n; i++) {
      let sum = 0;
      bars.forEach((s, j) => {
        const v = s.values[i]; if (v === null) return;
        const from = Y(stacked ? sum : 0), to = Y((stacked ? sum : 0) + v), j2 = rtl ? sides - 1 - j : j, x = stacked || sides < 2 ? X(i) - wide / 2 : X(i) - sides * wide / 2 + j2 * wide + gap / 2; sum += v;
        const seam = stacked && from - to > 3 ? 1 : 0;
        put("path", {d: slab(x, Math.min(from, to), wide - gap, Math.abs(from - to) - seam, d.bins ? 2 : 3, stacked && bars.slice(j + 1).some(q => q.values[i]) ? "" : v < 0 ? "bottom" : "top"), fill: chCol(d, s.k), mark: "col", s: s.k, i});
        if (show) text(said(i), X(i), v < 0 ? to + 14 : to - 5, {anchor: "middle", cls: "ch-val", fill: "ink", halo: true});
      });
    }
  }
  for (const s of set.filter(x => !isBar(x))) {
    const runs = []; let run = null;
    s.values.forEach((v, i) => { if (v === null) { run = null; return; } if (!run) runs.push(run = []); run.push([+X(i).toFixed(2), +Y(v).toFixed(2), i]); });
    const path = runs.map(r => "M" + r.map(p => `${p[0]} ${p[1]}`).join("L")).join(""), area = d.kind === "area" || s.type === "area";
    if (area) put("path", {d: runs.map(r => `M${r[0][0]} ${Y(0)}L${r.map(p => `${p[0]} ${p[1]}`).join("L")}L${r[r.length - 1][0]} ${Y(0)}Z`).join(""), fill: chCol(d, s.k), alpha: .16, mark: "area", s: s.k});
    put("path", {d: path, stroke: chCol(d, s.k), sw: 2, ...(area ? {} : {mark: "line", s: s.k})});
    const dots = n <= 20; for (const r of runs) for (const [x, y, i] of r) if (dots || r.length === 1) put("circle", {x, y, r: 3.5, fill: chCol(d, s.k), stroke: "bg", sw: 1.5, i});
  }
  return {list, at, w, h, tips: set.map(s => s.values.map(v => v === null ? null : Y(v)))};
}
// A pie has its parts written beside it, in the order they go round: name, value and share.
function chPie(d, w, h, o, {list, put, text}) {
  const v = d.series[0].values, unit = d.series[0].unit, sum = v.reduce((a, b) => a + b, 0), n = v.length, rtl = o.rtl, r = Math.max(40, Math.min(h / 2 - 8, w * .22)), cx = rtl ? w - r - 10 : r + 10, cy = h / 2, at = [];
  let a = -Math.PI / 2; const inner = d.kind === "ring" ? r * .6 : 0, P = (q, z) => `${(cx + z * Math.cos(q)).toFixed(2)} ${(cy + z * Math.sin(q)).toFixed(2)}`;
  const row = Math.min(28, h / n), y0 = cy - row * n / 2, x0 = 2 * r + 34, most = w - x0 - 22;
  const share = x => { const p = x / sum * 100; return p > 0 && p < .1 ? "<0.1%" : p < 100 && p > 99.9 ? ">99.9%" : `${+p.toFixed(1)}%`; };
  const says = v.map(x => unit === "%" ? chFmt(x, unit) : `${chFmt(x, unit).length > 12 ? chTick(x, unit, 100) : chFmt(x, unit)} (${share(x)})`), vw = Math.max(...says.map(s => chW(s, 12, true))), room = Math.min(most, Math.max(...d.labels.map(l => chW(l))) + vw + 40), xe = x0 + 20 + room;
  v.forEach((x, i) => {
    const b = a + Math.min(x / sum, .99999) * 2 * Math.PI, big = b - a > Math.PI ? 1 : 0, mid = (a + b) / 2, y = y0 + row * i;
    if (x > 0) put("path", {d: `M${P(a, r)}A${r} ${r} 0 ${big} 1 ${P(b, r)}` + (inner ? `L${P(b, inner)}A${inner} ${inner} 0 ${big} 0 ${P(a, inner)}Z` : `L${cx} ${cy}Z`), fill: i + 1, stroke: n > 1 && x < sum ? "bg" : null, sw: 1.5, mark: "slice", s: 0, i});
    at.push({x: x0 - 8, y, w: w - x0 + 8, h: row, cx: cx + r * .7 * Math.cos(mid), cy: cy + r * .7 * Math.sin(mid), arc: [a, a + x / sum * 2 * Math.PI]});
    if (rtl) at[i].x = 0;
    const X = p => rtl ? w - p : p, ty = y + row / 2 + 4;
    put("rect", {x: rtl ? w - x0 - 10 : x0, y: y + row / 2 - 5, w: 10, h: 10, r: 2, fill: i + 1});
    text(chClip(d.labels[i], Math.max(24, room - vw - 8)), X(x0 + 18), ty, {anchor: rtl ? "end" : "start", fill: "ink"});
    text(says[i], X(xe), ty, {anchor: rtl ? "start" : "end"});
    a = a + x / sum * 2 * Math.PI;
  });
  return {list, at, w, h, down: true, pie: {cx, cy, r, inner}};
}

/* ---------- shapes -> page, picture, file ---------- */
const CH_NS = "http://www.w3.org/2000/svg";
function chSVG(list, w, h, C) {
  const el = (n, a) => { const e = document.createElementNS(CH_NS, n); for (const k in a) if (a[k] != null) e.setAttribute(k, a[k]); return e; }, svg = el("svg", {width: w, height: h, viewBox: `0 0 ${w} ${h}`});
  svg.style.direction = "ltr";                                                                    // the shapes are mirrored already
  for (const s of list) {
    const a = s.t === "circle" ? {cx: s.x, cy: s.y, r: s.r} : s.t === "rect" ? {x: s.x, y: s.y, width: s.w, height: s.h, rx: s.r} : s.t === "path" ? {d: s.d} : {x: s.x, y: s.y, "text-anchor": s.anchor, "font-size": s.size, "font-weight": s.bold ? 600 : null}, e = el(s.t, a);
    if (s.dy) e.setAttribute("transform", `translate(0 ${s.dy})`);
    e.style.fill = s.fill ? C[s.fill] : "none"; if (s.stroke) { e.style.stroke = C[s.stroke]; e.style.strokeWidth = s.sw; e.style.strokeLinejoin = "round"; } if (s.alpha) e.style.fillOpacity = s.alpha;
    if (s.halo) { e.style.paintOrder = "stroke"; e.style.stroke = C.bg; e.style.strokeWidth = 4; e.style.strokeLinejoin = "round"; }      // a grid line does not run through a number
    if (s.cls) e.setAttribute("class", s.cls);
    if (s.mark) { e.dataset.mark = s.mark; e.dataset.s = s.s; if (s.i != null) e.dataset.i = s.i; }
    if (s.lines && s.lines.length > 1) s.lines.forEach((l, i) => { const t = el("tspan", {x: s.x, dy: i ? 15 : 0}); t.textContent = l + (i < s.lines.length - 1 ? " " : ""); e.append(t); }); else if (s.t === "text") e.textContent = s.s;
    svg.append(e);
  }
  return svg;
}
function chPNG(list, w, h, C) {
  const c = document.createElement("canvas"), k = 2; c.width = Math.round(w * k); c.height = Math.round(h * k); const g = c.getContext("2d"); g.scale(k, k); g.fillStyle = C.bg; g.fillRect(0, 0, w, h);
  for (const s of list) {
    g.save(); if (s.dy) g.translate(0, s.dy);
    if (s.t === "text") { g.fillStyle = C[s.fill]; g.font = `${s.bold ? 600 : 400} ${s.size}px ${CH_FONT}`; g.direction = "ltr"; g.textAlign = {start: "left", end: "right", middle: "center"}[s.anchor]; (s.lines || [s.s]).forEach((l, i) => { if (s.halo) { g.strokeStyle = C.bg; g.lineWidth = 4; g.lineJoin = "round"; g.strokeText(l, s.x, s.y); } g.fillText(l, s.x, s.y + i * 15); }); g.restore(); continue; }
    const p = s.t === "path" ? new Path2D(s.d) : new Path2D(); if (s.t === "circle") p.arc(s.x, s.y, s.r, 0, 7); if (s.t === "rect") p.rect(s.x, s.y, s.w, s.h);
    if (s.fill) { g.globalAlpha = s.alpha || 1; g.fillStyle = C[s.fill]; g.fill(p); g.globalAlpha = 1; }
    if (s.stroke) { g.strokeStyle = C[s.stroke]; g.lineWidth = s.sw; g.lineJoin = "round"; g.stroke(p); }
    g.restore();
  }
  return c.toDataURL("image/png");
}
const chRtl = d => MP_LANG === "ar" || crDir([d.title, ...(d.labels || d.names || [])].join(" ")) === "rtl";
const chLegend = d => d.points ? d.names.length > 1 ? d.names.map((x, k) => x || T("chart.series", {n: k + 1})) : [] : d.series.length > 1 ? d.series.map((_, k) => chName(d, k)) : [];
const chNote = d => d.why || d.note ? T("chart.why_" + (d.why || d.note)) : "";
// The plots of one chart: one for each unit, one under the other, so there are never two scales in one picture.
function chPlots(d, w, h, plan) {
  const units = d.points || !d.series ? [""] : chUnits(d), rtl = chRtl(d); if (units.length < 2) return [chPlot(d, w, h, {unit: units[0], rtl, flat: plan.flat})];
  return units.map((unit, i) => chPlot(d, w, Math.floor(h / units.length), {unit, rtl, flat: plan.flat, gap: i ? 12 : 0}));
}
// The whole chart on white, with its title, names and note, for paper, slides and mail.
function chWhole(d) {
  const w = 760, pad = 24, rtl = chRtl(d), list = [], text = (s, x, y, a) => list.push({t: "text", s: chBidi(s), x, y, size: 13, fill: "ink2", anchor: rtl ? "end" : "start", ...a}), lines = (s, size, bold) => { const out = []; let cur = ""; for (const x of s.split(/\s+/)) { const t = cur ? cur + " " + x : x; if (cur && chW(t, size, bold) > w - 2 * pad) { out.push(cur); cur = x; } else cur = t; } out.push(cur); return out.slice(0, 3).map(l => chClip(l, w - 2 * pad, size)); };
  const at = rtl ? w - pad : pad; let y = pad - 6;
  if (d.title) for (const l of lines(d.title, 18, true)) { y += 22; text(l, at, y, {size: 18, bold: true, fill: "ink"}); }
  const names = chLegend(d); if (names.length) { y += 24; let x = 0; names.forEach((nm, k) => { nm = chClip(nm, 220, 13); const tw = chW(nm, 13) + 34; if (x && x + tw > w - 2 * pad) { x = 0; y += 20; } list.push({t: "rect", x: rtl ? w - pad - x - 10 : pad + x, y: y - 10, w: 10, h: 10, r: 2, fill: k + 1}); text(nm, rtl ? w - pad - x - 16 : pad + x + 16, y); x += tw; }); }
  const plan = chPlan(d, w - 2 * pad), high = Math.max(340, plan.high - 60); y += 14;
  for (const p of chPlots(d, w - 2 * pad, high, plan)) { for (const s of p.list) { const q = {...s, x: s.x + pad, dy: y}; if (s.t === "path") q.shift = pad; list.push(q); } y += p.h; }
  const note = chNote(d); if (note) for (const l of lines(note, 13)) { y += 20; text(l, at, y + 4); }
  return {list: list.map(s => s.shift ? {...s, d: chShift(s.d, s.shift)} : s), w, h: Math.round(y + pad)};
}
// A path moved to the side: every x of its M, L, H, Q and A commands (V has none).
function chShift(d, by) {
  return d.replace(/([MLHVQAZ])([^MLHVQAZ]*)/g, (_, c, a) => { const v = a.trim() ? a.trim().split(/[\s,]+/).map(Number) : [], xs = {M: [0], L: [0], H: [0], Q: [0, 2], A: [5]}[c] || []; for (const i of xs) v[i] = +(v[i] + by).toFixed(2); return c + v.join(" "); });
}

/* For Copy, export and files: source (the text of the block) -> {source, title, note, head, rows, png, svg}. png is a
   data: address on white; png and svg are null when there is only a table. chartParts is the same as a promise. */
function chParts(source, open) {
  const src = String(source || "").trim(), key = (open ? 1 : 0) + src, had = CH.parts.get(key); if (had) return had;
  const d = chartRead(src, open), out = {source: src, title: d.title, note: chNote(d), ...chTable(d), png: null, svg: null};
  if (!d.why) { const a = chWhole(d), s = chSVG(a.list, a.w, a.h, CH_LIGHT); s.setAttribute("xmlns", CH_NS); s.style.background = "#fff"; s.style.fontFamily = CH_FONT; s.setAttribute("role", "img"); s.setAttribute("aria-label", chSays(d)); out.svg = new XMLSerializer().serializeToString(s); out.png = chPNG(a.list, a.w, a.h, CH_LIGHT); }
  CH.parts.set(key, out); if (CH.parts.size > 24) CH.parts.delete(CH.parts.keys().next().value);
  return out;
}
async function chartParts(source) { try { await document.fonts.ready; } catch (e) { /* an old web view */ } return chParts(source); }
const chSays = d => [d.title, T("chart.kind_" + d.kind)].filter(Boolean).join(". ");

/* ---------- the chart in the reply ---------- */
const chEl = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
function chTableEl(d) {
  const {head, rows} = chTable(d), t = chEl("table", "ch-table"), named = d.why || !d.points || d.names.length > 1, tr = chEl("tr"); if (!rows.length) return t;
  head.forEach(h => { const c = chEl(h ? "th" : "td", "", h); if (h) c.scope = "col"; c.dir = "auto"; tr.append(c); }); t.append(chEl("thead")); t.tHead.append(tr); const b = chEl("tbody"); t.append(b);
  for (const r of rows) { const row = chEl("tr"); r.forEach((x, i) => { const c = chEl(i || !named ? "td" : "th", "", i || !named ? chVal(x) : x); if (!i && named) { c.scope = "row"; c.dir = "auto"; } row.append(c); }); b.append(row); }
  return t;
}
// Makes the inside of one box. A box that is still being written says so, at the height it will have.
function chartMount(b, live) {
  const open = b.dataset.open === "1", src = b.dataset.chart, wait = open && live, key = `${open ? 1 : 0}${wait ? 1 : 0}${src}`; if (b._key === key) return;
  b._key = key;
  if (wait) {
    if (!b._wait) { b.dataset.state = "loading"; b.replaceChildren(chEl("div", "ch-wait", T("chart.loading"))); b._wait = true; }
    // the lines it has so far say how high it will be; it never gets lower while it grows
    const o = src[0] === "{" && chJSON(src).v || {}, n = (o.labels || o.data?.labels || []).length; if (n > 12 && n <= CH_LABELS && !/^(line|area)$/.test(chKind(o.type))) b.style.minHeight = Math.max(parseFloat(b.style.minHeight) || 0, n * 22 + 148) + "px";
    return;
  }
  const d = b._d = chartRead(src, open); b._wait = false;
  b.style.minHeight = ""; b.dir = chRtl(d) ? "rtl" : "ltr"; b.dataset.kind = d.why ? "table" : d.kind;
  const main = chEl("div", "ch-main"), table = chEl("div", "ch-tablew"), note = chNote(d); table.append(chTableEl(d));
  if (d.title) { const t = chEl("div", "ch-title", d.title); t.dir = "auto"; main.append(t); }
  const names = d.why ? [] : chLegend(d); if (names.length) { const l = chEl("div", "ch-legend"); names.forEach((x, k) => { const s = chEl("span", "", x), i = chEl("i"); i.style.background = `var(--ch-${k + 1})`; s.prepend(i); l.append(s); }); main.append(l); }
  if (d.why) { main.append(chEl("div", "ch-note", note)); table.classList.add("on"); b.dataset.state = "table"; b.replaceChildren(main, ...(d.rows.length ? [table] : [])); return; }
  const plot = chEl("div", "ch-plot"); plot.dataset.chPlot = ""; plot.tabIndex = 0; plot.setAttribute("role", "group"); plot.setAttribute("aria-label", `${chSays(d)}. ${T("chart.keys")}`);
  const pics = chEl("div", "ch-pics"); pics.setAttribute("aria-hidden", "true"); const tip = chEl("div", "ch-tip"); tip.setAttribute("aria-live", "polite"); plot.append(pics, tip); main.append(plot);
  if (note) main.append(chEl("div", "ch-note", note));
  const acts = chEl("div", "ch-acts"); for (const k of ["picture", "artifact", "numbers"]) { const x = chEl("button", "linkbtn", T("chart." + k)); x.type = "button"; x.dataset.ch = k; if (k === "numbers") x.setAttribute("aria-expanded", "false"); acts.append(x); }
  main.append(acts); b.replaceChildren(main, table); b._at = -1; chWire(b, plot, tip);
  b._ro?.disconnect(); let w0 = 0; b._ro = new ResizeObserver(() => { const w = Math.floor(b.clientWidth); if (w && w !== w0) { w0 = w; chLay(b, w); } }); b._ro.observe(b);
  const w = Math.floor(b.clientWidth); if (w) { w0 = w; chLay(b, w); } else b.dataset.state = "loading";
}
function chLay(b, w) {
  const d = b._d, main = $(".ch-main", b), plot = $("[data-ch-plot]", b), pics = $(".ch-pics", b); if (!plot) return;
  const plan = chPlan(d, w); main.style.height = plan.high + "px"; chPick(b, -1);
  const h = Math.max(120, Math.floor(plot.clientHeight)), plots = chPlots(d, w, h, plan); b._plots = plots;
  pics.replaceChildren(...plots.map(p => { const s = chSVG(p.list, p.w, p.h, CH_ONPAGE), hot = document.createElementNS(CH_NS, "g"); s.setAttribute("class", "ch-svg"); hot.setAttribute("class", "ch-hot"); s.prepend(hot); return s; }));
  b.dataset.state = "drawn";
}
// Shows label i (what the mouse is on, or the arrows chose): its name and every value that belongs to it.
function chPick(b, i, from) {
  const tip = $(".ch-tip", b), d = b._d, plots = b._plots || []; if (b._at === i || !tip) return; b._at = i;
  $$(".ch-hot", b).forEach(g => g.replaceChildren()); $$(".ch-dim", b).forEach(x => x.classList.remove("ch-dim"));
  if (i < 0) { tip.replaceChildren(); return; }
  const row = (k, name, v) => { const r = chEl("div"), s = chEl("i"); s.style.background = `var(--ch-${k})`; r.append(s); if (name) r.append(chEl("span", "", name)); r.append(" ", chEl("b", "", v)); return r; };
  if (d.points) { const p = d.points[i], yx = chYears(d.points.map(q => q.x)), nm = chLegend(d)[p.s]; tip.replaceChildren(...(nm ? [chEl("strong", "", nm)] : []), row(p.s + 1, d.x || "x", chVal(chFmt(p.x, d.xunit, yx))), row(p.s + 1, d.y || "y", chVal(chFmt(p.y, d.unit)))); }
  else { const pie = plots[0]?.pie, many = d.series.length > 1; tip.replaceChildren(chEl("strong", "", chLabel(d, i)), " ", ...d.series.flatMap((s, k) => [row(pie ? i + 1 : k + 1, many ? chName(d, k) : "", s.values[i] === null ? T("chart.none") : chVal(chFmt(s.values[i], s.unit))), " "])); }
  plots.forEach((p, n) => {
    const a = p.at[i], g = $$(".ch-hot", b)[n]; if (!a || !g) return;
    if (p.pie || d.points) $$("[data-mark]", $$(".ch-svg", b)[n]).forEach(m => m.classList.toggle("ch-dim", +m.dataset.i !== i));
    else { const r = document.createElementNS(CH_NS, "rect"), box = a.line ? {x: a.cx - .5, w: 1} : a; for (const [k, v] of [["x", box.x], ["y", a.y], ["width", box.w], ["height", a.h]]) r.setAttribute(k, v); g.append(r); if (a.line) r.setAttribute("class", "ch-cross"); }
    if (a.line) p.tips.forEach((t, k) => { if (t[i] == null) return; const c = document.createElementNS(CH_NS, "circle"); c.setAttribute("cx", a.cx); c.setAttribute("cy", t[i]); c.setAttribute("r", 6); g.append(c); });
  });
  const p = plots[0], a = p?.at[i]; if (!a) return;
  const W = p.w, tw = tip.offsetWidth, th = tip.offsetHeight, side = p.pie || p.down, x = from ? from.x : a.cx, y = from && side ? from.y : side || a.near ? a.cy : 0;
  const right = x + 14 + tw <= W; tip.style.left = Math.max(0, Math.min(W - tw, right ? x + 14 : x - tw - 14)) + "px"; tip.style.top = Math.max(-8, Math.min(p.h * plots.length - th, y - th / 2)) + "px";
}
function chWire(b, plot, tip) {
  const count = () => b._d.points ? b._d.points.length : b._d.labels.length;
  const find = e => {
    const r = $(".ch-pics", b).getBoundingClientRect(), x = e.clientX - r.left; let y = e.clientY - r.top, k = 0; const ps = b._plots || []; while (k < ps.length - 1 && y > ps[k].h) y -= ps[k++].h;
    const p = ps[k]; if (!p || x < 0 || x > p.w || y < 0 || y > p.h) return [-1];
    if (p.pie) { const {cx, cy, r: R, inner} = p.pie, q = Math.hypot(x - cx, y - cy); if (q <= R && q >= inner) { let an = Math.atan2(y - cy, x - cx); if (an < -Math.PI / 2) an += 2 * Math.PI; return [p.at.findIndex(s => an >= s.arc[0] && an < s.arc[1]), {x, y}]; } }
    if (b._d.points) { let best = -1, near = 28; p.at.forEach((s, i) => { const q = Math.hypot(x - s.cx, y - s.cy); if (q < near) { near = q; best = i; } }); return [best]; }
    if (!p.pie && !p.down && p.at[0]?.line) { let best = 0; p.at.forEach((s, i) => { if (Math.abs(x - s.cx) < Math.abs(x - p.at[best].cx)) best = i; }); return [best]; }
    const i = p.at.findIndex(s => x >= s.x && x <= s.x + s.w && y >= s.y && y <= s.y + s.h + (p.down ? 0 : 60)); return [i, p.down ? {x, y} : null];
  };
  const move = e => { const [i, from] = find(e); if (i !== b._at) chPick(b, i, from); };
  plot.addEventListener("pointermove", move); plot.addEventListener("pointerdown", move); plot.addEventListener("pointerleave", () => chPick(b, -1)); plot.addEventListener("blur", () => chPick(b, -1));
  plot.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const n = count(), at = b._at, on = b.dir === "rtl" ? "ArrowLeft" : "ArrowRight", back = b.dir === "rtl" ? "ArrowRight" : "ArrowLeft", down = b._plots?.[0]?.down;
    const to = e.key === on || down && e.key === "ArrowDown" ? Math.min(n - 1, at + 1) : e.key === back || down && e.key === "ArrowUp" ? Math.max(0, at < 0 ? n - 1 : at - 1) : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : e.key === "Escape" && at >= 0 ? -1 : null;
    if (to === null) return; e.preventDefault(); e.stopPropagation(); chPick(b, to);
  });
}

/* ---------- Save as picture, Open as artifact, Show the numbers ---------- */
document.addEventListener("click", async e => {
  const x = e.target.closest?.(".chart-box [data-ch]"); if (!x || x.disabled) return;
  const b = x.closest(".chart-box"), d = b._d;
  if (x.dataset.ch === "numbers") { const on = $(".ch-tablew", b).classList.toggle("on"); x.setAttribute("aria-expanded", String(on)); x.textContent = T(on ? "chart.numbers_hide" : "chart.numbers"); return; }
  x.disabled = true;
  try {
    const p = chParts(b.dataset.chart, b.dataset.open === "1"), name = p.title || T("chart.name");
    if (x.dataset.ch === "picture") {
      const r = await post("/api/chart/save", {name, png: p.png});
      toast(T("chart.saved", {name: ltr(r.name)}), 6000, {label: T("chart.show"), fn: () => post("/api/fs/reveal", {abs: r.path, root: "", path: ""}).catch(err => toast(err.message))});
    } else { const r = await post("/api/chart/artifact", {chat: S.cur?.id || "", name, html: chPage(p, chRtl(d))}); await openPreview(r.root, r.path); }
  } catch (err) { toast(err.message, 8000); }
  finally { x.disabled = false; }
});
// The chart as a page of its own: a picture and its table, no script, nothing loaded from anywhere.
function chPage(p, rtl) {
  const rows = (tag, r) => `<tr>${r.map((c, i) => `<${i ? tag : "th"}>${esc(c)}</${i ? tag : "th"}>`).join("")}</tr>`;
  return `<!doctype html>\n<html lang="${rtl ? "ar" : "en"}" dir="${rtl ? "rtl" : "ltr"}">\n<head>\n<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>${esc(p.title || T("chart.name"))}</title>\n<style>body{margin:0;background:#fff;color:#171717;font:14px/1.5 "IBM Plex Sans","Segoe UI",system-ui,sans-serif}main{max-width:900px;margin:0 auto;padding:16px}svg{display:block;width:100%;height:auto}table{border-collapse:collapse;margin:16px 24px}th,td{border:1px solid #ddd;padding:6px 12px;text-align:start;font-weight:400}td{text-align:end;font-variant-numeric:tabular-nums}thead th,thead td{font-weight:600}</style>\n</head>\n<body>\n<main>\n${p.svg || ""}\n<table>\n<thead>${rows("th", p.head)}</thead>\n<tbody>${p.rows.map(r => rows("td", r)).join("\n")}</tbody>\n</table>\n</main>\n</body>\n</html>\n`;
}
// Copy: the title, the picture and the table, in place of the box (copyreply.js).
function chCopy(b) {
  const p = chParts(b.dataset.chart, b.dataset.open === "1"), out = document.createDocumentFragment(), t = chEl("table");
  if (p.title) out.append(chEl("p")), out.lastChild.append(chEl("strong", "", p.title));
  const pic = p.png ? Object.assign(chEl("img"), {src: p.png, alt: p.title || T("chart.name"), width: 620}) : null; if (pic) out.append(chEl("p")), out.lastChild.append(pic);
  if (p.note) out.append(chEl("p", "", p.note));
  if (p.rows.length) { for (const [i, r] of [p.head, ...p.rows].entries()) { const tr = chEl("tr"); r.forEach((x, k) => tr.append(chEl(i ? "td" : "th", "", x))); if (i || r.some(Boolean)) t.append(tr); } out.append(t); }
  return [out, pic];
}

/* ---------- in the stream ---------- */
// A fence of a reply (app.js md) -> its box, or "" when it is no chart. Only inside a reply: a file's preview shows its source.
function chartFence(p, closed) {
  if (!CH.on) return "";
  const nl = p.indexOf("\n"), info = nl < 0 ? p : p.slice(0, nl), body = nl < 0 ? "" : closed ? p.slice(nl + 1) : p.slice(nl + 1).replace(/\n`{1,2}$/, "");      // half of its last fence is not its text
  if (nl < 0 && !closed && ["chart", "calculator", "json chart"].some(k => k.startsWith(info.trim().toLowerCase()))) return `<div class="ch-soon"></div>`;     // the first letters of its name
  if (typeof calcFence === "function" && calcFence(info)) return `<div class="calc-box" data-calc="${esc(body.trim())}"${closed ? "" : ` data-open="1"`}></div>`;
  return chartIs(info, body, closed) ? `<div class="chart-box" data-chart="${esc(body.trim())}"${closed ? "" : ` data-open="1"`}></div>` : "";
}
// The boxes of one reply. The same chart twice is shown once, and a copy still being written is not shown at all.
function chartBoxes(node, live) {
  const seen = [];
  for (const b of $$(".chart-box", node)) {
    const s = b.dataset.chart;
    if (seen.includes(s)) { b._ro?.disconnect(); b.className = "ch-twice"; b.hidden = true; b.replaceChildren(); continue; }
    b.hidden = b.dataset.open === "1" && seen.some(x => x.startsWith(s)); seen.push(s); if (!b.hidden) chartMount(b, live);
  }
  if (typeof calcMount === "function") for (const b of $$(".calc-box", node)) calcMount(b, live);
}
const _mdRenderCh = mdRender;
mdRender = function (node, text) { CH.on = true; let r; try { r = _mdRenderCh.apply(this, arguments); } finally { CH.on = false; } if (node.querySelector(".chart-box, .calc-box")) chartBoxes(node, S.cur?.live === node); return r; };
// The reply is over, or was stopped: a block that never closed is settled with what it holds.
const _evCh = ev010;
ev010 = function (ev) { _evCh(ev); if (/^(assistant|turn_end|interrupted|error)$/.test(ev.type)) $$(".msg-ai", colEl()).slice(-6).forEach(n => { if (n.querySelector(':is(.chart-box, .calc-box)[data-open="1"]')) chartBoxes(n, false); }); };
