"""Known primary sources, read directly with no search: a science topic goes to the agencies that publish it, a listed company
to its own investor pages and filings (resolved once, then remembered). Search is the fallback, not the way in."""
from __future__ import annotations

import json
import re
from pathlib import Path

TOPICS: list[tuple[str, list[str]]] = [
    (r"(?i)water cycle|hydrolog|evaporat|precipitation|groundwater|aquifer|freshwater|runoff|residence time",
     ["https://www.usgs.gov/water-science-school/science/water-cycle",
      "https://www.usgs.gov/water-science-school/science/how-much-water-there-earth",
      "https://www.usgs.gov/water-science-school/science/where-earths-water",
      "https://water.usgs.gov/edu/gallery/watercyclekids/earth-water-distribution.html",
      "https://www.usgs.gov/water-science-school/science/groundwater-storage",
      "https://www.noaa.gov/education/resource-collections/freshwater/water-cycle",
      "https://gpm.nasa.gov/education/water-cycle",
      "https://scied.ucar.edu/learning-zone/climate-change-impacts/water-cycle-climate-change"]),
    (r"(?i)climate|warming|greenhouse|co2|carbon dioxide|sea level",
     ["https://www.ipcc.ch/report/ar6/wg1/",
      "https://www.noaa.gov/education/resource-collections/climate",
      "https://climate.nasa.gov/vital-signs/global-temperature/"]),
]


def urls_for(text: str, limit: int = 8) -> list[str]:
    out: list[str] = []
    for pat, urls in TOPICS:
        if re.search(pat, text or ""):
            out += [u for u in urls if u not in out]
    return out[:limit]


def ir_registry(path: str | Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def remember_ir(path: str | Path, company: str, urls: list[str]) -> None:
    p = Path(path)
    reg = ir_registry(p)
    reg[company.lower()] = urls[:6]
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(reg, indent=1), encoding="utf-8")
    except OSError:
        pass
