"""Peer sets by industry, as a rule and not as the writer's memory: a comparable-company page names companies of the
subject's own industry. A tyre maker is not compared with Harley-Davidson, Polaris or Winnebago."""
from __future__ import annotations

import re

INDUSTRIES: dict[str, dict] = {
    "tyres": {"words": r"\b(tyres?|tires?|pirelli|michelin|bridgestone|continental ag)\b",
              "peers": ["Michelin", "Bridgestone", "Continental", "Goodyear", "Sumitomo Rubber", "Yokohama", "Hankook", "Pirelli",
                        "Nokian", "Toyo", "Cooper Tire"]},
    "luxury autos": {"words": r"\b(ferrari|lamborghini|porsche|aston martin|supercar|luxury car)\b",
                     "peers": ["Ferrari", "Porsche", "Aston Martin", "Lamborghini", "McLaren", "Bentley", "Rolls-Royce", "Mercedes",
                               "BMW", "Hermes", "LVMH"]},
    "mass autos": {"words": r"\b(volkswagen|toyota|ford motor|general motors|stellantis|automaker|car maker)\b",
                   "peers": ["Volkswagen", "Toyota", "Stellantis", "General Motors", "Ford", "Honda", "Hyundai", "Renault", "Nissan",
                             "BMW", "Mercedes"]},
    "recreational vehicles": {"words": r"\b(harley|polaris|winnebago|thor industries|motorcycle maker)\b",
                              "peers": ["Harley-Davidson", "Polaris", "Winnebago", "Thor", "BRP", "Yamaha"]},
    "semiconductors": {"words": r"\b(semiconductors?|chipmaker|nvidia|tsmc|asml)\b",
                       "peers": ["Nvidia", "AMD", "Intel", "TSMC", "Broadcom", "Qualcomm", "Micron", "ASML", "Texas Instruments"]},
}
_COMP_PAGE = re.compile(r"(?i)\b(peers?|comps?|comparable|trading multiples?|precedent|benchmark)\b")


def _industry(text: str) -> str | None:
    best, n = None, 0
    for name, d in INDUSTRIES.items():
        k = len(re.findall(d["words"], text, re.I))
        if k > n:
            best, n = name, k
    return best


def peer_findings(slides: list[dict], brief: str) -> dict[int, list[str]]:
    """{slide: [message]} for comparable-company pages whose peers are not the subject's industry. slides: dicts with
    'title' and 'text' (the page's words). Silent when the subject's industry is not in the table."""
    hit = [n for n, d in INDUSTRIES.items() if re.search(d["words"], brief or "", re.I)]
    if not hit:
        return {}
    subject = " / ".join(hit)                       # a deal names two industries: peers of either are fine
    ok = [p for n in hit for p in INDUSTRIES[n]["peers"]]
    out: dict[int, list[str]] = {}
    for i, s in enumerate(slides, 1):
        text = " ".join(str(s.get(k, "")) for k in ("title", "text"))
        if i == 1 or not _COMP_PAGE.search(str(s.get("title", ""))):
            continue
        other = [(n, d) for n, d in INDUSTRIES.items() if n not in hit]
        wrong = sorted({p for n, d in other for p in d["peers"] if re.search(r"\b" + re.escape(p) + r"\b", text)
                        and not any(re.search(r"\b" + re.escape(q) + r"\b", p) for q in ok)})
        right = [p for p in ok if re.search(r"\b" + re.escape(p) + r"\b", text)]
        if wrong and len(right) < 2:
            out[i] = [f"peer set is wrong for a {subject} subject: {', '.join(wrong[:4])} are not {subject} companies; "
                      f"compare with {', '.join(ok[:6])}"]
        elif not right and re.search(r"(?i)\b(peers?|comps?|multiples?)\b", text):
            out[i] = [f"no {subject} peer appears on the comparable-company page: use {', '.join(ok[:6])}"]
    return out
