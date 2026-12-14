// Stand-in Excel, PowerPoint and Word for the meshpool panel's live editing tests (testkit/office_live.js).
// Served in place of Microsoft's office.js. Unlike office_panel.js's light stubs, these hold a real document:
//   Excel       sheets of cells with formulas that calculate (+ - * /, SUM, other sheets), formats, rows that
//               insert and delete (references follow), freeze panes, charts, notes.
//   PowerPoint  slides kept as slide XML; exportAsBase64 builds a real package with JSZip and
//               insertSlidesFromBase64 reads one back, so the panel's export, edit, re-insert path runs for real.
//   Word        paragraphs with styles and list flags; OOXML and HTML in and out, search ranges, comments,
//               tracked-changes mode.
// The page's host comes from ?host=; window.__fake exposes each document for the test to read.
(function () {
  "use strict";
  const host = new URLSearchParams(location.search).get("host");
  if (!host) {                                        // a plain browser tab: no Office host
    window.Office = {onReady(cb) { setTimeout(() => cb({host: null}), 0); return Promise.resolve({host: null}); }};
    return;
  }
  const API = window.__api = Object.assign({ExcelApi: "1.17", WordApi: "1.5", PowerPointApi: "1.8"},
    JSON.parse(sessionStorage.getItem("fakeApi") || "{}"));
  const ver = v => String(v).split(".").map(Number);
  const atLeast = (have, want) => { const a = ver(have), b = ver(want); return a[0] > b[0] || (a[0] === b[0] && (a[1] || 0) >= (b[1] || 0)); };
  const clone = x => JSON.parse(JSON.stringify(x));
  const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const officeError = (code, msg) => Object.assign(new Error(msg), {code, debugInfo: {code, message: msg}});

  /** A request context: sync() waits for work the API started (package builds) and raises its errors. */
  function context(extra) {
    const pending = [];
    const errors = [];
    const c = Object.assign({
      later(p) { pending.push(p); return p; },
      fail(e) { errors.push(e); },
      async sync() {
        while (pending.length) await pending.shift();
        if (errors.length) { const e = errors.shift(); errors.length = 0; throw e; }
      },
    }, extra);
    return c;
  }
  const loadable = o => Object.assign(o, {load() { return o; }});
  /** A PNG (base64, no prefix) of lines of text, as Excel or PowerPoint would draw the content. */
  function picture(w, h, lines) {
    const cv = document.createElement("canvas");
    cv.width = w; cv.height = h;
    const g = cv.getContext("2d");
    g.fillStyle = "#ffffff"; g.fillRect(0, 0, w, h);
    g.fillStyle = "#000000"; g.font = "14px sans-serif";
    lines.forEach((t, i) => g.fillText(String(t).slice(0, 120), 8, 20 + i * 20));
    window.__fake.pictures = (window.__fake.pictures || 0) + 1;
    return cv.toDataURL("image/png").split(",")[1];
  }
  /** A real PDF of lines of text, 30 lines a page (what Word's getFileAsync(Pdf) gives). */
  function pdfBytes(lines) {
    const pages = [];
    for (let i = 0; i < Math.max(1, lines.length); i += 30) pages.push(lines.slice(i, i + 30));
    const objs = ["<< /Type /Catalog /Pages 2 0 R >>", null, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
    const kids = [];
    for (const pg of pages) {
      const txt = pg.map(t => "(" + String(t).replace(/[^\x20-\x7e]/g, "?").replace(/([()\\])/g, "\\$1") + ") Tj T*").join(" ");
      const stream = `BT /F1 12 Tf 16 TL 56 790 Td ${txt} ET`;
      objs.push(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
      objs.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents ${objs.length} 0 R >>`);
      kids.push(objs.length);
    }
    objs[1] = `<< /Type /Pages /Kids [${kids.map(k => k + " 0 R").join(" ")}] /Count ${kids.length} >>`;
    let out = "%PDF-1.4\n";
    const at = [];
    objs.forEach((o, i) => { at.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n`; });
    const xref = out.length;
    out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n` + at.map(n => String(n).padStart(10, "0") + " 00000 n \n").join("");
    out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
    return Uint8Array.from(out, ch => ch.charCodeAt(0));
  }

  // =============================================================================================== Excel
  const colNum = s => s.split("").reduce((t, ch) => t * 26 + ch.charCodeAt(0) - 64, 0);
  const colName = n => { let s = ""; for (; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + (n - 1) % 26) + s; return s; };
  const A1 = (r, c) => colName(c + 1) + (r + 1);
  const MAXR = 1048576, MAXC = 16384;

  function excelFake() {
    const book = window.__fake = {
      order: ["Sales"],
      sheets: {Sales: {cells: {}, fmt: {}, frozen: 0, frozenCols: 0, tabColor: "", charts: [], id: "{S1}"}},
      notes: [], selection: {sheet: "Sales", address: "A1:C5"}, nextChart: 1,
    };
    const seed = [["Region", "Q1", "Q2"], ["North", 120, 140], ["South", 90, 110], ["East", 75, 95], ["West", 60, 80]];
    seed.forEach((row, r) => row.forEach((v, c) => { book.sheets.Sales.cells[r + "," + c] = v; }));
    book.original = clone({order: book.order, sheets: book.sheets});

    // ---- formulas
    const REF = /(?:'([^']+)'|([A-Za-z_][\w.]*))?(!)?(\$?)([A-Z]{1,3})(\$?)(\d+)(?::(\$?)([A-Z]{1,3})(\$?)(\d+))?/g;
    function cellValue(sheet, r, c, depth) {
      const sh = book.sheets[sheet];
      if (!sh) return "#REF!";
      const raw = sh.cells[r + "," + c];
      if (raw === undefined || raw === "") return "";
      if (typeof raw === "string" && raw.startsWith("'")) return raw.slice(1);
      if (typeof raw === "string" && raw.startsWith("=")) return evaluate(sheet, raw, depth + 1);
      return raw;
    }
    function rangeNums(sheet, r1, c1, r2, c2, depth) {
      const out = [];
      for (let r = r1; r <= r2; r++) for (let c = c1; c <= c2; c++) {
        const v = cellValue(sheet, r, c, depth);
        if (typeof v === "string" && v.startsWith("#")) throw v;
        if (typeof v === "number") out.push(v);
      }
      return out;
    }
    function evaluate(sheet, f, depth) {
      if (depth > 50) return "#REF!";
      try {
        let ex = f.slice(1);
        if (/#REF!/.test(ex)) return "#REF!";
        ex = ex.replace(/SUM\(([^()]*)\)/gi, (_, args) => {
          let t = 0;
          for (const a of args.split(",")) {
            const m = new RegExp("^" + REF.source + "$").exec(a.trim());
            if (m) {
              const sh = m[3] ? (m[1] || m[2]) : sheet;
              const r1 = +m[7] - 1, c1 = colNum(m[5]) - 1;
              const r2 = m[11] ? +m[11] - 1 : r1, c2 = m[9] ? colNum(m[9]) - 1 : c1;
              t += rangeNums(sh, r1, c1, r2, c2, depth).reduce((x, y) => x + y, 0);
            } else if (a.trim()) t += Number(a);
          }
          return String(t);
        });
        ex = ex.replace(REF, (all, q, bare, bang, d1, col, d2, row) => {
          if (!bang && bare) return all;                 // a name, not a reference
          const sh = bang ? (q || bare) : sheet;
          const v = cellValue(sh, +row - 1, colNum(col) - 1, depth);
          if (typeof v === "string" && v.startsWith("#")) throw v;
          if (v === "") return "0";
          if (typeof v !== "number") throw "#VALUE!";
          return "(" + v + ")";
        });
        if (!/^[\d.+\-*/() eE]*$/.test(ex)) return "#NAME?";
        const v = Function('"use strict";return (' + (ex || "0") + ")")();
        if (!isFinite(v)) return "#DIV/0!";
        return Math.round(v * 1e10) / 1e10;
      } catch (e) {
        return typeof e === "string" ? e : "#VALUE!";
      }
    }
    /** Move relative references when a formula is copied by (dr, dc). */
    function shiftFormula(f, dr, dc) {
      return f.replace(REF, (all, q, bare, bang, d1, col, d2, row, e1, col2, e2, row2) => {
        if (!bang && bare) return all;
        const pre = bang ? (q ? `'${q}'!` : bare + "!") : "";
        const one = (dc0, cl, dr0, rw) => `${dc0}${dc0 ? cl : colName(colNum(cl) + dc)}${dr0}${dr0 ? rw : +rw + dr}`;
        return pre + one(d1, col, d2, row) + (col2 ? ":" + one(e1, col2, e2, row2) : "");
      });
    }
    /** References after rows [at, at + n) of `sheet` are deleted (n < 0) or n rows are inserted at `at`. */
    function moveRows(sheet, at, n) {
      for (const [name, sh] of Object.entries(book.sheets)) {
        for (const [k, v] of Object.entries(sh.cells)) {
          if (typeof v !== "string" || !v.startsWith("=")) continue;
          sh.cells[k] = v.replace(REF, (all, q, bare, bang, d1, col, d2, row, e1, col2, e2, row2) => {
            if (!bang && bare) return all;
            const target = bang ? (q || bare) : name;
            if (target !== sheet) return all;
            const pre = bang ? (q ? `'${q}'!` : bare + "!") : "";
            const fix = (rw, end) => {
              const r = +rw - 1;
              if (n > 0) return r >= at ? r + n + 1 : r + 1;
              const gone = -n;
              if (r >= at + gone) return r - gone + 1;
              if (r >= at) return col2 ? (end ? at : at + 1) : null;
              return r + 1;
            };
            const a = fix(row, false);
            if (!col2) return a == null ? "#REF!" : `${pre}${d1}${col}${d2}${a}`;
            const b = fix(row2, true);
            if (b < a) return "#REF!";
            return `${pre}${d1}${col}${d2}${a}:${e1}${col2}${e2}${b}`;
          });
        }
      }
    }

    // ---- ranges
    function parse(addr) {
      const s = String(addr).replace(/\$/g, "").toUpperCase();
      let m = /^([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?$/.exec(s);
      if (m) {
        const r1 = +m[2] - 1, c1 = colNum(m[1]) - 1, r2 = m[3] ? +m[4] - 1 : r1, c2 = m[3] ? colNum(m[3]) - 1 : c1;
        return [Math.min(r1, r2), Math.min(c1, c2), Math.abs(r2 - r1) + 1, Math.abs(c2 - c1) + 1];
      }
      m = /^([A-Z]+):([A-Z]+)$/.exec(s);
      if (m) return [0, colNum(m[1]) - 1, MAXR, colNum(m[2]) - colNum(m[1]) + 1];
      m = /^(\d+):(\d+)$/.exec(s);
      if (m) return [+m[1] - 1, 0, +m[2] - +m[1] + 1, MAXC];
      throw officeError("InvalidArgument", "The argument is invalid or missing or has an incorrect format: " + addr);
    }
    const FMT0 = () => ({bold: false, italic: false, underline: "None", color: "#000000", size: 11, name: "Calibri", fill: "#FFFFFF", align: "General", wrap: false, nf: "General"});
    class Range {
      constructor(sheet, r, c, rows, cols) { Object.assign(this, {sheet, r, c, rows, cols}); this.isNullObject = false; }
      load() { return this; }
      get sh() { const s = book.sheets[this.sheet]; if (!s) throw officeError("ItemNotFound", "The sheet is gone."); return s; }
      get left() { return this.c * 48; }               // points: 48 a column, 15 a row in the stand-in sheet
      get top() { return this.r * 15; }
      get address() {
        const q = /^[A-Za-z_]\w*$/.test(this.sheet) ? this.sheet : `'${this.sheet}'`;
        if (this.cols === MAXC) return `${q}!${this.r + 1}:${this.r + this.rows}`;
        if (this.rows === MAXR) return `${q}!${colName(this.c + 1)}:${colName(this.c + this.cols)}`;
        return `${q}!${A1(this.r, this.c)}${this.rows * this.cols > 1 ? ":" + A1(this.r + this.rows - 1, this.c + this.cols - 1) : ""}`;
      }
      get rowCount() { return this.rows; } get columnCount() { return this.cols; }
      get rowIndex() { return this.r; } get columnIndex() { return this.c; }
      each(fn) {
        if (this.rows * this.cols > 2e6) throw officeError("ResponsePayloadSizeLimitExceeded", "Too many cells.");
        return Array.from({length: this.rows}, (_, i) => Array.from({length: this.cols}, (_, j) => fn(this.r + i, this.c + j)));
      }
      get formulas() { return this.each((r, c) => { const v = this.sh.cells[r + "," + c]; return v === undefined ? "" : v; }); }
      set formulas(m) {
        const one = !Array.isArray(m);
        this.each((r, c) => {
          const v = one ? m : m[r - this.r][c - this.c];
          const k = r + "," + c;
          if (v === "" || v == null) delete this.sh.cells[k]; else this.sh.cells[k] = typeof v === "string" && /^-?\d+(\.\d+)?$/.test(v) ? Number(v) : v;
        });
      }
      set values(m) { this.formulas = m; }
      get values() { return this.each((r, c) => cellValue(this.sheet, r, c, 0)); }
      get text() { return this.each((r, c) => { const v = cellValue(this.sheet, r, c, 0); return v === "" ? "" : String(v); }); }
      fmtAt(r, c) { return Object.assign(FMT0(), this.sh.fmt[r + "," + c] || {}); }
      setFmt(patch) { this.each((r, c) => { const k = r + "," + c; this.sh.fmt[k] = Object.assign(this.sh.fmt[k] || {}, patch); }); }
      get numberFormat() { return this.each((r, c) => this.fmtAt(r, c).nf); }
      set numberFormat(m) { this.each((r, c) => { const k = r + "," + c; this.sh.fmt[k] = Object.assign(this.sh.fmt[k] || {}, {nf: Array.isArray(m) ? m[r - this.r][c - this.c] : m}); }); }
      get format() {
        const self = this;
        const prop = (key, conv) => ({get() { return self.fmtAt(self.r, self.c)[key]; }, set(v) { self.setFmt({[key]: conv ? conv(v) : v}); }});
        const font = Object.defineProperties({}, {bold: prop("bold"), italic: prop("italic"), underline: prop("underline"),
          color: prop("color"), size: prop("size"), name: prop("name")});
        const fill = Object.defineProperties({clear() { self.setFmt({fill: "#FFFFFF"}); }}, {color: prop("fill")});
        const f = {font, fill, autofitColumns() {}, autofitRows() {}, borders: {getItem() { return {}; }}, columnWidth: 64, rowHeight: 15, load() { return this; }};
        return Object.defineProperties(f, {horizontalAlignment: prop("align"), wrapText: prop("wrap")});
      }
      getCellProperties() {
        return {value: this.each((r, c) => { const x = this.fmtAt(r, c); return {format: {font: {bold: x.bold, italic: x.italic, underline: x.underline, color: x.color, size: x.size, name: x.name},
          fill: {color: x.fill, pattern: "Solid"}, horizontalAlignment: x.align, wrapText: x.wrap}}; })};
      }
      setCellProperties(m) {
        this.each((r, c) => {
          const p = m[r - this.r][c - this.c].format || {};
          const k = r + "," + c;
          const x = Object.assign(this.sh.fmt[k] || {}, {bold: p.font.bold, italic: p.font.italic, underline: p.font.underline, color: p.font.color,
            size: p.font.size, name: p.font.name, fill: p.fill.color, align: p.horizontalAlignment, wrap: p.wrapText});
          const plain = FMT0();
          if (Object.keys(x).every(key => key === "nf" || x[key] === plain[key])) { const nf = x.nf; delete this.sh.fmt[k]; if (nf && nf !== "General") this.sh.fmt[k] = {nf}; }
          else this.sh.fmt[k] = x;
        });
      }
      getCell(i, j) { return new Range(this.sheet, this.r + i, this.c + j, 1, 1); }
      getRow(i) { return new Range(this.sheet, this.r + i, this.c, 1, this.cols); }
      getColumn(j) { return new Range(this.sheet, this.r, this.c + j, this.rows, 1); }
      getImage() { const t = this.text; return {value: picture(64 * this.cols, 20 * this.rows, t.map(r => r.join(" | ")))}; }
      getResizedRange(dr, dc) { return new Range(this.sheet, this.r, this.c, this.rows + dr, this.cols + dc); }
      getIntersectionOrNullObject(o) {
        const r1 = Math.max(this.r, o.r), c1 = Math.max(this.c, o.c);
        const r2 = Math.min(this.r + this.rows, o.r + o.rows) - 1, c2 = Math.min(this.c + this.cols, o.c + o.cols) - 1;
        if (r2 < r1 || c2 < c1) return {isNullObject: true, load() { return this; }};
        return new Range(this.sheet, r1, c1, r2 - r1 + 1, c2 - c1 + 1);
      }
      clear(how) {
        this.each((r, c) => {
          const k = r + "," + c;
          if (how !== "Formats") delete this.sh.cells[k];
          if (how !== "Contents") delete this.sh.fmt[k];
        });
      }
      copyFrom(src, type) {
        const from = src instanceof Range ? src : rangeAt(this.sheet, String(src));
        const s = book.sheets[from.sheet];
        this.each((r, c) => {
          const i = (r - this.r) % from.rows, j = (c - this.c) % from.cols;
          const k0 = (from.r + i) + "," + (from.c + j), k = r + "," + c;
          const v = s.cells[k0];
          if (v === undefined) delete this.sh.cells[k];
          else this.sh.cells[k] = typeof v === "string" && v.startsWith("=") ? shiftFormula(v, r - from.r - i, c - from.c - j) : v;
          if (type !== "Values") { if (s.fmt[k0]) this.sh.fmt[k] = clone(s.fmt[k0]); else delete this.sh.fmt[k]; }
        });
      }
      insert(shift) {
        if (shift !== "Down" || this.cols !== MAXC) throw officeError("NotImplemented", "The stand-in Excel inserts whole rows only.");
        const sh = this.sh, n = this.rows, at = this.r;
        for (const key of ["cells", "fmt"]) {
          const next = {};
          for (const [k, v] of Object.entries(sh[key])) { const [r, c] = k.split(",").map(Number); next[(r >= at ? r + n : r) + "," + c] = v; }
          sh[key] = next;
        }
        moveRows(this.sheet, at, n);
      }
      delete(shift) {
        if (shift !== "Up" || this.cols !== MAXC) throw officeError("NotImplemented", "The stand-in Excel deletes whole rows only.");
        const sh = this.sh, n = this.rows, at = this.r;
        for (const key of ["cells", "fmt"]) {
          const next = {};
          for (const [k, v] of Object.entries(sh[key])) { const [r, c] = k.split(",").map(Number); if (r < at) next[k] = v; else if (r >= at + n) next[(r - n) + "," + c] = v; }
          sh[key] = next;
        }
        moveRows(this.sheet, at, -n);
      }
      select() { book.selection = {sheet: this.sheet, address: this.address.split("!")[1]}; }
      set rowHidden(v) {} set columnHidden(v) {}
    }
    const rangeAt = (sheet, addr) => { const [r, c, rows, cols] = parse(addr); return new Range(sheet, r, c, rows, cols); };

    function worksheet(name) {
      if (!book.sheets[name]) throw officeError("ItemNotFound", `The requested resource doesn't exist: ${name}`);
      const ws = {
        get name() { return name; },
        set name(v) {
          if (book.sheets[v]) throw officeError("InvalidArgument", "That name is taken.");
          book.sheets[v] = book.sheets[name]; delete book.sheets[name];
          book.order = book.order.map(x => (x === name ? v : x));
          for (const sh of Object.values(book.sheets)) for (const [k, f] of Object.entries(sh.cells))
            if (typeof f === "string" && f.startsWith("=")) sh.cells[k] = f.split(name + "!").join(v + "!");
          name = v;
        },
        get position() { return book.order.indexOf(name); },
        set position(p) { book.order = book.order.filter(x => x !== name); book.order.splice(Math.max(0, Math.min(p, book.order.length)), 0, name); },
        get id() { return book.sheets[name].id; },
        get tabColor() { return book.sheets[name].tabColor; }, set tabColor(v) { book.sheets[name].tabColor = v; },
        visibility: "Visible",
        load() { return ws; },
        getRange(a) { return rangeAt(name, a || "A1"); },
        getUsedRangeOrNullObject() {
          const ks = Object.keys(book.sheets[name].cells).map(k => k.split(",").map(Number));
          if (!ks.length) return {isNullObject: true, load() { return this; }};
          const r = Math.max(...ks.map(x => x[0])), c = Math.max(...ks.map(x => x[1]));
          return new Range(name, 0, 0, r + 1, c + 1);
        },
        activate() { book.active = name; },
        delete() { delete book.sheets[name]; book.order = book.order.filter(x => x !== name); },
        copy(where) {
          let n = 2, nm; do { nm = `${name} (${n++})`; } while (book.sheets[nm]);
          book.sheets[nm] = clone(book.sheets[name]); book.sheets[nm].id = "{" + nm + "}";
          book.order.splice(book.order.indexOf(name) + 1, 0, nm);
          return worksheet(nm);
        },
        freezePanes: {getLocationOrNullObject() {
          const s = book.sheets[name], r = s.frozen || 0, c = s.frozenCols || 0;
          if (!r && !c) return {isNullObject: true, load() { return this; }};
          return new Range(name, 0, 0, r || MAXR, c || MAXC);
        }, freezeRows(k) { book.sheets[name].frozen = k; }, freezeColumns(k) { book.sheets[name].frozenCols = k; }, unfreeze() { book.sheets[name].frozen = 0; book.sheets[name].frozenCols = 0; }},
        tables: loadable({items: [], add() { throw officeError("NotImplemented", "The stand-in Excel has no tables."); }}),
        get charts() {
          const list = book.sheets[name].charts;
          const chart = ch => ({get name() { return ch.name; }, get id() { return ch.id; },
            get chartType() { return ch.type; }, set chartType(v) { ch.type = v; },
            title: {get text() { return ch.title; }, set text(v) { ch.title = v; }},
            setPosition(a) { ch.anchor = a; }, setData(r) { ch.source = r.address; }, load() { return this; },
            delete() { list.splice(list.indexOf(ch), 1); }});
          return {load() { return this; }, get items() { return list.map(chart); },
            add(type, r) { const ch = {name: "Chart " + book.nextChart, id: "{C" + book.nextChart++ + "}", type, source: r.address, title: ""}; list.push(ch); return chart(ch); },
            getItem(n) { const ch = list.find(x => x.name === n); if (!ch) throw officeError("ItemNotFound", "No chart " + n); return chart(ch); }};
        },
        pivotTables: loadable({items: []}),
        get shapes() {                                  // pictures (ExcelApi 1.9): addImage, getItem, delete
          const list = book.sheets[name].shapes = book.sheets[name].shapes || [];
          const shape = sp => ({get id() { return sp.id; }, get name() { return sp.name; }, set name(v) { sp.name = v; },
            get left() { return sp.left; }, set left(v) { sp.left = v; }, get top() { return sp.top; }, set top(v) { sp.top = v; },
            get width() { return sp.width; }, set width(v) { sp.width = v; }, get height() { return sp.height; }, set height(v) { sp.height = v; },
            set lockAspectRatio(v) { sp.locked = v; }, load() { return this; }, delete() { list.splice(list.indexOf(sp), 1); }});
          return {load() { return this; }, get items() { return list.map(shape); },
            addImage(b64) {
              if (!/^(iVBORw0KGgo|\/9j\/)/.test(String(b64))) throw officeError("InvalidArgument", "addImage takes a PNG or JPEG as base64.");
              const sp = {id: "{P" + book.nextChart++ + "}", name: "Picture " + (list.length + 1), left: 0, top: 0, width: 100, height: 100, bytes: atob(b64).length};
              list.push(sp);
              return shape(sp);
            },
            getItem(id) { const sp = list.find(x => x.id === id || x.name === id); if (!sp) throw officeError("ItemNotFound", "No shape " + id); return shape(sp); }};
        },
      };
      return ws;
    }
    const worksheets = {
      load() { return worksheets; },
      get items() { return book.order.map(worksheet); },
      add(n) { if (book.sheets[n]) throw officeError("ItemAlreadyExists", "A sheet named " + n + " exists."); book.sheets[n] = {cells: {}, fmt: {}, frozen: 0, frozenCols: 0, tabColor: "", charts: [], id: "{" + n + "}"}; book.order.push(n); return worksheet(n); },
      getItem: worksheet,
      getActiveWorksheet() { return worksheet(book.order.includes(book.active) ? book.active : book.order[0]); },
    };
    const workbook = {
      worksheets,
      getSelectedRange() { return rangeAt(book.selection.sheet, book.selection.address); },
      comments: {add(where, text) { book.notes.push({where, text}); }},
      tables: {getItem() { throw officeError("ItemNotFound", "No tables here."); }},
    };
    book.value = (sheet, a) => { const [r, c] = parse(a); return cellValue(sheet, r, c, 0); };
    book.state = () => clone({order: book.order, sheets: book.sheets});
    window.Excel = {run: async fn => fn(context({workbook}))};
  }

  // =============================================================================================== PowerPoint
  const NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main";
  const NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main";
  const NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
  const EMU = 12700;

  function pptFake() {
    const LAYOUTS = [{id: "2147483649", name: "Title Slide", ph: [["ctrTitle", "Title 1", 60, 120, 840, 120], ["subTitle", "Subtitle 2", 120, 260, 720, 80]]},
                     {id: "2147483650", name: "Title and Content", ph: [["title", "Title 1", 48, 24, 864, 80], ["body", "Content Placeholder 2", 48, 120, 864, 380]]},
                     {id: "2147483651", name: "Title Only", ph: [["title", "Title 1", 48, 24, 864, 80]]},
                     {id: "2147483652", name: "Blank", ph: []}];
    const SIZE = {cx: 960 * EMU, cy: 540 * EMU};
    const deck = window.__fake = {slides: [], nextId: 256, size: SIZE, packages: 0};
    const para = (text, sz, bold) => `<a:p><a:r><a:rPr lang="en-US"${sz ? ` sz="${sz * 100}"` : ""}${bold ? ' b="1"' : ""}/><a:t>${esc(text)}</a:t></a:r></a:p>`;
    function spXml(id, name, ph, x, y, w, h, lines, sz) {
      const phx = ph ? `<p:nvPr><p:ph type="${ph}"${ph === "body" ? ' idx="1"' : ""}/></p:nvPr>` : "<p:nvPr/>";
      const body = lines == null ? "" : `<p:txBody><a:bodyPr/><a:lstStyle/>${(lines.length ? lines : [""]).map(t => (t === "" ? '<a:p><a:endParaRPr lang="en-US"/></a:p>' : para(t, sz))).join("")}</p:txBody>`;
      return `<p:sp><p:nvSpPr><p:cNvPr id="${id}" name="${esc(name)}"/><p:cNvSpPr${ph ? "" : ' txBox="1"'}/>${phx}</p:nvSpPr>` +
        `<p:spPr><a:xfrm><a:off x="${Math.round(x * EMU)}" y="${Math.round(y * EMU)}"/><a:ext cx="${Math.round(w * EMU)}" cy="${Math.round(h * EMU)}"/></a:xfrm></p:spPr>${body}</p:sp>`;
    }
    const sldXml = shapes => `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sld xmlns:a="${NS_A}" xmlns:r="${NS_R}" xmlns:p="${NS_P}">` +
      `<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>${shapes}</p:spTree></p:cSld>` +
      '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>';
    function fromLayout(layout, texts) {
      const shapes = layout.ph.map(([ph, name, x, y, w, h], i) => spXml(i + 2, name, ph, x, y, w, h, texts && texts[i] != null ? String(texts[i]).split("\n") : [], /title/i.test(ph) ? 40 : 24)).join("");
      return {id: String(deck.nextId++), layout: layout.id, xml: sldXml(shapes)};
    }
    deck.slides.push(fromLayout(LAYOUTS[0], ["Q3 Review", "Draft"]));
    deck.slides.push(fromLayout(LAYOUTS[1], ["Highlights", "Revenue up\nCosts flat"]));
    deck.slides.push(fromLayout(LAYOUTS[1], ["Next steps", "Hire\nShip"]));

    const parseXml = s => new DOMParser().parseFromString(s, "application/xml");
    const ser = d => new XMLSerializer().serializeToString(d);
    const findSlide = id => { const s = deck.slides.find(x => x.id === id); if (!s) throw officeError("ItemNotFound", "The slide is gone: " + id); return s; };
    const PHTYPE = {ctrTitle: "CenterTitle", title: "Title", subTitle: "Subtitle", body: "Body"};

    /** What a test reads: per slide, its layout and its shapes' text (paragraphs) and bold runs. */
    deck.read = () => deck.slides.map(s => {
      const d = parseXml(s.xml);
      const sps = Array.from(d.getElementsByTagNameNS(NS_P, "sp"));
      return {id: s.id, layout: (LAYOUTS.find(l => l.id === s.layout) || {}).name,
        shapes: sps.map(sp => ({id: sp.getElementsByTagNameNS(NS_P, "cNvPr")[0].getAttribute("id"),
          name: sp.getElementsByTagNameNS(NS_P, "cNvPr")[0].getAttribute("name"),
          ph: (sp.getElementsByTagNameNS(NS_P, "ph")[0] || {getAttribute: () => null}).getAttribute("type"),
          paras: Array.from(sp.getElementsByTagNameNS(NS_A, "p")).map(p => Array.from(p.getElementsByTagNameNS(NS_A, "t")).map(t => t.textContent).join("")),
          bold: Array.from(sp.getElementsByTagNameNS(NS_A, "rPr")).filter(r => r.getAttribute("b") === "1").length}))};
    });
    deck.text = () => deck.read().map(s => s.shapes.map(x => x.paras.join("\n")));
    /** The charts and pictures on each slide, from its own package parts (what a test checks after edit_slide_chart
        and insert_image): charts with their type, title, series and the workbook kept with them; pictures with their
        bytes. */
    deck.objects = () => deck.slides.map(s => {
      const d = parseXml(s.xml), parts = s.parts || {};
      const rel = id => { const m = new RegExp(`<Relationship\\b[^>]*\\bId="${id}"[^>]*>`).exec(s.rels || ""); const t = m && /Target="([^"]*)"/.exec(m[0]); return t ? "ppt/" + t[1].replace(/^\.\.\//, "") : ""; };
      const charts = Array.from(d.getElementsByTagNameNS(NS_P, "graphicFrame")).map(fr => {
        const nv = fr.getElementsByTagNameNS(NS_P, "cNvPr")[0];
        const c = fr.getElementsByTagNameNS("http://schemas.openxmlformats.org/drawingml/2006/chart", "chart")[0];
        const part = c ? rel(c.getAttributeNS(NS_R, "id")) : "";
        const x = parts[part] ? new TextDecoder().decode(parts[part]) : "";
        const kind = (/<c:(\w+?)Chart>/.exec(x) || [])[1] || "";
        const dir = (/<c:barDir val="(\w+)"/.exec(x) || [])[1];
        const sers = (x.match(/<c:ser>[\s\S]*?<\/c:ser>/g) || []).map(t => ({
          name: (/<c:tx>[\s\S]*?<c:v>([^<]*)<\/c:v>/.exec(t) || [])[1],
          values: ((/<c:val>[\s\S]*?<\/c:val>/.exec(t) || [""])[0].match(/<c:v>([^<]*)<\/c:v>/g) || []).map(v => Number(v.replace(/<[^>]+>/g, ""))),
          color: (/<c:spPr>[\s\S]*?srgbClr val="(\w+)"/.exec(t) || [])[1]}));
        const relsPart = part.replace(/charts\/(chart\d+\.xml)$/, "charts/_rels/$1.rels");
        const pk = parts[relsPart] ? /Target="\.\.\/([^"]*)"/.exec(new TextDecoder().decode(parts[relsPart])) : null;
        return {id: nv.getAttribute("id"), name: nv.getAttribute("name"), part, type: kind === "bar" ? (dir === "bar" ? "bar" : "column") : kind,
                title: (/<c:title>[\s\S]*?<a:t>([^<]*)<\/a:t>/.exec(x) || [])[1] || "", series: sers,
                legend: (/<c:legendPos val="(\w+)"/.exec(x) || [])[1] || "none", labels: /<c:showVal val="1"/.test(x),
                workbook: pk && parts["ppt/" + pk[1]] ? parts["ppt/" + pk[1]].length : 0};
      });
      const pics = Array.from(d.getElementsByTagNameNS(NS_P, "pic")).map(pc => {
        const nv = pc.getElementsByTagNameNS(NS_P, "cNvPr")[0];
        const b = pc.getElementsByTagNameNS(NS_A, "blip")[0];
        const media = b ? rel(b.getAttributeNS(NS_R, "embed")) : "";
        const off = pc.getElementsByTagNameNS(NS_A, "off")[0], ext = pc.getElementsByTagNameNS(NS_A, "ext")[0];
        return {id: nv.getAttribute("id"), name: nv.getAttribute("name"), media, bytes: parts[media] ? parts[media].length : 0,
                left: +off.getAttribute("x") / EMU, top: +off.getAttribute("y") / EMU, width: +ext.getAttribute("cx") / EMU, height: +ext.getAttribute("cy") / EMU};
      });
      return {charts, pics};
    });

    // The slide master and its layouts keep their shapes as plain records; Office.js reaches them through
    // ShapeCollection (addTextBox, addGeometricShape, addLine, getItem) and Shape (fill, lineFormat, textFrame).
    const font0 = size => ({name: "Calibri", size, color: "#000000", bold: false, italic: false});
    const phShape = (id, name, ph, x, y, w, h, text, size) => ({id: String(id), name, type: "Placeholder", ph, left: x, top: y, width: w, height: h,
      text, font: font0(size), fill: "none", line: "none"});
    deck.masters = [{id: "2147483648", name: "Office Theme",
      shapes: [phShape(2, "Title Placeholder 1", "Title", 48, 24, 864, 80, "Click to edit Master title style", 44),
               phShape(3, "Text Placeholder 2", "Body", 48, 120, 864, 340, "Click to edit Master text styles", 28),
               phShape(4, "Footer Placeholder 3", "Footer", 330, 500, 300, 28, "", 12)],
      layouts: LAYOUTS.map(l => ({id: l.id, name: l.name,
        shapes: l.ph.map(([ph, name, x, y, w, h], i) => phShape(i + 2, name, PHTYPE[ph] || "Body", x, y, w, h, "", /title/i.test(ph) ? 44 : 28))}))}];
    deck.nextShape = 100;
    deck.masterState = () => JSON.parse(JSON.stringify(deck.masters));
    function lookShape(list, o) {
      const font = {load() { return this; },
        get name() { return o.font.name; }, set name(v) { o.font.name = v; }, get size() { return o.font.size; }, set size(v) { o.font.size = v; },
        get color() { return o.font.color; }, set color(v) { o.font.color = v; }, get bold() { return o.font.bold; }, set bold(v) { o.font.bold = v; },
        get italic() { return o.font.italic; }, set italic(v) { o.font.italic = v; }};
      const x = {
        get id() { return o.id; }, get name() { return o.name; }, set name(v) { o.name = v; }, get type() { return o.type; },
        get left() { return o.left; }, set left(v) { o.left = v; }, get top() { return o.top; }, set top(v) { o.top = v; },
        get width() { return o.width; }, set width(v) { o.width = v; }, get height() { return o.height; }, set height(v) { o.height = v; },
        get textFrame() {
          if (o.type === "Line") throw officeError("InvalidArgument", "A line has no text frame.");
          return {textRange: {load() { return this; }, get text() { return o.text; }, set text(v) { o.text = String(v); }, font}};
        },
        get fill() {
          return {load() { return this; }, get type() { return o.fill === "none" ? "NoFill" : "Solid"; }, get foregroundColor() { return o.fill === "none" ? null : o.fill; },
                  setSolidColor(c) { if (!/^#[0-9A-F]{6}$/i.test(c)) throw officeError("InvalidArgument", "Bad colour " + c); o.fill = c.toUpperCase(); }, clear() { o.fill = "none"; }};
        },
        get lineFormat() {
          const ln = () => (o.line === "none" ? (o.line = {color: "#000000", weight: 1}) : o.line);
          return {load() { return this; }, get visible() { return o.line !== "none"; }, set visible(v) { if (!v) o.line = "none"; else ln(); },
                  get color() { return o.line === "none" ? null : o.line.color; }, set color(v) { ln().color = String(v).toUpperCase(); },
                  get weight() { return o.line === "none" ? null : o.line.weight; }, set weight(v) { ln().weight = v; }};
        },
        get placeholderFormat() { return {load() { return this; }, type: o.ph || null}; },
        delete() { list.splice(list.indexOf(o), 1); },
        load() { return this; },
      };
      return x;
    }
    function lookShapes(holder) {
      const list = holder.shapes;
      const add = (type, b, extra) => { const o = Object.assign({id: String(deck.nextShape++), name: `${type} ${deck.nextShape - 1}`, type, ph: null, left: b.left, top: b.top,
        width: b.width, height: b.height, text: "", font: font0(18), fill: "none", line: "none"}, extra); list.push(o); return lookShape(list, o); };
      return {load() { return this; }, get items() { return list.map(o => lookShape(list, o)); },
        getItem(id) { const o = list.find(z => z.id === id); if (!o) throw officeError("ItemNotFound", "No shape " + id); return lookShape(list, o); },
        addTextBox(text, b) { return add("TextBox", b, {text: String(text)}); },
        addGeometricShape(g, b) { if (!["Rectangle", "RoundRectangle", "Ellipse"].includes(g)) throw officeError("InvalidArgument", "Unknown geometry " + g); return add("GeometricShape", b, {geometry: g, fill: "#4472C4"}); },
        addLine(t, b) { return add("Line", b, {line: {color: "#000000", weight: 1}, text: null}); }};
    }

    function shapeProxy(slide, el, ctx) {
      const nv = el.getElementsByTagNameNS(NS_P, "cNvPr")[0];
      const ph = el.getElementsByTagNameNS(NS_P, "ph")[0];
      const off = el.getElementsByTagNameNS(NS_A, "off")[0], ext = el.getElementsByTagNameNS(NS_A, "ext")[0];
      const id = nv.getAttribute("id");
      const tx = () => el.getElementsByTagNameNS(NS_P, "txBody")[0];
      const commit = () => { slide.xml = ser(el.ownerDocument); };
      return {
        id, name: nv.getAttribute("name"), type: ph ? "Placeholder" : (el.getElementsByTagNameNS(NS_P, "cNvSpPr")[0].getAttribute("txBox") ? "TextBox" : "GeometricShape"),
        left: off ? +off.getAttribute("x") / EMU : 0, top: off ? +off.getAttribute("y") / EMU : 0,
        width: ext ? +ext.getAttribute("cx") / EMU : 0, height: ext ? +ext.getAttribute("cy") / EMU : 0,
        get placeholderFormat() { return {type: ph ? (PHTYPE[ph.getAttribute("type")] || "Body") : null, load() { return this; }}; },
        get textFrame() {
          return {textRange: {
            load() { if (!tx()) ctx.fail(officeError("InvalidArgument", "This shape has no text.")); return this; },
            get text() { const t = tx(); return t ? Array.from(t.getElementsByTagNameNS(NS_A, "p")).map(p => Array.from(p.getElementsByTagNameNS(NS_A, "t")).map(x => x.textContent).join("")).join("\n") : ""; },
            set text(v) {
              const t = tx();
              const sz = (t && t.getElementsByTagNameNS(NS_A, "rPr")[0] || {getAttribute: () => null}).getAttribute("sz");
              for (const p of Array.from(t.getElementsByTagNameNS(NS_A, "p"))) t.removeChild(p);
              for (const line of String(v).split(/\r?\n|\r|\v/)) {
                const frag = parseXml(`<w xmlns:a="${NS_A}">${para(line, sz ? sz / 100 : 0)}</w>`).documentElement.firstChild;
                t.appendChild(el.ownerDocument.importNode(frag, true));
              }
              commit();
            },
            get font() { const r = tx() && tx().getElementsByTagNameNS(NS_A, "rPr")[0]; const sz = r && r.getAttribute("sz"); return {size: sz ? sz / 100 : (ph && /itle/.test(ph.getAttribute("type")) ? 44 : 18)}; },
          }};
        },
      };
    }
    function slideProxy(s, ctx) {
      const doc = () => parseXml(s.xml);
      return {
        get id() { return s.id; },
        get layout() { return {name: (LAYOUTS.find(l => l.id === s.layout) || {name: "Custom"}).name, load() { return this; }}; },
        get shapes() {
          const d = doc();
          const items = Array.from(d.getElementsByTagNameNS(NS_P, "sp")).map(el => shapeProxy(s, el, ctx));
          return {load() { return this; }, items,
            addTextBox(text, o) {
              const ids = items.map(x => +x.id).concat([1]);
              const frag = parseXml(`<w xmlns:a="${NS_A}" xmlns:p="${NS_P}">${spXml(Math.max(...ids) + 1, "TextBox " + (Math.max(...ids) + 1), null, o.left, o.top, o.width, o.height, String(text).split("\n"), 18)}</w>`).documentElement.firstChild;
              d.getElementsByTagNameNS(NS_P, "spTree")[0].appendChild(d.importNode(frag, true));
              s.xml = ser(d);
            }};
        },
        exportAsBase64() {
          const out = {value: null};
          ctx.later((async () => {
            const z = new window.JSZip();
            z.file("[Content_Types].xml", s.ct || '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>');
            for (const [p, bytes] of Object.entries(s.parts || {})) z.file(p, bytes);
            z.file("ppt/presentation.xml", `<p:presentation xmlns:p="${NS_P}"><p:sldSz cx="${deck.size.cx}" cy="${deck.size.cy}"/></p:presentation>`);
            z.file("ppt/slides/slide1.xml", s.xml);
            z.file("ppt/slides/_rels/slide1.xml.rels", s.rels || `<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout${s.layout}.xml"/></Relationships>`);
            out.value = await z.generateAsync({type: "base64"});
            deck.packages++;
          })());
          return out;
        },
        getImageAsBase64(o) {
          const w = (o && o.width) || 960, texts = Array.from(parseXml(s.xml).getElementsByTagNameNS(NS_A, "t")).map(t => t.textContent);
          return {value: picture(w, Math.round(w * 9 / 16), texts)};
        },
        delete() { deck.slides.splice(deck.slides.indexOf(s), 1); },
        moveTo(i) { deck.slides.splice(deck.slides.indexOf(s), 1); deck.slides.splice(Math.max(0, Math.min(i, deck.slides.length)), 0, s); },
        load() { return this; },
      };
    }
    function presentation(ctx) {
      const slides = {
        load() { return slides; },
        get items() { return deck.slides.map(s => slideProxy(s, ctx)); },
        getItem(id) { return slideProxy(findSlide(id), ctx); },
        add(o) {
          const layout = (o && LAYOUTS.find(l => l.id === o.layoutId)) || LAYOUTS[1];
          deck.slides.push(fromLayout(layout));
        },
      };
      return {
        slides,
        slideMasters: {load() { return this; }, get items() {
          return deck.masters.map(m => ({id: m.id, name: m.name, get shapes() { return lookShapes(m); }, load() { return this; },
            get layouts() { return {load() { return this; }, items: m.layouts.map(l => ({id: l.id, name: l.name, get shapes() { return lookShapes(l); }, load() { return this; }}))}; }}));
        }},
        getSelectedSlides() { return {load() { return this; }, items: deck.slides.slice(0, 1).map(s => slideProxy(s, ctx))}; },
        insertSlidesFromBase64(b64, o) {
          ctx.later((async () => {
            const z = await window.JSZip.loadAsync(b64, {base64: true});
            const path = Object.keys(z.files).filter(p => /^ppt\/slides\/slide\d+\.xml$/.test(p)).sort()[0];
            const xml = await z.file(path).async("string");
            const bad = parseXml(xml).getElementsByTagName("parsererror")[0];
            if (bad) throw officeError("InvalidArgument", "The slide package is damaged.");
            const relsF = z.file(path.replace(/slides\/(slide\d+\.xml)$/, "slides/_rels/$1.rels"));
            const rels = relsF ? await relsF.async("string") : "";
            const lay = /slideLayout(\d+)\.xml/.exec(rels);
            // the slide's other parts (charts, their workbooks, pictures) come with it, as PowerPoint takes them in:
            // a relationship to a part the package lacks, or a part with no content type, is a damaged package
            const ctF = z.file("[Content_Types].xml");
            const ct = ctF ? await ctF.async("string") : "";
            const parts = {};
            for (const p of Object.keys(z.files)) {
              if (z.files[p].dir || p === path || p === "[Content_Types].xml" || p === "ppt/presentation.xml" || /^ppt\/slides\/_rels\//.test(p)) continue;
              parts[p] = await z.file(p).async("uint8array");
            }
            const typed = p => new RegExp(`PartName="/${p.replace(/[.[\]]/g, "\\$&")}"`).test(ct) || new RegExp(`Extension="${p.split(".").pop()}"`, "i").test(ct) || /\.(rels|xml)$/.test(p) && !/^ppt\/charts\/chart\d+\.xml$/.test(p);
            const check = (relsText, from) => {
              for (const m of relsText.match(/<Relationship\b[^>]*>/g) || []) {
                if (/TargetMode="External"/.test(m) || /slideLayout/.test(m)) continue;
                const t = /Target="([^"]*)"/.exec(m)[1];
                const dir = from.split("/").slice(0, -1);
                for (const x of t.split("/")) { if (x === "..") dir.pop(); else dir.push(x); }
                const target = dir.join("/");
                if (!parts[target]) throw officeError("InvalidArgument", `The slide package is damaged: ${target} is missing.`);
                if (!typed(target)) throw officeError("InvalidArgument", `The slide package is damaged: ${target} has no content type.`);
              }
            };
            check(rels, path);
            for (const p of Object.keys(parts)) if (/\/_rels\/.+\.rels$/.test(p)) check(new TextDecoder().decode(parts[p]), p.replace(/_rels\/(.+)\.rels$/, "$1"));
            const s = {id: String(deck.nextId++), layout: lay ? lay[1] : LAYOUTS[1].id, xml, rels, parts, ct};
            const at = o && o.targetSlideId ? deck.slides.indexOf(findSlide(o.targetSlideId)) + 1 : 0;
            deck.slides.splice(at, 0, s);
          })());
        },
      };
    }
    deck.state = () => deck.read().map(s => ({layout: s.layout, shapes: s.shapes.map(x => ({ph: x.ph, paras: x.paras, bold: x.bold}))}));
    deck.original = deck.state();
    window.PowerPoint = {run: async fn => { const c = context({}); c.presentation = presentation(c); return fn(c); }};
  }

  // =============================================================================================== Word
  const NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
  function wordFake() {
    const P = (text, style, list) => ({text, style: style || "Normal", list: !!list});
    const doc = window.__fake = {
      paras: [P("Project Plan", "Title"), P("Goals", "Heading 1"), P("We will ship teh app in Q3.", "Normal"),
              P("Budget is TBD.", "Normal"), P("Risks", "Heading 1"), P("None known.", "Normal")],
      tracking: "Off", revisions: 0, comments: [], nextComment: 1, selection: null,
    };
    const touched = () => { if (doc.tracking !== "Off") doc.revisions++; };
    const STYLE_ID = {"Heading 1": "Heading1", "Heading 2": "Heading2", "Heading 3": "Heading3", "List Paragraph": "ListParagraph"};
    const STYLE_NAME = Object.fromEntries(Object.entries(STYLE_ID).map(([k, v]) => [v, k]));
    const idx = rec => { const i = doc.paras.indexOf(rec); if (i < 0) throw officeError("ItemNotFound", "The paragraph is gone."); return i; };
    const picXml = p => (p.pic ? `<w:r><w:drawing bytes="${p.pic.bytes}" width="${p.pic.width}" height="${p.pic.height}" alt="${esc(p.pic.alt || "")}"/></w:r>` : "");
    const pXml = p => `<w:p><w:pPr>${p.style !== "Normal" ? `<w:pStyle w:val="${STYLE_ID[p.style] || p.style}"/>` : ""}${p.list ? '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>' : ""}</w:pPr>${picXml(p)}<w:r><w:t xml:space="preserve">${esc(p.text)}</w:t></w:r></w:p>`;
    const pkg = list => `<pkg:package xmlns:pkg="http://schemas.microsoft.com/office/2006/xmlPackage"><pkg:part pkg:name="/word/document.xml"><pkg:xmlData><w:document xmlns:w="${NS_W}"><w:body>${list.map(pXml).join("")}<w:sectPr/></w:body></w:document></pkg:xmlData></pkg:part></pkg:package>`;
    function fromOoxml(xml) {
      const d = new DOMParser().parseFromString(xml, "application/xml");
      if (d.getElementsByTagName("parsererror")[0]) throw officeError("InvalidArgument", "The OOXML is not valid.");
      return Array.from(d.getElementsByTagNameNS(NS_W, "p")).map(p => {
        const st = p.getElementsByTagNameNS(NS_W, "pStyle")[0];
        const id = st ? st.getAttributeNS(NS_W, "val") || st.getAttribute("w:val") : "";
        const rec = P(Array.from(p.getElementsByTagNameNS(NS_W, "t")).map(t => t.textContent).join(""), id ? (STYLE_NAME[id] || id) : "Normal",
                      p.getElementsByTagNameNS(NS_W, "numPr").length > 0 || id === "ListParagraph");
        const dr = p.getElementsByTagNameNS(NS_W, "drawing")[0];
        if (dr && dr.getAttribute("bytes")) rec.pic = {bytes: +dr.getAttribute("bytes"), width: +dr.getAttribute("width"), height: +dr.getAttribute("height"), alt: dr.getAttribute("alt") || ""};
        return rec;
      });
    }
    function fromHtml(html) {
      const d = new DOMParser().parseFromString(`<body>${html}</body>`, "text/html");
      const out = [];
      const walk = n => {
        for (const el of Array.from(n.children)) {
          const tag = el.tagName.toLowerCase();
          if (/^h[1-6]$/.test(tag)) out.push(P(el.textContent.trim(), "Heading " + tag[1]));
          else if (tag === "li") out.push(P(el.textContent.trim(), "List Paragraph", true));
          else if (tag === "ul" || tag === "ol" || tag === "div" || tag === "table" || tag === "tbody" || tag === "tr") walk(el);
          else if (tag === "td" || tag === "th" || tag === "p" || tag === "blockquote" || tag === "pre") out.push(P(el.textContent.trim(), "Normal"));
        }
      };
      walk(d.body);
      if (!out.length && d.body.textContent.trim()) out.push(P(d.body.textContent.trim(), "Normal"));
      return out;
    }
    /** Put parsed paragraphs at a paragraph: Replace takes its place, Before and After go next to it. */
    function place(rec, recs, loc) {
      touched();
      if (!recs.length) return rec;
      const i = idx(rec);
      if (loc === "Replace") { doc.paras.splice(i, 1, ...recs); return recs[0]; }
      doc.paras.splice(loc === "Before" || loc === "Start" ? i : i + 1, 0, ...recs);
      return recs[0];
    }
    function searchIn(recs, find, o) {
      const items = [];
      const flags = o && o.matchCase ? "g" : "gi";
      const word = o && o.matchWholeWord;
      const re = new RegExp((word ? "\\b" : "") + find.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + (word ? "\\b" : ""), flags);
      for (const rec of recs) {
        rec.shift = 0;
        let m;
        while ((m = re.exec(rec.text))) items.push(textRange(rec, m.index, m[0].length));
      }
      return {load() { return this; }, items};
    }
    function textRange(rec, at, len) {
      return {
        get text() { return rec.text.substr(at + rec.shift, len); },
        load() { return this; },
        insertText(t, loc) {
          if (loc !== "Replace") throw officeError("NotImplemented", "Only Replace here.");
          const s = at + rec.shift;
          rec.text = rec.text.slice(0, s) + t + rec.text.slice(s + len);
          rec.shift += t.length - len;
          touched();
        },
        insertComment(text) { return addComment(rec, rec.text.substr(at + rec.shift, len), text); },
      };
    }
    function addComment(rec, quote, text) {
      const c = {id: "c" + doc.nextComment++, content: text, rec, quote};
      doc.comments.push(c);
      return {get id() { return c.id; }, load() { return this; }};
    }
    function rangeOf(recs) {
      const r = {
        recs,
        load() { return r; },
        get text() { return recs.map(x => x.text).join("\n"); },
        get paragraphs() { return {load() { return this; }, items: recs.map(para)}; },
        expandTo(o) { const a = Math.min(idx(recs[0]), idx(o.recs[0])), b = Math.max(idx(recs[recs.length - 1]), idx(o.recs[o.recs.length - 1])); return rangeOf(doc.paras.slice(a, b + 1)); },
        getRange(where) { return rangeOf(where === "End" ? recs.slice(-1) : recs.slice(0, 1)); },
        getOoxml() { return {value: pkg(recs)}; },
        insertComment(text) { return addComment(recs[0], recs.map(x => x.text).join("\n"), text); },
        insertHtml(html, loc) { const got = fromHtml(html); if (loc === "Replace") { const i = idx(recs[0]); doc.paras.splice(i, recs.length, ...got); touched(); } else place(loc === "Before" || loc === "Start" ? recs[0] : recs[recs.length - 1], got, loc); },
        search(find, o) { return searchIn(recs, find, o); },
      };
      return r;
    }
    function para(rec) {
      return {
        get text() { return rec.text; },
        get style() { return rec.style; }, set style(v) { rec.style = v; rec.list = v === "List Paragraph"; touched(); },
        set styleBuiltIn(v) { rec.style = {Normal: "Normal", Heading1: "Heading 1", Heading2: "Heading 2", Title: "Title"}[v] || v; rec.list = false; },
        get tableNestingLevel() { return 0; },
        get isListItem() { return rec.list; },
        get outlineLevel() { const m = /^Heading (\d)/.exec(rec.style); return m ? +m[1] : 10; },
        insertText(t, loc) { touched(); if (loc === "Replace") rec.text = t; else if (loc === "Start") rec.text = t + rec.text; else rec.text += t; return rangeOf([rec]); },
        insertParagraph(t, loc) { return para(place(rec, [P(t, rec.style, rec.list)], loc)); },     // the new one takes this one's style, as Word does
        insertInlinePictureFromBase64(b64, loc) {
          if (!/^(iVBORw0KGgo|\/9j\/)/.test(String(b64))) throw officeError("InvalidArgument", "The picture is not a PNG or JPEG.");
          if (loc !== "Start" && loc !== "End" && loc !== "Replace") throw officeError("InvalidArgument", "Start, End or Replace.");
          touched();
          const pic = rec.pic = {bytes: atob(b64).length, width: 100, height: 100, alt: ""};
          return {set width(v) { pic.width = v; }, set height(v) { pic.height = v; }, set altTextDescription(v) { pic.alt = v; }, load() { return this; }};
        },
        insertHtml(html, loc) { return place(rec, fromHtml(html), loc); },
        insertOoxml(xml, loc) { return place(rec, fromOoxml(xml), loc); },
        delete() { touched(); doc.paras.splice(idx(rec), 1); },
        getRange() { return rangeOf([rec]); },
        search(find, o) { return searchIn([rec], find, o); },
        load() { return this; },
      };
    }
    const body = {
      load() { return body; },
      get text() { return doc.paras.map(p => p.text).join("\n"); },
      get paragraphs() { return {load() { return this; }, items: doc.paras.map(para)}; },
      getOoxml() { return {value: pkg(doc.paras)}; },
      insertOoxml(xml, loc) { const got = fromOoxml(xml); if (loc === "Replace") { doc.paras = got.length ? got : [P("", "Normal")]; touched(); } else place(loc === "Start" ? doc.paras[0] : doc.paras[doc.paras.length - 1], got, loc === "Start" ? "Before" : "After"); },
      search(find, o) { return searchIn(doc.paras, find, o); },
      getRange(where) { return rangeOf(where === "End" ? doc.paras.slice(-1) : doc.paras.slice(0, 1)); },
      getComments() { return {load() { return this; }, items: doc.comments.map(c => ({get id() { return c.id; }, get content() { return c.content; }, delete() { doc.comments.splice(doc.comments.indexOf(c), 1); }}))}; },
    };
    const document_ = {
      body,
      load() { return document_; },
      get changeTrackingMode() { return doc.tracking; }, set changeTrackingMode(v) { doc.tracking = v; },
      sections: {load() { return this; }, items: [{}]},
      getSelection() {
        const sel = doc.selection;
        if (!sel) return Object.defineProperty(rangeOf(doc.paras.slice(0, 1)), "text", {get: () => ""});
        return rangeOf(doc.paras.filter(p => p.text.includes(sel)));
      },
    };
    doc.state = () => ({paras: doc.paras.map(p => [p.style, p.text, p.list]), tracking: doc.tracking, comments: doc.comments.map(c => [c.content, c.quote])});
    doc.original = doc.state();
    window.Word = {run: async fn => fn(context({document: document_}))};
  }

  if (host === "Excel") excelFake();
  if (host === "PowerPoint") pptFake();
  if (host === "Word") wordFake();

  window.Office = {
    HostType: {}, CoercionType: {Text: "text"}, FileType: {Pdf: "pdf", Compressed: "compressed"}, AsyncResultStatus: {Succeeded: "succeeded"}, EventType: {DocumentSelectionChanged: "sel"},
    onReady(cb) { setTimeout(() => cb({host}), 0); return Promise.resolve({host}); },
    context: {requirements: {isSetSupported: (set, v) => !!API[set] && atLeast(API[set], v || "1.1")},
      document: {addHandlerAsync() {}, getSelectedDataAsync(t, cb) { cb({status: "succeeded", value: ""}); },
        setSelectedDataAsync(text, o, cb) { cb({status: "succeeded"}); },
        url: host === "Excel" ? "https://example.sharepoint.com/Shared%20Documents/Q1%20sales.xlsx" : undefined,
        getFileAsync(type, o, cb) {
          if (host !== "Word" || type !== "pdf") { cb({status: "failed", error: {message: "Not supported here"}}); return; }
          const bytes = pdfBytes(window.__fake.paras.map(p => p.text));
          const size = (o && o.sliceSize) || 4194304, n = Math.ceil(bytes.length / size);
          window.__fake.exports = (window.__fake.exports || 0) + 1;
          cb({status: "succeeded", value: {size: bytes.length, sliceCount: n, closed: false,
            getSliceAsync(i, done) { done({status: "succeeded", value: {index: i, data: Array.from(bytes.slice(i * size, (i + 1) * size)), size: Math.min(size, bytes.length - i * size)}}); },
            closeAsync(done) { this.closed = true; if (done) done({status: "succeeded"}); }}});
        }}},
  };
})();
