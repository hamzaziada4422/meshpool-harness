/* Charts in a reply (G4), first half: the text of a ```chart block -> data. The form is the one make_pdf has:
     {"type": "column", "title": "Sales", "unit": "$", "labels": ["Q1", "Q2"], "values": [10, 20]}
   A weak model sends the same thing in other shapes: numbers as text, Chart.js, CSV, comments, half a block. They are read
   into the same data. What cannot be read for certain is not guessed: `why` names the sentence, and head and rows hold
   what was sent, for the table. Drawing is in charts.js. The whole contract: app/tests/test_reply_charts.py. */
const CH_KINDS = {column: "column", columns: "column", col: "column", vertical: "column", verticalbar: "column", bar: "bar", bars: "bar", horizontal: "bar", horizontalbar: "bar",
  line: "line", lines: "line", spline: "line", area: "area", scatter: "scatter", points: "scatter", scatterplot: "scatter", pie: "pie", ring: "ring", donut: "ring", doughnut: "ring",
  stacked: "stacked", stackedbar: "stacked", stackedcolumn: "stacked", combined: "combined", combo: "combined", mixed: "combined", histogram: "histogram", hist: "histogram"};
const CH_KEYS = /^(type|kind|chart|title|unit|labels|categories|values|series|points|data|x|y|options|xlabel|ylabel)$/i;
const CH_MISS = /^(|-|--|\u2013|\u2014|\.\.\.|n\/?a|nan|null|none|nil|undefined|unknown|no value|no data|missing)$/i;
const CH_MONEY = /^(?:[A-Z]{0,3}[$\u00a2-\u00a5\u20a0-\u20cf\ufdfc]|[A-Z]{3})$/;
const CH_LABELS = 40, CH_SERIES = 8;
const chKind = t => { const k = String(t || "").toLowerCase().replace(/chart|graph|plot$|[^a-z]/g, ""); return Object.hasOwn(CH_KINDS, k) ? CH_KINDS[k] : ""; };
const chObj = v => !!v && typeof v === "object" && !Array.isArray(v);
// Any value as the words for a table cell: never "[object Object]", never braces.
const chText = v => v == null ? "" : Array.isArray(v) ? v.map(chText).join(", ") : typeof v === "object" ? Object.entries(v).map(([k, x]) => `${k}: ${chText(x)}`).join(", ") : String(v);

/* JSON as models write it: comments, single or curly quotes, bare words, commas too many or missing. A text that stops
   halfway gives what was complete before it: the last number may be half a number, so it is left out. `open` holds the
   lists and objects that were still open. */
function chJSON(s) {
  let i = 0, cut = false; const open = new Set(), NONE = {};
  const skip = () => { for (;;) { const m = /^(?:\s+|\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$)|#[^\n]*)/.exec(s.slice(i, i + 4000)); if (!m) return; i += m[0].length; } };
  const text = () => {
    const q = s[i++], end = q === "\u201c" ? "\u201d" : q === "\u2018" ? "\u2019" : q; let out = "";
    for (; i < s.length; i++) {
      const c = s[i];
      if (c === end || q === "\u201c" && c === '"') { i++; return out; }
      if (c !== "\\") { out += c; continue; }
      const n = s[++i]; if (n === undefined) break;
      if (n === "u" && /^[0-9a-f]{4}$/i.test(s.slice(i + 1, i + 5))) { out += String.fromCharCode(parseInt(s.slice(i + 1, i + 5), 16)); i += 4; }
      else out += {n: " ", t: " ", r: "", b: "", f: ""}[n] ?? n;
    }
    cut = true; return NONE;
  };
  const bare = stop => {
    const m = stop.exec(s.slice(i)), t = (m ? s.slice(i, i + m.index) : s.slice(i)).trim(); i = m ? i + m.index : s.length;
    if (!m) { cut = true; return NONE; }
    return /^-?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(t) ? +t : /^(null|None|NaN|undefined)$/.test(t) ? null : /^true$/i.test(t) ? true : /^false$/i.test(t) ? false : t;
  };
  const value = deep => {
    skip(); const c = s[i];
    if (c === undefined || deep > 12) { cut = true; return NONE; }
    if (c === '"' || c === "'" || c === "\u201c" || c === "\u2018") return text();
    if (c !== "[" && c !== "{") return bare(/[,\]}\n]|\/\/|\/\*/);
    const list = c === "[", out = list ? [] : Object.create(null), end = list ? "]" : "}"; i++;
    for (;;) {
      skip(); while (s[i] === ",") { i++; skip(); }
      if (s[i] === undefined) { cut = true; open.add(out); return out; }
      if (s[i] === end) { i++; return out; }
      if (/[\]}]/.test(s[i])) return out;
      let k = "";
      if (!list) {
        k = /["'\u201c\u2018]/.test(s[i]) ? text() : bare(/[:\n,}]/); skip();
        if (k === NONE || s[i] === undefined) { cut = true; open.add(out); return out; }
        if (s[i] === ":" || s[i] === "=") i++; else continue;
      }
      const at = i, v = value(deep + 1);
      if (v !== NONE) { if (list) out.push(v); else out[k] = v; }
      if (cut) { open.add(out); return out; }
      if (i === at) i++;
    }
  };
  const v = value(0);
  return {v: v === NONE ? undefined : v, cut, open};
}

