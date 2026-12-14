"""The MD writes the model plan before the analyst touches it.

The persona that signs a DCF off authors its blueprint from its own rubric and the playbook: the conclusion it expects to
defend, the revenue drivers per segment, the peer set to research, what separates the three scenarios, the market-gap
story to test, and what to research first. The analyst (the builder) then researches, fills sourced inputs and runs the
engine; it does not choose the structure. One short model call per company, kept in research/<ticker>/md_brief.json so a
rebuild reads the same plan. Never raises: no model means no brief and the build goes ahead.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ASK = """You are about to have a DCF of this company built for a client. Write the blueprint the analyst follows, as the
managing director who will sign the finished model off against the rubric below. The analyst researches and fills sourced
inputs; the engine builds the workbook. You decide the structure, the analyst does not.

Return JSON only:
{"conclusion_first": "the one-sentence answer you expect to defend, as a hypothesis to test (value vs price, and why)",
 "primary_method": "dcf | multiples | other, with the reason in one sentence",
 "revenue_drivers": [{"segment": "name as reported", "volume_driver": "what moves units (customers, capacity x utilisation, stores...)",
   "price_driver": "what moves price or yield (inflation, mix, pricing power)", "research": "the figures to find and where"}],
 "peer_set": ["5 to 8 named listed comparables that fit this business, with the reason in a few words each"],
 "scenarios": {"bull": "what differs in the drivers", "base": "...", "bear": "..."},
 "market_gap_story": "if the price differs from the base value, the three most likely reasons to test with figures",
 "wacc_notes": "the risk-free source, the beta source and the cost of debt basis for this country and sector",
 "research_first": ["the 6 to 10 lookups, in order, that unlock the build"],
 "attack_points": ["what a hostile committee would attack in this specific model"]}
Be specific to this company and country. Name real peers and real data sources. Keep every field short."""


def _rubric() -> str:
    try:
        from engines.valuation import dcf_md
        from engines.valuation.consult import RUBRIC
        book = RUBRIC.parent / "MD_PLAYBOOK.md"
        return (book.read_text(encoding="utf-8") if book.exists() else "") + "\n\n" + RUBRIC.read_text(encoding="utf-8")[:7000] \
            + "\n\n" + dcf_md.masterclass()[:5000]
    except Exception:  # noqa: BLE001
        return ""


def _file(project: Path, ticker, company) -> Path:
    return project / ".meshpool" / "research" / re.sub(r"[^A-Za-z0-9._-]+", "_", str(ticker or company))[:40] / "md_brief.json"


def author(client, model: str, company: str, ticker: str = "", country: str = "", industry: str = "", ask: str = "") -> dict:
    """The MD's blueprint, {} when no model is available or it fails."""
    if client is None or not model:
        return {}
    try:
        from engines.review import personas as P
        from engines.review.memory import lessons_block
        lessons = lessons_block("excel")
        msgs = [{"role": "system", "content": P.PERSONAS["md"]["who"] + " " + P.PERSONAS["md"]["voice"] + "\n\n" + ASK},
                {"role": "user", "content": f"COMPANY: {company}  TICKER: {ticker}  COUNTRY: {country}  INDUSTRY: {industry}\n"
                 f"CLIENT REQUEST: {ask[:1500]}\n\nRUBRIC AND MASTERCLASS:\n{_rubric()}\n\n"
                 + (f"LESSONS FROM EARLIER REVIEWS:\n{lessons}\n" if lessons else "")}]
        r = client.chat(model=model, messages=msgs, max_tokens=2200, temperature=0.2, task_id="dcf-md-author", role="worker",
                        extra={"response_format": {"type": "json_object"}})
        txt = r["choices"][0]["message"].get("content") or ""
        d = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001 - the blueprint is direction; the build goes ahead without it
        return {}


def load_or_author(project: Path, client, model: str, company: str, ticker: str = "", country: str = "", industry: str = "",
                   ask: str = "") -> dict:
    f = _file(project, ticker, company)
    try:
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    d = author(client, model, company, ticker, country, industry, ask)
    if d:
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(d, indent=1), encoding="utf-8")
        except OSError:
            pass
    return d


def render(d: dict) -> str:
    """The blueprint as the instruction the analyst follows."""
    if not d:
        return ""
    def j(v):
        return "; ".join(x if isinstance(x, str) else json.dumps(x, default=str) for x in v) if isinstance(v, list) else (
            json.dumps(v, default=str) if isinstance(v, dict) else str(v))
    parts = [("Conclusion to test", d.get("conclusion_first")), ("Primary method", d.get("primary_method")),
             ("Revenue drivers", d.get("revenue_drivers")), ("Peer set to research", d.get("peer_set")),
             ("Scenarios", d.get("scenarios")), ("Market-gap story to test", d.get("market_gap_story")),
             ("WACC", d.get("wacc_notes")), ("Research first", d.get("research_first")),
             ("The committee will attack", d.get("attack_points"))]
    return ("YOU ARE BUILDING A 10. The managing director who signs this off wrote this blueprint and holds the standard in "
            "docs/dcf/MD_PLAYBOOK.md; follow its structure, research its figures, and where a fact contradicts it say so in the sources. "
            "BLUEPRINT: "
            + " | ".join(f"{k}: {j(v)}" for k, v in parts if v))[:5000]
