"""Small shared pieces: the list entry, calendar files, zips, notes, and the frame of a web page."""
import datetime as dt
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .kit import LOOK, when


@dataclass
class Item:
    name: str
    date: str
    title: str
    make: Callable
    pages: int = 0      # how many page pictures a main file gets; 0 means not a main file, one picture

    @property
    def at(self):
        return when(self.date)


def md(path, text):
    Path(path).write_text(text, encoding="utf-8")


def ics(path, events):
    """London local time written as UTC: every event here is in winter, when they are the same."""
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Harlow & Reed//Calendar//EN", "CALSCALE:GREGORIAN"]
    esc = lambda s: s.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")
    for i, (name, start, mins, where, note) in enumerate(events):
        s = when(start)
        out += ["BEGIN:VEVENT", f"UID:{Path(path).stem.lower().replace(' ', '-')}-{i + 1}@harlowreed.example", "DTSTAMP:20261201T090000Z",
                f"DTSTART:{s:%Y%m%dT%H%M%SZ}", f"DTEND:{s + dt.timedelta(minutes=mins):%Y%m%dT%H%M%SZ}", f"SUMMARY:{esc(name)}",
                f"LOCATION:{esc(where)}", f"DESCRIPTION:{esc(note)}", "END:VEVENT"]
    Path(path).write_text("\r\n".join(out + ["END:VCALENDAR", ""]), encoding="utf-8", newline="")


def make_zip(path, names, at):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            f = Path(path).parent / n
            t = dt.datetime.fromtimestamp(os.path.getmtime(f))
            z.writestr(zipfile.ZipInfo(n, t.timetuple()[:6]), f.read_bytes(), zipfile.ZIP_DEFLATED)


BASE = """*{box-sizing:border-box}body{margin:0;font:15px/1.5 Calibri,Carlito,"Segoe UI",sans-serif;color:#22272E;background:#fff}
.page{max-width:1160px;margin:0 auto;padding:38px 44px 48px}h1{font:500 34px/1.15 Cambria,Caladea,serif;color:#INK;margin:0}h2{font:600 17px/1.3 Calibri,Carlito,sans-serif;margin:0 0 12px;color:#INK}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:24px}header p{margin:4px 0 0;color:#5B6470;font-size:16px}
table{border-collapse:collapse;width:100%}th{text-align:left;font-weight:600;color:#5B6470;border-bottom:1.5px solid #INK;padding:7px 10px 7px 0}td{border-bottom:1px solid #E3E7EB;padding:8px 10px 8px 0}.n{text-align:right;padding-right:26px}
.seg{display:flex;border:1px solid #C3CAD2;border-radius:8px;overflow:hidden}.seg button{font:inherit;border:0;background:#fff;color:#22272E;padding:8px 16px;cursor:pointer;border-left:1px solid #E3E7EB}.seg button:first-child{border:0}.seg .on{background:#MAIN;color:#fff}
button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #SOFT;outline-offset:2px}
.st{display:inline-block;padding:1px 10px;border-radius:10px;font-size:13.5px;background:#EEF1F4}.sL,.sS{background:#DDF0E6;color:#12543C}.sI{background:#E3ECF8;color:#1D4372}.sT,.sO{background:#EEF1F4;color:#4A525C}.sA{background:#FBE9DD;color:#8A3A12}"""


def web(path, title, look, body, css="", js=""):
    c = LOOK[look]
    base = BASE.replace("#INK", "#" + c["ink"]).replace("#MAIN", "#" + c["main"]).replace("#SOFT", "#" + c["soft"])
    Path(path).write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>{base}
{css}</style></head><body><div class="page">
{body}
</div>{f'<script>{js}</script>' if js else ''}</body></html>
""", encoding="utf-8")
