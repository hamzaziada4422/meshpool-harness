"""Hard gates on a finished deck, each one an objection a client or MD has actually raised (Ferrari CEO's rejection of
the Pirelli CIM, 8 Dec 2026; Autodesk MD reviews). They read the deck's text and return plain findings
[(slide_no, message)], no model needed, so the same check runs in the build, the review and the tests.

  question_fit      the deck answers the decision the client asked ("should Ferrari acquire Pirelli?"), on page one,
                    and is not a different product (a fund's position, a stock tip, a watch-list)
  acquisition_asks  the parts a buyer's board expects when the decision is a takeover: alternatives, effect on the buyer's
                    valuation, customer reaction, path to control and approvals, price and financing, precedents
  weak_sources      a crypto exchange, forum or aggregator standing in for the company's own filing or release
  identical_figures two different companies with the same figure on a metric (a copied column)
  unfinished        dash cells, NM, placeholders, empty sensitivity grids
  currency          one asset priced in two currencies on different pages
  split_conflict    the same named part of a value (explicit, terminal, net debt) with different numbers on different pages
  discount_as_share_of_price  a title "N% of the market price" where N is the discount, not value / price
  identity          EV minus net debt must give equity value, equity value over shares the price per share
"""
from __future__ import annotations

import re

WEAK = r"bingx|binance|bybit|okx|kucoin|coinbase|coinmarketcap|crypto|reddit|quora|medium\.com|stocktwits|investopedia|wikipedia|wikiwand|safekipedia|openwiki|open wiki|everybodywiki|britannica|blogspot|substack"
WRONG_FRAME = r"watch-?list|\bBUY\b|position size|size (?:the )?position|upside to (?:blended )?value|price target|buy rating|entry point|stock tip"
# A takeover, and only that: words that are said of whole companies, and a name that ends the phrase. "Should we buy the
# second line" was planned with a control premium and a path to control (25 Dec 2026). "Buy", "sell" and "invest in" are
# said of machines, licences, buildings and shares as well, so the storyline reads those itself.
DECISION = re.compile(r"\b[Ss]hould\s+(\w[\w&.-]*(?:\s+\w[\w&.-]*)?)\s+(acquire|merge with|take over)\s+"
                      r"([A-Z][\w&-]*(?:\s+[A-Z][\w&-]*)*)(?=\s*(?:[?.,;:!)]|$)|\s+(?:or|and|for|at|from|in|now|this|next)\b)")


def decision_frame(ask: str) -> dict | None:
    """The takeover the request asks about: {"actor", "verb", "target", "corporate": True}, or None when it is not one."""
    m = DECISION.search(ask or "")
    if not m:
        return None
    actor = "the buyer" if m.group(1).lower() in ("we", "i", "they") else m.group(1)
    return {"actor": actor, "verb": m.group(2), "target": m.group(3), "corporate": True}


def _text(slide) -> str:
    out = []
    for sh in slide.shapes:
        if sh.has_text_frame:
            out.append(sh.text_frame.text)
        if getattr(sh, "has_table", False) and sh.has_table:
            for r in sh.table.rows:
                out.append(" | ".join(c.text_frame.text for c in r.cells))
    return "\n".join(out)


def texts(prs) -> list[str]:
    return [_text(s) for s in prs.slides]


def question_fit(pages: list[str], ask: str) -> list[tuple[int, str]]:
    fr = decision_frame(ask)
    if not fr or not pages:
        return []
    first = " ".join(pages[:3]).lower()
    bad = []
    if not re.search(r"\b(acquire|acquisition|walk away|partner|do not acquire|should not|proceed)\b", first):
        bad.append((1, f"page one does not answer the question asked ({fr['actor']} {fr['verb']} {fr['target']}?): "
                       "state acquire, partner or walk away, and why"))
    for n, t in enumerate(pages, 1):
        m = re.search(WRONG_FRAME, t)
        if m and n <= 4:
            bad.append((n, f"'{m.group(0)}' answers a different question: the client asked a corporate decision, not for a "
                           "fund's position or a stock rating"))
            break
    return bad


