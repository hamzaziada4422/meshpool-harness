/* How Markdown is drawn: replies (live and in history), .md previews and review cards. Loaded before app.js.
   markdown-it (vendor/) reads the text. Raw HTML is off: a tag shows as text, except <br> and <details>, which are read
   here. What comes out passes DOMPurify with the short list of elements and attributes this file writes, then goes on
   the page. The rules below add what models write and CommonMark does not have: maths, files of the chat's folder, bold
   with no space after it, and lists and tables that are a little off. */

/* ---------- reading ---------- */
// A line that opens or closes a code block, after any quote and list marks. f is the open block's fence ("" for none);
// the answer is the fence that is open after the line.
const MD_FENCE_RX = /^[ \t>]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)*(`{3,}|~{3,})(.*)$/;
function mdFence(line, f) {
  const m = MD_FENCE_RX.exec(line); if (!m) return f;
  if (f) return m[1][0] === f[0] && m[1].length >= f.length && !m[2].trim() ? "" : f;
  return m[1][0] === "`" && m[2].includes("`") ? "" : m[1];
}
// The |---|---| line; some write it |---+---|, or draw +---+---+ around the table.
const MD_ROWS_RX = /^[ \t>]*[|+]?[ \t]*:?-+:?[ \t]*(?:[|+][ \t]*:?-+:?[ \t]*)*[|+]?[ \t]*$/;
const mdBars = s => s.replace(/\\\|/g, "\u0002\u0002");          // "\|" is a sign in a cell, not its edge (same length; no lookbehind: Safari before 16.4 cannot read it)
const mdCells = line => mdBars(line).replace(/^[ \t>]*/, "").trim().replace(/^\|/, "").replace(/\|$/, "").split("|");
const mdIsRows = line => line.includes("-") && /[|+]/.test(line) && MD_ROWS_RX.test(line);
const mdSides = line => mdCells(line.replace(/\+/g, "|")).map(c => c.trim());
// The |---|---| line for a table heading: the columns already written, the rest plain.
const mdRowsFor = (head, typed) => { const t = typed ? mdSides(typed) : []; return "|" + mdCells(head).map((_, i) => /^:?-+:?$/.test(t[i] || "") ? t[i] : "---").join("|") + "|"; };
const mdFull = s => /^\|.*\|$/.test(mdBars(s).trim());            // a row with its bar at both ends
const MD_START_RX = /^(?:(?:[-*+]|\d{1,9}[.)]|#{1,6})(?:[ \t]|$)|>|`{3}|~{3})/;
// The table that starts at line a, or null. get(n) is line n without its indent and quote marks, "" for an empty line, null where
// the text it stands in ends. Models leave the |---| line out, and put empty lines between the rows: with a bar at both ends of
// each row it is still a table. A single "|x|", or one line such as "|a| = |b|", is not.
function mdTable(get, a) {
  let head = get(a); if (!head) return null;
  if (mdIsRows(head) && /^[|+]/.test(head)) { head = get(++a); if (!head || !mdFull(head)) return null; }        // a line above the heading
  if (!head.includes("|") || mdIsRows(head)) return null;
  const lead = head[0] === "|", full = mdFull(head), alone = full && /^\|[ \t]/.test(head) && mdCells(head).length > 1, rows = []; let z = a + 1, sides = null;
  for (;;) {
    let k = z; while (lead && get(k) === "") k++;
    const s = get(k); if (!s) break;
    if (mdIsRows(s) && (!lead || /^[|+]/.test(s)) && (!sides && !rows.length || mdSides(s).every(c => /^:?-{3,}:?$/.test(c) || !c))) { sides ||= mdSides(s); z = k + 1; continue; }
    if (lead ? s[0] !== "|" : !sides || !s.includes("|") || MD_START_RX.test(s)) break;
    if (k > z && (!mdFull(s) || mdIsRows(get(k + 1) || ""))) break;                                       // after an empty line: a whole row, and not the heading of the next table
    if (!sides && !alone && !(full && k === a + 1 && mdFull(s))) return null;
    rows.push({s, at: k}); z = k + 1;
  }
  if (!sides && !alone && !rows.length) return null;
  return {head: {s: head, at: a}, rows, sides: sides || [], end: z, lead};
}
// Lists a little off, put right before the text is read (the lines keep their numbers). Four spaces before a line make it code in
// Markdown, or the end of the line above it; models indent a list by four or more under a heading, by six under a bullet, or by
// less than the width of "10." under a number. Each list, and each code block, table and formula, is moved to where its place in
// the text says it belongs, with the lines under it. Other text indented by four after an empty line is still code.
// A place is {items: the open list items, fence, code, para, gap, colon, more, quote: the place inside ">"}.
const MD_ITEM_RX = /^([-*+]|\d{1,9}[.)])([ \t]+|$)/, MD_COLON_RX = /[:\uff1a][\s*_]*$/, MD_LINE_RX = /^([-*_])(?:[ \t]*\1){2,}[ \t]*$/;
const mdPlaceNew = () => ({items: [], fence: "", code: 0, para: false, gap: true, colon: false, quote: null, base: 0, shift: 0, held: false, more: 0});
function mdMove(s, by) {                                                       // more or fewer columns before a line; a tab goes to the next multiple of 4
  if (by >= 0) return " ".repeat(by) + s;
  let i = 0, col = 0; for (; col < -by && /[ \t]/.test(s[i] || ""); i++) col += s[i] === "\t" ? 4 - col % 4 : 1;
  return " ".repeat(Math.max(0, col + by)) + s.slice(i);
}
function mdPlace(p, s, ahead) {
  let i = 0, ind = 0; for (; s[i] === " " || s[i] === "\t"; i++) ind += s[i] === "\t" ? 4 - ind % 4 : 1;
  const rest = s.slice(i), items = p.items; if (!rest) { p.gap = true; p.quote = null; return s; }
  const gap = p.gap; p.gap = false;
  if (p.fence) {
    if (p.held || ind + p.shift >= p.base) {
      if (/^(?:`{3,}|~{3,})[ \t]*$/.test(rest) && rest[0] === p.fence[0] && rest.trim().length >= p.fence.length) { p.fence = ""; return " ".repeat(p.base) + rest; }
      return mdMove(s, p.shift);
    }
    p.fence = "";
  }
  if (p.code && ind >= p.code) return mdMove(s, p.shift);
  p.code = 0;
  const line = MD_LINE_RX.test(rest) || /^#{1,6}(?:\s|$)/.test(rest), m = line ? null : MD_ITEM_RX.exec(rest), f = !m && mdFence(rest, ""), row = !m && (/^\|.*\|/.test(mdBars(rest)) || /^\+-[-+]*\+$/.test(rest)), quoted = rest[0] === ">";
  const block = !!(m || f || row || quoted || /^(?:\$\$|\\\[)/.test(rest));
  if (p.para && !gap && !block && !line) { p.colon = MD_COLON_RX.test(rest); return s; }                      // the paragraph goes on
  const num = m && /\d/.test(m[1]), all = items.length, text = m ? rest.slice(m[0].length) : "";
  if (gap && all && items[all - 1].bare) items.pop();                                          // an empty item ends at an empty line
  while (items.length) { const t = items[items.length - 1]; if (ind >= t.at + (t.num && (m && !num || f) ? 1 : 2)) break; items.pop(); }
  if (m && p.para && !gap && !p.quote && items.length === all && (!text || num && m[1].slice(0, -1) !== "1" && !(p.colon && m[1].length < 5))) return s;        // "born in / 1986. Then" is no list
  const t = items[items.length - 1], base = t ? t.now : 0, pad = " ".repeat(base), at = t || p; let over = ind - (t ? t.to : 0);
  if (block && over > 3) at.more = over; else if (over < at.more) at.more = 0; else if (!block) over -= at.more;          // words after a list that was moved move as it did
  p.para = !f && !row && !line; p.colon = MD_COLON_RX.test(rest); if (t) t.bare = false; if (!quoted) p.quote = null;
  if (m) {
    if (!text && !t && ind >= 4) return s;
    let w = 0; for (const c of m[2]) w += c === "\t" ? 4 - (ind + m[1].length + w) % 4 : 1;
    if (!text || w > 4) w = 1;
    const wide = m[1].length + w; items.push({at: ind, num, to: ind + wide, now: base + wide, bare: !text, more: 0});
    p.para = false; if (!text) return pad + rest;
    return pad + m[1] + " ".repeat(w) + mdPlace(p, " ".repeat(ind + wide) + text, ahead).slice(base + wide);
  }
  if (quoted) {
    const q = /^> ?/.exec(rest)[0]; p.quote ||= mdPlaceNew();
    const out = (over < 0 || over > 3 ? pad : " ".repeat(base + over)) + q + mdPlace(p.quote, rest.slice(q.length), () => ({shut: false})); p.para = p.quote.para; return out;
  }
  const to = over < 0 || over > 3 && block ? base : base + over;
  if (f) {
    const code = ahead(f); let by = to - ind;                                 // code that stands left of the list item it is in: moved as one
    if (code.shut && code.least + by < base) by = base - code.least;
    Object.assign(p, {fence: f, base, shift: by, held: code.shut}); return mdMove(s, to - ind);
  }
  if (over > 3 && !block) Object.assign(p, {code: ind - over + 4, shift: to - ind, para: false});
  return mdMove(s, to - ind);
}
function mdLoosen(src, live) {
  const L = src.split("\n"), p = mdPlaceNew(); let at = 0;
  // The code after the marks f: whether they are closed further down (while a reply arrives: they will be), and its least indent.
  const ahead = f => {
    let least = Infinity;
    for (let i = at + 1; i < L.length; i++) {
      const m = /^([ \t]*)(?:(`{3,}|~{3,})(.*)|\S)/.exec(L[i]); if (!m) continue;
      if (m[2] && m[2][0] === f[0] && m[2].length >= f.length) return {shut: !m[3].trim(), least};
      least = Math.min(least, m[1].replace(/\t/g, "    ").length);
    }
    return {shut: !!live, least};
  };
  for (; at < L.length; at++) L[at] = mdPlace(p, L[at], ahead);
  return L.join("\n");
}
// Whether a run of n marks at i may open or close bold, italic or struck text: CommonMark's rule, but "**Total:**12" is
// bold, "2*3*4", "2**3", "src/*.py" and "src/**/x" are not, nor is a name such as __init__.py or a/__tests__/b.
function mdFlank(s, i, n, end = s.length) {
  const c = s[i], a = i > 0 ? s[i - 1] : " ", b = i + n < end ? s[i + n] : " ", b2 = i + n + 1 < end ? s[i + n + 1] : " ";
  const ws = x => /\s/.test(x), pu = x => /[\p{P}\p{S}]/u.test(x), word = x => /[\p{L}\p{N}]/u.test(x);
  if (c === "_") {
    const left = !ws(b) && (!pu(b) || ws(a) || pu(a)), right = !ws(a) && (!pu(a) || ws(b) || pu(b));
    return {open: left && (!right || pu(a)) && !/[\/\\]/.test(a), close: right && (!left || pu(b)) && !/[\/\\(]/.test(b) && !(b === "." && word(b2))};
  }
  if (c === "*") {
    if (n === 1 && (word(a) && word(b) || a === "/" || b === "/" || b === "." && word(b2))) return {open: false, close: false};
    if (n === 2 && (/\d/.test(a) && /\d/.test(b) || a === "/" && /[\/\s]/.test(b) || b === "/" && ws(a))) return {open: false, close: a === "/" && ws(b)};
  }
  return {open: !ws(b), close: !ws(a) && !/[([{]/.test(a)};                             // "f(**a) and g(**b)"
}
// Bold with a space just inside its marks: "**Label: **text", "**Total ** 5", "** Note:** read". By the rule above such marks open or
// close nothing, so their signs showed. Marks that found no partner are paired in the order they stand in their line; the answer is
// {where a run starts: {open, close}} for those, or null. "2 ** 3 ** 4" and "**args and **kwargs" stay as typed.
let mdPairsLast = {s: "", got: null};
function mdPairs(s) {
  if (!/(?:\*|__)\s|\s(?:\*|__)/.test(s)) return null;
  if (mdPairsLast.s === s) return mdPairsLast.got;
  const runs = [], got = new Map();
  for (let i = 0; i < s.length;) {
    const c = s[i];
    if (c === "\\" || c === "$") { const r = mdMath(s, i); i = r && !r.open ? r.end : i + (c === "\\" && !mdSlash(s, i) ? 2 : 1); continue; }
    if (c === "`") { const n = /^`+/.exec(s.slice(i))[0], e = new RegExp("(?:^|[^`])" + n + "(?!`)").exec(s.slice(i + n.length)); i += n.length + (e ? e.index + e[0].length : 0); continue; }
    if (c !== "*" && c !== "_") { i++; continue; }
    let n = 1; while (s[i + n] === c) n++;
    if (c === "*" || n > 1) runs.push(Object.assign(mdFlank(s, i, n), {c, n, i, to: null}));
    i += n;
  }
  const wait = [], pair = (o, z) => { got.set(o.i, {open: true, close: false}); got.set(z.i, {open: false, close: true}); };
  for (const r of runs) {
    if (r.close) { const k = wait.findLastIndex(o => o.c === r.c && o.n === r.n); if (k >= 0) { wait[k].to = r; r.to = wait[k]; wait.length = k; continue; } }
    if (r.open) wait.push(r);
  }
  const left = runs.filter(r => !r.to), tried = new Set(), start = i => s.lastIndexOf("\n", i - 1) + 1;
  const fits = (o, z) => {
    const text = s.slice(o.i + o.n, z.i), before = s.slice(start(o.i), o.i).trimEnd(), after = s[z.i + z.n] || " ";
    if (o.c !== z.c || o.n !== z.n || !text.trim() || text.includes("\n") || !o.open && !z.close) return false;
    if (o.open && z.close) return true;
    if (o.open ? !/\s$/.test(text) : !/^\s/.test(text) || before && /[\p{L}\p{N})]$/u.test(before) && /[\p{L}\p{N}]/u.test(after)) return false;
    if (o.n === 1 && !(o.open && /[\p{L}\p{N})]\s*[:.!?\u060c\u061b\u061f]\s+$/u.test(text))) return false;               // one star is also "times": only "*Note: *text"
    return !(/^[\s\d.,]+$/.test(text) && /\d$/.test(before) || /^(?:kw)?args\b/.test(s.slice(z.i + z.n)));
  };
  for (let k = 0; k < left.length; k++) {
    const o = left[k], z = left[k + 1], at = start(o.i), end = (s + "\n").indexOf("\n", o.i);
    if (got.has(o.i)) continue;
    // two by two along the line, when that leaves fewer over: "**Sum: **5. ** Note:** x"
    const line = at + o.c + o.n, row = tried.has(line) ? [] : runs.filter(r => r.i >= at && r.i < end && r.c === o.c && r.n === o.n), two = []; tried.add(line);
    for (let q = 0; q + 1 < row.length; q++) if (fits(row[q], row[q + 1])) two.push(q++);
    if (row.length - 2 * two.length < row.filter(r => !r.to).length && row.every(r => !r.to || r.to.i >= at && r.to.i < end)) {
      for (const q of two) pair(row[q], row[q + 1]); continue;
    }
    if (z && !got.has(z.i) && fits(o, z) && !runs.some(r => r.to && r.i < r.to.i && (r.i < o.i) !== (r.to.i < o.i) !== ((r.i < z.i) !== (r.to.i < z.i)))) { pair(o, z); k++; }          // never across another pair
  }
  mdPairsLast = {s, got: got.size ? got : null}; return mdPairsLast.got;
}
// Whether the backslash at i belongs to a Windows path, or to other text that is no Markdown escape. Markdown drops a
// backslash that stands before a sign, so \\server\share, C:\me\_work and C:\me\[old] lost one, and the changed path was
// no longer known as the chat's file. A path written the Markdown way (C:\\me\\\_work) is read as Markdown.
const MD_DRIVE_RX = /(^|[^\p{L}\p{N}\\])(?:[A-Za-z]:\\(?!\\)|\\\\[^\s\\\/:*?"'<>|()[\]]+\\(?!\\))/gu;
function mdInPath(s, i) {
  if (s[i] !== "\\") return false;
  const a = Math.max(0, i - 600, s.lastIndexOf("\n", i - 1) + 1), nl = s.indexOf("\n", i), z = Math.min(nl < 0 ? s.length : nl, i + 300);
  let from = -1; for (const m of s.slice(a, z).matchAll(MD_DRIVE_RX)) { const at = a + m.index + m[1].length; if (at > i) break; from = at; }
  if (from < 0) return false;
  const gone = s.slice(from, i), rest = s.slice(i + 1, z); if (/[<>"|?*`]|.:\s|[^A-Za-z]:/.test(gone.slice(1))) return false;
  if (!/\s/.test(gone) || s[from - 1] === '"') return true;
  // after a space the path may be over ("C:\temp and snake\_case"): it goes on in the chat's folder, or when a file or a folder follows
  const root = typeof curRoot === "function" ? String(curRoot() || "").toLowerCase() : "";
  return !/\s/.test(s[i - 1]) && (root.startsWith((gone + "\\").toLowerCase()) || /^[^\\\/:*?"<>|]{1,120}(?:\\[\p{L}\p{N}]|\.[A-Za-z]\w{0,4}(?!\w))/u.test(rest));
}
function mdSlash(s, i) {
  if (s[i] !== "\\") return false; if (mdInPath(s, i)) return true;
  let a = i, z = i + 1; while (a > 0 && i - a < 300 && !/\s/.test(s[a - 1])) a--; while (z < s.length && z - i < 300 && !/\s/.test(s[z])) z++;
  const word = s.slice(a, z); return !word.includes("\\\\") && /\\[A-Za-z0-9]/.test(word);          // out\_final\report.docx, \d+\.\d+
}
// Whether the text between two dollar signs is a formula. "Revenue ($) and cost ($)", "$5/month (or 50$)" and
// "$1 = 50 EGP and 2$" are not: their brackets do not match, or they hold words. With `part` it is the start of the
// text, still arriving, and the answer is whether it may become one.
const MD_FUNC_RX = /^(?:sin|cos|tan|cot|sec|log|ln|exp|max|min|lim|mod|gcd|det|var|cov|arg)$/i;
function mdFormula(tex, part) {
  if (/^(?:[)\]},;:!?"'&*~\/\u2013\u2014\u2018-\u201d]|\.(?!\d)|-\p{L}{3})/u.test(tex) || /["`\u2013-\u201d@€£¥]|(?:^|[^\\])\$|https?:|\b(?:US|CA|AU|HK|NZ|SG)\b/.test(tex)) return false;
  if (!part && (!/[\p{L}\p{N}\\]/u.test(tex) || /(?:^|[^\\^_])[\/,;:\-\u2013\u2014]$/.test(tex))) return false;
  if (!/\\(?:left|right|[bB]ig|[lr]floor|[lr]ceil)/.test(tex)) {
    let deep = 0; for (const c of tex.replace(/\\./g, "")) { if ("([{".includes(c)) deep++; else if (")]}".includes(c) && --deep < 0) return false; }
    if (deep && !part) return false;
  }
  if (/\\[A-Za-z]{2}/.test(tex) && !/[A-Za-z]:\\/.test(tex)) return true;                             // \frac, \times
  let bare = tex, was; do { was = bare; bare = bare.replace(/\{[^{}]*\}/g, ""); } while (bare !== was);
  bare = bare.replace(/\{.*$/, "").replace(/[_^]\s*[\p{L}\p{N}]+/gu, "_");
  const words = bare.match(/\p{L}+/gu) || [], long = n => words.some(w => w.length > n && !MD_FUNC_RX.test(w)), pair = /(\p{L}{2,})\s+\p{L}{2,}/u.exec(bare);
  if (pair && !MD_FUNC_RX.test(pair[1]) || /\s(?:or|to|is|in|of|vs|an|at|by|as|if)(?:\s|$)/i.test(bare) || /\p{L}\s+C$|\d\s*C$|\p{L}{3}\s+\d/u.test(bare)) return false;
  if (/^[-+]?[\d.,]*\d/.test(bare)) {                                                                 // it begins as a price does
    if (long(1) || /[\u0590-\u08ff]/.test(bare) || words.length && /[,;]\s/.test(bare) || /^[\d.,]+[KMB]\b|\d\s+\d|\*\*/.test(bare)) return false;
    return !(/^[\d.,]+[kKmMbB]?\s+\D/.test(tex) && !/[\\^_=+*<>{}|\/]/.test(tex));
  }
  return !long(2) || !/[,;:.!?](?:\s|$)/.test(bare) && (!!part || /[=<>\u2264\u2265\u2248^_+*\/\u00d7\u00f7]|\s-\s/.test(bare));
}
// Maths that starts at i: {tex, src, end, display}, {open: true} when its end is not there, or null. A price is not maths:
// "$5 and $6", "US$5", "$20-$30", "costs $$5 and $$10", "$$-$$$".
function mdMath(s, i, max = s.length) {
  const got = (tex, end, display) => ({tex, end, display, src: s.slice(i, end)});
  if (s[i] === "\\") {
    const c = s[i + 1]; if (c !== "(" && c !== "[" || mdInPath(s, i)) return null;
    const cap = s.slice(i + 2, Math.min(max, i + (c === "(" ? 600 : 6000))), q = cap.indexOf(c === "(" ? "\\)" : "\\]");
    if (q < 0) return {open: true};
    const tex = cap.slice(0, q); return !tex.trim() || (c === "(" ? tex.includes("\n") : !/[\\^_=+*\/<>|(-]/.test(tex)) ? null : got(tex, i + q + 4, c === "[");         // "\[4\]" is a number in brackets
  }
  if (s[i] !== "$") return null;
  if (s[i + 1] === "$") {
    if (s[i - 1] === "$") return null;
    const cap = s.slice(i + 2, Math.min(max, i + 6000)), q = cap.indexOf("$$");
    if (q < 0) return {open: true};
    const tex = cap.slice(0, q), first = !s.slice(0, i).replace(/^[\s\S]*\n/, "").trim();
    return /[\d$]/.test(s[i + q + 4] || "") || !first && /^\s|\s$/.test(tex) || !mdFormula(tex.trim()) ? null : got(tex, i + q + 4, true);
  }
  if (/[A-Za-z0-9$\\]/.test(s[i - 1] || " ") || /\s/.test(s[i + 1] || " ")) return null;
  let q = i + 1; const stop = Math.min(max, i + 600);
  while (q < stop && s[q] !== "$" && s[q] !== "\n") q += s[q] === "\\" ? 2 : 1;
  if (q >= stop || s[q] !== "$") return {open: true};
  const tex = s.slice(i + 1, q);
  return /\s$/.test(tex) || /[A-Za-z0-9$]/.test(s[q + 1] || " ") || !mdFormula(tex) ? null : got(tex, q + 1, false);
}
// The path, inside the chat's folder, of a file a reply names in ![..](..) or [..](..); "" for anything else. An address
// written as file:///... or with %20 for a space is read as the file's path.
function mdPath(src) {
  const root = typeof curRoot === "function" ? curRoot() : "";
  let p = String(src).trim().replace(/^file:\/\/(localhost)?(?=\/)/i, "");
  if (/%[0-9a-f]{2}/i.test(p)) { try { p = decodeURIComponent(p); } catch (e) { /* not an encoded address: kept as written */ } }
  p = p.replace(/\\/g, "/").replace(/^\/([A-Za-z]:\/)/, "$1").replace(/^\.\//, "");
  if (!root) return "";
  const r = root.replace(/\\/g, "/").replace(/\/$/, "");
  if (p.startsWith(r + "/") || (/^[A-Za-z]:\//.test(r) && p.toLowerCase().startsWith(r.toLowerCase() + "/"))) p = p.slice(r.length + 1);
  if (!/\.\w{1,6}$/.test(p) || /^[a-z][\w+.-]*:/i.test(p) || p.startsWith("/") || p.split("/").some(x => x === ".." || x.startsWith("."))) return "";
  return p;
}
// ![alt](<a name with spaces.png>), ![alt](a name with spaces.png) and [name](report.docx "title")
const MD_FILE_RX = /!?\[([^\]\n]{0,500})\]\((?:<([^\n>]{1,500})>|((?:[^()\n]|\([^()\n]{0,200}\)){1,500}?))(?:\s+"[^\n]{0,500}?")?\)/y;

let MDI = null;
// The parser, made at first use; null when its files did not load (md() then shows the text as it is).
function mdIt() {
  if (MDI || !window.markdownit || !window.DOMPurify) return MDI;
  const m = window.markdownit({html: false, breaks: true, linkify: true});
  m.validateLink = u => /^(?:https?:\/\/|mailto:)/i.test(u.trim());
  for (const x of ["ftp:", "mailto:", "//"]) m.linkify.add(x, null);          // in plain text only http(s) addresses are links
  if (window.markdownitFootnote) m.use(window.markdownitFootnote).inline.ruler.disable("footnote_inline");
  m.inline.State = class extends m.inline.State {
    scanDelims(start) { let n = 1; while (start + n < this.posMax && this.src[start + n] === this.src[start]) n++; const r = mdPairs(this.src)?.get(start) || mdFlank(this.src, start, n, this.posMax); return {can_open: r.open, can_close: r.close, length: n}; }
  };
  m.inline.ruler.before("escape", "maths", (st, quiet) => {
    const r = mdMath(st.src, st.pos, st.posMax); if (!r || r.open) return false;
    if (!quiet) st.push("maths", "", 0).meta = r;
    st.pos = r.end; return true;
  });
  m.inline.ruler.before("escape", "slash", (st, quiet) => { if (!mdSlash(st.src, st.pos)) return false; if (!quiet) st.pending += "\\"; st.pos++; return true; });
  m.inline.ruler.before("link", "file", (st, quiet) => {
    if (st.src[st.pos] !== "[" && st.src[st.pos] !== "!") return false;
    MD_FILE_RX.lastIndex = st.pos; const r = MD_FILE_RX.exec(st.src), pic = st.src[st.pos] === "!"; if (!r || st.pos + r[0].length > st.posMax) return false;
    const p = mdPath(r[2] || r[3]); if (!p || pic && !IMG_EXT_RX.test(p)) return false;
    if (!quiet && pic) st.push("file_pic", "", 0).meta = {p, alt: r[1]};
    else if (!quiet) {
      const max = st.posMax, end = st.pos + r[0].length;
      st.push("file_open", "", 1).meta = {p}; st.posMax = st.pos + 1 + r[1].length; st.pos++; st.md.inline.tokenize(st); st.push("file_close", "", -1);
      st.pos = end; st.posMax = max; return true;
    }
    st.pos += r[0].length; return true;
  });
  m.inline.ruler.before("autolink", "br", (st, quiet) => {
    const r = /^<br ?\/?>/i.exec(st.src.slice(st.pos, st.pos + 6)); if (!r) return false;
    if (!quiet) st.push("hardbreak", "br", 0);
    st.pos += r[0].length; return true;
  });
  // While a reply arrives, [^1] is a note's number before the note itself has come.
  m.inline.ruler.push("note_soon", (st, quiet) => {
    const r = st.env.live && /^\[\^[^\]\s]+\]/.exec(st.src.slice(st.pos, st.pos + 40)); if (!r) return false;
    if (!quiet) { const w = st.env.soon ||= []; let k = w.indexOf(r[0]); if (k < 0) k = w.push(r[0]) - 1; st.push("footnote_ref", "", 0).meta = {id: (st.env.footnotes?.list?.length || 0) + k}; }
    st.pos += r[0].length; return true;
  });
  const alt = ["paragraph", "reference", "blockquote", "list"], line = (st, n) => st.src.slice(st.bMarks[n] + st.tShift[n], st.eMarks[n]);
  // A numbered list that goes on after words ("The next steps:" and then "4. Deploy"): by itself only "1." may follow a line of text.
  const list = m.block.ruler.__rules__.find(r => r.name === "list").fn;
  m.block.ruler.at("list", (st, a, z, quiet) => list(st, a, z, quiet) || !!quiet && st.parentType === "paragraph" && a > 0 && st.sCount[a] >= st.blkIndent && st.sCount[a] - st.blkIndent < 4
    && /^\d{1,3}[.)][ \t]+\S/.test(line(st, a)) && MD_COLON_RX.test(line(st, a - 1)), {alt: ["paragraph", "reference", "blockquote"]});
  m.block.ruler.at("table", (st, a, z, quiet) => {
    const blk = quiet ? Math.min(st.blkIndent, st.sCount[a]) : st.blkIndent;             // the words of a list item end at a table, also at one that stands outside the list
    const t = mdTable(n => n >= z ? null : st.isEmpty(n) ? "" : st.sCount[n] < blk || st.sCount[n] - blk > 3 ? null : line(st, n).trimEnd(), a); if (!t || quiet) return !!t;
    const push = (type, tag, nest) => { const k = st.push(type, tag, nest); k.block = true; return k; }, n = Math.max(...[t.head, ...t.rows].map(r => mdCells(r.s).length)); let room = 65536;
    const row = (r, tag) => {
      push("tr_open", "tr", 1); const cells = mdCells(r.s);
      for (let i = 0; i < (room > 0 ? n : cells.length); i++, room--) {
        const side = /^(:?)-+(:?)$/.exec(t.sides[i] || ""), k = push(tag + "_open", tag, 1); if (side && (side[1] || side[2])) k.attrSet("class", side[1] && side[2] ? "a-center" : side[1] ? "a-left" : "a-right");
        const c = push("inline", "", 0); c.content = (cells[i] || "").replace(/\u0002\u0002/g, "|").trim(); c.children = []; c.map = [r.at, r.at + 1];
        push(tag + "_close", tag, -1);
      }
      push("tr_close", "tr", -1);
    };
    push("table_open", "table", 1).map = [a, t.end]; push("thead_open", "thead", 1); row(t.head, "th"); push("thead_close", "thead", -1);
    if (t.rows.length) { push("tbody_open", "tbody", 1); for (const r of t.rows) row(r, "td"); push("tbody_close", "tbody", -1); }
    push("table_close", "table", -1); st.line = t.end; return true;
  }, {alt: ["paragraph", "reference", "blockquote"]});
  const fence = m.block.ruler.__rules__.find(r => r.name === "fence").fn;
  m.block.ruler.at("fence", (st, a, z, quiet) => {
    if (!fence(st, a, z, quiet)) return false;
    if (!quiet) { const t = st.tokens[st.tokens.length - 1]; t.meta = {open: st.line - 1 === a || mdFence(line(st, st.line - 1), t.markup) !== ""}; }
    return true;
  }, {alt});
  m.block.ruler.before("fence", "maths", (st, a, z, quiet) => {
    const head = line(st, a), o = head.slice(0, 2); if (o !== "$$" && o !== "\\[" || head[2] === "$" || st.sCount[a] - st.blkIndent >= 4) return false;
    let n = a, tex = head.slice(2); const c = o === "$$" ? "$$" : "\\]";
    while (!tex.includes(c)) { if (++n >= z || st.isEmpty(n) || st.sCount[n] < st.blkIndent || tex.length > 6000) return false; tex += "\n" + line(st, n); }
    const q = tex.indexOf(c); if (!/[\p{L}\p{N}\\]/u.test(tex.slice(0, q)) || tex.slice(q + 2).trim()) return false;      // words after it: a paragraph with maths in it
    if (quiet) return true;
    const t = st.push("maths_block", "", 0); t.meta = {tex: tex.slice(0, q), display: true, src: o + tex.trimEnd()}; t.map = [a, st.line = n + 1]; return true;
  }, {alt});
  // A link's address ([1]: https://...) is kept as a line of its own: mdFinish says whether it shows.
  const refer = m.block.ruler.__rules__.find(r => r.name === "reference").fn;
  m.block.ruler.at("reference", (st, a, z, quiet) => {
    const name = m.utils.normalizeReference(/^\[((?:\\.|[^[\]\\])+)\]:/.exec(line(st, a))?.[1] || ""), had = st.env.references?.[name]; if (!refer(st, a, z, quiet)) return false;
    if (quiet) return true;
    const key = !had && st.env.references?.[name] ? name : "", t = st.push("ref_lines", "", 0);          // "": the second address of one number, which no link uses
    t.map = [a, st.line]; t.meta = {lines: st.getLines(a, st.line, st.blkIndent, false).split("\n").map(x => x.trim()), href: key ? st.env.references[key].href : "", key}; return true;
  });
  // A note nothing points to is listed after the others: the plugin leaves it out. So is a second note with the same number.
  if (window.markdownitFootnote) m.core.ruler.before("footnote_tail", "notes_kept", state => {
    const seen = new Set(), F = state.env.footnotes;
    for (const t of state.tokens) {
      if (t.type !== "footnote_reference_open") continue;
      const k = t.meta.label, again = seen.has(k); if (again) t.meta.label = k + "\n" + seen.size;
      seen.add(t.meta.label); if (again || F.refs[":" + k] < 0) (F.list ||= []).push({label: t.meta.label, count: 0});
    }
  });
  // <details>, with its <summary> on the same line or the next one. Only the bare tags: with any attribute they are text.
  m.block.ruler.before("heading", "details", (st, a, z, quiet) => {
    const r = /^<details( open)?>(.*)$/i.exec(line(st, a).trim()); if (!r || st.sCount[a] - st.blkIndent >= 4 || (st.env.deep || 0) > 12) return false;
    if (quiet) return true;
    let deep = 1, n = a, f = "", body = [r[2]];
    for (;;) {
      const s = body[body.length - 1], was = f; f = mdFence(s, f);
      if (!was && !f) { if (n > a && /^\s*<details(?: open)?>/i.test(s)) deep++; for (const _ of s.match(/<\/details>/gi) || []) deep--; }
      if (deep <= 0) { body[body.length - 1] = s.replace(/<\/details>\s*$/i, ""); break; }
      if (n + 1 >= z || !st.isEmpty(n + 1) && st.sCount[n + 1] < st.blkIndent) break;
      body.push(st.getLines(++n, n + 1, st.blkIndent, false));
    }
    let text = body.join("\n"), sum = "";
    const s = /^\s*<summary>([^\n]*?)(?:<\/summary>|(?=\n)|$)/i.exec(text); if (s) { sum = s[1].trim(); text = text.slice(s[0].length); }
    const t = st.push("details_open", "details", 1); t.block = true; t.map = [a, n + 1]; if (r[1]) t.attrSet("open", "");
    st.push("summary_open", "summary", 1);
    const i = st.push("inline", "", 0); i.content = sum || T("chat.details"); i.children = [];
    st.push("summary_close", "summary", -1).block = true;
    st.env.deep = (st.env.deep || 0) + 1; st.md.block.parse(text, st.md, st.env, st.tokens); st.env.deep--;
    st.push("details_close", "details", -1).block = true; st.line = n + 1; return true;
  }, {alt});
  m.core.ruler.push("finish", mdFinish);
  mdRules(m.renderer.rules, m);
  DOMPurify.addHook("uponSanitizeAttribute", (n, e) => { if (e.attrName === "data-mermaid" || e.attrName === "data-open") e.forceKeepAttr = true; });     // kept to the letter
  return MDI = m;
}
// After the text is read: "- [x]" boxes, and the side each list, quote, table and fold reads from, by its first letter
// outside code and maths. The bullets and the words of an Arabic list in an English reply are then on one side.
// A link's address shows as written, unless words of the reply already link there ("see [the guide][1]") and it does not
// stand under a heading of its own ("Sources"). A bare [1] does not name the source, so its address stays.
function mdRefs(state) {
  const T0 = state.tokens, named = new Set(), out = [], refs = state.env.references || {}; if (!T0.some(t => t.type === "ref_lines")) return;
  for (const t of T0) (t.children || []).forEach((k, i, all) => {
    if (k.type !== "link_open") return;
    let w = ""; for (let j = i + 1; j < all.length && all[j].type !== "link_close"; j++) w += all[j].content;
    if (!w || k.markup) return;
    named.add(k.attrGet("href") + " " + w.trim());
    if (/^\d+$/.test(w) && refs[w]?.href === k.attrGet("href") && all[i + 2]?.type === "link_close") all[i + 1].content = `[${w}]`;            // "5% [1]" keeps its brackets
  });
  const heads = i => { while (out[i] && out[i].nesting < 0 && out[i].type !== "heading_close" && out[i].type !== "paragraph_close") i--; const t = out[i - 1];
    return out[i]?.type === "heading_close" || out[i]?.type === "paragraph_close" && t?.type === "inline" && (/:[\s*_]*$/.test(t.content) || /^(\*\*|__)[^\n]+\1$/.test(t.content.trim())); };
  let under = false;
  for (const t of T0) {
    if (t.type !== "ref_lines") { out.push(t); under = false; continue; }
    const m = t.meta, last = out[out.length - 1]; under ||= heads(out.length - 1);
    if (!under && m.key && [...named].some(x => x.startsWith(m.href + " ") && x.slice(m.href.length + 1).toUpperCase() !== m.key)) continue;
    if (last?.type === "ref_lines" && last.map[1] === t.map[0]) { last.meta.lines.push(...m.lines); last.map[1] = t.map[1]; } else out.push(t);
  }
  state.tokens = out;
}
const MD_RTL_RX = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]/, MD_RTL_ALL_RX = /[\u05d0-\u05f2\u0620-\u064a\u066e-\u06d3\u0750-\u077f\u08a0-\u08c9\ufb1d-\ufdff\ufe70-\ufefc]/g;
// A figure with a sign, a currency or a percent. Between Arabic words the browser puts that on its other side: "-450" is drawn "450-".
// A date, a span ("5-10"), a phone and a code ("TRF-55") are none, and nor are Arabic digits: their sign stands on the right (Unicode's own form).
// ar: written onto an Arabic word it is a sign only when it is an amount ("by-450 dirhams"): "B-12" is a flat. After "and" another signed
// figure before it will do, and after "by" or "for" one right before it (mdSigns).
const MD_AND_RX = /(?<![\p{L}\p{M}\p{N}_])[\u0648\u0641\u0628\u0644\u0643\u0623]{1,3}$/u, MD_MONEY = "(?:\u062c\u0646\u064a\u0647|\u062f\u0631\u0647\u0645|\u0631\u064a\u0627\u0644|\u062f\u064a\u0646\u0627\u0631|\u062f\u0648\u0644\u0627\u0631|\u064a\u0648\u0631\u0648|\u0644\u064a\u0631\u0629|\u062c\\.\u0645|[\u0623\u0627]\u0644\u0641|\u0645\u0644\u064a\u0648\u0646|\u0645\u0644\u064a\u0627\u0631)";
const MD_MONEY_RX = new RegExp(`^[ \u00a0\u202f]?${MD_MONEY}`, "u");
const MD_SIGNED_RX = (() => {
  const cur = "[$\u00a3\u20ac\u00a5\u20b9\u20ba\u20aa]", sp = "[ \\u00a0\\u202f]?", num = "(?:\\d{1,3}(?:[\\u00a0\\u202f]\\d{3})+(?:[.,]\\d+)?|\\d{1,3}(?: \\d{3}){2,}(?:[.,]\\d+)?|\\d+(?:[.,'\u2019]\\d+)*|\\.\\d+)";
  const share = "[%\u066a\u2030]", unit = `(?:${sp}(?:${share}|${cur}|\u00d7|(?:x|bps?|bn?|[BMmKk]|million|billion|thousand)(?![\\p{L}\\p{N}_]))|\u00b0[CF]?|[A-Za-z]{1,4}(?![\\p{L}\\p{N}_]))?`;
  const sign = "[-\u2212\u2013+\u00b1]", ar = `(?<=(?<![\\p{L}\\p{M}\\p{N}_])[\u0648\u0641\u0628\u0644\u0643\u0623]{1,3})|(?<=\\d[%\u066a]?\\/)|(?<=[\u0621-\u0652])(?=${sign}(?:${cur}|${num}${sp}(?:${share}|${cur}|${MD_MONEY})))`;
  return new RegExp(`(?:(?:(?<=^|[\\s([{"'\u00ab\u201c\u2018:\u060c\u061b;=~\u2248<>|\u0640])|${ar})${cur}?${sign}(?:[A-Z]{1,3}(?![A-Za-z])${sp})?(?:${cur}${sp})?${num}${unit}`
    + `|(?<![A-Za-z\\p{N}_.,'\u2019\\\\@#])(?:${cur}\u00a0?${num}${unit}|${num}${sp}(?:${share}|${cur})))(?![A-Za-z\\p{N}_]|\\.[A-Za-z]|(?<=\\d)[.,:'\u2019\\/\\\\\u2013-]\\d)`, "gmu");
})();
const MD_PHONE_RX = /^\+\d[\d ().\u00a0-]{7,}\d(?![\d.,]*[%\u066a])/, mdIsRtl = c => c === "\u200f" || MD_RTL_RX.test(c || "");
// For each figure (matches, in order): "R" when the browser reads it as part of the Arabic before it, "L" when not; "r" or "l", the side of the lines
// above, when no letter of its line stands before it. The last letter decides, and a bracket after it: one with Arabic in it takes the side of
// an Arabic line ("P-508 (-220.00 درهم)"), and so does a Latin word in brackets after an Arabic one ("(EBITDA) -450").
function mdAfter(s, figs, dir) {
  const marks = [...s.matchAll(/[\p{L}\p{N}\u200e\u200f()[\]{}\n]/gu)], pairs = new Map(), out = []; let open = [], before = "", rtl, letter, side, i = 0, done = 0;
  const isLetter = c => !/[\p{N}()[\]{}\n]/u.test(c), of = c => mdIsRtl(c) || !isLetter(c) && letter !== "L" ? "R" : "L";      // a number goes with the letter before it
  for (const {0: c, index} of marks) {
    const k = "([{".indexOf(c);
    if (c === "\n") { open = []; letter = ""; }
    else if (k >= 0) { if (open.length < 60) open.push({index, end: ")]}"[k], in: new Set()}); }
    else if (/[)\]}]/.test(c)) {
      const n = open.findLastIndex(o => o.end === c), o = open[n]; if (!o) continue;
      open = open.slice(0, n); pairs.set(o.index, o).set(index, o); for (const x of o.in) open[n - 1]?.in.add(x);
    } else { const d = of(c); if (isLetter(c)) letter = d; open[open.length - 1]?.in.add(d); }
  }
  const line = () => { rtl = dir === "rtl"; letter = side = ""; }; line();
  for (const {0: c, index} of [...marks, {0: "\n", index: s.length}]) {
    for (; figs[i]?.index <= index; i++) { out.push(letter ? letter === "R" || rtl && side === "R" ? "R" : "L" : before === "R" ? "r" : "l"); if (out[i] === "R") done = figs[i].index + figs[i][0].length; }
    if (index < done) continue;                                                       // it gets its span, so it says nothing of what follows
    const o = pairs.get(index);
    if (c === "\n") { before = letter || before; line(); }
    else if (o) { if (o.in.size) side = o.side ||= o.in.has("R") || side !== "L" ? "R" : "L"; }
    else if (!/[()[\]{}]/.test(c)) { side = of(c); if (isLetter(c)) { if (!dir && !letter) rtl = side === "R"; letter = side; } }
  }
  return out;
}
// Puts each such figure of the words `t` that the browser would turn round in a span that reads left to right; the text itself gets no hidden marks,
// so a copy has none. dir: the side the line was given, "" when its own first letter decides. Code, formulas, addresses and files' names stay as they are.
function mdSigns(state, t, dir) {
  if (!MD_RTL_RX.test(t.content)) return;
  const kids = t.children.filter(k => k.type !== "text" || k.content); let s = "", own = "", deep = 0, shut = 0;       // s: all the words; own: the same without those in bold or a link, which an Arabic page reads by themselves
  for (const k of kids) {
    if (k.type === "file_open" || k.markup === "linkify" || k.markup === "autolink") shut += k.nesting; else if (k.type === "file_close") shut--;
    if (k.nesting < 0) deep--;
    const w = /break$/.test(k.type) ? "\n" : k.nesting ? "" : k.type === "text" && !shut ? k.content : "\ufffc".repeat(k.content.length || 1);
    k.meta = {...k.meta, size: w.length}; s += w; own += deep ? w.replace(/[^\n]/g, "\ufffc") : w; if (k.nesting > 0) deep++;
  }
  const all = [...s.matchAll(MD_SIGNED_RX)], near = mdAfter(s, all, dir), alone = mdAfter(own, all, dir), figs = [], path = /[\\/\n<"'`)]/g, next = /[\p{L}\u200e\u200f\n]/gu;
  let slash = false, stop = null, ahead = null, last = 0;                       // slash: a path may have begun before this figure
  all.forEach((m, i) => {
    const a = m.index, b = a + m[0].length, by = MD_AND_RX.exec(s.slice(Math.max(0, a - 4), a))?.[0];
    if (by && /^[\d\s.,'\u2019+\u2212\u2013\u00b1-]+$/.test(m[0]) && !MD_MONEY_RX.test(s.slice(b, b + 8)) && !(last && (/^[\u0648\u0641]$/.test(by) || !s.slice(last, a - by.length).trim()))) return;
    if (/^\D*[-\u2212\u2013+\u00b1]/.test(m[0])) last = b;
    const phone = MD_PHONE_RX.exec(s.slice(a, a + 40));
    for (;;) { if (!stop) stop = path.exec(s) || {index: s.length}; if (stop.index >= a) break; slash = /[\\/]/.test(stop[0]); stop = null; }
    if (phone && phone[0].replace(/\D/g, "").length > 8 && (phone[0].length > m[0].length || !/[.,]/.test(m[0]))) return;
    if (!/[RL]/.test(near[i]) && (!ahead || ahead.index < b)) { next.lastIndex = b; ahead = next.exec(s) || {index: s.length, 0: "\n"}; }
    if (near[i] !== "R" && alone[i] !== "R" && (near[i] === "L" || dir !== "rtl" && !(ahead[0] === "\n" ? near[i] === "r" : mdIsRtl(ahead[0])))) return;
    if (!(slash && /^[^\n<"'`)\\/]{0,250}\.[a-z]{2,5}(?!\w)/i.test(s.slice(b, b + 260)))) figs.push([a, b]);       // not a part of a file's path
  });
  if (!figs.length) return;
  const cuts = new Set(figs.flat()), out = [], from = new Map(), to = new Map(); let pos = 0;
  for (const k of kids) {                                                             // the words, cut where a figure begins and ends
    const {size} = k.meta; delete k.meta.size; let was = 0;
    if (k.type === "text") for (let n = 1; n < size; n++) if (cuts.has(pos + n)) { const r = new state.Token("text", "", 0); r.content = k.content.slice(was, n); from.set(pos + was, out.length); out.push(r); to.set(pos + n, out.length); was = n; }
    if (k.type === "text") { k.content = k.content.slice(was); from.set(pos + was, out.length); }
    out.push(k); pos += size; if (k.type === "text") to.set(pos, out.length);
  }
  const opens = new Set(), closes = new Set();
  for (const [a, b] of figs) {
    let i = from.get(a), z = to.get(b), part = 0, low = 0; for (let k = i; k < z; k++) low = Math.min(low, part += out[k].nesting);
    while (low < 0 && out[i - 1]?.nesting > 0) { i--; low++; part++; }                  // "**12**%": the span goes round the bold, never half of it
    while (part > 0 && out[z]?.nesting < 0) { z++; part--; }
    if (!part && !low) { opens.add(i); closes.add(z); }
  }
  t.children = [];
  for (let i = 0; i <= out.length; i++) {
    if (closes.has(i)) t.children.push(new state.Token("span_close", "span", -1));
    if (opens.has(i)) { const o = new state.Token("span_open", "span", 1); o.attrSet("dir", "ltr"); t.children.push(o); }
    if (out[i]) t.children.push(out[i]);
  }
}
// The person's own words, as text: the same for each of their lines.
const mdSignText = text => text.split("\n").map(line => {
  const t = {children: [{type: "text", content: line, nesting: 0}], content: line};
  mdSigns({Token: function (type, tag, nesting) { Object.assign(this, {type, nesting, content: "", attrSet() {}}); }}, t, "");
  return t.children.map(k => k.type === "text" ? esc(k.content) : k.nesting > 0 ? '<span dir="ltr">' : "</span>").join("");
}).join("\n");
function mdFinish(state) {
  mdRefs(state);
  const T0 = state.tokens, open = [];
  for (let i = 0; i < T0.length; i++) {
    const t = T0[i];
    if (/^(?:bullet_list|ordered_list|blockquote|table|details|footnote_block)_/.test(t.type)) {
      if (t.nesting > 0) { open.push(t); continue; }
      const o = open.pop(), side = o.type === "table_open" && o.attrGet("dir"); if (!side) continue;
      // The side of the table is known at its end. In one that reads from the right every cell is given the direction of its words, so that a copy
      // keeps it, and all stand at the right (app.css); in any other only an Arabic cell whose first word does not say so to the page.
      // The order is the one a streamed reply ends with: known from the start in the first, added when the Arabic word comes in the other.
      for (let k = i; T0[--k] !== o;) { const m = T0[k].meta; if (m?.cell && (side === "rtl" || m.cell === "rtl" && !m.own)) T0[k].attrs = side === "rtl" ? [["dir", m.cell], ...(T0[k].attrs || [])] : [...(T0[k].attrs || []), ["dir", m.cell]]; }
      continue;
    }
    if (t.type !== "inline") continue;
    const kids = t.children || [], c = kids[0];
    const box = c?.type === "text" && T0[i - 1]?.type === "paragraph_open" && T0[i - 2]?.type === "list_item_open" && /^\[([ xX])\](?:\s+|$)/.exec(c.content);
    if (box) { c.content = c.content.slice(box[0].length); const b = new state.Token("task_box", "", 0); b.meta = {on: box[1] !== " "}; kids.unshift(b); T0[i - 2].attrJoin("class", "task"); }
    // a paragraph whose first word is bold, a link or a picture's name: the page finds its side only in words of its own (not in an element isolated for bidi)
    const at = kids.findIndex(k => k.type === "text" ? /\p{L}/u.test(k.content) : k.type === "image" || k.type === "file_pic"), pic = at >= 0 && kids[at].type !== "text", deep = pic || at > 0 && kids.slice(0, at).some(k => k.nesting);
    const words = pic ? kids[at].content || kids[at].meta?.alt || "" : at >= 0 ? kids[at].content : "", letter = /\p{L}/u.exec(words)?.[0];
    const p = T0[i - 1], li = T0[i - 2], cell = /^t[hd]_open$/.test(p?.type); if (!letter) { if (cell) p.meta = {cell: "ltr"}; continue; }
    // the script most of the line is written in, not its first letter: "NR-01" or a product's name before Arabic words is still an Arabic line
    const said = kids.map(k => k.type === "text" ? k.content : "").join(" "), rtl = (said.match(MD_RTL_ALL_RX) || []).length, first = MD_RTL_RX.test(letter) ? "rtl" : "ltr";
    const dir = first === "ltr" && rtl && rtl * 2 >= (said.match(/\p{L}/gu) || []).length ? "rtl" : first; for (const o of open) if (!o.attrGet("dir")) o.attrSet("dir", dir);
    if (cell) p.meta = {cell: dir, own: !deep && dir === first};
    const it = !deep && dir === first || !/^(?:paragraph|heading)_open$/.test(p?.type) ? null : !p.hidden ? p
      : li?.type === "list_item_open" && open[open.length - 1]?.attrGet("dir") === dir ? li : null;      // never against its list: its bullet would change sides
    it?.attrSet("dir", dir); mdSigns(state, t, it || cell ? dir : "");
  }
}

/* ---------- writing ---------- */
const MD_PURE = {ALLOWED_TAGS: ["#text", "p", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "blockquote", "strong", "em", "s", "code", "pre", "span", "div", "i", "small",
  "table", "thead", "tbody", "tr", "th", "td", "a", "img", "button", "input", "details", "summary", "sup", "section"],
  ALLOWED_ATTR: ["class", "href", "target", "rel", "title", "start", "src", "alt", "loading", "referrerpolicy", "type", "checked", "disabled", "open", "dir", "aria-label"],
  ADD_URI_SAFE_ATTR: ["target", "rel", "start", "loading", "referrerpolicy", "type", "checked", "disabled", "open", "dir"], ALLOWED_URI_REGEXP: /^(?:https?:\/\/|mailto:|\/raw\?)/i,
  SAFE_FOR_XML: false};                // it drops any attribute holding "-->", as a diagram's source does; no element here holds raw text
// The browser writes " and ' in words, and < and > in attributes, as they are. linkFiles (app.js) reads this HTML as text, so they are escaped again.
const MD_BARE_RX = /(<\/?[a-z](?:"[^"]*"|[^">])*>)|["']/gi;
const mdPure = html => DOMPurify.sanitize(html, MD_PURE).replace(MD_BARE_RX, (c, tag) => tag ? tag.replace(/"[^"]*"/g, v => v.replace(/</g, "&lt;").replace(/>/g, "&gt;")) : c === '"' ? "&quot;" : "&#39;");
const MD_ICONS = /<i data-ic="(\w+)"><\/i>/g;           // icons are put in last: no drawing passes the sanitizer
// The formula as it was typed, until chat.js rich010 has drawn it: words are never missing where it is not drawn. A bare "%" would begin
// a remark in TeX and hide the rest.
const mdMathHTML = (r, tag) => `<${tag} class="mathsrc" data-display="${r.display ? 1 : 0}" data-tex="${b64utf8(r.tex.replace(/\\.|%/g, m => m === "%" ? "\\%" : m))}">${esc(r.src)}</${tag}>`;
const MD_FIGURE_RX = /^[*\s$€£(+−-]*\d[\d.,%)*\s]*$/;
function mdRules(R, m) {
  R.link_open = (tk, i, o, env, self) => { tk[i].attrSet("target", "_blank"); tk[i].attrSet("rel", "noopener"); return self.renderToken(tk, i, o); };
  R.code_inline = (tk, i) => { const c = tk[i].content; return `<code${c.length <= 32 && !/\s/.test(c) ? ' class="nw"' : ""}>${esc(c)}</code>`; };
  R.fence = (tk, i, o, env) => mdCode(tk[i].content, (/^[\w+.#-]+/.exec(tk[i].info.trim()) || [""])[0].toLowerCase(), tk[i].meta?.open, env.live);
  R.code_block = (tk, i) => mdCode(tk[i].content, "", false);
  R.maths = (tk, i) => mdMathHTML(tk[i].meta, "span");
  R.maths_block = (tk, i) => mdMathHTML(tk[i].meta, "div");
  R.image = (tk, i, o, env, self) => mdWebPic(self.renderInlineAsText(tk[i].children || [], o, env), tk[i].attrGet("src"));
  R.file_pic = (tk, i) => mdFilePic(tk[i].meta.alt, tk[i].meta.p);
  R.file_open = (tk, i) => { const p = esc(tk[i].meta.p); return `<button type="button" class="flink" data-open="${p}" title="${esc(T("chat.open_file", {name: tk[i].meta.p}))}"><i data-ic="files"></i>`; };
  R.file_close = () => "</button>";
  R.task_box = (tk, i) => `<input type="checkbox" disabled${tk[i].meta.on ? " checked" : ""}>`;
  R.table_open = (tk, i, o, env, self) => { const d = tk[i].attrGet("dir"); return `<div class="tblw"${d ? ` dir="${d}"` : ""}>${self.renderToken(tk, i, o)}`; };
  R.table_close = () => "</table></div>";
  // a cell that is one figure keeps to one line
  R.td_open = (tk, i, o, env, self) => { const c = tk[i].attrGet("class") || ""; if (MD_FIGURE_RX.test(tk[i + 1]?.content || "") && !/\bfig\b/.test(c)) tk[i].attrSet("class", (c + " fig").trim()); return self.renderToken(tk, i, o); };
  R.ref_lines = (tk, i) => `<p class="refs">${tk[i].meta.lines.map(x => { const r = /^(\[[\s\S]*?\]:\s*<?)(https?:\/\/[^\s>]+|mailto:[^\s>]+)([\s\S]*)$/i.exec(x);
    return r ? `${esc(r[1])}<a href="${esc(m.normalizeLink(r[2]))}" target="_blank" rel="noopener">${esc(r[2])}</a>${esc(r[3])}` : esc(x); }).join("<br>")}</p>`;
  R.footnote_ref = (tk, i) => { const n = tk[i].meta.id + 1; return `<sup><button type="button" class="fnref" data-fn="${n}" aria-label="${esc(T("chat.note_n", {n}))}">${n}</button></sup>`; };
  R.footnote_block_open = (tk, i) => { const d = tk[i].attrGet("dir"); return `<section class="fnotes"><ol${d ? ` dir="${d}"` : ""}>`; };
  R.footnote_block_close = () => "</ol></section>";
  R.footnote_open = (tk, i) => `<li data-fnote="${tk[i].meta.id + 1}">`;
  R.footnote_close = () => "</li>";
  R.footnote_anchor = () => "";
}
// A picture of a file in the chat's folder (a chart the agent saved) shows as the picture, through the same
// token-checked /raw route as the file cards under a reply.
function mdFilePic(alt, p) {
  const url = rawImgSrc(curRoot(), p);
  if (REPLY_IMG_BAD.has(url)) return `<span class="mdimgx">${esc(alt || p)}</span>`;     // not there: its name, not a broken icon
  return `<img class="mdimg" alt="${esc(alt)}" data-p="${esc(p)}" loading="lazy" src="${esc(url)}">`;
}
// A picture on a web site is not fetched by itself: the site would learn that the reply was opened, and an address the
// model was talked into could carry the chat's words out. Its name and its site show, and a click loads it.
function mdWebPic(alt, url) {
  let site = ""; try { site = new URL(url).hostname; } catch (e) { return esc(alt || url); }
  if (REPLY_IMG_BAD.has(url)) return `<span class="mdimgx">${esc(alt || site)}</span>`;
  return `<a class="mdweb" href="${esc(url)}" target="_blank" rel="noopener noreferrer" title="${esc(T("chat.picture_tip", {site}))}"><i data-ic="fimg"></i><span>${esc(alt || T("chat.picture"))}</span><small>${esc(T("chat.picture_load", {site}))}</small></a>`;
}
document.addEventListener("click", e => {
  const n = e.target.closest?.("button.fnref");
  if (n) {
    const li = n.closest(".mdh, .md")?.querySelector(`[data-fnote="${n.dataset.fn}"]`); if (!li) return;
    li.scrollIntoView({block: "center", behavior: lessMotion() ? "auto" : "smooth"}); li.classList.add("on"); setTimeout(() => li.classList.remove("on"), 1600);
  }
}, true);

// Base64 of a string's UTF-8 bytes (decoded by unb64 in chat.js). A lone surrogate (half of an emoji cut by the model,
// or typed in maths) is not valid UTF-16: encodeURIComponent threw URIError on it and the live reply stopped drawing.
// It becomes U+FFFD instead.
function b64utf8(t) {
  let s = String(t || "").trim();
  s = s.replace(/[\uD800-\uDBFF][\uDC00-\uDFFF]|[\uD800-\uDFFF]/g, m => m.length > 1 ? m : "\uFFFD");
  const u = new TextEncoder().encode(s); let bin = "";
  for (let i = 0; i < u.length; i += 0x8000) bin += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
  return btoa(bin);
}
// Code blocks: coloured with the editor's tokenizer (editor.js), with a Copy button.
const CODE_EXT = {python: "py", py: "py", javascript: "js", js: "js", jsx: "js", typescript: "ts", ts: "ts", tsx: "ts", json: "json",
  bash: "sh", sh: "sh", shell: "sh", zsh: "sh", console: "sh", powershell: "ps1", ps1: "ps1", sql: "sql", html: "html", xml: "xml",
  svg: "svg", css: "css", scss: "css", yaml: "yaml", yml: "yaml", toml: "toml", ini: "ini", go: "go", golang: "go", rust: "rs", rs: "rs",
  ruby: "rb", rb: "rb", php: "php", java: "java", kotlin: "kt", kt: "kt", swift: "swift", c: "c", h: "c", cpp: "cpp", "c++": "cpp",
  cs: "cs", csharp: "cs", "c#": "cs", markdown: "md", md: "md", vue: "vue", dockerfile: "dockerfile", makefile: "makefile"};
const CODE_LABEL = {py: "python", js: "javascript", ts: "typescript", sh: "shell", rs: "rust", rb: "ruby", md: "markdown"};
function codeHTML(text, lang) {
  const ext = CODE_EXT[lang];
  if (!ext || typeof edTokens !== "function" || typeof edLangOf !== "function" || text.length > 60000) return esc(text);
  try {
    const L = edLangOf(ext === "dockerfile" || ext === "makefile" ? ext : "x." + ext);
    return edTokens(text, L).map(([c, s]) => c ? `<span class="tk-${c}">${esc(s)}</span>` : esc(s)).join("");
  } catch (e) { return esc(text); }
}
// The code of a block that is still open grows by a few characters a frame: colouring all of it again each time cost a
// tokenizer pass (CPU audit). What was coloured last is kept for CODE_RECOLOUR_MS and the new text added as plain text;
// the block is coloured in full once it closes or the reply ends.
const CODE_RECOLOUR_MS = 300;
let mdLastCode = {text: "\u0000", lang: "", html: "", at: 0};
function mdColour(text, lang, open) {
  if (!open) return codeHTML(text, lang);
  const c = mdLastCode;
  if (c.lang === lang && text.startsWith(c.text) && Date.now() - c.at < CODE_RECOLOUR_MS) return c.html + esc(text.slice(c.text.length));
  mdLastCode = {text, lang, html: codeHTML(text, lang), at: Date.now()}; return mdLastCode.html;
}
function mdCode(text, lang, open, live) {
  if (lang === "mermaid" && !open) return `<div class="mermaid-box" data-mermaid="${esc(text)}"><pre><code>${esc(text)}</code></pre></div>`;
  const tip = T("chat.copy_code"), see = (lang === "html" || lang === "svg") && !open;          // a closed block only: not while it streams
  const prev = see ? `<button class="pvbtn" type="button" data-pvcode="${lang}" title="${esc(T("chat.preview_code", {lang: lang.toUpperCase()}))}">${esc(T("panel.preview"))}</button>` : "";
  return `<div class="codewrap"><div class="codehd"><span>${esc(CODE_LABEL[lang] || lang || T("chat.code_text"))}</span><span class="codeacts">${prev}<button class="pvbtn" type="button" data-copycode="1" title="${esc(tip)}" aria-label="${esc(tip)}">${esc(T("chat.copy"))}</button></span></div><pre><code>${mdColour(text, lang, open && live)}</code></pre></div>`;
}
document.addEventListener("click", e => {
  const b = e.target.closest?.("[data-copycode]"); if (!b) return;
  const code = b.closest(".codewrap")?.querySelector("pre code")?.textContent || "";
  navigator.clipboard.writeText(code).then(() => { b.textContent = T("chat.copied"); setTimeout(() => { b.textContent = T("chat.copy"); }, 1500); }, () => toast(T("chat.no_copy")));
});

/* ---------- drawing ---------- */
// The text as its outer blocks (a paragraph, a list, a table...), each with where it starts and how to write its HTML.
// `note` changes when something outside a block can change how it is drawn: a link's address or a note further down.
function mdParse(src, live) {
  const m = mdIt();
  if (!m) return {note: "", blocks: src.trim() ? [{at: 0, end: src.length, html: () => `<p>${esc(src).replace(/\n/g, "<br>")}</p>`}] : []};
  const env = {live}, toks = m.parse(src, env), at = [0], blocks = [];
  for (let i = src.indexOf("\n"); i >= 0; i = src.indexOf("\n", i + 1)) at.push(i + 1);
  for (let i = 0, from = 0, deep = 0; i < toks.length; i++) {
    if (!deep) from = i;
    deep += toks[i].nesting; if (deep) continue;
    const part = toks.slice(from, i + 1), t = part[0];
    blocks.push({at: t.map ? at[t.map[0]] : src.length, code: t.type === "fence" && t.meta.open ? {text: t.content, info: t.info} : null, open: part.some(x => x.type === "fence" && x.meta.open),
      html: () => mdPure(m.renderer.render(part, m.options, env)).replace(MD_ICONS, (x, k) => ICON[k] || "")});
  }
  blocks.forEach((b, i) => { b.end = blocks[i + 1]?.at ?? src.length; });
  const refs = Object.entries(env.references || {}).map(([k, v]) => k + " " + v.href + " " + v.title).concat(toks.filter(t => t.type === "ref_lines").map(t => t.map.join("-")));
  return {note: refs.concat(Object.keys(env.footnotes?.refs || {}), env.soon ? ["soon"] : []).join("\n"), blocks};
}
// The text with one kind of line end, and with a code block that opens at the end of a line of words ("Run this:```sh") on a line of
// its own: else its last line would open a block, and the rest of the reply be code.
const MD_GLUED_RX = /^([^`\n]*[^`\s][^`\n]*[:\uff1a][ \t]*)(`{3,}[\w+.#-]*[ \t]*)$/;
// A file named and then given again with its whole path is named once, with the link ("File: x.pptx.x.pptx").
const MD_TWICE_RX = /(`|\*\*)([^`*\n\/\\]+\.\w{2,5})\1(?:,? (?:which is )?(?:saved )?(?:at|in|here:?)|[.,:]?)[ \t]*(`(?:[^`\n]*[\/\\])\2`)/g;
function mdText(t) {
  t = String(t || "").replace(/\r\n?/g, "\n");
  if (t.search(MD_TWICE_RX) >= 0) { let f = ""; t = t.split("\n").map(s => { if (!f) s = s.replace(MD_TWICE_RX, "$3"); f = mdFence(s, f); return s; }).join("\n"); }
  if (!/[:\uff1a][ \t]*```/.test(t)) return t;
  let f = ""; return t.split("\n").map(s => { if (!f) s = s.replace(MD_GLUED_RX, (m, words, open) => words + "\n" + (/^[ \t>]*/.exec(words)[0]) + open); f = mdFence(s.split("\n").pop(), f); return s; }).join("\n");
}
// For everything but a reply (a .md file, an approval, a review): the caller puts this HTML on the page in the same turn, and what is drawn
// from its source, formulas and diagrams, is drawn right after, wherever that is (also in a chat that is still being built off-screen: S.cur.stage).
function md(src) {
  const html = mdParse(mdLoosen(mdText(src))).blocks.map(b => b.html()).join("");
  if (/class="(?:mathsrc|mermaid-box)"/.test(html)) queueMicrotask(() => { rich010(document); if (S.cur?.stage) rich010(S.cur.stage); });
  return html;
}
function mdRoot(node) { let r = node.querySelector(":scope > .mdh"); if (!r) { const w = node.querySelector(":scope > .who"); r = document.createElement("div"); r.className = "mdh"; node.textContent = ""; if (w) node.appendChild(w); node.appendChild(r); node._md = null; } return r; }
// A link's address ([1]: https://...) or a note ([^1]: ...) can come after the words that use it: such a text is always
// read whole. Any other is read again only from its last two blocks: what stands before them can no longer change.
const MD_WHOLE_RX = /\[\^[^\]\s]+\]|^[ \t>]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)*\[[^\]\n]+\]:/m;
// One renderer for the live reply and for history. Blocks that did not change are never touched, so the finished reply is
// what was on screen while it streamed. A block that grows keeps its elements and is patched where it differs (shell.js
// morphNode), so a selection in it survives and the line being written does not flash (UX audit 0.0.18: 840 elements
// replaced while one long reply streamed).
function mdRender(node, text, live) {
  const root = mdRoot(node), src = mdLoosen(mdText(text), live), was = node._md || {src: "", note: "", whole: false, blocks: []}, prev = was.blocks, whole = MD_WHOLE_RX.test(src);
  let keep = 0;
  if (!whole && !was.whole) for (let k = prev.length - 1; k >= 2; k--) if (src.startsWith(was.src.slice(0, prev[k].at))) { keep = k - 1; break; }
  const from = keep ? prev[keep].at : 0, now = mdParse(from ? src.slice(from) : src, !!live);
  node._md = {src, note: now.note, whole, blocks: prev};
  for (let j = 0; j < now.blocks.length; j++) {
    const b = now.blocks[j], i = keep + j, pv = prev[i], a = b.at + from, z = b.end + from;
    if (pv && now.note === was.note && !(pv.pale && !live) && z > a && src.slice(a, z) === was.src.slice(pv.at, pv.end)) { pv.at = a; pv.end = z; continue; }
    if (live && pv?.code && b.code && pv.code.info === b.code.info && b.code.text.startsWith(pv.code.text) && Date.now() - pv.hl < CODE_RECOLOUR_MS) {
      const box = pv.nodes[0], code = pv.nodes.length === 1 && box.classList?.contains("codewrap") ? box.querySelector("pre > code") : null, add = b.code.text.slice(pv.code.text.length);
      if (code) { if (add) { code.appendChild(document.createTextNode(add)); pv.pale = true; } pv.at = a; pv.end = z; pv.code = b.code; continue; }
    }
    const t = document.createElement("template"); t.innerHTML = linkFiles(b.html());
    const old = pv?.nodes || []; mdKeep(old, t.content);
    const fresh = [...t.content.childNodes], nodes = [];
    let first = old.length ? old[0] : (prev[i + 1]?.nodes[0] || null); if (first && first.parentNode !== root) first = null;
    let k = 0;
    for (; k < fresh.length; k++) {
      const o = old[k], n = fresh[k], on = o && o.parentNode === root;
      if (on && o.nodeName === n.nodeName && (o.nodeType !== 1 || o.className === n.className)) { morphNode(o, n); nodes.push(o); continue; }
      const next = nodes.length ? nodes[nodes.length - 1].nextSibling : (on ? o : first);
      root.insertBefore(n, next); nodes.push(n); if (on) o.remove();
    }
    for (; k < old.length; k++) old[k].remove();
    prev[i] = {at: a, end: z, nodes, code: b.code, hl: Date.now(), pale: !!(live && b.open)};
  }
  while (prev.length > keep + now.blocks.length) { for (const n of prev.pop().nodes) n.remove(); }
  dedupeReplyImages(root);
  return node;
}
// A block drawn again keeps what the page did to it: maths and diagrams already drawn (chat.js rich010), and a fold the
// person opened. Without this a formula in a growing list was drawn again at every frame.
function mdKeep(old, fresh) {
  const all = sel => old.flatMap(o => o.nodeType === 1 ? [...(o.matches(sel) ? [o] : []), ...o.querySelectorAll(sel)] : []);
  const maths = ".mathsrc, .mermaid-box", key = n => n.dataset.mermaid != null ? "d" + n.dataset.mermaid : n.nodeName + n.dataset.display + n.dataset.tex;
  const want = fresh.querySelectorAll(maths);
  if (want.length) {
    const done = new Map(all(maths).filter(n => n.dataset.done && n.firstChild).map(n => [key(n), n]));
    want.forEach(n => { const d = done.get(key(n)); if (d) n.replaceWith(d.cloneNode(true)); });
  }
  const folds = fresh.querySelectorAll("details");
  if (folds.length) { const o = all("details"); folds.forEach((d, i) => { if (o[i]) d.open = o[i].open; }); }
}
// One picture once in a reply: ![chart](chart.png) and the bare path of the same file each drew it (the chart twice).
// The Markdown picture stays; a repeat keeps only its file button.
function dedupeReplyImages(root) {
  const seen = new Set([...root.querySelectorAll("img.mdimg")].map(i => i.dataset.p));
  for (const b of root.querySelectorAll(".rimgb")) { const k = b.dataset.open; b.hidden = seen.has(k); seen.add(k); }
}

/* ---------- a reply that is still arriving ---------- */
// Marks that have only half arrived showed as raw signs for a moment and then jumped into place. What cannot be told yet
// (half a link's address, "$x", the first dash of a line) waits for the next words; open bold, italic, struck text and
// code are closed for now, so the words show styled as they come; a table is a table from its first cell. Only the text on
// the screen changes: the reply itself is untouched, and once it is whole mdRender draws it as it is.
function mdLive(text) {
  const L = mdText(text).split("\n"); let n = L.length - 1, f = "", shut = -1;                 // shut: the line that closed the last code block
  for (let i = 0; i < n; i++) { const was = f; f = mdFence(L[i], f); if (was && !f) shut = i; }
  const done = () => L.slice(0, n + 1).join("\n").replace(/(^|\n)[ \t>]*<details(?: open)?>\s*$/i, "$1"), wait = () => { n--; return done(); };
  if (f) { const m = /^[ \t>]*([`~]+)[ \t]*$/.exec(L[n]); return m && m[1][0] === f[0] && m[1].length < f.length ? wait() : done(); }          // in a code block: only its closing marks wait
  const quote = s => /^[ \t>]*/.exec(s)[0], row = s => /^[ \t>]*\|/.test(s);
  // a table: the line being written is a row of it, its |---| line, or its heading
  const bare = s => s.replace(/^[ \t>]*/, "").trimEnd(), cur = bare(L[n]), marks = /^[|+:\- \t]*$/.test(cur), table = (h, z) => mdTable(i => i >= z || quote(L[i]).split(">").length !== quote(L[h]).split(">").length ? (i < z && !bare(L[i]) ? "" : null) : bare(L[i]), h);
  let h = n - 1, t = null; while (h > shut && (!bare(L[h]) || L[h].includes("|") || mdIsRows(L[h]))) h--;
  for (h++; h < n;) { t = bare(L[h]) ? table(h, n) : null; if (!t) { h++; continue; } h = t.end; while (h < n && !bare(L[h])) h++; if (h < n) t = null; }
  if (t) {
    if (t.lead ? cur[0] === "|" || t.end === n && /^\+[-+]*$/.test(cur) : cur && t.end === n && !MD_START_RX.test(cur) && (cur.includes("|") || cur.length < 80)) {
      if (marks || !cur.includes("|")) return wait();
      L[n] = mdRow(L[n]); return done();
    }
    shut = Math.max(shut, t.end - 1);
  }
  const up = n - 1 > shut ? L[n - 1] : "", heads = s => /^\|[ \t]/.test(s) && mdCells(s).filter(c => c.trim()).length > 1;
  if (row(up) && !mdIsRows(up) && (mdFull(bare(up)) || !cur && !heads(bare(up)))) {                // "|x|", "| a |": a heading only if a row or the |---| line follows
    if (!cur || cur[0] === "|" && marks) { n -= 2; return done(); }
    if (cur[0] === "|") { L[n] = mdRow(L[n]); return done(); }
  }
  if (up.includes("|") && !mdIsRows(up) && /^[|:-]?[ \t|:-]*$/.test(cur) && (row(up) || /--|\|/.test(cur))) { L[n] = quote(up) + mdRowsFor(up, cur.replace(/[^|]*$/, "")); return done(); }
  if (row(L[n])) {
    if (marks || cur.length < 200 && !heads(cur)) return wait();
    if (heads(cur)) { const r = mdRow(L[n]); if (!heads(bare(r))) return wait(); L[n] = r; return done(); }
  }
  const ended = !L[n].trim(); if (ended && !up.trim()) return done();
  if (ended) n--;                                             // the line before is whole, its paragraph is not
  if (!ended && (mdFence(L[n], "") || /^[ \t>]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)*(?:`{1,2}|~{1,2})$/.test(L[n]))) return wait();          // ``` and its language
  const lead = s => /^[ \t>]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)*(?:\[[ xX]\][ \t]+)?(?:#{1,6}[ \t]+)?/.exec(s)[0], rest = L[n].slice(lead(L[n]).length);
  if (!rest.trim() || /^(?:[-_*=+][ \t]*)+$/.test(rest) || /^\[\^[^\]]*\]?:?[ \t]*$/.test(rest) || /^\[[^\]^][^\]]*\]:[ \t]*\S*(?:[ \t]+["'(][^"')]*["')]?)?[ \t]*$/.test(rest)
      || !ended && /^(?:#{1,6}|\d{1,3}[.)]?|\+|\[[ xX]?\]?)[ \t]*$/.test(rest)) return ended ? done() : wait();
  // the paragraph the words belong to: marks may have opened on an earlier line of it
  let a = n; const head = s => /^[ \t>]*#{1,6}[ \t]/.test(s), starts = s => head(s) || /^[ \t>]*(?:[-*+]|\d{1,9}[.)])[ \t]/.test(s);
  while (a > shut + 1 && !starts(L[a]) && L[a - 1].trim() && !head(L[a - 1])) a--;
  const pre = lead(L[a]); let body = L.slice(a, n + 1).join("\n").slice(pre.length); if (head(pre + "x")) body = body.replace(/[ \t]+#+[ \t]*$/, "");
  body = mdTail(body); L.length = a; n = a - 1;
  if (body.trim()) { L.push(pre + body); n++; }
  return done();
}
// A table row that is being written: its last cell is closed.
function mdRow(s) {
  const b = mdBars(s); if (/\|[ \t]*$/.test(b)) return s;
  const i = b.lastIndexOf("|") + 1, cell = mdTail(s.slice(i));
  return s.slice(0, i) + cell + (cell.trim() || i === 0 ? " |" : "");
}
// The end of a paragraph with its open marks closed and its undecided ones left out.
function mdTail(s) {
  const st = []; let i = 0;
  const cut = () => { s = s.slice(0, i); };
  while (i < s.length) {
    const c = s[i], r = c === "\\" || c === "$" ? mdMath(s, i) : null, rest = s.slice(i + 1);
    if (r && !r.open) { i = r.end; continue; }
    if (r?.open) {
      const two = c === "\\" || rest[0] === "$", tex = two ? rest.slice(1) : rest, first = !s.slice(0, i).replace(/^[\s\S]*\n/, "").trim();
      const soon = c === "\\" ? tex.length < (rest[0] === "[" && first ? 3000 : 300) : two ? !tex || first && /^[ \t]*\n/.test(tex) && tex.length < 3000
          || !/^\d[\d.,]*(?:\s|$)/.test(tex) && (first || !/^\s/.test(tex)) && tex.length < (first ? 3000 : 300) && mdFormula(tex.trim(), true)
        : tex.length < 160 && (!/^\d/.test(tex) || /[\\^_={}]/.test(tex)) && mdFormula(tex, true);
      if (soon) { cut(); break; }
      i += two ? 2 : 1; continue;
    }
    if (c === "\\" || c === "$" && !rest) { if (!rest) { cut(); break; } i += mdSlash(s, i) ? 1 : 2; continue; }
    if (c === "`") {
      const n = /^`+/.exec(s.slice(i))[0].length; let q = i + n, end = -1;
      while (q < s.length) { if (s[q] !== "`") { q++; continue; } const k = /^`+/.exec(s.slice(q))[0].length; if (k === n) { end = q + n; break; } q += k; }
      if (end >= 0) { i = end; continue; }
      const code = s.slice(i + n).replace(/[\s`]+$/, ""); if (!code) { cut(); break; }
      s = s.slice(0, i + n) + code + "`".repeat(n); i = s.length; break;
    }
    if (c === "[" || c === "!" && s[i + 1] === "[") {
      const pic = c === "!", o = pic ? i + 1 : i, e = mdBracket(s, o);
      if (pic && e < 0 || s[o + 1] === "^" && !/^\[\^[^\]\s]+\]/.test(s.slice(o))) { cut(); break; }
      if (e < 0) { s = s.slice(0, i) + s.slice(i + 1); continue; }           // a link's words show before its address is there
      if (e + 1 === s.length && pic) { cut(); break; }
      if (e + 1 === s.length && s[o + 1] !== "^") { s = s.slice(0, i) + s.slice(i + 1, e); continue; }
      if (s[e + 1] === "(") {
        const z = mdBracket(s, e + 1), to = s.slice(e + 2);
        if (z >= 0) { i = z + 1; continue; }
        if (pic && to.length < 400) { cut(); break; }
        if (!pic && !/^\S+\s+[^\s"'(]/.test(to)) { s = s.slice(0, i) + s.slice(i + 1, e); continue; }
      } else if (s[e + 1] === "[" && mdBracket(s, e + 1) < 0) { s = s.slice(0, i) + s.slice(i + 1, e); continue; }
      i = pic ? e + 1 : i + 1; continue;
    }
    if (c === "<" && /^(?:\/?[a-z]{0,10}(?: ?\/?| open)|https?:?[^\s>]*)$/i.test(rest) || c === "&" && /^#?\w{0,8}$/.test(rest)) { cut(); break; }
    if (c === "*" || c === "_" || c === "~") {
      let n = 1; while (s[i + n] === c) n++;
      if (i + n === s.length) { cut(); break; }                 // at the very end: it closes what is open, or opens what is to come
      const w = mdPairs(s)?.get(i) || mdFlank(s, i, n);
      if (n === 2 && c === "*" && !w.open && !w.close && !/[\p{L}\p{N})]\s*$/u.test(s.slice(0, i)) && /^\s+\S[^\n*]{0,80}\*{0,2}$/.test(s.slice(i + n))) {          // "** Note" is bold once its end comes
        s = s.slice(0, i + n) + s.slice(i + n).trimStart(); w.open = true;
      }
      let left = c === "~" ? n - n % 2 : n;
      if (w.close) while (left) { const k = st.findLastIndex(x => x.c === c); if (k < 0) break; const use = Math.min(st[k].n, left); st[k].n -= use; left -= use; if (!st[k].n) st.length = k; else st.length = k + 1; }
      if (left && w.open) st.push({c, n: left});
      i += n; continue;
    }
    i++;
  }
  if (!st.length) return s;
  s = s.trimEnd();
  for (const x of st.reverse()) s += x.c.repeat(x.n);
  return s;
}
// Where the bracket at i closes (its own kind counted, code and "\]" passed over); -1 when it does not yet.
function mdBracket(s, i) {
  const o = s[i], c = o === "[" ? "]" : ")"; let deep = 0;
  for (let q = i, z = Math.min(s.length, i + 3000); q < z; q++) {
    if (s[q] === "\\") q++;
    else if (s[q] === "`" && o === "[") { const n = /^`+/.exec(s.slice(q))[0], e = s.indexOf(n, q + n.length); if (e < 0) return -1; q = e + n.length - 1; }
    else if (s[q] === '"' && o === "(" && /\s/.test(s[q - 1])) { const e = s.indexOf('"', q + 1); if (e < 0) return -1; q = e; }
    else if (s[q] === o) deep++;
    else if (s[q] === c && !--deep) return q;
  }
  return -1;
}
