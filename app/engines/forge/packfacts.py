"""The research pack (engines/valuation/research_pack.py: filings, guidance, street targets, consensus, news, risks,
each with source and date) as the deck's facts, so a deck written from thin web search still stands on the same reading
an analyst does before a DCF. A pack that cannot be built, or is not in this build, adds nothing (MH_DECK_PACK=0 off)."""
from __future__ import annotations

import os

LIMITS = {"guidance": 8, "price_targets": 10, "consensus": 8, "analyst_ratings": 6, "filings": 6, "earnings_releases": 4,
          "news": 8, "events": 6, "risks": 5, "financials": 12, "market": 6, "transcripts": 3}


def facts(company: dict, no: int, build=None) -> tuple[list[dict], dict]:
    """(facts, summary). company: one dossier identity entry (name, ticker, country). Never raises."""
    if os.environ.get("MH_DECK_PACK", "1") == "0" or not isinstance(company, dict):
        return [], {}
    try:
        if build is None:
            from engines.valuation import research_pack as RP
            build = RP.build
        pack = build(str(company.get("name") or company.get("short") or ""), ticker=str(company.get("ticker") or ""),
                     country=str(company.get("country") or "US"))
    except ImportError:
        return [], {}
    except Exception as e:  # noqa: BLE001 - a thinner deck, never a failed build
        return [], {"error": f"{type(e).__name__}: {e}"[:200]}
    out: list[dict] = []
    for sec, lim in LIMITS.items():
        rows = sorted(pack.get(sec), key=lambda f: (getattr(f, "tier", 3), "" if not getattr(f, "date", "") else
                                                    "".join(chr(255 - ord(c)) for c in f.date)))[:lim]
        for f in rows:
            src = " ".join(x for x in (getattr(f, "publisher", ""), getattr(f, "date", ""), getattr(f, "url", "")) if x)
            out.append({"id": f"F{no + len(out)}", "research": True, "section": sec,
                        "text": f"{f.text} (source: {src or 'research pack'})",
                        "source": src or "research pack", "url": getattr(f, "url", "") or None})
    t = pack.analyst_targets() if hasattr(pack, "analyst_targets") else {}
    if t and t.get("n"):                                    # the street's range in one fact the football field can quote
        out.append({"id": f"F{no + len(out)}", "research": True, "section": "price_targets", "derived": True,
                    "text": f"Street price targets: low {t['low']:g}, median {t['median']:g}, high {t['high']:g} "
                            f"{t.get('currency', '')} from {t['n']} brokers (computed from the named targets above)",
                    "source": "research pack"})
    gaps = list(getattr(pack, "gaps", []) or [])
    return out, {"facts": len(out), "gaps": gaps[:8]}
