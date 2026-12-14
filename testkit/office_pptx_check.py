"""The panel's chart and picture edits on a real deck: builds a .pptx with python-pptx, runs the panel's own tools.js
(edit_slide_chart for every chart type, an update, insert_image) in Chromium against a stand-in PowerPoint whose slide
export is that whole deck, then opens the result with python-pptx and openpyxl and, with --render, draws it with
LibreOffice. The stand-in Office in office_live.js keeps parts as the panel writes them; this checks that another
OOXML reader takes them.

    python testkit/office_pptx_check.py [--render OUT.png]
"""
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

OFFICE = Path(__file__).resolve().parents[1] / "app" / "meshpool_harness" / "office"

JS = r"""
const {chromium} = require("playwright");
const fs = require("fs");
const [office, base, pic, out] = process.argv.slice(2);
(async () => {
  const b = await chromium.launch(); const page = await b.newPage();
  await page.setContent("<html><body></body></html>");
  await page.addScriptTag({content: fs.readFileSync(office + "/jszip.min.js", "utf8")});
  await page.evaluate(b64 => {
    window.Office = {context: {requirements: {isSetSupported: () => true}}};
    const deck = window.__deck = {slides: [{id: "256", b64}], next: 257};
    const ctx = () => { const later = []; return {sync: async () => { while (later.length) await later.shift(); }, presentation: {
      get slides() { return {load() { return this; }, get items() { return deck.slides.map(s => ({id: s.id, exportAsBase64() { return {value: s.b64}; },
        delete() { deck.slides.splice(deck.slides.indexOf(s), 1); }, moveTo() {}})); }}; },
      insertSlidesFromBase64(b) { later.push((async () => { await JSZip.loadAsync(b, {base64: true}); deck.slides.unshift({id: String(deck.next++), b64: b}); })()); }}}; };
    window.PowerPoint = {run: fn => fn(ctx())};
  }, fs.readFileSync(base).toString("base64"));
  await page.addScriptTag({content: fs.readFileSync(office + "/tools.js", "utf8")});
  const res = await page.evaluate(async png => {
    const run = (t, a) => MPTools.run("PowerPoint", t, Object.assign({slide_index: 0}, a)).then(r => r.result);
    const cats = ["North", "South", "East", "West"], sers = [{name: "2024", values: [30, 20, 25, 25], color: "#1F4E79"}, {name: "2025", values: [35, 22, 28, 30]}];
    const kinds = [["bar", true], ["line", false], ["pie", false], ["doughnut", false], ["area", true], ["column", false]];
    const made = [];
    for (const [i, [t, st]] of kinds.entries())
      made.push(await run("edit_slide_chart", {operation: "create", chart_type: t, stacked: st, title: t, categories: cats, series: sers,
        data_labels: t === "pie", left: 20 + 310 * (i % 3), top: 110 + 210 * Math.floor(i / 3), width: 300, height: 200}));
    await run("edit_slide_chart", {operation: "update", shape_id: made[5].created, title: "column updated", legend: "bottom",
      series: sers.concat([{name: "2026", values: [40, 25, 30, 33], color: "#C00000"}])});
    const p = await run("insert_image", {path: "pic.png", image: {b64: png, mime: "image/png", w: 64, h: 32}, left: 860, top: 20, width: 80});
    return {read: (await run("read_slide_charts", {})).charts, pic: p, b64: __deck.slides[0].b64};
  }, fs.readFileSync(pic).toString("base64"));
  fs.writeFileSync(out, Buffer.from(res.b64, "base64"));
  delete res.b64;
  console.log(JSON.stringify(res));
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


def main() -> int:
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Pt
    import openpyxl
    render = sys.argv[sys.argv.index("--render") + 1] if "--render" in sys.argv else ""
    d = Path(tempfile.mkdtemp(prefix="mp_pptx_"))
    p = Presentation()
    p.slide_width, p.slide_height = Pt(960), Pt(540)
    p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = "Charts"
    p.save(d / "base.pptx")
    Image.new("RGB", (64, 32), (192, 0, 0)).save(d / "pic.png")
    (d / "run.js").write_text(JS)
    npm = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
    r = subprocess.run(["node", str(d / "run.js"), str(OFFICE), str(d / "base.pptx"), str(d / "pic.png"), str(d / "out.pptx")],
                       capture_output=True, text=True, timeout=120, env={**__import__("os").environ, "NODE_PATH": npm})
    if r.returncode:
        print(r.stderr)
        return 1
    panel = json.loads(r.stdout)
    fails = []
    deck = Presentation(d / "out.pptx")
    charts = [sh for sh in deck.slides[0].shapes if sh.has_chart]
    pics = [sh for sh in deck.slides[0].shapes if sh.shape_type == 13]
    want = ["BAR_STACKED", "LINE", "PIE", "DOUGHNUT", "AREA_STACKED", "COLUMN_CLUSTERED"]
    got = [str(sh.chart.chart_type).split(" ")[0] for sh in charts]
    if got != want:
        fails.append(f"chart types {got}")
    last = charts[-1].chart if charts else None
    if last is not None:
        vals = [list(s.values) for s in last.plots[0].series]
        book = openpyxl.load_workbook(io.BytesIO(last.part.chart_workbook.xlsx_part.blob)).active
        rows = [[c.value for c in row] for row in book.iter_rows()]
        if last.chart_title.text_frame.text != "column updated" or len(vals) != 3 or vals[2] != [40, 25, 30, 33]:
            fails.append(f"updated chart {last.chart_title.text_frame.text} {vals}")
        if rows[0] != [None, "2024", "2025", "2026"] or rows[4] != ["West", 25, 30, 33]:
            fails.append(f"embedded workbook {rows}")
    if len(pics) != 1 or (round(pics[0].width.pt), round(pics[0].height.pt)) != (80, 40):
        fails.append(f"picture {[(s.width.pt, s.height.pt) for s in pics]}")
    if [c["chart_type"] for c in panel["read"]] != ["bar", "line", "pie", "doughnut", "area", "column"]:
        fails.append(f"read_slide_charts {[c['chart_type'] for c in panel['read']]}")
    if render and shutil.which("soffice"):
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(d), str(d / "out.pptx")],
                       capture_output=True, timeout=180)
        import pypdfium2
        pypdfium2.PdfDocument(str(d / "out.pdf"))[0].render(scale=1).to_pil().save(render)
        print("rendered", render)
    print("\n".join(["FAIL " + f for f in fails]) or "all passed: 6 chart types, an update and a picture read back from a real deck")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
