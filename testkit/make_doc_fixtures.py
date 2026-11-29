"""The document and OCR files the smoke runs read (packaging/mac/test.sh, testkit/JOURNEYS.md): report.pdf (a text
PDF, two pages), model.pbix (a Power BI report layout and data model), scan.pdf (a scanned page: a picture, no text
layer) and ru.png (a picture of Russian text). The 0.0.21 run had none of them (B10), so each read printed "not found"
and nothing failed. Usage: python testkit/make_doc_fixtures.py DIR   (scan.pdf and ru.png need Pillow)"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path


def _pdf(path: Path, pages: list[list[str]]) -> None:
    """A small, valid PDF with one Helvetica text block per page, written by hand (no library needed)."""
    objs: list[bytes] = []
    kids = []
    font_id = 3 + 2 * len(pages)
    for i, lines in enumerate(pages):
        page_id, content_id = 3 + 2 * i, 4 + 2 * i
        kids.append(f"{page_id} 0 R")
        text = "BT /F1 14 Tf 72 740 Td 18 TL " + " ".join(
            "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for ln in lines) + " ET"
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode())
        objs.append(f"<< /Length {len(text)} >>\nstream\n{text}\nendstream".encode())
    body = [b"<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode(), *objs,
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for n, b in enumerate(body, 1):
        offs.append(len(out))
        out += f"{n} 0 obj\n".encode() + b + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(body) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(body) + 1} /Root 1 0 R /Info << /Title (Quarterly report) >> >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def _pbix(path: Path) -> None:
    visual = {"singleVisual": {"visualType": "clusteredColumnChart",
                               "projections": {"Category": [{"queryRef": "Sales.Region"}],
                                               "Y": [{"queryRef": "Sum(Sales.Amount)"}]},
                               "vcObjects": {"title": [{"properties": {"text": {"expr": {"Literal": {
                                   "Value": "'Sales by region'"}}}}}]}}}
    layout = {"sections": [{"name": "s1", "displayName": "Sales overview",
                            "visualContainers": [{"config": json.dumps(visual)}]}]}
    model = {"model": {"tables": [{"name": "Sales", "columns": [{"name": "Region"}, {"name": "Amount"}, {"name": "Date"}],
                                   "measures": [{"name": "Total sales", "expression": "SUM(Sales[Amount])"}]},
                                  {"name": "Calendar", "columns": [{"name": "Date"}, {"name": "Month"}]}],
                       "relationships": [{"fromTable": "Sales", "fromColumn": "Date", "toTable": "Calendar",
                                          "toColumn": "Date"}]}}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Version", "1.28".encode("utf-16-le"))
        z.writestr("Report/Layout", json.dumps(layout).encode("utf-16-le"))
        z.writestr("DataModelSchema", json.dumps(model).encode("utf-16-le"))


def _font(size: int):
    from PIL import ImageFont
    for f in ("/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial Unicode.ttf",
              "/System/Library/Fonts/Helvetica.ttc", "C:/Windows/Fonts/arial.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)        # Pillow 10.1 and later
    except TypeError:
        return ImageFont.load_default()


def _picture(lines: list[str], size=(1240, 600)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    f = _font(40)
    for i, ln in enumerate(lines):
        d.text((60, 60 + 64 * i), ln, fill="black", font=f)
    return im


def main(d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    _pdf(d / "report.pdf", [["Quarterly report", "Revenue grew 12 percent to 4.2 million.", "Costs held flat."],
                            ["Next steps", "Open two new regions in the spring."]])
    _pbix(d / "model.pbix")
    try:
        _picture(["Invoice 2041", "Total due: 1,250.00 EUR", "Due date: 15 March 2026"]).save(d / "scan.pdf", "PDF")
        _picture(["Привет, мир!", "Счёт номер 2041", "Итого: 1250 рублей"]).save(d / "ru.png")
    except ImportError:
        print("Pillow is missing: scan.pdf and ru.png were not made.", file=sys.stderr)
    print("Made:", ", ".join(sorted(p.name for p in d.iterdir() if p.name in
                                    ("report.pdf", "model.pbix", "scan.pdf", "ru.png"))))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python make_doc_fixtures.py DIR")
    main(Path(sys.argv[1]))