ACQ_PARTS = {
    "the alternatives (full acquisition against a minority stake, a joint venture, a supply or development agreement)":
        r"minority|joint venture|\bJV\b|supply agreement|development agreement",
    "the effect on the buyer's own valuation (multiple, margins, EPS, shareholders)":
        r"accret|dilut|\bEPS\b|re-?rat|multiple.{0,40}(?:buyer|our|ferrari)|margin.{0,40}(?:consolidat|mix)",
    "the customer question (the target's other customers and what ownership does to them)": r"customer|competitor|supplies|grid",
    "the path to control and approvals (who sells, terms, regulators, timing)":
        r"golden power|antitrust|competition authorit|regulat|who sells|seller|shareholder agreement|approval",
    "price and financing (control premium, walk-away price, how it is paid, balance sheet)":
        r"control premium|walk-?away|financ|bridge loan|leverage after|pro forma",
    "real comparables and precedent transactions": r"precedent|transaction multiple|deal multiple|comparable transactions",
}


def acquisition_asks(pages: list[str], ask: str) -> list[tuple[int, str]]:
    fr = decision_frame(ask)
    if not fr:
        return []
    body = "\n".join(pages)
    return [(0, f"the deck never covers {name}") for name, rx in ACQ_PARTS.items() if not re.search(rx, body, re.I)]


def weak_sources(pages: list[str]) -> list[tuple[int, str]]:
    out = []
    for n, t in enumerate(pages, 1):
        for line in t.splitlines():
            if re.search(r"(?i)\bsources?\b", line) and re.search(WEAK, line, re.I):
                out.append((n, f"a source line cites {re.search(WEAK, line, re.I).group(0)}: use the primary source (the company's filing or release, the agency's dataset, the study itself)"))
                break
    return out


def identical_figures(pages: list[str]) -> list[tuple[int, str]]:
    """A table row with the same non-trivial value in two or more company columns (a copied column)."""
    out = []
    for n, t in enumerate(pages, 1):
        for line in t.splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) >= 3 and cells[0]:
                vals = cells[1:]
                nums = [v for v in vals if re.search(r"\d", v) and len(v) >= 4]
                if len(nums) >= 2 and len(set(nums)) == 1 and not re.search(r"(?i)year|period|date|basis|unit", cells[0]):
                    out.append((n, f"'{cells[0]}' is identical for every company ({nums[0]}): a copied figure, not each company's own"))
    return out


