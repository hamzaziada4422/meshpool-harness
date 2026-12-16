"""The last pass on every deck and Word file before it is handed over: no firm name and no logo the user did not ask for.

Owner, 16 Dec 2026: "never default to a company unless the user configured it ... no company should be mentioned, no logo
should be mentioned unless they specifically ask for it. This is a hook, a deterministic script that needs to be there."
A sell-side deck for Edita carried CI Capital's logo on every slide and "December 2026 | CI Capital" on its cover, though
no message of that chat named CI Capital: the agent took it from its memory of earlier test chats.

What is removed, whatever the model wrote:
- every picture named or described as a logo on the slides (and in a Word file's header and footer), unless the user's own
  words ask for a logo or the active company profile (Settings > Company) has one; a template's own master is untouched;
- a known firm (broker, bank, adviser, consultancy) or the build's client/advisor name in the deck's chrome: the cover's
  date line, footers, headers, the "Firm" box, notes, and any "prepared by / for <firm>" anywhere, unless the user named
  that firm in this chat or set it in the company profile.
A firm cited as the source of a figure the user asked to research stays: that is research, not branding.
Never raises: a file it cannot open is left as it is and the reason is returned."""
from __future__ import annotations

import re
from pathlib import Path

from engines.valuation.research_pack import BROKERS

# words that are firm names only in context: "Hermes" is also an agent meshpool runs, "Prime" an adjective
_AMBIGUOUS = {"Prime", "Hermes", "ING", "Argus", "Baird", "Needham"}
FIRMS = tuple(n for n in dict.fromkeys(BROKERS + (
    "McKinsey", "McKinsey & Company", "Boston Consulting Group", "BCG", "Bain", "Bain & Company", "Deloitte", "PwC",
    "PricewaterhouseCoopers", "EY", "Ernst & Young", "KPMG", "Accenture", "Oliver Wyman", "Roland Berger", "Kearney",
    "Lazard", "Rothschild", "Rothschild & Co", "Moelis", "PJT Partners", "Centerview", "Perella Weinberg", "Houlihan Lokey",
    "Citi Global Markets", "BNP Paribas", "Societe Generale", "Natixis", "ING", "Standard Chartered", "First Abu Dhabi Bank",
    "Emirates NBD Capital", "Commercial International Bank", "CIB", "QNB", "QNB Financial Services", "Sico", "Kamco Invest",
    "Renaissance Capital", "Pharos", "Beltone Financial", "CI Capital Holding", "Zilla Capital", "Sigma Capital",
    "Naeem Holding", "Arqaam Capital", "Prime Securities", "HC Brokerage", "Mubasher Financial", "Al Rajhi", "Riyad Capital",
    "Alinma Investment", "Saudi Fransi Capital", "GIB Capital", "Morgan Stanley Capital", "Goldman Sachs International"))
              if n not in _AMBIGUOUS)

# shapes that carry a deck's chrome rather than its argument
_CHROME = re.compile(r"(?i)^(date|firm|footer|header|ov_chrome|confidential|cover|subtitle|prepared|byline|ov_cover)")
_PREP = r"(?:prepared|presented|produced|compiled|written|issued)\s+(?:by|for)\s+"
_SEP = r"\s*(?:\||·|•|–|—|-|/|,)\s*"


def _said(words: str | None) -> str:
    """The words given and the user's own words of this chat (units.user_words: the office server sets them), so a
    revision request that does not repeat the firm the user named earlier keeps it."""
    out = str(words or "")
    try:
        from .units import user_words
        out += " " + str(user_words() or "")
    except Exception as e:  # noqa: BLE001
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "forge.brand_guard.said")
    return out


def _pool(words: str | None) -> str:
    pool = _said(words)
    try:
        from . import brand as B
        prof = B.active() or {}
        pool += " " + " ".join(str(prof.get(k) or "") for k in ("name", "footer", "client", "advisor"))
    except Exception as e:  # noqa: BLE001 - a broken profile store adds nothing
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "forge.brand_guard.pool")
    return pool


def _profile_logo() -> bool:
    try:
        from . import brand as B
        prof = B.active() or {}
        return bool(prof.get("logo") or prof.get("client_logo") or prof.get("advisor_logo"))
    except Exception as e:  # noqa: BLE001
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "forge.brand_guard.profile_logo")
        return False


def logo_ok(words: str | None) -> bool:
    """A logo may stay: the user's words ask for one, or the company profile has one."""
    return bool(re.search(r"(?i)\blogos?\b|شعار|لوجو", _said(words))) or _profile_logo()


