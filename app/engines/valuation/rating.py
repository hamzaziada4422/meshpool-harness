"""Rating a source the registry has never seen. The registry (sources.yaml) names the sources trusted for each input;
the research still meets new pages: a ministry's press release, a regulator's circular, a newspaper quoting an
auction, a company's own site. This module judges such a page the way an analyst would, from what can be checked:

    who publishes it   the host: a government, central bank, exchange or regulator, a multilateral body, the issuer
                       itself, a university, a rating agency or tax adviser, an official news agency, the press, an
                       aggregator, or user content (rejected);
    is it primary      does the page state the figure as its own (an official release) or report someone else's
                       (then it may only corroborate unless it names the primary source);
    can it be dated    a figure without a stated date cannot meet a freshness rule;
    is it served safely  plain http is a mark against it.

    r = rate("https://www.wam.ae/en/article/...", text=page_text, issuer_domains=("orientalweavers.com",))
    r.tier, r.max_confidence, r.can_set, r.reasons

An unlisted source never reaches high confidence on its own: the cap is medium (low for the press), and only an
independent corroborating reading lifts it one level. Every rating carries its reasons, which go into the research
tab, so a person can see why a page was believed.
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass

from .records import Confidence

MULTILATERAL = ("imf.org", "worldbank.org", "bis.org", "oecd.org", "un.org", "afdb.org", "ebrd.com", "adb.org",
                "isdb.org", "europa.eu", "amf.org.ae", "aiib.org", "ifc.org")
RATING_AND_TAX = ("moodys.com", "spglobal.com", "fitchratings.com", "capitalintelligence.com", "pwc.com", "kpmg.com",
                  "ey.com", "deloitte.com", "taxsummaries.pwc.com", "bdo.global", "grantthornton.global")
NEWS_AGENCIES = ("wam.ae", "spa.gov.sa", "mena.org.eg", "sis.gov.eg", "kuna.net.kw", "qna.org.qa", "bna.bh",
                 "omannews.gov.om", "petra.gov.jo", "mapexpress.ma")
PRESS = ("reuters.com", "bloomberg.com", "ft.com", "wsj.com", "economist.com", "cnbc.com", "apnews.com",
         "thenationalnews.com", "khaleejtimes.com", "gulfnews.com", "arabnews.com", "argaam.com", "mubasher.info",
         "english.mubasher.info", "enterprise.press", "ahram.org.eg", "dailynewsegypt.com", "amwalalghad.com",
         "arabianbusiness.com", "agbi.com", "aawsat.com", "asharqbusiness.com", "aleqt.com", "alarabiya.net",
         "egypttoday.com", "zawya.com", "tradearabia.com", "nasdaq.com")
UGC = re.compile(r"(?i)(^|\.)(wiki|forum|forums|blog|blogs|community|answers)\.|wiki|blogspot|wordpress|medium\.com|"
                 r"substack|reddit|quora|facebook|instagram|linkedin|twitter|x\.com|tiktok|youtube|telegram|t\.me$")
GOV = re.compile(r"(?i)(^|\.)(gov|gouv|gob|govt|government|go|gv|mil)(\.[a-z]{2})?$|\.gov\.[a-z]{2}$|\.gov$")
CENTRAL_BANK = re.compile(r"(?i)central-?bank|centralbank|reservebank|nationalbank|bundesbank|banque-?france|"
                          r"bankofengland|federalreserve|ecb\.europa|^cbe\.org\.eg$|^sama\.gov\.sa$|^cbk\.gov\.kw$|"
                          r"^qcb\.gov\.qa$|^cbb\.gov\.bh$|^cbo\.gov\.om$|^cbj\.gov\.jo$|^bkam\.ma$|^cbn\.gov\.ng$|"
                          r"^rbi\.org\.in$|^boj\.or\.jp$")
MARKET = re.compile(r"(?i)exchange|bourse|boursa|bursa|borsa|boerse|nasdaq|nyse|lseg|^egx\.com\.eg$|tadawul|saudiexchange|"
                    r"^dfm\.ae$|^adx\.ae$|^sec\.gov$|^fra\.gov\.eg$|^cma\.org\.sa$|^sca\.gov\.ae$|^fca\.org\.uk$|"
                    r"^esma\.europa\.eu$|^mcdr\.com\.eg$|^edgar")
ACADEMIC = re.compile(r"(?i)\.edu$|\.edu\.[a-z]{2}$|\.ac\.[a-z]{2}$|^(pages\.)?stern\.nyu\.edu$")
DATE = re.compile(r"(?i)\b(20\d\d-\d\d-\d\d|\d{1,2}[/.-]\d{1,2}[/.-]20\d\d|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|"
                  r"nov|dec)[a-z]*\.? \d{1,2},? 20\d\d|\d{1,2} (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
                  r"[a-z]* 20\d\d)\b")
ATTRIBUTION = re.compile(r"(?i)\b(according to|said in a statement|announced|data from|source:|published by|"
                         r"the ministry of finance|central bank|ministry|the exchange|annual report|"
                         r"financial statements|press release|وزارة|البنك المركزي|البورصة)\b")
PROMO = re.compile(r"(?i)sponsored|advertorial|paid (post|content)|partner content|promoted")


@dataclass(frozen=True)
class Rating:
    host: str
    kind: str                     # government | central_bank | market | multilateral | issuer | academic |
                                  # rating_or_tax | news_agency | press | aggregator | unknown | user_content | blocked
    tier: int                     # 1 primary and official, 2 reputable secondary, 3 weak
    max_confidence: Confidence
    can_set: bool                 # may set an input (else it may only corroborate)
    reasons: tuple = ()

    def summary(self) -> str:
        what = ("rejected" if self.max_confidence == Confidence.NONE else
                "may set a figure" if self.can_set else "may only corroborate")
        return f"{self.host}: {self.kind.replace('_', ' ')}, tier {self.tier}, {what}; " + "; ".join(self.reasons)


def host_of(url: str) -> str:
    p = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    return p.netloc.lower().split("@")[-1].split(":")[0].removeprefix("www.")


def _on(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


_ORDER = [Confidence.NONE, Confidence.LOW, Confidence.MEDIUM, Confidence.HIGH]


def _down(c: Confidence, n: int = 1) -> Confidence:
    return _ORDER[max(1, _ORDER.index(c) - n)]


def rate(url: str, text: str = "", issuer_domains=(), blocked=(), cross_check=()) -> Rating:
    """The rating of a page the registry does not list. `text` (the page's text) adds the signals a host cannot give:
    a stated date, an attribution to a primary source, promotional content."""
    h = host_of(url)
    scheme = urllib.parse.urlparse(url if "://" in url else "https://" + url).scheme
    path = urllib.parse.urlparse(url if "://" in url else "https://" + url).path.lower()
    if _on(h, blocked):
        return Rating(h, "blocked", 3, Confidence.NONE, False, ("on the registry's blocklist",))
    if UGC.search(h) or "/wiki/" in path:
        return Rating(h, "user_content", 3, Confidence.NONE, False,
                      ("user-edited or social content: find the primary source it points to",))
    if _on(h, cross_check):
        return Rating(h, "aggregator", 3, Confidence.LOW, False, ("an aggregator on the cross-check list",))
    issuer = tuple(d.lower().removeprefix("www.") for d in issuer_domains if d)
    if issuer and _on(h, issuer):
        kind, tier, cap, can, why = "issuer", 1, Confidence.HIGH, True, "the company's own site: primary for its own figures"
    elif _on(h, MULTILATERAL) or h.endswith(".int"):
        kind, tier, cap, can, why = "multilateral", 1, Confidence.MEDIUM, True, "a multilateral institution"
    elif CENTRAL_BANK.search(h):
        kind, tier, cap, can, why = "central_bank", 1, Confidence.MEDIUM, True, "a central bank"
    elif MARKET.search(h):
        kind, tier, cap, can, why = "market", 1, Confidence.MEDIUM, True, "an exchange or market regulator"
    elif _on(h, NEWS_AGENCIES):
        kind, tier, cap, can, why = ("news_agency", 2, Confidence.MEDIUM, True,
                                     "an official state news agency, which carries government releases verbatim")
    elif GOV.search(h):
        kind, tier, cap, can, why = "government", 1, Confidence.MEDIUM, True, "a government domain"
    elif ACADEMIC.search(h):
        kind, tier, cap, can, why = "academic", 2, Confidence.MEDIUM, True, "a university"
    elif _on(h, RATING_AND_TAX):
        kind, tier, cap, can, why = "rating_or_tax", 2, Confidence.MEDIUM, True, "a rating agency or tax adviser"
    elif _on(h, PRESS):
        kind, tier, cap, can, why = ("press", 2, Confidence.LOW, False,
                                     "established financial press: reports figures published by others")
    else:
        kind, tier, cap, can, why = "unknown", 3, Confidence.LOW, False, "a publisher with no known standing"
    reasons = [why] + (["not in the registry, so capped below high until another source agrees"]
                       if cap != Confidence.HIGH else [])
    score = 0
    if text:
        if DATE.search(text[:20000]):
            score += 1
        else:
            reasons.append("no date stated on the page")
            score -= 1
        if ATTRIBUTION.search(text[:20000]):
            score += 1
            if kind == "press":
                can = True
                reasons.append("names the primary source of the figure, so it may set it at low confidence")
        elif kind in ("press", "unknown"):
            reasons.append("does not say where the figure comes from")
        if PROMO.search(text[:5000]):
            reasons.append("promotional content")
            score -= 2
    if scheme == "http":
        reasons.append("served without encryption")
        score -= 1
    if score < 0:
        cap = _down(cap)
    return Rating(h, kind, tier, cap, can, tuple(reasons))


def lift(c: Confidence, cap: Confidence) -> Confidence:
    """A corroborated reading from a rated source: one level above its cap, never above high."""
    return _ORDER[min(3, max(_ORDER.index(c), _ORDER.index(cap) + 1))]