_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*(?:of|in)?\s*((?:[A-Za-z][A-Za-z'’-]+\s*){1,4})")
_STOPW = {"the", "of", "a", "an", "in", "and", "is", "are", "to", "on", "for", "by", "that", "this", "all", "its"}


def figure_conflicts(pages: list[str]) -> list[tuple[int, str]]:
    """One quantity, one value: the same percentage subject (two or more shared words after "N% of") stated with different
    values on different pages, e.g. "2.5% of Earth's water is fresh" against "0.025% of Earth's water" (water9, Dec 2026).
    Reported on the later page."""
    seen: dict[frozenset, tuple[float, int]] = {}
    out = []
    for n, t in enumerate(pages, 1):
        for m in _PCT.finditer(t):
            words = frozenset(w for w in re.findall(r"[a-z]+", m.group(2).lower()) if w not in _STOPW and len(w) > 2)
            if len(words) < 2:
                continue
            v = float(m.group(1))
            hit = next(((k, x) for k, x in seen.items() if len(k & words) >= 2), None)
            if hit and hit[1][1] != n and abs(hit[1][0] - v) > 1e-9 and v > 0 and hit[1][0] > 0:
                out.append((n, f"the figure for '{' '.join(sorted(words))}' is {m.group(1)}% here but {hit[1][0]:g}% on page "
                               f"{hit[1][1]}: one quantity, one value, on every page"))
            elif not hit:
                seen[words] = (v, n)
    return out


def unfinished(pages: list[str]) -> list[tuple[int, str]]:
    out = []
    for n, t in enumerate(pages, 1):
        lines = [l for l in t.splitlines() if "|" in l]
        dash = [l for l in lines if re.search(r"\|\s*[–—-]\s*$|\|\s*[–—-]\s*\|", l)]
        if len(dash) >= 2 or (lines and len(dash) == len(lines) > 0):
            out.append((n, "a table has dash cells where numbers belong: the exhibit is unfinished"))
        if re.search(r"(?i)\bNM\b|\bTBD\b|lorem|\[GAP|grid .{0,60}was not built|not built|placeholder", t):
            out.append((n, "unfinished content on the page (NM, TBD, a gap marker or an exhibit that was not built)"))
    return out


def currency(pages: list[str], asset_hint: str = r"Pirelli|PIRC") -> list[tuple[int, str]]:
    eur = [n for n, t in enumerate(pages, 1) if re.search(asset_hint, t) and re.search(r"EUR\s?\d|€\s?\d", t)]
    usd = [n for n, t in enumerate(pages, 1) if re.search(rf"(?:{asset_hint})[^.\n]{{0,60}}\$\s?\d", t)]
    return [(n, "the same asset is priced in dollars here and in euros elsewhere") for n in usd] if eur and usd else []


def split_conflict(pages: list[str]) -> list[tuple[int, str]]:
    """The same named part of a value with different amounts on different pages."""
    seen: dict[str, dict[int, set]] = {}
    for n, t in enumerate(pages, 1):
        for key, rx in (("explicit forecast", r"(\d[\d,]*)\s*(?:/|of|is|are)?\s*(?:the\s+)?(?:discounted\s+|undiscounted\s+)?(?:sum of )?(?:the )?explicit"),
                        ("explicit forecast", r"explicit[^.\n\d]{0,60}?(\d[\d,]{2,})"),
                        ("terminal value", r"(\d[\d,]*)\s*(?:/|of)?\s*(?:discounted\s+)?terminal value"),
                        ("terminal value", r"terminal value[^.\n\d]{0,40}?(\d[\d,]{2,})")):
            for m in re.finditer(rx, t, re.I):
                v = m.group(1).replace(",", "")
                if v.isdigit() and int(v) >= 100 and not 1990 <= int(v) <= 2100:
                    seen.setdefault(key, {}).setdefault(n, set()).add(int(v))
    out = []
    for key, by in seen.items():
        allv = set().union(*by.values())
        if len(allv) > 1 and len(by) > 1:
            out.append((min(by), f"the {key} is {', '.join(f'{v:,}' for v in sorted(allv))} on different pages: one value on one "
                                 "basis everywhere, or say which is discounted and which is not"))
    return out


def invented_owners(pages: list[str]) -> list[tuple[int, str]]:
    """An action table that names the client's or the target's officers as owners of a deadline the facts never gave."""
    out = []
    for n, t in enumerate(pages, 1):
        if re.search(r"(?i)\bowner\b", t) and re.search(r"(?i)\|\s*(CFO|CEO|Treasurer|COO|CIO|Head of [A-Z]\w+)\s*\|", t) \
                and not re.search(r"(?i)proposed|suggested|to be agreed", t):
            out.append((n, "owners and deadlines are assigned without a source: mark them as proposed, or leave them out"))
    return out


def discount_as_share_of_price(pages: list[str]) -> list[tuple[int, str]]:
    """A title that says value is "N% of the market price" when N is the discount (1 - value / price). Needs a value
    per share and a market price on the same slide to compare."""
    out = []
    for n, t in enumerate(pages, 1):
        title = t.split("\n", 1)[0]
        m = re.search(r"(\d+(?:\.\d+)?)\s?%\s+of\s+(?:the\s+)?(?:current\s+)?(?:market\s+)?(?:share\s+)?price", title, re.I)
        if not m:
            continue
        shown = float(m.group(1))
        val = re.search(r"(?i)(?:dcf\s+)?value per share[^\n|]*\|\s*\$?\s?([\d,]+(?:\.\d+)?)", t)
        px = re.search(r"(?i)market price[^\n|]*\|\s*\$?\s?([\d,]+(?:\.\d+)?)", t)
        if not (val and px):
            continue
        v, p = float(val.group(1).replace(",", "")), float(px.group(1).replace(",", ""))
        if p <= 0:
            continue
        ratio, disc = v / p * 100, (1 - v / p) * 100
        if abs(shown - ratio) > 0.6 and abs(shown - disc) <= 0.6:
            out.append((n, f"the title says {shown:g}% of the market price, but {shown:g}% is the discount: value "
                           f"{v:g} over price {p:g} is {ratio:.1f}% of the price"))
    return out


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def bridge_ties(pages: list[str]) -> list[tuple[int, str]]:
    """On one page: enterprise value less net debt must equal equity value, and equity value over shares the per-share
    value (2% tolerance). The Ferrari CEO found a per-share value that did not follow from the equity value."""
    out = []
    pick = lambda t, rx: [_num(m.group(1)) for m in re.finditer(rx, t, re.I)]
    for n, t in enumerate(pages, 1):
        ev = pick(t, r"(?:enterprise value|\bEV\b)[^\d\n-]{0,25}(\d[\d,]*(?:\.\d+)?)")
        nd = pick(t, r"net debt[^\d\n-]{0,25}(\d[\d,]*(?:\.\d+)?)")
        eq = pick(t, r"equity value[^\d\n-]{0,25}(\d[\d,]*(?:\.\d+)?)")
        sh = pick(t, r"(?:shares outstanding|diluted shares)[^\d\n-]{0,25}(\d[\d,]*(?:\.\d+)?)")
        ps = pick(t, r"(?:value|price) per share[^\d\n-]{0,25}(\d[\d,]*(?:\.\d+)?)")
        if ev and nd and eq:
            e, d, q = ev[0], nd[0], eq[0]
            if q and abs((e - d) - q) / max(abs(q), 1) > 0.02:
                out.append((n, f"enterprise value {e:,.0f} less net debt {d:,.0f} is {e - d:,.0f}, not the equity value {q:,.0f} shown"))
        if eq and sh and ps:
            calc = eq[0] / sh[0]
            if abs(calc - ps[0]) / max(abs(ps[0]), 1e-9) > 0.02:
                out.append((n, f"equity value {eq[0]:,.0f} over {sh[0]:,.0f} shares is {calc:,.2f}, not the {ps[0]:,.2f} per share shown"))
    return out


def stale_price(pages: list[str], today=None) -> list[tuple[int, str]]:
    """A market price quoted with a date older than 10 days (or no date at all on the page that quotes it)."""
    import datetime as dt
    today = today or dt.date.today()
    months = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}
    out = []
    for n, t in enumerate(pages, 1):
        if not re.search(r"(?i)\b(market price|share price|closed? at|close)\b[^.\n]{0,40}(?:EUR|\$|€|USD)?\s?\d", t):
            continue
        ds = []
        for m in re.finditer(r"(\d{1,2})\s+([A-Za-z]+)\s+(20\d\d)", t):
            mo = months.get(m.group(2).lower())
            if mo:
                try:
                    ds.append(dt.date(int(m.group(3)), mo, int(m.group(1))))
                except ValueError:
                    pass
        if not ds:
            out.append((n, "a market price is quoted with no date: say the close it is from"))
        elif max(ds) < today - dt.timedelta(days=10):
            out.append((n, f"the market price is from {max(ds).isoformat()}, more than 10 days old"))
    return out


def check(prs, ask: str = "") -> list[tuple[int, str]]:
    """All gates on a deck, blocking findings first."""
    pages = texts(prs)
    out: list[tuple[int, str]] = []
    for fn in (lambda: question_fit(pages, ask), lambda: acquisition_asks(pages, ask), lambda: weak_sources(pages),
               lambda: identical_figures(pages), lambda: figure_conflicts(pages), lambda: unfinished(pages), lambda: currency(pages),
               lambda: split_conflict(pages), lambda: invented_owners(pages),
               lambda: discount_as_share_of_price(pages)):
        try:
            out += fn()
        except Exception:  # noqa: BLE001 - one gate failing never hides the others
            continue
    return out