// One value: {n} a number, {} missing, {bad} not a plain number. unit: what stood beside it ("$", "%", "kg").
function chNum(v, loose) {
  if (typeof v === "number") return Number.isFinite(v) ? {n: v, unit: ""} : {};
  if (v == null) return {};
  if (typeof v !== "string") return {bad: true};
  let t = v.replace(/[\u0660-\u0669]/g, d => d.charCodeAt(0) - 0x660).replace(/[\u06f0-\u06f9]/g, d => d.charCodeAt(0) - 0x6f0).replace(/\u066b/g, ".").replace(/\u066c/g, ",").replace(/\u066a/g, "%")
    .replace(/[\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]/g, "").replace(/[\u00a0\u202f\u2009]/g, " ").replace(/^\+|\u2212/g, m => m === "+" ? "" : "-").trim();
  if (CH_MISS.test(t)) return {};
  let neg = false; const br = /^\((.+)\)$/.exec(t); if (br) { neg = true; t = br[1].trim(); }          // (40) in accounts is -40
  const m = /^(-?)\s*([^\d\s.,()-]{1,4})?\s*(-?)(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?: \d{3})+(?:\.\d+)?|\d*\.?\d+)(e[+-]?\d+)?\s*([^\d\s.,()[\]{}<>=:;+*]{0,14})$/i.exec(t);
  if (!m || m[2] && !CH_MONEY.test(m[2]) && !/^[~\u2248]$/.test(m[2]) || /^[~\u2248]/.test(m[2] || "")) return {bad: true};
  if (!loose && /^[1-9]\d{0,2}\.\d{3}$/.test(m[4])) return {bad: true};                           // 1.200: one point two, or 1200?
  let n = m[4].replace(/[, ]/g, ""), unit = m[6] || "", e = m[5] || "";
  const big = {k: 3, K: 3, M: 6, mn: 6, m: m[2] ? 6 : 0, B: 9, bn: 9, b: m[2] ? 9 : 0, T: m[2] ? 12 : 0}[unit];
  if (big && !e) { e = "e" + big; unit = ""; }                                                     // $1.2M is $1,200,000
  n = +(n + e); if (neg || m[1] || m[3]) n = -n;
  return Number.isFinite(n) ? {n, unit: (m[2] || "") + unit} : {bad: true};
}
const chUnit = u => { const t = typeof u === "string" ? u.trim().slice(0, 40) : ""; return /^percent(age)?$/i.test(t) ? "%" : t; };