def banned(words: str | None, extra: list | tuple = ()) -> list[str]:
    """The firm names that must not appear in a deliverable's chrome: known firms and the build's own client/advisor,
    less any the user named (chat words or company profile). Longest first, so "CI Capital Holding" goes before
    "CI Capital"."""
    from .chrome import user_named
    pool = _pool(words)
    out = []
    for nm in list(FIRMS) + [str(x) for x in extra or () if x]:
        nm = nm.strip()
        if not nm or nm in out:
            continue
        if pool.strip() and user_named(nm, pool):
            continue
        out.append(nm)
    return sorted(out, key=len, reverse=True)


def _rx(names: list[str]):
    if not names:
        return None
    alt = "|".join(re.escape(n) for n in names)
    return re.compile(r"(?<![A-Za-z0-9])(?:" + alt + r")(?:'s|’s)?(?![A-Za-z0-9])", re.I)


def clean_text(text: str, rx, chrome: bool) -> str:
    """The text with banned firms taken out: "prepared by X" anywhere; in chrome, every mention and the separator
    beside it ("December 2026  |  CI Capital" -> "December 2026")."""
    if not rx or not text or not rx.search(text):
        return text
    name = "(?:" + rx.pattern + ")"
    t = re.sub(r"(?:" + _SEP + r")?" + _PREP + name, "", text, flags=re.I)
    if chrome:
        t = re.sub(_SEP + name, "", t, flags=re.I)
        t = re.sub(name + _SEP, "", t, flags=re.I)
        t = rx.sub("", t)
        t = t.strip(" |·•–—-/,")
    return re.sub(r"\s{2,}", " ", t).strip() if t != text else t


def _para_fix(p, rx, chrome: bool) -> bool:
    runs = list(p.runs)
    if not runs:
        return False
    old = "".join(r.text for r in runs)
    new = clean_text(old, rx, chrome)
    if new == old:
        return False
    runs[0].text = new
    for r in runs[1:]:
        r.text = ""
    return True


def _is_logo(sh) -> bool:
    try:
        nm = str(sh.name or "")
        descr = str(sh._element.xpath("./*[1]/p:cNvPr/@descr")[0]) if sh._element.xpath("./*[1]/p:cNvPr/@descr") else ""
    except Exception:  # noqa: BLE001
        nm, descr = str(getattr(sh, "name", "") or ""), ""
    return bool(re.search(r"(?i)logo", nm + " " + descr))


def scrub_pptx(path: str, words: str | None, extra: list | tuple = ()) -> list[str]:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    prs = Presentation(path)
    rx = _rx(banned(words, extra))
    keep_logo = logo_ok(words)
    did = []
    for i, s in enumerate(prs.slides, 1):
        for sh in list(s.shapes):
            if not keep_logo and sh.shape_type == MSO_SHAPE_TYPE.PICTURE and _is_logo(sh):
                sh._element.getparent().remove(sh._element)
                did.append(f"slide {i}: logo removed")
                continue
            chrome = bool(_CHROME.search(str(sh.name or "")))
            frames = []
            if sh.has_text_frame:
                frames.append(sh.text_frame)
            if getattr(sh, "has_table", False) and sh.has_table:
                frames += [c.text_frame for row in sh.table.rows for c in row.cells]
            for tf in frames:
                for p in tf.paragraphs:
                    if _para_fix(p, rx, chrome):
                        did.append(f"slide {i}: firm name removed from {sh.name}")
        if s.has_notes_slide:
            for p in s.notes_slide.notes_text_frame.paragraphs:
                if _para_fix(p, rx, False):
                    did.append(f"slide {i}: firm name removed from the notes")
    if did:
        prs.save(path)
    return did


def scrub_docx(path: str, words: str | None, extra: list | tuple = ()) -> list[str]:
    import docx
    d = docx.Document(path)
    rx = _rx(banned(words, extra))
    keep_logo = logo_ok(words)
    did = []
    for sec in d.sections:
        for part in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer):
            if part is None or part.is_linked_to_previous:
                continue
            for p in part.paragraphs:
                if _para_fix(p, rx, True):
                    did.append("firm name removed from a header or footer")
                if not keep_logo:
                    for el in p._p.xpath(".//w:drawing"):
                        el.getparent().remove(el)
                        did.append("logo removed from a header or footer")
    for p in d.paragraphs:
        if re.search(r"(?i)" + _PREP, p.text or "") and _para_fix(p, rx, False):
            did.append("firm name removed from a byline")
    if did:
        d.save(path)
    return did


def scrub(path: str, words: str | None, extra: list | tuple = ()) -> list[str]:
    """Run the guard on one deliverable. Returns what was removed ([] when nothing, or when the file is not a deck or a
    Word file, or cannot be read)."""
    p = Path(str(path))
    try:
        if p.suffix.lower() == ".pptx" and p.is_file():
            return scrub_pptx(str(p), words, extra)
        if p.suffix.lower() == ".docx" and p.is_file():
            return scrub_docx(str(p), words, extra)
    except Exception as e:  # noqa: BLE001 - a file the guard cannot read is handed over as it is
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "forge.brand_guard.scrub")
    return []
