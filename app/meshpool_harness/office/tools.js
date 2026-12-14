/* meshpool in Excel, PowerPoint and Word: the document tools (0.0.35). The agent calls a tool (agent/office_live.py),
   the panel runs it here with Office.js and sends the result back. Every write keeps what it replaced, so the panel's
   change list can undo it. The tools follow Claude in Excel and PowerPoint and the open-source office-agents (MIT):
   ranges and sheets for Excel; for PowerPoint, the slide exported on its own, its XML edited, and the slide put back in
   its place; paragraphs by index for Word. */
"use strict";

// ------------------------------------------------------------------------------------------- pure helpers (tested)
const MPT_ERR = /^#(REF!|NAME\?|VALUE!|DIV\/0!|N\/A|NUM!|NULL!|SPILL!|CALC!|FIELD!|BLOCKED!|CONNECT!|BUSY!|UNKNOWN!|GETTING_DATA)/;
// Formulas that reach outside the workbook (web requests, links, other programs) are written as text: a document can
// carry instructions to the model, and such a formula would send the workbook's cells to a web address.
const MPT_OUTSIDE = /\b(WEBSERVICE|FILTERXML|HYPERLINK|RTD|CALL|REGISTER\.ID|IMAGE|STOCKHISTORY|ENCODEURL|DDE|DDEAUTO)\s*\(|^=\s*[\w.-]+\|/i;

function colNum(letters) {                      // "A" -> 1, "AA" -> 27
  let n = 0;
  for (const ch of String(letters).toUpperCase()) n = n * 26 + ch.charCodeAt(0) - 64;
  return n;
}

function colName(n) {                           // 1 -> "A", 27 -> "AA"
  let s = "";
  for (; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + (n - 1) % 26) + s;
  return s;
}

function a1(row0, col0) { return colName(col0 + 1) + (row0 + 1); }

function bareAddress(addr) {                    // "'My sheet'!A1:B2" -> "A1:B2"
  const s = String(addr || "");
  const i = s.lastIndexOf("!");
  return i < 0 ? s : s.slice(i + 1);
}

/** A1 range text to 0-based bounds; whole columns ("A:D") and rows ("3:5") too. null when it is not an A1 range. */
function parseRange(text) {
  const s = bareAddress(text).replace(/\$/g, "").trim().toUpperCase();
  let m = /^([A-Z]{1,3})(\d+)(?::([A-Z]{1,3})(\d+))?$/.exec(s);
  if (m) {
    const r1 = +m[2] - 1, c1 = colNum(m[1]) - 1;
    const r2 = m[3] ? +m[4] - 1 : r1, c2 = m[3] ? colNum(m[3]) - 1 : c1;
    return {r1: Math.min(r1, r2), c1: Math.min(c1, c2), r2: Math.max(r1, r2), c2: Math.max(c1, c2), kind: "cells"};
  }
  m = /^([A-Z]{1,3}):([A-Z]{1,3})$/.exec(s);
  if (m) return {c1: colNum(m[1]) - 1, c2: colNum(m[2]) - 1, kind: "columns"};
  m = /^(\d+):(\d+)$/.exec(s);
  if (m) return {r1: +m[1] - 1, r2: +m[2] - 1, kind: "rows"};
  return null;
}

/** The text Excel gets for one cell of set_cell_range: a formula, a value, or (style only) what is there now. */
function cellInput(cell, before) {
  const c = cell && typeof cell === "object" ? cell : {value: cell};
  if (typeof c.formula === "string" && c.formula.trim()) {
    const f = c.formula.trim();
    return f.startsWith("=") ? f : "=" + f;
  }
  if (Object.prototype.hasOwnProperty.call(c, "value")) {
    const v = c.value;
    if (v === null || v === undefined) return "";
    if (typeof v === "string" && /^[=+@]/.test(v)) return "'" + v;      // text that looks like a formula stays text
    return v;
  }
  return before === undefined ? "" : before;
}

/** Rows padded to one width; [matrix, rows, cols]. */
function padRows(rows, fill) {
  const w = Math.max(1, ...rows.map(r => (Array.isArray(r) ? r.length : 1)));
  return [rows.map(r => (Array.isArray(r) ? r : [r]).concat(Array(Math.max(0, w - (Array.isArray(r) ? r.length : 1))).fill(fill))), rows.length, w];
}

/** Outside-reaching formulas written as text. [matrix, cells kept as text]. */
function guardFormulas(m) {
  const held = [];
  const out = m.map((r, i) => r.map((v, j) => {
    const s = typeof v === "string" ? v.trim() : "";
    if (s.startsWith("=") && MPT_OUTSIDE.test(s)) { held.push([i, j]); return "'" + s; }
    return v;
  }));
  return [out, held];
}

function csvCell(v) {
  const s = v == null ? "" : String(v);
  return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

/** Apply exact find/replace pairs to a text; each find must occur exactly once at the time it is applied. */
function applyEdits(text, edits) {
  let s = String(text);
  (edits || []).forEach((e, n) => {
    const find = String(e && e.find != null ? e.find : "");
    if (!find) throw new Error(`Edit ${n + 1}: find is empty.`);
    const at = s.indexOf(find);
    if (at < 0) throw new Error(`Edit ${n + 1}: the text to find is not in the slide XML. Read it again with read_slide_xml and copy the exact text (spaces and attributes included).`);
    if (s.indexOf(find, at + 1) >= 0) throw new Error(`Edit ${n + 1}: the text to find occurs more than once. Include more of the XML around it so it is unique.`);
    s = s.slice(0, at) + String(e.replace == null ? "" : e.replace) + s.slice(at + find.length);
  });
  return s;
}

/** Bare & in XML text, which the model often leaves, as &amp;. */
function fixAmpersands(xml) {
  return String(xml).replace(/&(?!(?:[a-zA-Z][a-zA-Z0-9]*|#\d+|#x[0-9a-fA-F]+);)/g, "&amp;");
}

/** External targets in a package's relationship files: a slide edit may not add one (a link or a web picture). */
function externalTargets(relsTexts) {
  const out = new Set();
  for (const t of relsTexts) {
    const re = /<Relationship\b[^>]*>/g;
    let m;
    while ((m = re.exec(t))) {
      if (/TargetMode\s*=\s*"External"/i.test(m[0])) {
        const tg = /Target\s*=\s*"([^"]*)"/.exec(m[0]);
        if (tg) out.add(tg[1]);
      }
    }
  }
  return out;
}

/** A Word OOXML body fragment (<w:p>, <w:tbl>) as the package insertOoxml takes; a full package passes through. */
function wordPackage(xml) {
  const s = String(xml || "").trim();
  if (/^<pkg:package\b/.test(s) || /^<\?xml[^>]*>\s*<pkg:package\b/.test(s)) return s;
  return '<pkg:package xmlns:pkg="http://schemas.microsoft.com/office/2006/xmlPackage">' +
    '<pkg:part pkg:name="/_rels/.rels" pkg:contentType="application/vnd.openxmlformats-package.relationships+xml"><pkg:xmlData>' +
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" ' +
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>' +
    '</Relationships></pkg:xmlData></pkg:part><pkg:part pkg:name="/word/document.xml" ' +
    'pkg:contentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"><pkg:xmlData>' +
    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' +
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body>' + s +
    "</w:body></w:document></pkg:xmlData></pkg:part></pkg:package>";
}

/** The <w:body> children of a Word OOXML package (no section properties), for reading paragraphs. */
function wordBody(pkg) {
  const s = String(pkg || "");
  const a = s.indexOf("<w:body>"), b = s.lastIndexOf("</w:body>");
  const body = a >= 0 && b > a ? s.slice(a + 8, b) : s;
  return body.replace(/<w:sectPr\b[\s\S]*?<\/w:sectPr>\s*$/, "").trim();
}

/** Two boxes overlap by more than a sliver (points). */
function overlapArea(a, b) {
  const w = Math.min(a.left + a.width, b.left + b.width) - Math.max(a.left, b.left);
  const h = Math.min(a.top + a.height, b.top + b.height) - Math.max(a.top, b.top);
  return w > 0 && h > 0 ? w * h : 0;
}

/** Lines of text a box of this width holds at this font size, roughly (average glyph ~0.5 em). */
function textHeight(text, width, size) {
  const per = Math.max(1, Math.floor(Math.max(10, width - 14) / (Math.max(6, size) * 0.5)));
  const lines = String(text || "").split(/\r?\n|\r|\v/).reduce((n, p) => n + Math.max(1, Math.ceil(p.length / per)), 0);
  return lines * size * 1.2 + 8;
}

/** Steps that delete something ask the user first (the default; the panel's setting can ask before every change or
 * never): rows, columns, sheets, charts, slides, shapes, paragraphs, cell contents, text replaced by nothing, and code
 * the model wrote that deletes, removes or clears. Every other change is made without asking, and the change list
 * keeps Undo for all of them. */
const DELETES_IN_CODE = /\.(?:delete\w*|remove\w*|clear\w*)\s*\(|\bdeleteRows\b|\bdeleteColumns\b/;
const SHAPE_XML = /<p:(?:sp|pic|graphicFrame|grpSp|cxnSp)\b/;
function risky(tool, args) {
  const a = args || {};
  if (tool === "delete_slides") return true;
  if (tool === "execute_office_js") return DELETES_IN_CODE.test(String(a.code || ""));
  if (["modify_workbook_structure", "modify_sheet_structure", "modify_object"].includes(tool)) return a.operation === "delete";
  if (tool === "clear_cell_range") return a.clearType !== "formats";
  if (tool === "edit_paragraphs") return (a.edits || []).some(e => e && e.action === "delete");
  if (tool === "search_replace") return String(a.find || "") !== "" && String(a.replace ?? "") === "";
  if (tool === "edit_slide_xml") {
    const count = x => (String(x || "").match(new RegExp(SHAPE_XML.source, "g")) || []).length;
    if (a.xml != null) return true;                  // a whole slide rewritten: it may drop shapes
    return (a.edits || []).some(e => e && count(e.find) > count(e.replace));
  }
  return false;
}

const MPT_READS = new Set(["get_workbook_info", "get_cell_ranges", "get_range_as_csv", "search_data", "get_all_objects",
  "get_presentation_info", "list_slide_shapes", "read_slide_text", "read_slide_xml", "verify_slides",
  "get_document_structure", "get_document_text", "get_paragraph_ooxml",
  "screenshot_range", "screenshot_slide", "screenshot_document"]);

if (typeof module !== "undefined") {
  module.exports = {colNum, colName, a1, bareAddress, parseRange, cellInput, padRows, guardFormulas, csvCell, applyEdits,
    fixAmpersands, externalTargets, wordPackage, wordBody, overlapArea, textHeight, risky, MPT_READS};
}

// ------------------------------------------------------------------------------------------- the tools
const MPTools = (function () {
  const G = typeof window !== "undefined" ? window : globalThis;
  const S = v => String(v == null ? "" : v);
  const fail = msg => { throw new Error(msg); };
  const isErr = v => typeof v === "string" && MPT_ERR.test(v);
  const plainText = md => (typeof G.plain === "function" ? G.plain(md) : S(md));
  const html = md => (typeof G.mdToHtml === "function" ? G.mdToHtml(md) : S(md).replace(/[&<>]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;"}[c])));
  const hasApi = (set, v) => { try { return !!(G.Office && Office.context.requirements.isSetSupported(set, v)); } catch (e) { return false; } };

  // =========================================================================== pictures
  /** base64 of bytes (a PDF slice list), in chunks so a large file does not overflow the call stack. */
  function bytesB64(bytes) {
    let out = "";
    for (let i = 0; i < bytes.length; i += 0x8000) out += String.fromCharCode.apply(null, Array.from(bytes.slice(i, i + 0x8000)));
    return G.btoa(out);
  }

  /** Excel's picture of a range with row numbers and column letters around it, so the model can tell which cell is
      which. widths and heights are in points, as Excel gives them; the picture is scaled to them. Falls back to the
      plain picture when there is no canvas. */
  async function withHeaders(b64, firstRow, firstCol, widths, heights) {
    const D = G.document;
    if (!D || !D.createElement || !widths.length || !heights.length) return b64;
    const img = await new Promise((ok, no) => { const i = new G.Image(); i.onload = () => ok(i); i.onerror = () => no(new Error("bad image")); i.src = "data:image/png;base64," + b64; });
    const sx = img.width / Math.max(1, widths.reduce((x, y) => x + y, 0));
    const sy = img.height / Math.max(1, heights.reduce((x, y) => x + y, 0));
    const L = 8 + 7 * String(firstRow + heights.length).length, T = 20;
    const cv = D.createElement("canvas");
    cv.width = img.width + L; cv.height = img.height + T;
    const g = cv.getContext("2d");
    if (!g) return b64;
    g.fillStyle = "#f3f3f3"; g.fillRect(0, 0, cv.width, T); g.fillRect(0, 0, L, cv.height);
    g.drawImage(img, L, T);
    g.strokeStyle = "#c8c8c8"; g.fillStyle = "#444"; g.font = "11px sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
    let x = L;
    widths.forEach((w, j) => { const px = w * sx; g.strokeRect(x, 0, px, T); if (px > 10) g.fillText(colName(firstCol + j + 1), x + px / 2, T / 2); x += px; });
    let y = T;
    heights.forEach((h, i) => { const px = h * sy; g.strokeRect(0, y, L, px); if (px > 8) g.fillText(String(firstRow + i + 1), L / 2, y + px / 2); y += px; });
    return cv.toDataURL("image/png").split(",")[1];
  }

  // =========================================================================== Excel
  async function sheetList(c) {
    const ws = c.workbook.worksheets;
    ws.load("items/name,items/position,items/visibility,items/id");
    await c.sync();
    return ws.items.slice().sort((a, b) => a.position - b.position);
  }

  async function sheetById(c, id) {
    const all = await sheetList(c);
    const n = Number(id);
    const s = Number.isInteger(n) ? all[n - 1] : all.find(x => x.name === String(id));
    if (!s) fail(`There is no sheet ${id}. The workbook has ${all.length}: ${all.map((x, i) => `${i + 1} ${x.name}`).join(", ")}. Use get_workbook_info for the ids.`);
    return s;
  }

  function rangeOf(sheet, text) {
    const p = parseRange(text);
    if (!p) fail(`"${text}" is not an A1 range (e.g. B2, A1:D20, A:D or 3:5).`);
    return sheet.getRange(bareAddress(text).replace(/\$/g, ""));
  }

  const CELLPROPS = {format: {font: {bold: true, italic: true, color: true, size: true, name: true, underline: true},
                              fill: {color: true, pattern: true}, horizontalAlignment: true, wrapText: true}};

  /** What a range holds now (formulas, number formats, fonts and fills), to put back on Undo. */
  async function snap(c, sheet, address) {
    const r = sheet.getRange(bareAddress(address));
    r.load("address,formulas,numberFormat,rowCount,columnCount");
    await c.sync();
    const s = {sheet: sheet.name, address: r.address, formulas: r.formulas, numberFormat: r.numberFormat, props: null};
    if (r.rowCount * r.columnCount <= 40000 && typeof r.getCellProperties === "function") {
      try { const p = r.getCellProperties(CELLPROPS); await c.sync(); s.props = p.value; } catch (e) { s.props = null; }
    }
    return s;
  }

  async function restore(list) {
    await Excel.run(async c => {
      for (const s of list.slice().reverse()) {
        const r = c.workbook.worksheets.getItem(s.sheet).getRange(bareAddress(s.address));
        r.formulas = s.formulas;
        r.numberFormat = s.numberFormat;
        if (s.props && typeof r.setCellProperties === "function") r.setCellProperties(s.props);
      }
      await c.sync();
    });
    return `Put back ${list.map(s => `${s.sheet}!${bareAddress(s.address)}`).join(", ")}.`;
  }

  function styleRange(r, st, rows, cols) {
    if (!st || typeof st !== "object") return;
    const f = r.format;
    if (st.bold != null) f.font.bold = !!st.bold;
    if (st.italic != null) f.font.italic = !!st.italic;
    if (st.underline != null) f.font.underline = st.underline ? "Single" : "None";
    if (st.fontSize) f.font.size = Number(st.fontSize);
    if (st.fontName) f.font.name = S(st.fontName);
    if (st.fontColor) f.font.color = S(st.fontColor);
    if (st.fill) { if (/^none$/i.test(st.fill)) f.fill.clear(); else f.fill.color = S(st.fill); }
    if (st.numberFormat) r.numberFormat = Array.from({length: rows}, () => Array(cols).fill(S(st.numberFormat)));
    if (st.horizontalAlignment) f.horizontalAlignment = {left: "Left", center: "Center", right: "Right"}[st.horizontalAlignment] || "General";
    if (st.wrapText != null) f.wrapText = !!st.wrapText;
    if (st.border) {
      const all = ["EdgeTop", "EdgeBottom", "EdgeLeft", "EdgeRight"];
      const w = {thin: "Thin", medium: "Medium", thick: "Thick"}[st.border] || "Thin";
      const edges = st.border === "top" ? ["EdgeTop"] : st.border === "bottom" ? ["EdgeBottom"] : all;
      for (const e of (st.border === "none" ? all : edges)) {
        const b = f.borders.getItem(e);
        b.style = st.border === "none" ? "None" : "Continuous";
        if (st.border !== "none") b.weight = w;
      }
    }
  }

  async function errorsIn(c, r, cap) {
    r.load("address,values,formulas,rowIndex,columnIndex");
    await c.sync();
    const errs = [];
    r.values.forEach((row, i) => row.forEach((v, j) => {
      if (isErr(v) && errs.length < (cap || 30)) errs.push({cell: a1(r.rowIndex + i, r.columnIndex + j), value: v, formula: r.formulas[i][j]});
    }));
    return errs;
  }

  function sample(values, maxRows, maxCols) {
    return values.slice(0, maxRows).map(r => r.slice(0, maxCols));
  }

  const excel = {
    async get_workbook_info() {
      return Excel.run(async c => {
        const all = await sheetList(c);
        const used = all.map(s => { const u = s.getUsedRangeOrNullObject(true); u.load("address,rowCount,columnCount"); return u; });
        const tabs = all.map(s => { const t = s.tables; t.load("items/name"); return t; });
        const charts = all.map(s => { const t = s.charts; t.load("items/name"); return t; });
        const active = c.workbook.worksheets.getActiveWorksheet();
        active.load("name");
        const sel = c.workbook.getSelectedRange();
        sel.load("address");
        await c.sync();
        return {sheets: all.map((s, i) => ({id: i + 1, name: s.name, visibility: s.visibility,
                  usedRange: used[i].isNullObject ? null : bareAddress(used[i].address),
                  rows: used[i].isNullObject ? 0 : used[i].rowCount, columns: used[i].isNullObject ? 0 : used[i].columnCount,
                  tables: tabs[i].items.map(t => t.name), charts: charts[i].items.map(t => t.name)})),
                activeSheet: active.name, selection: sel.address};
      });
    },

    async get_cell_ranges(a) {
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        let left = Math.max(1, Math.min(Number(a.cellLimit) || 2000, 20000));
        const out = {sheet: sh.name, cells: {}, cut: false};
        for (const text of (a.ranges || []).slice(0, 20)) {
          let r = rangeOf(sh, text);
          r.load("address,rowCount,columnCount,rowIndex,columnIndex");
          await c.sync();
          if (r.rowCount * r.columnCount > left) {        // the first rows that fit
            const rows = Math.max(1, Math.floor(left / r.columnCount));
            r = r.getCell(0, 0).getResizedRange(rows - 1, Math.min(r.columnCount, left) - 1);
            out.cut = true;
            r.load("address,rowCount,columnCount,rowIndex,columnIndex");
          }
          r.load("values,formulas,numberFormat");
          let props = null;
          await c.sync();
          if (a.includeStyles && typeof r.getCellProperties === "function") {
            try { const p = r.getCellProperties({format: {font: {bold: true, color: true, italic: true}, fill: {color: true}}}); await c.sync(); props = p.value; } catch (e) { props = null; }
          }
          r.values.forEach((row, i) => row.forEach((v, j) => {
            const f = r.formulas[i][j], nf = r.numberFormat[i][j];
            const st = props && props[i] && props[i][j] && props[i][j].format;
            const styled = st && (st.font.bold || st.font.italic || (st.font.color && !/^#000000$/i.test(st.font.color)) ||
                                  (st.fill.color && !/^#FFFFFF$/i.test(st.fill.color)));
            if (v === "" && f === "" && !styled) return;
            const cell = {v};
            if (typeof f === "string" && f.startsWith("=")) cell.f = f;
            if (nf && nf !== "General") cell.nf = nf;
            if (styled) cell.s = {b: st.font.bold || undefined, i: st.font.italic || undefined, color: st.font.color, fill: st.fill.color};
            out.cells[a1(r.rowIndex + i, r.columnIndex + j)] = cell;
          }));
          left -= r.rowCount * r.columnCount;
          if (left <= 0) { out.cut = true; break; }
        }
        if (out.cut) out.note = "Cut at the cell limit: read the rest with a smaller range or a higher cellLimit.";
        return out;
      });
    },

    async get_range_as_csv(a) {
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        let r = rangeOf(sh, a.range);
        r.load("rowCount,columnCount");
        await c.sync();
        const max = Math.max(1, Math.min(Number(a.maxRows) || 500, 5000));
        if (r.rowCount > max) r = r.getCell(0, 0).getResizedRange(max - 1, r.columnCount - 1);
        r.load("text,address");
        await c.sync();
        return {sheet: sh.name, range: bareAddress(r.address), csv: r.text.map(row => row.map(csvCell).join(",")).join("\n")};
      });
    },

    async screenshot_range(a) {
      if (!hasApi("ExcelApi", "1.7")) fail("This Excel cannot draw a range as a picture (it needs ExcelApi 1.7). Read it with get_cell_ranges instead.");
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        const r = rangeOf(sh, a.range);
        r.load("address,rowCount,columnCount,rowIndex,columnIndex");
        await c.sync();
        if (r.rowCount * r.columnCount > 5000) fail(`${bareAddress(r.address)} is ${r.rowCount * r.columnCount} cells; a picture takes up to 5,000. Take a smaller range.`);
        const img = r.getImage();
        await c.sync();
        let data = img.value;
        if (r.columnCount <= 200 && r.rowCount <= 1000) {          // row numbers and column letters around it
          try {
            const cols = Array.from({length: r.columnCount}, (_, j) => { const f = r.getColumn(j).format; f.load("columnWidth"); return f; });
            const rows = Array.from({length: r.rowCount}, (_, i) => { const f = r.getRow(i).format; f.load("rowHeight"); return f; });
            await c.sync();
            data = await withHeaders(data, r.rowIndex, r.columnIndex, cols.map(f => f.columnWidth), rows.map(f => f.rowHeight));
          } catch (e) { data = img.value; }
        }
        return {sheet: sh.name, range: bareAddress(r.address), image: {mime: "image/png", data}};
      });
    },

    async search_data(a) {
      return Excel.run(async c => {
        const all = await sheetList(c);
        const pick = a.sheetId ? [await sheetById(c, a.sheetId)] : all;
        let re;
        try { re = a.regex ? new RegExp(S(a.searchTerm), a.matchCase ? "" : "i") : null; } catch (e) { fail("The regex does not parse: " + e.message); }
        const needle = a.matchCase ? S(a.searchTerm) : S(a.searchTerm).toLowerCase();
        const hit = v => { const s = S(v); return re ? re.test(s) : (a.matchCase ? s : s.toLowerCase()).includes(needle); };
        const found = [];
        for (const sh of pick) {
          const r = a.range ? rangeOf(sh, a.range) : sh.getUsedRangeOrNullObject(true);
          r.load("values,formulas,rowIndex,columnIndex,rowCount,columnCount");
          await c.sync();
          if (r.isNullObject) continue;
          if (r.rowCount * r.columnCount > 400000) fail(`Sheet ${sh.name} is too large to search whole: give a range.`);
          r.values.forEach((row, i) => row.forEach((v, j) => {
            const f = r.formulas[i][j];
            if (hit(v) || (a.inFormulas && typeof f === "string" && f.startsWith("=") && hit(f))) {
              found.push({sheet: sh.name, cell: a1(r.rowIndex + i, r.columnIndex + j), value: v, formula: typeof f === "string" && f.startsWith("=") ? f : undefined});
            }
          }));
        }
        const off = Math.max(0, Number(a.offset) || 0);
        return {total: found.length, offset: off, matches: found.slice(off, off + 100),
                more: found.length > off + 100 ? `Call again with offset ${off + 100} for more.` : undefined};
      });
    },

    async get_all_objects(a) {
      return Excel.run(async c => {
        const pick = a.sheetId ? [await sheetById(c, a.sheetId)] : await sheetList(c);
        const out = [];
        for (const sh of pick) {
          const ch = sh.charts, tb = sh.tables;
          ch.load("items/name,items/id,items/chartType");
          tb.load("items/name,items/id");
          await c.sync();
          const ranges = tb.items.map(t => { const r = t.getRange(); r.load("address"); return r; });
          await c.sync();
          let pv = null;                                // pivot tables: ExcelApi 1.8, asked on their own
          try { pv = sh.pivotTables; pv.load("items/name,items/id"); await c.sync(); } catch (e) { pv = null; }
          ch.items.forEach(x => out.push({type: "chart", sheet: sh.name, id: x.id, name: x.name, chartType: x.chartType}));
          tb.items.forEach((x, i) => out.push({type: "table", sheet: sh.name, id: x.id, name: x.name, range: bareAddress(ranges[i].address)}));
          (pv && pv.items || []).forEach(x => out.push({type: "pivotTable", sheet: sh.name, id: x.id, name: x.name}));
        }
        return {objects: out};
      });
    },

    async set_cell_range(a) {
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        const [cells, rows, cols] = padRows(a.cells, {});
        const target = rangeOf(sh, a.range).getCell(0, 0).getResizedRange(rows - 1, cols - 1);
        target.load("address,formulas,values,rowIndex,columnIndex");
        await c.sync();
        if (!a.allow_overwrite) {                          // overwrite protection, as Claude in Excel has it
          const busy = [];
          target.formulas.forEach((row, i) => row.forEach((f, j) => {
            const c0 = cells[i][j] || {};
            const writes = c0.formula != null || Object.prototype.hasOwnProperty.call(c0, "value");
            if (writes && f !== "" && f != null && busy.length < 25) busy.push({cell: a1(target.rowIndex + i, target.columnIndex + j), now: f});
          }));
          if (busy.length) fail(`Not written: ${bareAddress(target.address)} already holds data in ${busy.length}${busy.length === 25 ? "+" : ""} cell(s): ` +
            busy.map(b => `${b.cell}=${JSON.stringify(b.now)}`).join(", ") + ". Check they are cells the request means to change (not data to keep), then call again with allow_overwrite true.");
        }
        const before = [await snap(c, sh, target.address)];
        const [m, held] = guardFormulas(cells.map((row, i) => row.map((cell, j) => cellInput(cell, target.formulas[i][j]))));
        target.formulas = m;
        const styled = new Map();                             // one call per distinct style, not per cell
        cells.forEach((row, i) => row.forEach((cell, j) => {
          if (cell && cell.style && typeof cell.style === "object") {
            const k = JSON.stringify(cell.style);
            if (!styled.has(k)) styled.set(k, []);
            styled.get(k).push([i, j]);
          }
        }));
        for (const [k, at] of styled) for (const [i, j] of at) styleRange(target.getCell(i, j), JSON.parse(k), 1, 1);
        const notes = [];
        cells.forEach((row, i) => row.forEach((cell, j) => { if (cell && cell.note) notes.push([a1(target.rowIndex + i, target.columnIndex + j), S(cell.note)]); }));
        await c.sync();
        let noted = 0;
        for (const [addr, text] of notes) {
          try {
            const full = `'${sh.name.replace(/'/g, "''")}'!${addr}`;
            if (c.workbook.notes && typeof c.workbook.notes.add === "function") c.workbook.notes.add(full, text);
            else c.workbook.comments.add(full, text);
            await c.sync();
            noted++;
          } catch (e) { /* notes need a newer Excel: the result says how many went in */ }
        }
        let copied = null;
        if (a.copyToRange) {
          const dest = rangeOf(sh, a.copyToRange);
          before.push(await snap(c, sh, a.copyToRange));
          dest.copyFrom(target, "All");
          dest.load("address");
          await c.sync();
          copied = dest;
        }
        if (a.autofit) { target.format.autofitColumns(); await c.sync(); }
        const errors = await errorsIn(c, target);
        if (copied) errors.push(...(await errorsIn(c, copied)));
        target.load("values");
        await c.sync();
        const res = {written: bareAddress(target.address), sheet: sh.name, cells: rows * cols,
                     values: sample(target.values, 40, 20), errors};
        if (copied) res.filled = bareAddress(copied.address);
        if (held.length) res.asText = `${held.length} formula(s) that reach outside the workbook (web, links, other programs) were written as text.`;
        if (notes.length) res.notes = noted === notes.length ? noted : `${noted} of ${notes.length} notes added (this Excel cannot add the rest).`;
        if (errors.length) res.fix = "Some cells show errors: fix their formulas.";
        return {result: res, change: {label: `${sh.name}!${bareAddress(target.address)}${copied ? " and " + bareAddress(copied.address) : ""}`,
                                      where: {sheet: sh.name, address: bareAddress(target.address)}, undo: () => restore(before)}};
      });
    },

    async format_range(a) {
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        const r = rangeOf(sh, a.range);
        r.load("address,rowCount,columnCount");
        await c.sync();
        if (r.rowCount * r.columnCount > 1000000) fail("That range is too large to format at once.");
        const before = [await snap(c, sh, r.address)];
        styleRange(r, a.style, r.rowCount, r.columnCount);
        await c.sync();
        return {result: {formatted: bareAddress(r.address), sheet: sh.name},
                change: {label: `Format ${sh.name}!${bareAddress(r.address)}`, where: {sheet: sh.name, address: bareAddress(r.address)}, undo: () => restore(before)}};
      });
    },

    async clear_cell_range(a) {
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        const r = rangeOf(sh, a.range);
        r.load("address");
        await c.sync();
        const before = [await snap(c, sh, r.address)];
        const how = {contents: "Contents", formats: "Formats", all: "All"}[a.clearType || "contents"] || "Contents";
        r.clear(how);
        await c.sync();
        return {result: {cleared: bareAddress(r.address), sheet: sh.name, what: how.toLowerCase()},
                change: {label: `Clear ${sh.name}!${bareAddress(r.address)}`, where: {sheet: sh.name, address: bareAddress(r.address)}, undo: () => restore(before)}};
      });
    },

    async copy_to(a) {
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        const to = a.destinationSheetId ? await sheetById(c, a.destinationSheetId) : sh;
        const src = rangeOf(sh, a.sourceRange), dest = rangeOf(to, a.destinationRange);
        const before = [await snap(c, to, a.destinationRange)];
        dest.copyFrom(src, "All");
        dest.load("address");
        await c.sync();
        const errors = await errorsIn(c, dest);
        return {result: {copied: `${sh.name}!${bareAddress(a.sourceRange)}`, to: `${to.name}!${bareAddress(dest.address)}`, errors},
                change: {label: `Copy to ${to.name}!${bareAddress(dest.address)}`, where: {sheet: to.name, address: bareAddress(dest.address)}, undo: () => restore(before)}};
      });
    },

    async modify_sheet_structure(a) {
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        const op = a.operation, n = Math.max(1, Math.min(Number(a.count) || 1, 10000));
        if (op === "unfreeze") {
          sh.freezePanes.unfreeze();
          await c.sync();
          return {result: {unfrozen: sh.name}, change: {label: `Unfroze the panes on ${sh.name}`, undo: null}};
        }
        const rows = a.dimension !== "columns";
        const ref = S(a.reference).trim().toUpperCase();
        if (op === "freeze") {
          const k = ref ? (rows ? Number(ref) : colNum(ref)) : n;
          if (rows) sh.freezePanes.freezeRows(k); else sh.freezePanes.freezeColumns(k);
          await c.sync();
          return {result: {frozen: `${k} ${rows ? "row" : "column"}${k === 1 ? "" : "s"}`, sheet: sh.name},
                  change: {label: `Froze ${k} ${rows ? "row" : "column"}${k === 1 ? "" : "s"} on ${sh.name}`, undo: () => Excel.run(async c2 => { c2.workbook.worksheets.getItem(sh.name).freezePanes.unfreeze(); await c2.sync(); return "Unfroze the panes."; })}};
        }
        if (!ref || (rows ? !/^\d+$/.test(ref) : !/^[A-Z]{1,3}$/.test(ref))) fail(`reference must be a ${rows ? "row number like '5'" : "column letter like 'C'"}.`);
        let start = rows ? Number(ref) : colNum(ref);
        if (op === "insert" && a.position === "after") start += 1;
        const end = start + n - 1;
        const addr = rows ? `${start}:${end}` : `${colName(start)}:${colName(end)}`;
        const r = sh.getRange(addr);
        const what = n === 1 ? `${rows ? "row" : "column"} ${rows ? start : colName(start)}` : `${rows ? "rows" : "columns"} ${addr}`;
        const label = `${{insert: "Inserted", delete: "Deleted", hide: "Hid", unhide: "Showed"}[op] || op} ${what} on ${sh.name}`;
        if (op === "insert") {
          r.insert(rows ? "Down" : "Right");
          await c.sync();
          return {result: {inserted: addr, sheet: sh.name},
                  change: {label, undo: () => Excel.run(async c2 => { c2.workbook.worksheets.getItem(sh.name).getRange(addr).delete(rows ? "Up" : "Left"); await c2.sync(); return `Removed the inserted ${addr}.`; })}};
        }
        if (op === "delete") {
          const used = sh.getUsedRangeOrNullObject(true);
          used.load("address");
          await c.sync();
          let keep = null;                                   // what was in the deleted rows, inside the used range
          if (!used.isNullObject) {
            const part = r.getIntersectionOrNullObject(used);
            part.load("address,rowCount,columnCount");
            await c.sync();
            if (!part.isNullObject && part.rowCount * part.columnCount <= 200000) keep = await snap(c, sh, part.address);
          }
          r.delete(rows ? "Up" : "Left");
          await c.sync();
          return {result: {deleted: addr, sheet: sh.name},
                  change: {label, undo: () => Excel.run(async c2 => {
                    c2.workbook.worksheets.getItem(sh.name).getRange(addr).insert(rows ? "Down" : "Right");
                    await c2.sync();
                    if (keep) await restore([keep]);
                    return `Put back ${addr}${keep ? " with what was in it" : ""}.`;
                  })}};
        }
        if (op === "hide" || op === "unhide") {
          if (rows) r.rowHidden = op === "hide"; else r.columnHidden = op === "hide";
          await c.sync();
          return {result: {[op === "hide" ? "hidden" : "shown"]: addr, sheet: sh.name},
                  change: {label, undo: () => Excel.run(async c2 => { const x = c2.workbook.worksheets.getItem(sh.name).getRange(addr); if (rows) x.rowHidden = op !== "hide"; else x.columnHidden = op !== "hide"; await c2.sync(); return `Undid ${op} of ${addr}.`; })}};
        }
        fail(`Unknown operation ${op}.`);
      });
    },

    async modify_workbook_structure(a) {
      return Excel.run(async c => {
        const op = a.operation;
        const all = await sheetList(c);
        if (op === "create") {
          const name = S(a.sheetName).trim() || `Sheet${all.length + 1}`;
          if (all.some(s => s.name.toLowerCase() === name.toLowerCase())) fail(`A sheet named ${name} exists already.`);
          const ws = c.workbook.worksheets.add(name);
          if (a.position) ws.position = Math.max(0, Number(a.position) - 1);
          if (a.tabColor) ws.tabColor = S(a.tabColor);
          ws.activate();
          await c.sync();
          const now = await sheetList(c);
          return {result: {created: name, sheetId: now.findIndex(s => s.name === name) + 1},
                  change: {label: `New sheet ${name}`, undo: () => Excel.run(async c2 => { c2.workbook.worksheets.getItem(name).delete(); await c2.sync(); return `Removed the sheet ${name}.`; })}};
        }
        const sh = await sheetById(c, a.sheetId);
        const name = sh.name;
        if (op === "delete") {
          if (all.filter(s => s.visibility === "Visible").length <= 1) fail("That is the only visible sheet: Excel keeps at least one.");
          sh.delete();
          await c.sync();
          return {result: {deleted: name}, change: {label: `Deleted sheet ${name} (Excel's own Undo may bring it back)`, undo: null}};
        }
        if (op === "rename") {
          const to = S(a.newName).trim();
          if (!to) fail("newName is empty.");
          sh.name = to;
          await c.sync();
          return {result: {renamed: name, to},
                  change: {label: `Rename ${name} to ${to}`, undo: () => Excel.run(async c2 => { c2.workbook.worksheets.getItem(to).name = name; await c2.sync(); return `Renamed ${to} back to ${name}.`; })}};
        }
        if (op === "duplicate") {
          if (typeof sh.copy !== "function") fail("Copying a sheet needs a newer Excel (ExcelApi 1.10).");
          const copy = sh.copy("After", sh);
          copy.load("name");
          await c.sync();
          if (a.newName) { copy.name = S(a.newName); await c.sync(); copy.load("name"); await c.sync(); }
          if (a.position) { copy.position = Math.max(0, Number(a.position) - 1); await c.sync(); }
          const cname = copy.name;
          const now = await sheetList(c);
          return {result: {duplicated: name, as: cname, sheetId: now.findIndex(s => s.name === cname) + 1},
                  change: {label: `Copy of ${name} as ${cname}`, undo: () => Excel.run(async c2 => { c2.workbook.worksheets.getItem(cname).delete(); await c2.sync(); return `Removed ${cname}.`; })}};
        }
        if (op === "move") {
          const from = sh.position;
          sh.position = Math.max(0, Number(a.position || 1) - 1);
          await c.sync();
          return {result: {moved: name, to: Number(a.position || 1)},
                  change: {label: `Move ${name}`, undo: () => Excel.run(async c2 => { c2.workbook.worksheets.getItem(name).position = from; await c2.sync(); return `Moved ${name} back.`; })}};
        }
        if (op === "tabColor") {
          sh.load("tabColor");
          await c.sync();
          const was = sh.tabColor;
          sh.tabColor = S(a.tabColor);
          await c.sync();
          return {result: {colored: name},
                  change: {label: `Tab colour of ${name}`, undo: () => Excel.run(async c2 => { c2.workbook.worksheets.getItem(name).tabColor = was || ""; await c2.sync(); return "Put the tab colour back."; })}};
        }
        fail(`Unknown operation ${op}.`);
      });
    },

    async resize_range(a) {
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        const p = parseRange(a.range);
        if (!p || p.kind === "cells") fail("range is columns like 'A:D' or rows like '1:5'.");
        const cols = p.kind === "columns";
        const items = [];
        const n0 = cols ? p.c1 : p.r1, n1 = Math.min(cols ? p.c2 : p.r2, n0 + 499);
        for (let k = n0; k <= n1; k++) {
          const r = sh.getRange(cols ? `${colName(k + 1)}:${colName(k + 1)}` : `${k + 1}:${k + 1}`);
          r.load(cols ? "format/columnWidth" : "format/rowHeight");
          items.push(r);
        }
        await c.sync();
        const was = items.map(r => (cols ? r.format.columnWidth : r.format.rowHeight));
        const all = sh.getRange(bareAddress(a.range));
        if (a.autofit) { if (cols) all.format.autofitColumns(); else all.format.autofitRows(); }
        if (a.width != null && cols) all.format.columnWidth = Number(a.width);
        if (a.height != null && !cols) all.format.rowHeight = Number(a.height);
        await c.sync();
        return {result: {resized: bareAddress(a.range), sheet: sh.name},
                change: {label: `Size of ${sh.name}!${bareAddress(a.range)}`, undo: () => Excel.run(async c2 => {
                  const s2 = c2.workbook.worksheets.getItem(sh.name);
                  was.forEach((w, i) => { const k = n0 + i; const r = s2.getRange(cols ? `${colName(k + 1)}:${colName(k + 1)}` : `${k + 1}:${k + 1}`); if (cols) r.format.columnWidth = w; else r.format.rowHeight = w; });
                  await c2.sync();
                  return "Put the sizes back.";
                })}};
      });
    },

    async modify_object(a) {
      return Excel.run(async c => {
        const sh = await sheetById(c, a.sheetId);
        const p = a.properties || {};
        const op = a.operation, kind = a.objectType;
        const find = coll => {
          coll.load("items/name,items/id");
          return c.sync().then(() => coll.items.find(x => x.id === a.id || x.name === a.id) || fail(`No ${kind} ${a.id} on ${sh.name}: use get_all_objects.`));
        };
        if (kind === "chart") {
          if (op === "create") {
            if (!p.source) fail("A chart needs properties.source, the data range.");
            const ch = sh.charts.add(S(p.chartType || "ColumnClustered"), rangeOf(sh, p.source), "Auto");
            if (p.title) ch.title.text = S(p.title);
            if (p.anchor) ch.setPosition(bareAddress(p.anchor));
            ch.load("name,id");
            await c.sync();
            const nm = ch.name;
            return {result: {chart: nm, id: ch.id},
                    change: {label: `New chart ${nm}`, undo: () => Excel.run(async c2 => { c2.workbook.worksheets.getItem(sh.name).charts.getItem(nm).delete(); await c2.sync(); return `Removed the chart ${nm}.`; })}};
          }
          const ch = await find(sh.charts);
          if (op === "delete") { ch.delete(); await c.sync(); return {result: {deleted: a.id}, change: {label: `Deleted chart ${a.id}`, undo: null}}; }
          if (p.title != null) ch.title.text = S(p.title);
          if (p.chartType) ch.chartType = S(p.chartType);
          if (p.source) ch.setData(rangeOf(sh, p.source), "Auto");
          if (p.anchor) ch.setPosition(bareAddress(p.anchor));
          await c.sync();
          return {result: {updated: a.id}, change: {label: `Chart ${a.id}`, undo: null}};
        }
        if (kind === "table") {
          if (op === "create") {
            if (!p.range) fail("A table needs properties.range.");
            const t = sh.tables.add(rangeOf(sh, p.range), p.hasHeaders !== false);
            if (p.name) t.name = S(p.name);
            if (p.style) t.style = S(p.style);
            t.load("name");
            await c.sync();
            const nm = t.name;
            return {result: {table: nm},
                    change: {label: `Table ${nm}`, undo: () => Excel.run(async c2 => { c2.workbook.tables.getItem(nm).convertToRange(); await c2.sync(); return `Turned the table ${nm} back into cells.`; })}};
          }
          const t = await find(sh.tables);
          if (op === "delete") { t.convertToRange(); await c.sync(); return {result: {unlisted: a.id}, change: {label: `Table ${a.id} back to cells`, undo: null}}; }
          if (p.name) t.name = S(p.name);
          if (p.style) t.style = S(p.style);
          await c.sync();
          return {result: {updated: a.id}, change: {label: `Table ${a.id}`, undo: null}};
        }
        if (kind === "pivotTable") {
          if (!sh.pivotTables) fail("Pivot tables need a newer Excel (ExcelApi 1.8).");
          if (op === "create") {
            if (!p.source || !p.anchor) fail("A pivot table needs properties.source and properties.anchor.");
            const nm = S(p.name || "PivotTable" + Date.now() % 10000);
            const srcSheet = p.sourceSheetId ? await sheetById(c, p.sourceSheetId) : sh;
            const pt = sh.pivotTables.add(nm, rangeOf(srcSheet, p.source), rangeOf(sh, p.anchor));
            for (const f of p.rows || []) pt.rowHierarchies.add(pt.hierarchies.getItem(S(f)));
            for (const f of p.columns || []) pt.columnHierarchies.add(pt.hierarchies.getItem(S(f)));
            for (const f of p.values || []) pt.dataHierarchies.add(pt.hierarchies.getItem(S(f)));
            await c.sync();
            return {result: {pivotTable: nm},
                    change: {label: `Pivot table ${nm}`, undo: () => Excel.run(async c2 => { c2.workbook.pivotTables.getItem(nm).delete(); await c2.sync(); return `Removed ${nm}.`; })}};
          }
          const pt = await find(sh.pivotTables);
          if (op === "delete") { pt.delete(); await c.sync(); return {result: {deleted: a.id}, change: {label: `Deleted pivot ${a.id}`, undo: null}}; }
          for (const f of p.rows || []) pt.rowHierarchies.add(pt.hierarchies.getItem(S(f)));
          for (const f of p.columns || []) pt.columnHierarchies.add(pt.hierarchies.getItem(S(f)));
          for (const f of p.values || []) pt.dataHierarchies.add(pt.hierarchies.getItem(S(f)));
          await c.sync();
          return {result: {updated: a.id}, change: {label: `Pivot ${a.id}`, undo: null}};
        }
        fail(`Unknown object type ${kind}.`);
      });
    },
  };

  // =========================================================================== PowerPoint
  const NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main";
  const NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main";

  function need18() {
    if (!hasApi("PowerPointApi", "1.8")) fail("This PowerPoint is too old to edit slides this way (it needs PowerPointApi 1.8: Microsoft 365, updated). Use list_slide_shapes and add_slide, or ask the user to update Office.");
  }

  async function slideIds(c) {
    const s = c.presentation.slides;
    s.load("items/id");
    await c.sync();
    return s;
  }

  function slideAt(slides, i) {
    const n = Number(i);
    if (!Number.isInteger(n) || n < 0 || n >= slides.items.length) fail(`There is no slide index ${i}: the deck has ${slides.items.length} slides (indices 0 to ${slides.items.length - 1}).`);
    return slides.items[n];
  }

  async function exportSlide(c, index) {
    need18();
    const slides = await slideIds(c);
    const s = slideAt(slides, index);
    const ex = s.exportAsBase64();
    await c.sync();
    const zip = await G.JSZip.loadAsync(ex.value, {base64: true});
    const path = Object.keys(zip.files).filter(p => /^ppt\/slides\/slide\d+\.xml$/.test(p)).sort()[0];
    if (!path) fail("The exported slide has no slide XML.");
    return {slides, id: s.id, b64: ex.value, zip, path};
  }

  async function rels(zip) {
    const out = [];
    for (const p of Object.keys(zip.files)) if (/\.rels$/.test(p)) out.push(await zip.file(p).async("string"));
    return out;
  }

  /** Put a slide package (base64) where the slide with id `id` is, and remove that slide. Returns the new slide's id. */
  async function swapSlide(c, id, b64) {
    const slides = await slideIds(c);
    const ids = slides.items.map(s => s.id);
    const at = ids.indexOf(id);
    if (at < 0) fail("The slide is gone: it was deleted or the deck changed.");
    c.presentation.insertSlidesFromBase64(b64, at > 0 ? {targetSlideId: ids[at - 1], formatting: "KeepSourceFormatting"} : {formatting: "KeepSourceFormatting"});
    await c.sync();
    const now = await slideIds(c);
    const fresh = now.items.find(s => !ids.includes(s.id));
    now.items.find(s => s.id === id).delete();
    await c.sync();
    if (fresh) {
      const after = await slideIds(c);
      const k = after.items.findIndex(s => s.id === fresh.id);
      if (k !== at && typeof fresh.moveTo === "function") { fresh.moveTo(at); await c.sync(); }
    }
    return fresh ? fresh.id : null;
  }

  /** Write the edited slide back; refuses new external links. The change undoes by putting the old slide back. */
  async function commitSlide(c, info, index, label) {
    const xml = await info.zip.file(info.path).async("string");
    const fixed = fixAmpersands(xml);
    if (typeof G.DOMParser === "function") {
      const doc = new G.DOMParser().parseFromString(fixed, "application/xml");
      const bad = doc.getElementsByTagName("parsererror")[0];
      if (bad) fail("The new slide XML does not parse, so nothing was changed: " + S(bad.textContent).slice(0, 300));
    }
    info.zip.file(info.path, fixed);
    const was = externalTargets(info.relsBefore || []);
    for (const t of externalTargets(await rels(info.zip))) if (!was.has(t)) fail(`Not changed: the edit adds a link to ${t}. Slides may not gain new outside links here.`);
    const b64 = await info.zip.generateAsync({type: "base64"});
    const newId = await swapSlide(c, info.id, b64);
    const old = info.b64;
    return {newId, change: {label, undo: () => PowerPoint.run(async c2 => { if (newId) await swapSlide(c2, newId, old); return `Put ${label.toLowerCase()} back as it was.`; })}};
  }

  function shapeEl(doc, id) {
    const all = doc.getElementsByTagNameNS(NS_P, "cNvPr");
    for (let i = 0; i < all.length; i++) {
      if (all[i].getAttribute("id") === S(id) || all[i].getAttribute("name") === S(id)) return all[i].parentNode.parentNode;
    }
    return null;
  }

  async function shapesWithText(c, slide) {
    const sh = slide.shapes;
    sh.load("items/id,items/name,items/type,items/left,items/top,items/width,items/height");
    await c.sync();
    const texts = sh.items.map(() => "");
    const tryOne = async (x, i) => {
      try { const t = x.textFrame.textRange; t.load("text,font/size"); await c.sync(); texts[i] = {text: S(t.text), size: t.font.size}; } catch (e) { texts[i] = null; }
    };
    try {                                           // one round trip; a shape without text breaks it, then one by one
      const tr = sh.items.map(x => { const t = x.textFrame.textRange; t.load("text,font/size"); return t; });
      await c.sync();
      tr.forEach((t, i) => { texts[i] = {text: S(t.text), size: t.font.size}; });
    } catch (e) {
      for (let i = 0; i < sh.items.length; i++) await tryOne(sh.items[i], i);
    }
    let ph = sh.items.map(() => null);
    if (hasApi("PowerPointApi", "1.8")) {
      try {
        const fm = sh.items.map(x => (x.type === "Placeholder" ? (() => { const f = x.placeholderFormat; f.load("type"); return f; })() : null));
        await c.sync();
        ph = fm.map(f => (f ? f.type : null));
      } catch (e) { /* placeholder types: newer PowerPoint only */ }
    }
    return sh.items.map((x, i) => ({id: x.id, name: x.name, type: x.type, placeholder: ph[i] || undefined,
      left: Math.round(x.left), top: Math.round(x.top), width: Math.round(x.width), height: Math.round(x.height),
      text: texts[i] ? texts[i].text : undefined, fontSize: texts[i] ? texts[i].size : undefined, _shape: x}));
  }

  async function slideSize(c) {
    try {
      const info = await exportSlide(c, 0);
      const p = info.zip.file("ppt/presentation.xml");
      const m = p ? /<p:sldSz\b[^>]*\bcx="(\d+)"[^>]*\bcy="(\d+)"/.exec(await p.async("string")) : null;
      if (m) return {width: Math.round(+m[1] / 12700), height: Math.round(+m[2] / 12700)};
    } catch (e) { /* older PowerPoint: assume widescreen */ }
    return {width: 960, height: 540};
  }

  async function layoutsOf(c) {
    const masters = c.presentation.slideMasters;
    masters.load("items/id,items/name");
    await c.sync();
    const ls = masters.items.map(m => { const l = m.layouts; l.load("items/id,items/name"); return l; });
    await c.sync();
    return masters.items.map((m, i) => ({id: m.id, name: m.name, layouts: ls[i].items.map(l => ({id: l.id, name: l.name}))}));
  }

  const strip = list => list.map(({_shape, ...rest}) => rest);   // eslint-disable-line no-unused-vars

  const powerpoint = {
    async get_presentation_info() {
      return PowerPoint.run(async c => {
        const slides = c.presentation.slides;
        slides.load("items/id");
        await c.sync();
        const items = slides.items.slice(0, 150);
        let lay = items.map(() => "");
        try { const ls = items.map(s => { s.layout.load("name"); return s.layout; }); await c.sync(); lay = ls.map(l => l.name); } catch (e) { /* layout names: PowerPointApi 1.3 */ }
        const out = [];
        for (const [i, s] of items.entries()) {
          const shapes = await shapesWithText(c, s);
          const texts = shapes.map(x => (x.text || "").trim()).filter(Boolean);
          const title = shapes.find(x => /title/i.test(S(x.placeholder)) || /title/i.test(x.name));
          out.push({index: i, id: s.id, layout: lay[i] || undefined, title: title && title.text ? title.text.trim().slice(0, 120) : (texts[0] || "").slice(0, 120),
                    text: texts.join(" | ").slice(0, 300), shapes: shapes.length});
        }
        let masters = [];
        try { masters = await layoutsOf(c); } catch (e) { masters = []; }
        let selected = [];
        try { const sel = c.presentation.getSelectedSlides(); sel.load("items/id"); await c.sync(); selected = sel.items.map(x => slides.items.findIndex(s => s.id === x.id)); } catch (e) { selected = []; }
        return {slideCount: slides.items.length, slides: out, masters, selectedSlides: selected,
                note: slides.items.length > 150 ? "Only the first 150 slides are listed." : undefined};
      });
    },

    async list_slide_shapes(a) {
      return PowerPoint.run(async c => {
        const slides = await slideIds(c);
        const shapes = await shapesWithText(c, slideAt(slides, a.slide_index));
        return {slide_index: Number(a.slide_index), shapes: strip(shapes).map(x => ({...x, text: x.text != null ? x.text.slice(0, 2000) : undefined}))};
      });
    },

    async read_slide_text(a) {
      return PowerPoint.run(async c => {
        const info = await exportSlide(c, a.slide_index);
        const xml = await info.zip.file(info.path).async("string");
        const doc = new G.DOMParser().parseFromString(xml, "application/xml");
        const sp = shapeEl(doc, a.shape_id);
        if (!sp) fail(`No shape ${a.shape_id} on slide ${Number(a.slide_index) + 1}: use list_slide_shapes for the ids.`);
        const tx = sp.getElementsByTagNameNS(NS_P, "txBody")[0];
        if (!tx) return {shape_id: S(a.shape_id), paragraphs: "", note: "This shape has no text."};
        const ser = new G.XMLSerializer();
        const ps = Array.from(tx.childNodes).filter(n => n.nodeType === 1 && n.localName === "p").map(n => ser.serializeToString(n));
        return {shape_id: S(a.shape_id), paragraphs: ps.join("\n").replace(/ xmlns:a="[^"]*"/g, "")};
      });
    },

    async read_slide_xml(a) {
      return PowerPoint.run(async c => {
        const info = await exportSlide(c, a.slide_index);
        const xml = await info.zip.file(info.path).async("string");
        const relsFile = info.zip.file(info.path.replace(/slides\/(slide\d+\.xml)$/, "slides/_rels/$1.rels"));
        return {slide_index: Number(a.slide_index), xml, rels: relsFile ? await relsFile.async("string") : ""};
      });
    },

    async edit_slide_text(a) {
      return PowerPoint.run(async c => {
        const info = await exportSlide(c, a.slide_index);
        info.relsBefore = await rels(info.zip);
        const xml = await info.zip.file(info.path).async("string");
        const doc = new G.DOMParser().parseFromString(xml, "application/xml");
        const sp = shapeEl(doc, a.shape_id);
        if (!sp) fail(`No shape ${a.shape_id} on slide ${Number(a.slide_index) + 1}: use list_slide_shapes for the ids.`);
        const wrap = new G.DOMParser().parseFromString(`<w xmlns:a="${NS_A}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">${fixAmpersands(S(a.xml))}</w>`, "application/xml");
        const bad = wrap.getElementsByTagName("parsererror")[0];
        if (bad) fail("The paragraph XML does not parse: " + S(bad.textContent).slice(0, 300));
        const paras = Array.from(wrap.documentElement.childNodes).filter(n => n.nodeType === 1);
        if (!paras.length || paras.some(n => n.localName !== "p" || n.namespaceURI !== NS_A)) fail("xml must be one or more <a:p> elements and nothing else.");
        let tx = sp.getElementsByTagNameNS(NS_P, "txBody")[0];
        if (!tx) {
          tx = doc.createElementNS(NS_P, "p:txBody");
          tx.appendChild(doc.createElementNS(NS_A, "a:bodyPr"));
          tx.appendChild(doc.createElementNS(NS_A, "a:lstStyle"));
          sp.appendChild(tx);
        }
        for (const n of Array.from(tx.childNodes)) if (n.nodeType === 1 && n.localName === "p") tx.removeChild(n);
        for (const p of paras) tx.appendChild(doc.importNode(p, true));
        info.zip.file(info.path, new G.XMLSerializer().serializeToString(doc));
        const done = await commitSlide(c, info, a.slide_index, `Text of slide ${Number(a.slide_index) + 1}`);
        return {result: {slide_index: Number(a.slide_index), shape_id: S(a.shape_id), paragraphs: paras.length}, change: done.change};
      });
    },

    async edit_slide_xml(a) {
      return PowerPoint.run(async c => {
        const info = await exportSlide(c, a.slide_index);
        info.relsBefore = await rels(info.zip);
        const xml = await info.zip.file(info.path).async("string");
        const next = a.xml ? S(a.xml) : applyEdits(xml, a.edits);
        if (next === xml) fail("The edits change nothing.");
        info.zip.file(info.path, next);
        const done = await commitSlide(c, info, a.slide_index, `Slide ${Number(a.slide_index) + 1}`);
        return {result: {slide_index: Number(a.slide_index), edits: a.xml ? "whole slide" : (a.edits || []).length,
                         next: "Check it with list_slide_shapes or verify_slides."}, change: done.change};
      });
    },

    async add_slide(a) {
      return PowerPoint.run(async c => {
        const before = await slideIds(c);
        const ids = before.items.map(s => s.id);
        let opts;
        try {
          const masters = await layoutsOf(c);
          const want = S(a.layout).trim().toLowerCase();
          let pick = null;
          for (const m of masters) for (const l of m.layouts) {
            if (!pick && want && (l.id === S(a.layout) || l.name.toLowerCase() === want)) pick = {m, l};
          }
          if (!pick && want) for (const m of masters) for (const l of m.layouts) if (!pick && l.name.toLowerCase().includes(want)) pick = {m, l};
          if (!pick && want) fail(`No layout "${a.layout}". The layouts are: ${masters.flatMap(m => m.layouts.map(l => l.name)).join(", ")}.`);
          if (!pick) for (const m of masters) for (const l of m.layouts) if (!pick && /title and content|title, content|^content$/i.test(l.name)) pick = {m, l};
          opts = pick ? {slideMasterId: pick.m.id, layoutId: pick.l.id} : undefined;
        } catch (e) {
          if (/^No layout/.test(e.message)) throw e;
          opts = undefined;
        }
        c.presentation.slides.add(opts);
        await c.sync();
        const now = await slideIds(c);
        const s = now.items.find(x => !ids.includes(x.id)) || now.items[now.items.length - 1];
        const shapes = await shapesWithText(c, s);
        const isTitle = x => /title/i.test(S(x.placeholder)) || (!x.placeholder && /title/i.test(x.name));
        const isBody = x => /body|content|object/i.test(S(x.placeholder)) || (!x.placeholder && /content|text|body/i.test(x.name) && !/title/i.test(x.name));
        const t = shapes.find(isTitle), b = shapes.find(isBody);
        if (a.title) { if (t) t._shape.textFrame.textRange.text = S(a.title); else s.shapes.addTextBox(S(a.title), {left: 40, top: 28, width: 640, height: 60}); }
        if (a.body) { const txt = plainText(S(a.body)).replace(/^•\s*/gm, ""); if (b) b._shape.textFrame.textRange.text = txt; else s.shapes.addTextBox(txt, {left: 40, top: 110, width: 640, height: 360}); }
        await c.sync();
        if (a.position != null && typeof s.moveTo === "function") { s.moveTo(Math.max(0, Math.min(Number(a.position), now.items.length - 1))); await c.sync(); }
        const after = await slideIds(c);
        const idx = after.items.findIndex(x => x.id === s.id);
        const id = s.id;
        return {result: {added: idx, id, layout: opts ? "as asked" : "the deck's default", placeholders: shapes.map(x => ({id: x.id, name: x.name, placeholder: x.placeholder}))},
                change: {label: `New slide ${idx + 1}`, undo: () => PowerPoint.run(async c2 => { c2.presentation.slides.getItem(id).delete(); await c2.sync(); return "Removed the new slide."; })}};
      });
    },

    async delete_slides(a) {
      return PowerPoint.run(async c => {
        const slides = await slideIds(c);
        const want = [...new Set((a.slide_indices || []).map(Number))].sort((x, y) => x - y);
        if (!want.length) fail("slide_indices is empty.");
        if (want.length >= slides.items.length) fail("That would delete every slide.");
        const keep = [];
        for (const i of want) {
          const s = slideAt(slides, i);
          let b64 = null;
          if (hasApi("PowerPointApi", "1.8")) { const ex = s.exportAsBase64(); await c.sync(); b64 = ex.value; }
          keep.push({i, b64});
        }
        for (const i of want) slides.items[i].delete();
        await c.sync();
        const back = keep.every(k => k.b64);
        return {result: {deleted: want, slideCount: slides.items.length - want.length},
                change: {label: `Deleted slide${want.length > 1 ? "s" : ""} ${want.map(i => i + 1).join(", ")}`, undo: back ? () => PowerPoint.run(async c2 => {
                  for (const k of keep) {                        // lowest first: each goes back at its old index
                    const s2 = await slideIds(c2);
                    const ids = s2.items.map(x => x.id);
                    c2.presentation.insertSlidesFromBase64(k.b64, k.i > 0 ? {targetSlideId: ids[Math.min(k.i, ids.length) - 1], formatting: "KeepSourceFormatting"} : {formatting: "KeepSourceFormatting"});
                    await c2.sync();
                  }
                  return "Put the slides back.";
                }) : null}};
      });
    },

    async move_slide(a) {
      return PowerPoint.run(async c => {
        need18();
        const slides = await slideIds(c);
        const s = slideAt(slides, a.slide_index);
        const to = Math.max(0, Math.min(Number(a.to_index), slides.items.length - 1));
        const from = Number(a.slide_index), id = s.id;
        s.moveTo(to);
        await c.sync();
        return {result: {moved: from, to},
                change: {label: `Move slide ${from + 1} to ${to + 1}`, undo: () => PowerPoint.run(async c2 => { c2.presentation.slides.getItem(id).moveTo(from); await c2.sync(); return "Moved the slide back."; })}};
      });
    },

    async duplicate_slide(a) {
      return PowerPoint.run(async c => {
        const info = await exportSlide(c, a.slide_index);
        const ids = info.slides.items.map(s => s.id);
        c.presentation.insertSlidesFromBase64(info.b64, {targetSlideId: info.id, formatting: "KeepSourceFormatting"});
        await c.sync();
        const now = await slideIds(c);
        const fresh = now.items.find(s => !ids.includes(s.id));
        const id = fresh ? fresh.id : null;
        return {result: {duplicated: Number(a.slide_index), copyIndex: now.items.findIndex(s => s.id === id)},
                change: {label: `Copy of slide ${Number(a.slide_index) + 1}`, undo: id ? () => PowerPoint.run(async c2 => { c2.presentation.slides.getItem(id).delete(); await c2.sync(); return "Removed the copy."; }) : null}};
      });
    },

    async screenshot_slide(a) {
      if (!hasApi("PowerPointApi", "1.8")) fail("This PowerPoint cannot draw a slide as a picture (it needs PowerPointApi 1.8: Microsoft 365, updated). Check the slide with verify_slides and read_slide_text instead.");
      return PowerPoint.run(async c => {
        const slides = await slideIds(c);
        const img = slideAt(slides, a.slide_index).getImageAsBase64({width: 1280});
        await c.sync();
        return {slide_index: Number(a.slide_index), image: {mime: "image/png", data: img.value}};
      });
    },

    async verify_slides(a) {
      return PowerPoint.run(async c => {
        const slides = await slideIds(c);
        const size = hasApi("PowerPointApi", "1.8") ? await slideSize(c) : {width: 960, height: 540};
        const pick = (a.slide_indices && a.slide_indices.length ? a.slide_indices.map(Number) : slides.items.map((_, i) => i)).slice(0, 100);
        const issues = [];
        for (const i of pick) {
          const shapes = await shapesWithText(c, slideAt(slides, i));
          for (const x of shapes) {
            const where = `slide ${i + 1}, shape ${x.id} "${x.name}"`;
            if (x.left < -2 || x.top < -2 || x.left + x.width > size.width + 2 || x.top + x.height > size.height + 2) issues.push(`${where}: outside the slide`);
            if (x.placeholder && x.text != null && !x.text.trim()) issues.push(`${where}: empty placeholder (fill it or delete it)`);
            if (x.text && x.fontSize && textHeight(x.text, x.width, x.fontSize) > x.height * 1.15 + 6) issues.push(`${where}: the text likely overflows its box at ${x.fontSize} pt`);
          }
          const texty = shapes.filter(x => x.text && x.text.trim());
          for (let p = 0; p < texty.length; p++) for (let q = p + 1; q < texty.length; q++) {
            const ov = overlapArea(texty[p], texty[q]);
            const small = Math.min(texty[p].width * texty[p].height, texty[q].width * texty[q].height) || 1;
            if (ov / small > 0.1) issues.push(`slide ${i + 1}: text shapes ${texty[p].id} "${texty[p].name}" and ${texty[q].id} "${texty[q].name}" overlap`);
          }
        }
        return {checked: pick.length, slideSize: size, issues: issues.slice(0, 200), ok: !issues.length};
      });
    },
  };

  // =========================================================================== Word
  async function paragraphs(c, props) {
    const ps = c.document.body.paragraphs;
    ps.load(props || "items/text,items/style,items/tableNestingLevel,items/isListItem");
    await c.sync();
    return ps.items;
  }

  /** The whole body, to put back on Undo (documents up to a few MB). */
  async function bodySnap(c) {
    const o = c.document.body.getOoxml();
    await c.sync();
    return o.value && o.value.length < 6e6 ? o.value : null;
  }

  function bodyUndo(xml, label) {
    if (!xml) return {label: label + " (use Word's Undo: the document is too large to keep a copy)", undo: null};
    return {label, undo: () => Word.run(async c2 => {
      let mode = null;
      try { c2.document.load("changeTrackingMode"); await c2.sync(); mode = c2.document.changeTrackingMode; if (mode !== "Off") { c2.document.changeTrackingMode = "Off"; await c2.sync(); } } catch (e) { mode = null; }
      c2.document.body.insertOoxml(xml, "Replace");
      if (mode && mode !== "Off") c2.document.changeTrackingMode = mode;
      await c2.sync();
      return "Put the document back as it was before that change.";
    })};
  }

  async function selectionStart(c) {
    try {
      const sel = c.document.getSelection();
      const before = c.document.body.getRange("Start").expandTo(sel.getRange("Start")).paragraphs;
      before.load("items");
      const inSel = sel.paragraphs;
      inSel.load("items");
      await c.sync();
      return {first: Math.max(0, before.items.length - 1), count: inSel.items.length};
    } catch (e) { return null; }
  }

  const word = {
    async get_document_structure() {
      return Word.run(async c => {
        const ps = await paragraphs(c, "items/text,items/style,items/tableNestingLevel,items/outlineLevel");
        const heads = [], tables = [];
        let inTable = false;
        ps.forEach((p, i) => {
          if (/^(heading \d|title|subtitle)/i.test(S(p.style)) || (p.outlineLevel != null && p.outlineLevel < 9 && p.outlineLevel > 0 && p.tableNestingLevel === 0 && S(p.text).trim() && S(p.text).length < 200 && /heading/i.test(S(p.style))))
            heads.push({index: i, style: p.style, text: S(p.text).slice(0, 120)});
          if (p.tableNestingLevel > 0 && !inTable) tables.push({startsAt: i});
          inTable = p.tableNestingLevel > 0;
        });
        let sections = null, comments = null, tracking = null;
        try { const s = c.document.sections; s.load("items"); await c.sync(); sections = s.items.length; } catch (e) { sections = null; }
        try { const cm = c.document.body.getComments(); cm.load("items"); await c.sync(); comments = cm.items.length; } catch (e) { comments = null; }
        try { c.document.load("changeTrackingMode"); await c.sync(); tracking = c.document.changeTrackingMode; } catch (e) { tracking = null; }
        return {paragraphs: ps.length, headings: heads.slice(0, 300), tables, sections, comments, trackChanges: tracking,
                selection: await selectionStart(c)};
      });
    },

    async screenshot_document(a) {
      const doc = G.Office && Office.context && Office.context.document;
      if (!doc || typeof doc.getFileAsync !== "function" || !Office.FileType || !Office.FileType.Pdf) fail("This Word cannot export the document for a picture. Read it with get_document_text instead.");
      const asy = (fn, ...args) => new Promise((ok, no) => fn(...args, r => (r.status === "succeeded" || r.status === Office.AsyncResultStatus.Succeeded) ? ok(r.value) : no(new Error((r.error && r.error.message) || "Word did not export the document"))));
      let file;
      try { file = await asy(doc.getFileAsync.bind(doc), Office.FileType.Pdf, {sliceSize: 4194304}); }
      catch (e) { fail(`Word could not export the document as PDF (${e.message}). Word on the web cannot; read the document with get_document_text instead.`); }
      try {
        if (file.size > 12 * 1024 * 1024) fail("The document is over 12 MB as a PDF, too large for a picture. Read it with get_document_text instead.");
        const parts = [];
        for (let i = 0; i < file.sliceCount; i++) { const sl = await asy(file.getSliceAsync.bind(file), i); parts.push(sl.data); }
        const all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
        let at = 0;
        for (const p of parts) { all.set(p, at); at += p.length; }
        return {page: Math.max(1, Number(a.page) || 1), pdf: bytesB64(all)};
      } finally {
        try { file.closeAsync(() => {}); } catch (e) { /* closed */ }
      }
    },

    async get_document_text(a) {
      return Word.run(async c => {
        const ps = await paragraphs(c);
        const start = Math.max(0, Number(a.start) || 0);
        const end = Math.min(ps.length - 1, a.end != null ? Number(a.end) : start + 199);
        const lines = [];
        for (let i = start; i <= end; i++) {
          const p = ps[i];
          const tag = [p.style && p.style !== "Normal" ? p.style : "", p.isListItem ? "list" : "", p.tableNestingLevel > 0 ? "table" : ""].filter(Boolean).join(", ");
          lines.push(`[${i}]${tag ? ` (${tag})` : ""} ${S(p.text).slice(0, 3000)}`);
        }
        return {paragraphs: ps.length, from: start, to: end, text: lines.join("\n"),
                more: end < ps.length - 1 ? `Paragraphs ${end + 1} to ${ps.length - 1} follow: call again with start ${end + 1}.` : undefined};
      });
    },

    async get_paragraph_ooxml(a) {
      return Word.run(async c => {
        const ps = await paragraphs(c, "items/style");
        const i = Number(a.paragraphIndex), j = a.endParagraphIndex != null ? Number(a.endParagraphIndex) : i;
        if (!(i >= 0 && j >= i && j < ps.length)) fail(`Paragraph indices run from 0 to ${ps.length - 1}.`);
        const r = ps[i].getRange("Whole").expandTo(ps[j].getRange("Whole"));
        const o = r.getOoxml();
        await c.sync();
        return {from: i, to: j, ooxml: wordBody(o.value).slice(0, 60000)};
      });
    },

    async edit_paragraphs(a) {
      return Word.run(async c => {
        const ps = await paragraphs(c, "items/text,items/style");
        const edits = (a.edits || []).map((e, n) => ({...e, n, i: Number(e && e.paragraph_index)}));
        for (const e of edits) {
          if (!(e.i >= 0 && e.i < ps.length)) fail(`Edit ${e.n + 1}: there is no paragraph ${e.paragraph_index} (0 to ${ps.length - 1}).`);
          if (e.action !== "delete" && e.text == null && e.markdown == null && e.ooxml == null) fail(`Edit ${e.n + 1}: give text, markdown or ooxml.`);
        }
        const snapXml = await bodySnap(c);
        // the last paragraph first, so every index the model gave stays right; at one index: replace, then inserts
        edits.sort((x, y) => y.i - x.i || ({replace: 0, insert_after: 1, insert_before: 2, delete: 3}[x.action] - {replace: 0, insert_after: 1, insert_before: 2, delete: 3}[y.action]));
        const done = [];
        for (const e of edits) {
          const p = ps[e.i];
          const put = (target, loc) => {
            if (e.ooxml != null) return target.insertOoxml(wordPackage(e.ooxml), loc);
            if (e.markdown != null) return target.insertHtml(html(e.markdown), loc);
            return target.insertText(S(e.text), loc);
          };
          if (e.action === "delete") { p.delete(); done.push(`deleted ${e.i}`); continue; }
          if (e.action === "replace") {
            if (e.ooxml != null || e.markdown != null) put(p, "Replace");
            else p.insertText(S(e.text), "Replace");
            if (e.style) p.style = S(e.style);
            done.push(`replaced ${e.i}`);
            continue;
          }
          const loc = e.action === "insert_before" ? "Before" : "After";
          if (e.ooxml == null && e.markdown == null) {
            const np = p.insertParagraph(S(e.text), loc);
            if (e.style) np.style = S(e.style);
            else if (/^(heading|title|subtitle)/i.test(S(p.style))) np.styleBuiltIn = "Normal";   // Word gives it the heading's style
          } else {
            const np = p.insertParagraph("", loc);
            put(np, "Replace");
          }
          done.push(`${e.action.replace("_", " ")} ${e.i}`);
        }
        await c.sync();
        const after = await paragraphs(c, "items/style");
        return {result: {applied: done.reverse(), paragraphs: after.length, next: "Indices after the edited ones have moved: read get_document_text again before more edits."},
                change: bodyUndo(snapXml, `${edits.length} paragraph edit${edits.length === 1 ? "" : "s"}`)};
      });
    },

    async search_replace(a) {
      return Word.run(async c => {
        const find = S(a.find);
        if (!find || find.length > 255) fail("find must be 1 to 255 characters (Word's search limit).");
        const found = c.document.body.search(find, {matchCase: !!a.matchCase, matchWholeWord: !!a.wholeWord});
        found.load("items");
        await c.sync();
        if (!found.items.length) return {result: {replaced: 0, note: "No match."}, change: null};
        const snapXml = await bodySnap(c);
        const list = a.all === false ? found.items.slice(0, 1) : found.items;
        for (const r of list) r.insertText(S(a.replace), "Replace");
        await c.sync();
        return {result: {replaced: list.length, of: found.items.length}, change: bodyUndo(snapXml, `Replace "${find.slice(0, 40)}" (${list.length})`)};
      });
    },

    async set_track_changes(a) {
      return Word.run(async c => {
        if (!hasApi("WordApi", "1.4")) fail("Tracked changes need a newer Word (WordApi 1.4).");
        c.document.load("changeTrackingMode");
        await c.sync();
        const was = c.document.changeTrackingMode;
        const mode = {off: "Off", trackAll: "TrackAll", trackMineOnly: "TrackMineOnly"}[a.mode] || "TrackAll";
        c.document.changeTrackingMode = mode;
        await c.sync();
        return {result: {trackChanges: mode, was},
                change: {label: `Tracked changes ${mode === "Off" ? "off" : "on"}`, undo: () => Word.run(async c2 => { c2.document.changeTrackingMode = was; await c2.sync(); return "Put tracked changes back as they were."; })}};
      });
    },

    async add_comment(a) {
      return Word.run(async c => {
        const ps = await paragraphs(c, "items/style");
        const i = Number(a.paragraph_index);
        if (!(i >= 0 && i < ps.length)) fail(`There is no paragraph ${a.paragraph_index}.`);
        let target = ps[i].getRange("Whole");
        if (a.find) {
          const f = ps[i].search(S(a.find).slice(0, 255), {matchCase: false});
          f.load("items");
          await c.sync();
          if (f.items.length) target = f.items[0];
        }
        const cm = target.insertComment(S(a.comment));
        cm.load("id");
        await c.sync();
        const id = cm.id;
        return {result: {commented: i},
                change: {label: `Comment on paragraph ${i}`, undo: () => Word.run(async c2 => {
                  const all = c2.document.body.getComments();
                  all.load("items/id");
                  await c2.sync();
                  const it = all.items.find(x => x.id === id);
                  if (!it) return "That comment is gone already.";
                  it.delete();
                  await c2.sync();
                  return "Removed the comment.";
                })}};
      });
    },
  };

  // =========================================================================== code the model wrote
  const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
  // The names a step's code cannot use: the network, storage (the panel's own connection), other windows. Not a hard
  // sandbox (the panel's Content-Security-Policy also keeps it off other sites); it keeps a step to the document.
  const HIDDEN = ["fetch", "XMLHttpRequest", "WebSocket", "EventSource", "navigator", "localStorage", "sessionStorage",
    "indexedDB", "caches", "Worker", "SharedWorker", "importScripts", "open", "location", "document", "parent", "top",
    "opener", "frames", "postMessage", "Image", "window", "self", "globalThis"];

  async function executeOfficeJs(host, a) {
    const run = {Excel: G.Excel, Word: G.Word, PowerPoint: G.PowerPoint}[host];
    if (!run || !run.run) fail(`${host} is not available here.`);
    let fn;
    try { fn = new AsyncFunction("context", ...HIDDEN, S(a.code)); } catch (e) { fail("The code does not parse: " + e.message); }
    const out = await run.run(async c => {
      const v = await fn(c, ...HIDDEN.map(() => undefined));
      await c.sync();
      return v;
    });
    let res;
    try { res = out === undefined ? null : JSON.parse(JSON.stringify(out)); } catch (e) { res = S(out); }
    return {result: {returned: res}, change: {label: a.explanation ? S(a.explanation).slice(0, 60) : "Office.js code", undo: null}};
  }

  const BY = {Excel: excel, PowerPoint: powerpoint, Word: word};

  /** Run one tool in the open document. Returns {result, change}; change is null for a read. */
  async function run(host, tool, args) {
    const a = args && typeof args === "object" ? args : {};
    if (tool === "execute_office_js") return executeOfficeJs(host, a);
    const impl = BY[host] && BY[host][tool];
    if (!impl) fail(`${tool} does not work in ${host}.`);
    const out = await impl(a);
    if (out && typeof out === "object" && Object.prototype.hasOwnProperty.call(out, "result") && Object.prototype.hasOwnProperty.call(out, "change")) return out;
    return {result: out, change: null};
  }

  /** What the document looks like now, sent with each panel message (<doc_context>) so the model starts from the
      sheets, slides or paragraphs as they are without a call: the file, Excel's sheets (1-based id, used range, frozen
      panes, hidden), the active sheet and the selection; PowerPoint's slide count and selected slides; Word's
      paragraph count, tracked changes and selected paragraphs. Light: one round trip, no cell values. */
  async function context(host) {
    const url = S(G.Office && Office.context && Office.context.document && Office.context.document.url);
    const file = url ? decodeURIComponent(url.split(/[\\/]/).pop().split("?")[0]) : undefined;
    if (host === "Excel") return Excel.run(async c => {
      const all = await sheetList(c);
      const used = all.map(s => { const u = s.getUsedRangeOrNullObject(true); u.load("address"); return u; });
      const frz = all.map(s => { try { const f = s.freezePanes.getLocationOrNullObject(); f.load("address"); return f; } catch (e) { return null; } });
      const active = c.workbook.worksheets.getActiveWorksheet();
      active.load("name");
      const sel = c.workbook.getSelectedRange();
      sel.load("address");
      await c.sync();
      const sheets = all.slice(0, 40).map((s, i) => {
        const o = {id: i + 1, name: s.name, usedRange: used[i].isNullObject ? null : bareAddress(used[i].address)};
        if (frz[i] && !frz[i].isNullObject && frz[i].address) o.frozen = bareAddress(frz[i].address);
        if (s.visibility && s.visibility !== "Visible") o.hidden = true;
        return o;
      });
      const ai = all.findIndex(s => s.name === active.name);
      return {file, sheets, totalSheets: all.length, activeSheet: {id: ai + 1, name: active.name}, selection: bareAddress(sel.address)};
    });
    if (host === "PowerPoint") return PowerPoint.run(async c => {
      const slides = await slideIds(c);
      let selected = [];
      try { const sel = c.presentation.getSelectedSlides(); sel.load("items/id"); await c.sync(); selected = sel.items.map(x => slides.items.findIndex(t => t.id === x.id)); } catch (e) { selected = []; }
      return {file, slides: slides.items.length, selectedSlides: selected};
    });
    if (host === "Word") return Word.run(async c => {
      const ps = c.document.body.paragraphs;
      ps.load("items");
      await c.sync();
      let tracking = null;
      try { c.document.load("changeTrackingMode"); await c.sync(); tracking = c.document.changeTrackingMode; } catch (e) { tracking = null; }
      return {file, paragraphs: ps.items.length, trackChanges: tracking, selection: await selectionStart(c)};
    });
    return null;
  }

  /** Select a changed range in Excel (the change list's links). */
  async function show(where) {
    if (!where || !G.Excel) return;
    await Excel.run(async c => { c.workbook.worksheets.getItem(where.sheet).getRange(where.address).select(); await c.sync(); });
  }

  return {run, show, risky, context, reads: MPT_READS};
})();

if (typeof module !== "undefined") module.exports.MPTools = MPTools;