// Lines of CSV (commas, semicolons, tabs) or of a Markdown table -> rows of texts, or null.
function chCSV(s) {
  const lines = s.split("\n").map(x => x.trim()).filter(x => x && !/^#|^\|?[\s:|-]+$/.test(x)); if (lines.length < 2) return null;
  const by = lines[0].startsWith("|") ? "|" : ["\t", ";", ",", "|"].find(d => lines.every(l => l.includes(d))); if (!by) return null;
  return lines.map(l => {
    if (by === "|") return l.replace(/^\||\|$/g, "").split("|").map(x => x.trim());
    const out = []; let cur = "", q = false;
    for (let i = 0; i < l.length; i++) { const c = l[i]; if (c === '"') { if (q && l[i + 1] === '"') { cur += c; i++; } else q = !q; } else if (c === by && !q) { out.push(cur.trim()); cur = ""; } else cur += c; }
    return [...out, cur.trim()];
  });
}
function chFromRows(rows) {
  const w = rows[0].length, texts = rows[0].slice(1).every(x => { const v = chNum(x, true); return v.bad || !("n" in v); }), head = texts ? rows[0] : null, body = head ? rows.slice(1) : rows;
  return {type: "column", x: head?.[0] || "", labels: body.map(r => r[0]), loose: true, rag: rows.some(r => r.length !== w),
    series: Array.from({length: Math.max(...rows.map(r => r.length)) - 1}, (_, k) => ({name: head?.[k + 1] || "", values: body.map(r => r[k + 1] ?? null)}))};
}

// Mermaid's xychart and pie: the same data, drawn the same way (its own chart cut the axis where the model said).
const CH_MM = /^(?:\s*%%[^\n]*\n|\s*---[\s\S]*?\n---\s*\n)*\s*(xychart(?:-beta)?|pie)(?=\s|$)/;
function chMermaid(s) {
  const m = CH_MM.exec(s); if (!m) return null;
  const un = t => String(t || "").trim().replace(/^["'](.*)["']$/, "$1"), list = t => chJSON(t).v, out = {type: m[1] === "pie" ? "pie" : "column", labels: [], series: []};
  if (/^\s*horizontal/.test(s.slice(m[0].length))) out.type = "bar";
  for (const ln of s.slice(m[0].length).split("\n")) {
    let r;
    if ((r = /^\s*(?:(?:horizontal|showData)\s+)?title\s+(.+)$/.exec(ln))) out.title = un(r[1]);
    else if (out.type === "pie") { if ((r = /^\s*(["'].*["'])\s*:\s*(\S+)\s*$/.exec(ln))) { out.labels.push(un(r[1])); (out.values ||= []).push(r[2]); } }
    else if ((r = /^\s*x-axis\s+([^[]*?)\s*(\[.*)$/.exec(ln))) { out.x = un(r[1]); out.labels = list(r[2]); }
    else if ((r = /^\s*x-axis\s+(.*?)\s*(-?[\d.]+)\s*-->\s*(-?[\d.]+)/.exec(ln))) { out.x = un(r[1]); out.span = [+r[2], +r[3]]; }
    else if ((r = /^\s*y-axis\s+(.*?)\s*(?:-?[\d.]+\s*-->.*)?$/.exec(ln))) out.y = un(r[1]);
    else if ((r = /^\s*(bar|line)\s+([^[]*?)\s*(\[.*)$/.exec(ln))) out.series.push({name: un(r[2]), values: list(r[3]), type: r[1]});
  }
  if (out.type === "pie") delete out.series;
  else {
    const n = out.series[0]?.values?.length || 0, [a, b] = out.span || [1, n];
    if (!out.labels?.length) out.labels = Array.from({length: n}, (_, i) => +(a + (b - a) * i / Math.max(1, n - 1)).toFixed(4));
    const kinds = new Set(out.series.map(x => x.type)); if (kinds.size > 1) out.type = "combined"; else if (kinds.has("line")) out.type = "line";
  }
  return out;
}

// Chart.js, lists of records and other spellings -> {type, labels, series: [{name, values, type, unit}], points, ...}
function chShape(o, open) {
  const get = (...ks) => { for (const k of Object.keys(o)) if (ks.includes(k.toLowerCase())) return o[k]; }, words = v => typeof v === "string" || typeof v === "number" ? String(v).trim() : "";
  const opt = chObj(o.options) ? o.options : {}, scales = chObj(opt.scales) ? opt.scales : {}, ttl = get("title") ?? opt.plugins?.title;
  const d = {type: get("type", "kind", "chart"), title: words(chObj(ttl) ? ttl.text : ttl), unit: chUnit(get("unit", "units")), x: words(get("x", "xlabel", "xaxis")), y: words(get("y", "ylabel", "yaxis")), loose: !!o.loose, rag: !!o.rag};
  let labels = get("labels", "categories"), series = get("series", "datasets"), values = get("values"), points = get("points"), data = get("data");
  if (chObj(data) && (data.datasets || data.labels || data.series || data.values)) {
    labels ??= data.labels; series ??= data.datasets ?? data.series; values ??= data.values; data = null;
    if (chKind(d.type) === "bar" && opt.indexAxis !== "y") d.type = "column";                      // Chart.js calls standing columns "bar"
    if (Object.values(scales).some(x => x?.stacked)) d.type = "stacked";
  }
  if (Array.isArray(o.x) && Array.isArray(o.y)) points ??= o.x.length === o.y.length ? o.x.map((x, i) => [x, o.y[i]]) : [];
  const recs = [values, data, o.list].find(v => Array.isArray(v) && v.length && v.every(chObj) && v.some(x => Object.values(x).some(y => "n" in chNum(y))));
  const xy = p => Array.isArray(p) ? p.length >= 2 && [p[0], p[1]] : chObj(p) && "x" in p && "y" in p && [p.x, p.y], whole = v => v.filter(p => !open.has(p));
  if (recs && !labels && !series) {                                                              // [{"city": "Cairo", "sales": 120}, ...]
    const rs = whole(recs), keys = [...new Set(rs.flatMap(r => Object.keys(r)))], name = keys.find(k => /^(label|name|category|x)$/i.test(k)) || keys.find(k => rs.some(r => typeof r[k] === "string" && chNum(r[k]).bad)) || keys[0];
    if (chKind(d.type) === "scatter" && rs.every(xy)) points = rs;
    else { labels = rs.map(r => r[name]); const vs = keys.filter(k => k !== name); series = vs.map(k => ({name: vs.length > 1 || !/^(value|y|count|amount)$/i.test(k) ? k : "", values: rs.map(r => r[k] ?? null)})); values = null; }
  } else if (values == null && !series && data != null) values = data;
  if (chObj(values) && !labels) { labels = Object.keys(values); values = Object.values(values); }      // {"Cairo": 120, "Dubai": 95}
  if (chObj(series)) series = Object.entries(series).map(([name, v]) => chObj(v) ? {name, ...v} : {name, values: v});
  if (typeof values === "string" && /\d\s*,/.test(values)) values = values.split(/,\s+|\s*;\s*/);
  if (Array.isArray(series)) series = series.map(s => chObj(s) ? {name: words(s.name ?? s.label ?? s.title), values: s.values ?? s.data ?? s.points, type: s.type, unit: chUnit(s.unit)} : {name: "", values: s});
  else series = Array.isArray(values) ? [{name: "", values}] : [];
  series = series.filter(s => Array.isArray(s.values));
  if (chKind(d.type) === "scatter" || points && !series.length) {
    const sets = points ? [{name: "", values: Array.isArray(points) ? points : []}] : series;
    const nums = !points && Array.isArray(labels) && labels.every(v => "n" in chNum(v, true));
    const pts = sets.flatMap((s, k) => nums ? s.values.map((v, i) => ({s: k, p: [labels[i], v]})) : whole(s.values).map(v => ({s: k, p: xy(v)})));
    if (pts.length && pts.every(x => x.p) && (points || nums || !labels)) { d.points = pts; d.names = sets.map(s => s.name); if (!chKind(d.type)) d.type = "scatter"; return d; }
  }
  d.labels = Array.isArray(labels) ? labels.map(chText) : null; d.series = series;
  if (series.some(s => s.type) && !chKind(d.type) && !d.type || new Set(series.map(s => chKind(s.type)).filter(Boolean)).size > 1) d.type = "combined";
  return d;
}

/* source -> {kind, title, unit, x, y, labels, series: [{name, type, unit, values}], points, note} to draw, or
   {why, title, head, rows}: a sentence (a chart.why_ string) and the numbers as they were sent. `open`: the fence was never closed. */
function chartRead(source, open) {
  const s = String(source || "").replace(/\r/g, "").trim(); let o = null, cut = false, inner = new Set();
  if (CH_MM.test(s)) { cut = !!open; o = chMermaid(cut ? s.replace(/\n?[^\n]*$/, "") : s); }
  else {
    const at = /^[[{]/.test(s) ? 0 : /\{[\s\S]*["']?(?:labels|values|series|points|datasets|data)["']?\s*:/.test(s) ? s.indexOf("{") : -1;
    if (at >= 0) {
      const r = chJSON(s.slice(at)); cut = r.cut; inner = r.open; o = r.v;
      if (Array.isArray(o)) o = o.length === 1 && chObj(o[0]) && (o[0].labels || o[0].values || o[0].data) ? o[0] : {type: "column", [chObj(o[0]) ? "list" : "values"]: o};
      const only = chObj(o) && Object.values(o); if (only && only.length === 1 && chObj(only[0]) && /^(chart|config|spec)$/i.test(Object.keys(o)[0])) o = only[0];
    } else if (/^\s*(type|labels|values)\s*[:=]/im.test(s)) {                                       // type: bar / labels: [a, b]
      o = {}; cut = !!open; const lines = s.split("\n"); if (cut) lines.pop();
      for (const l of lines) { const m = /^\s*([\w]+)\s*[:=]\s*(.+)$/.exec(l); if (m) o[m[1].toLowerCase()] = /^[[{"']/.test(m[2]) ? chJSON(m[2]).v : m[2].trim(); }
    } else { cut = !!open; const rows = chCSV(cut ? s.replace(/\n?[^\n]*$/, "") : s); if (rows) o = chFromRows(rows); }
  }
  if (!chObj(o)) return {why: cut ? "cut" : "empty", title: "", head: [], rows: []};
  const d = chShape(o, inner), out = {kind: chKind(d.type), title: d.title.slice(0, 300), unit: d.unit, x: d.x, y: d.y, labels: d.labels, note: ""};
  const said = v => typeof v === "string" ? v.trim() : typeof v === "number" ? v : v == null ? null : chText(v);       // for a table of what was sent
  if (d.points) {
    const pts = d.points.map(q => ({s: q.s, x: chNum(q.p[0], d.loose), y: chNum(q.p[1], d.loose), said: q.p.map(said)})), many = d.names.length > 1;
    out.kind = "scatter"; out.names = d.names; out.points = pts.filter(q => "n" in q.x && "n" in q.y).map(q => ({s: q.s, x: q.x.n, y: q.y.n}));
    const ys = new Set(pts.map(q => q.y.unit).filter(Boolean)), xs = new Set(pts.map(q => q.x.unit).filter(Boolean));
    const bad = !pts.length ? "empty" : cut ? "cut" : pts.some(q => q.x.bad || q.y.bad) ? "words" : ys.size > 1 || xs.size > 1 || d.unit && ys.size && !ys.has(d.unit) ? "units" : many && d.names.length > CH_SERIES ? "series" : !out.points.length ? "empty" : "";
    out.unit = d.unit || [...ys][0] || ""; out.xunit = [...xs][0] || "";
    return bad ? {why: bad, title: out.title, head: [...(many ? [""] : []), d.x, d.y], rows: pts.map(q => [...(many ? [d.names[q.s]] : []), ...q.said])} : out;
  }
  const rows = Math.max(0, ...d.series.map(x => x.values.length)), read = d.series.map(x => x.values.map(v => chNum(v, d.loose)));
  if (!out.labels && rows) out.labels = Array.from({length: rows}, (_, i) => String(i + 1));
  const table = (why, n = Math.max(rows, out.labels?.length || 0)) => ({why, title: out.title, head: [d.x, ...d.series.map(x => x.name || d.y || (x.unit || d.unit || ""))],
    rows: Array.from({length: n}, (_, i) => [out.labels[i] ?? "", ...d.series.map(x => i < x.values.length ? said(x.values[i]) : "")])});
  const some = read.some(r => r.some(v => "n" in v || v.bad));
  if (!d.series.length || !rows || !some && !d.labels) return {why: cut ? "cut" : "empty", title: out.title, head: [], rows: []};
  if (cut) return table("cut", Math.min(out.labels.length, ...d.series.map(x => x.values.length)));
  if (d.rag || d.series.some(x => x.values.length !== out.labels.length)) return table("uneven");
  if (read.some(r => r.some(v => v.bad))) return table("words");
  if (!read.some(r => r.some(v => "n" in v))) return table("empty");
  out.series = d.series.map((x, k) => ({name: x.name, type: chKind(x.type), unit: x.unit || d.unit, values: read[k].map(v => v.n ?? null)}));
  for (let k = 0; k < read.length; k++) {                                                         // one unit in a series, or none is drawn
    const us = new Set(read[k].filter(v => "n" in v).map(v => chUnit(v.unit))), want = out.series[k].unit; us.delete(want);
    if (!want && us.size === 1) out.series[k].unit = [...us][0]; else if (us.size > (want && us.has("") ? 1 : 0)) return table("units");
  }
  if (out.series.length > CH_SERIES) return table("series");
  if (new Set(out.series.map(x => x.unit)).size > 3) return table("units");
  return chJudge(out, d, table);
}

// The kind that tells the truth about these numbers. One reason is enough for the note.
function chJudge(out, d, table) {
  const say = (kind, note) => { out.kind = kind; out.note ||= note; }, all = out.series.flatMap(s => s.values), n = out.labels.length;
  if (out.kind === "histogram") {
    if (!d.labels && out.series.length === 1) return chBins(out);
    out.kind = "column";                                                                          // already counted
  }
  if (!out.kind) say("column", d.type ? "kind" : "");
  if (out.kind === "scatter") say("column", "scatter");
  if (out.kind === "pie" || out.kind === "ring") {
    const v = out.series[0].values, sum = v.reduce((a, b) => a + (b || 0), 0), flat = n > 6 ? "bar" : "column";
    if (out.series.length > 1) say("column", "pie_series");
    else if (v.some(x => x < 0)) say(flat, "pie_below");
    else if (!sum) return table("zero");
    else if (v.includes(null)) say(flat, "pie_gap");
    else if (out.series[0].unit === "%" && Math.abs(sum - 100) > 1.01) say(flat, "pie_sum");
    else if (n > CH_SERIES) say("bar", "pie_many");
  }
  if (out.kind === "stacked") { if (out.series.length < 2) out.kind = "column"; else if (all.some(x => x < 0)) say("column", "stack_below"); }
  if (out.kind === "combined") { const plain = !out.series.some(s => s.type); out.series.forEach((s, k) => { s.type = s.type === "line" || s.type === "area" ? s.type : s.type || !plain || k < out.series.length - 1 || !k ? "column" : "line"; }); }
  if (n > CH_LABELS && !/^(line|area)$/.test(out.kind) || /^(column|bar)$/.test(out.kind) && n * out.series.length > 120) return table("many");
  if (n > 12 && /^(column|stacked)$/.test(out.kind)) out.flat = true;
  if (n > 12 && out.kind === "column") out.kind = "bar";
  if (n > 12 && out.kind === "combined") out.series.forEach(s => { s.type = "line"; });
  if (out.kind === "bar") out.flat = true;
  return out;
}

// Raw numbers -> how many fall in each step. Every number is in one step: from its start up to, not with, its end; the last one is whole.
function chBins(out) {
  const v = out.series[0].values.filter(x => x !== null), lo = Math.min(...v), hi = Math.max(...v), whole = v.every(Number.isInteger), want = Math.min(20, Math.max(4, Math.ceil(Math.log2(v.length) + 1)));
  let step = chStep((hi - lo || 1) / want); if (whole) step = Math.max(1, Math.round(step));
  const from = Math.floor(lo / step + 1e-9) * step, count = Math.max(1, whole ? Math.floor((hi - from) / step) + 1 : Math.ceil((hi - from) / step - 1e-9)), bins = new Array(count).fill(0);
  for (const x of v) bins[Math.min(count - 1, Math.max(0, Math.floor((x - from) / step + 1e-9)))]++;
  out.bins = {from, step, whole, unit: out.series[0].unit}; if (v.length < out.series[0].values.length) out.note ||= "not_counted"; out.x ||= out.series[0].name; out.y = "";
  out.series = [{name: "", type: "", unit: "", values: bins}]; out.labels = bins.map((_, i) => String(i));
  return out;
}
// The round step (1, 2, 2.5 or 5 times a power of ten) at or above x.
function chStep(x) { const p = 10 ** Math.floor(Math.log10(x)), f = x / p; return (f <= 1.0001 ? 1 : f <= 2.0001 ? 2 : f <= 2.5001 ? 2.5 : f <= 5.0001 ? 5 : 10) * p; }

/* The fence of a code block -> true when it is a chart: named so, a JSON block that holds exactly a chart, or a Mermaid
   chart. While a block is still being written its first lines decide, so its code is not shown and then taken away. */
function chartIs(info, body, closed) {
  const f = info.trim().toLowerCase();
  if (/^(charts?|json[ -]?charts?|chart[ -]?json|chart\.?js)$/.test(f)) return true;
  if (f === "mermaid" && CH_MM.test(body)) { if (!closed) return true; const r = chartRead(body); return !r.why || !!r.rows.length; }
  if (f !== "json" && f !== "jsonc" && f !== "json5") return false;
  if (!closed) return /^\s*\{\s*"type"\s*:\s*"\w+"\s*,\s*"(?:labels|values|series|unit|title|points)"/.test(body) && !!chKind(/"type"\s*:\s*"(\w+)"/.exec(body)[1]);
  if (body.length > 200000 || !/"type"/.test(body)) return false;
  const o = chJSON(body.trim()).v; if (!chObj(o) || !chKind(o.type) || !Object.keys(o).every(k => CH_KEYS.test(k))) return false;
  return Array.isArray(o.points) || chObj(o.data) && Array.isArray(o.data.datasets) || Array.isArray(o.labels) && !!(o.values || o.series) || chKind(o.type) === "histogram" && Array.isArray(o.values);
}
