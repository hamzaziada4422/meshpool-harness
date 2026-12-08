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


# ---------------------------------------------------------------- general rule: industry of every company, by classification
DAMODARAN = (
    "Advertising;Aerospace/Defense;Air Transport;Apparel;Auto & Truck;Auto Parts;Bank (Money Center);Banks (Regional);Beverage "
    "(Alcoholic);Beverage (Soft);Broadcasting;Brokerage & Investment Banking;Building Materials;Business & Consumer Services;"
    "Cable TV;Chemical (Basic);Chemical (Diversified);Chemical (Specialty);Coal & Related Energy;Computer Services;Computers/"
    "Peripherals;Construction Supplies;Diversified;Drugs (Biotechnology);Drugs (Pharmaceutical);Education;Electrical Equipment;"
    "Electronics (Consumer & Office);Electronics (General);Engineering/Construction;Entertainment;Environmental & Waste "
    "Services;Farming/Agriculture;Financial Svcs. (Non-bank & Insurance);Food Processing;Food Wholesalers;Furn/Home Furnishings;"
    "Green & Renewable Energy;Healthcare Products;Healthcare Support Services;Healthcare Information and Technology;Homebuilding;"
    "Hospitals/Healthcare Facilities;Hotel/Gaming;Household Products;Information Services;Insurance (General);Insurance (Life);"
    "Insurance (Prop/Cas.);Investments & Asset Management;Machinery;Metals & Mining;Office Equipment & Services;Oil/Gas "
    "(Integrated);Oil/Gas (Production and Exploration);Oil/Gas Distribution;Oilfield Svcs/Equip.;Packaging & Container;Paper/"
    "Forest Products;Power;Precious Metals;Publshing & Newspapers;R.E.I.T.;Real Estate (Development);Real Estate (General/"
    "Diversified);Real Estate (Operations & Services);Recreation;Reinsurance;Restaurant/Dining;Retail (Automotive);Retail "
    "(Building Supply);Retail (Distributors);Retail (General);Retail (Grocery and Food);Retail (REITs);Retail (Special Lines);"
    "Rubber& Tires;Semiconductor;Semiconductor Equip;Shipbuilding & Marine;Shoe;Software (Entertainment);Software (Internet);"
    "Software (System & Application);Steel;Telecom (Wireless);Telecom. Equipment;Telecom. Services;Tobacco;Transportation;"
    "Transportation (Railroads);Trucking;Utility (General);Utility (Water);Total Market").split(";")

CLASSIFY = ("You classify companies by industry using Damodaran's industry list (US January dataset). Given a deck's request and "
            "ONE comparable-company page, name the SUBJECT's industry (the company the page benchmarks, or the target of the "
            "deal) and the industry of every company the page uses as a peer. Use exactly names from this list: "
            + "; ".join(DAMODARAN) + '. Reply JSON {"subject":"<company>","subject_industry":"<industry>","peers":'
            '[{"name":"<company>","industry":"<industry>"}],"rationale_on_page":true|false} where rationale_on_page is true only when '
            "the page itself says why a peer from another industry is still comparable.")


def _json(text: str) -> dict:
    import json
    m = re.search(r"\{.*\}", str(text or ""), re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def industry_findings(pages: list[dict], brief: str, chat) -> dict[int, list[str]]:
    """The general peer rule. chat(system, user, max_tokens) -> str. For each comparable-company page, a peer whose
    Damodaran industry differs from the subject's is a finding unless the page says why. {} when it cannot classify."""
    out: dict[int, list[str]] = {}
    for i, s in enumerate(pages, 1):
        if i == 1 or not _COMP_PAGE.search(str(s.get("title", ""))):
            continue
        try:
            got = _json(chat(CLASSIFY, f"REQUEST:\n{brief[:1500]}\n\nPAGE {i}:\n{str(s.get('title'))}\n{str(s.get('text'))[:3000]}", 1500))
        except Exception:  # noqa: BLE001
            continue
        subj = str(got.get("subject_industry") or "").strip()
        peers = [p for p in got.get("peers") or [] if isinstance(p, dict) and p.get("name") and p.get("industry")]
        if not subj or got.get("rationale_on_page") or not peers:
            continue
        wrong = [p for p in peers if str(p["industry"]).strip().lower() != subj.lower()]
        if wrong and len(wrong) * 2 > len(peers) or (wrong and len(peers) <= 2):
            out[i] = [f"peers from a different industry than {got.get('subject') or 'the subject'} ({subj}): "
                      + ", ".join(f"{p['name']} ({p['industry']})" for p in wrong[:5])
                      + f". Use {subj} companies, or say on the page why these are comparable."]
    return out
