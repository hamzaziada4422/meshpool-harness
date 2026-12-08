"""The source registry: which sources the research engine trusts for each DCF input, read from sources.yaml.

    reg = load()                                     # the bundled sources.yaml (or load(path) for another file)
    reg.sources_for("risk_free_local", "EG")         # [cbe, mof_egypt, method_local_rf] in the order to try
    reg.classify("https://en.wikipedia.org/wiki/X")  # UrlVerdict(status="blocked", ...)
    fig, flags = reg.admit(fig, "risk_free_usd", today)   # grade a fetched figure: tier, freshness, blocklist
    reg.validate()                                   # problems in the file, [] when it is consistent

No network. The file is plain data so a non-engineer can edit it; validate() and the registry tests catch mistakes.
"""
from __future__ import annotations

import datetime as _dt
import urllib.parse
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

from .records import RESERVED_SOURCES, Confidence, Figure, Flag, Severity

DEFAULT_PATH = Path(__file__).with_name("sources.yaml")
_LEVELS = [Confidence.NONE, Confidence.LOW, Confidence.MEDIUM, Confidence.HIGH]

COUNTRY_CODES = {"egypt": "EG", "arab republic of egypt": "EG", "egy": "EG", "saudi arabia": "SA", "ksa": "SA",
                 "sau": "SA", "kingdom of saudi arabia": "SA", "united arab emirates": "AE", "uae": "AE", "are": "AE",
                 "united states": "US", "usa": "US", "us": "US", "kuwait": "KW", "kwt": "KW", "qatar": "QA",
                 "qat": "QA", "bahrain": "BH", "oman": "OM", "jordan": "JO", "morocco": "MA", "united kingdom": "GB",
                 "uk": "GB", "nigeria": "NG", "india": "IN"}


def country_code(country: str) -> str:
    """ISO alpha-2 code for a country given by code or common name; '' when unknown."""
    c = (country or "").strip()
    if len(c) == 2 and c.isalpha():
        return c.upper()
    return COUNTRY_CODES.get(c.lower(), "")


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    tier: int
    kind: str = ""
    publisher: str = ""
    url: str = ""
    domains: tuple = ()
    regions: tuple = ()
    cadence: str = ""
    access: str = "free"
    enabled: bool = True
    max_confidence: Confidence = Confidence.HIGH
    notes: str = ""


@dataclass(frozen=True)
class InputRule:
    key: str
    unit: str
    max_age_days: int | None
    primary: tuple
    alternates: tuple
    regions: dict = field(default_factory=dict)      # code -> {"primary": (...), "alternates": (...)}
    rule: str = ""


@dataclass(frozen=True)
class UrlVerdict:
    status: str              # trusted | cross_check | blocked | unlisted
    source_id: str = ""
    tier: int = 3
    host: str = ""


def _host(url: str) -> str:
    p = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    return p.netloc.lower().split("@")[-1].split(":")[0].removeprefix("www.")


def _on(host: str, domain: str) -> bool:
    d = domain.lower().removeprefix("www.")
    return host == d or host.endswith("." + d)


LICENSED_INPUTS = ("historical_financials", "consensus", "market_price", "shares_outstanding")


class Registry:
    def __init__(self, data: dict, path: str = ""):
        self.path = path
        self.version = str(data.get("version", ""))
        self.rules = data.get("confidence_rules") or {}
        self.sources: dict[str, Source] = {}
        for sid, s in (data.get("sources") or {}).items():
            self.sources[sid] = Source(
                id=sid, name=s.get("name", sid), tier=int(s.get("tier", 3)), kind=s.get("kind", ""),
                publisher=s.get("publisher", ""), url=s.get("url", ""), domains=tuple(s.get("domains") or ()),
                regions=tuple(s.get("regions") or ()), cadence=str(s.get("cadence", "")),
                access=s.get("access", "free"), enabled=bool(s.get("enabled", True)),
                max_confidence=Confidence(s.get("max_confidence", "high")), notes=s.get("notes", ""))
        self.inputs: dict[str, InputRule] = {}
        for key, r in (data.get("inputs") or {}).items():
            regions = {code.upper(): {k: (int(v) if k == "max_age_days" else tuple(v or ())) for k, v in (o or {}).items()}
                       for code, o in (r.get("regions") or {}).items()}
            self.inputs[key] = InputRule(key=key, unit=r.get("unit", "pct"), max_age_days=r.get("max_age_days"),
                                         primary=tuple(r.get("primary") or ()),
                                         alternates=tuple(r.get("alternates") or ()), regions=regions,
                                         rule=str(r.get("rule", "")).strip())
        cc = data.get("cross_check_only") or {}
        bl = data.get("blocklist") or {}
        self.cross_check = tuple(d.lower() for d in cc.get("domains") or ())
        self.blocked = tuple(d.lower() for d in bl.get("domains") or ())
        self.block_reason = str(bl.get("reason", "")).strip()

    def licensed(self, ids) -> "Registry":
        """A copy with the paid sources in `ids` switched on and tried first for the inputs a data vendor answers.
        The user connected their own licence (Settings, Connectors); sources.yaml itself stays disabled."""
        import copy
        import dataclasses
        ids = [i for i in ids if i in self.sources and self.sources[i].access == "paid"]
        if not ids:
            return self
        r = copy.copy(self)
        r.sources = dict(self.sources)
        for i in ids:
            r.sources[i] = dataclasses.replace(self.sources[i], enabled=True)
        r.inputs = dict(self.inputs)
        for key in LICENSED_INPUTS:
            rule = self.inputs.get(key)
            if rule:
                r.inputs[key] = dataclasses.replace(rule, primary=tuple(ids) + tuple(p for p in rule.primary if p not in ids))
        return r

    # ---- lookups
    def source(self, sid: str) -> Source:
        return self.sources[sid]

    def rule(self, key: str) -> InputRule:
        return self.inputs[key]

    def order(self, key: str, country: str = "") -> tuple:
        """(primary ids, alternate ids) for the input, with the country's override applied, enabled sources only."""
        r = self.inputs[key]
        o = r.regions.get(country_code(country), {})
        prim = o.get("primary", r.primary)
        alt = o.get("alternates", r.alternates)
        ok = lambda ids: tuple(i for i in ids if i in self.sources and self.sources[i].enabled)  # noqa: E731
        prim = ok(prim)
        return prim, tuple(i for i in ok(alt) if i not in prim)

    def sources_for(self, key: str, country: str = "") -> list:
        prim, alt = self.order(key, country)
        return [self.sources[i] for i in prim + alt]

    def classify(self, url: str) -> UrlVerdict:
        """What the registry says about a URL: blocked first, then cross-check-only, then a listed source's domain."""
        if not url:
            return UrlVerdict("unlisted")
        h = _host(url)
        if any(_on(h, d) for d in self.blocked):
            return UrlVerdict("blocked", host=h)
        if any(_on(h, d) for d in self.cross_check):
            return UrlVerdict("cross_check", tier=3, host=h)
        best = None
        for s in self.sources.values():
            if s.enabled and any(_on(h, d) for d in s.domains):
                if best is None or s.tier < best.tier:
                    best = s
        if best:
            return UrlVerdict("trusted", best.id, best.tier, h)
        return UrlVerdict("unlisted", tier=3, host=h)

    def rate(self, url: str, text: str = "", issuer_domains=()):
        """A rating for a page the registry does not list (rating.py): who publishes it, whether it is primary, dated
        and safe. A listed source keeps its registry tier; this is for everything else."""
        from . import rating as _R
        return _R.rate(url, text=text, issuer_domains=issuer_domains, blocked=self.blocked,
                       cross_check=self.cross_check)

    def is_blocked(self, url: str) -> bool:
        return self.classify(url).status == "blocked"

    # ---- grading
    def max_age(self, key: str, country: str = ""):
        """The freshness rule for an input, with the country's override (a monthly auction market needs a longer
        window than a weekly one)."""
        r = self.inputs.get(key)
        if r is None:
            return None
        return r.regions.get(country_code(country), {}).get("max_age_days", r.max_age_days)

    def grade(self, fig: Figure, key: str, today: _dt.date, corroborated: bool = False, rating=None,
              country: str = "") -> tuple:
        """(Confidence, [Flag]) for a figure used as input `key`. Starts from the source's tier, drops a level when
        stale, rises a level when an independent source corroborates it, and is capped by the source's
        max_confidence. A blocked URL is a BLOCK flag and confidence NONE."""
        flags = []
        sid = fig.source.source_id
        verdict = self.classify(fig.source.url) if fig.source.url else None
        if verdict and verdict.status == "blocked":
            flags.append(Flag("blocked_source", Severity.BLOCK,
                              f"{verdict.host} is on the blocklist ({self.block_reason or 'not a reliable source'}); "
                              "find the primary source instead.", key))
            return Confidence.NONE, flags
        start = {int(k): v for k, v in (self.rules.get("tier_start") or {1: "high", 2: "medium", 3: "low"}).items()}
        cap = Confidence.HIGH
        if sid in self.sources:
            src = self.sources[sid]
            tier = src.tier
            cap = src.max_confidence
            if not src.enabled:
                flags.append(Flag("disabled_source", Severity.BLOCK,
                                  f"{src.name} is not enabled (access: {src.access}); the owner has to approve it.", key))
                return Confidence.NONE, flags
            if verdict and verdict.status != "unlisted" and src.domains and not any(_on(verdict.host, d) for d in src.domains):
                flags.append(Flag("url_mismatch", Severity.REVIEW,
                                  f"the URL is on {verdict.host}, which is not a domain of {src.name}.", key))
            if key in self.inputs:
                prim, alt = self.order(key)
                allowed = set(prim + alt) | {i for o in self.inputs[key].regions.values() for k, v in o.items()
                                             if k != "max_age_days" for i in v}
                if sid not in allowed and sid not in RESERVED_SOURCES:
                    flags.append(Flag("source_not_listed_for_input", Severity.INFO,
                                      f"{src.name} is not listed for {key}; confidence is capped at medium.", key))
                    cap = min(cap, Confidence.MEDIUM, key=lambda c: c.rank)
        elif sid in ("statements", "user"):
            tier = 1
        elif sid == "derived":
            tier = max([i.source.tier or 2 for i in fig.inputs] or [2])
        elif sid == "unlisted" and verdict and verdict.status == "trusted":
            tier, cap = verdict.tier, self.sources[verdict.source_id].max_confidence   # a listed domain after all
        elif fig.source.url and verdict and verdict.status == "unlisted" and sid not in ("convention",):
            r = rating or self.rate(fig.source.url)  # a page the registry has never seen: rate it on its merits
            tier, cap = r.tier, r.max_confidence
            if not r.can_set:
                tier, cap = 3, min(cap, Confidence.LOW, key=lambda c: c.rank)
            flags.append(Flag("unlisted_source", Severity.INFO if r.can_set else Severity.REVIEW,
                              "Not in the registry; rated " + r.summary() + ".", key))
            if corroborated and r.can_set:
                from . import rating as _R
                cap = _R.lift(cap, cap)
        else:                                        # 'unlisted', 'convention', or an id not in the file
            tier = 3
        if verdict and verdict.status == "cross_check":
            tier, cap = 3, Confidence.LOW
            flags.append(Flag("cross_check_only", Severity.REVIEW,
                              f"{verdict.host} may corroborate a figure but cannot set one.", key))
        level = _LEVELS.index(Confidence(start.get(tier, "low")))
        rule = self.inputs.get(key)
        age = fig.age_days(today)
        max_age = self.max_age(key, country)
        if rule and max_age is not None:
            if age is None and sid not in ("user", "convention"):
                flags.append(Flag("undated", Severity.REVIEW, f"the figure for {key} has no as-of date.", key))
                level -= int(self.rules.get("stale_drops", 1))
            elif age is not None and age > max_age:
                flags.append(Flag("stale", Severity.REVIEW,
                                  f"the figure for {key} is {age} days old; the freshness rule is {max_age} days.",
                                  key))
                level -= int(self.rules.get("stale_drops", 1))
        if age is not None and age < -1:
            flags.append(Flag("future_date", Severity.REVIEW, f"the as-of date {fig.source.as_of} is in the future.", key))
        if corroborated:
            level += int(self.rules.get("corroborated_raises", 1))
        level = max(1, min(level, _LEVELS.index(cap)))
        return _LEVELS[level], flags

    def admit(self, fig: Figure, key: str, today: _dt.date, corroborated: bool = False, rating=None,
              country: str = "") -> tuple:
        """(the figure with its tier and confidence filled in, flags). The engine calls this on every fetched figure."""
        conf, flags = self.grade(fig, key, today, corroborated, rating, country)
        sid = fig.source.source_id
        tier = self.sources[sid].tier if sid in self.sources else (1 if sid in ("statements", "user") else 3)
        if sid == "unlisted" and fig.source.url and self.classify(fig.source.url).status == "trusted":
            tier = self.classify(fig.source.url).tier
        if sid not in self.sources and sid not in ("statements", "user", "convention") and fig.source.url and \
                self.classify(fig.source.url).status == "unlisted":
            r = rating or self.rate(fig.source.url)
            tier = r.tier if r.can_set else 3
        return replace(fig, confidence=conf, source=replace(fig.source, tier=tier)), flags

    def corroborates(self, a: Figure, b: Figure) -> bool:
        """Two readings agree within the registry's tolerance and come from different sources (and hosts)."""
        if not isinstance(a.value, (int, float)) or not isinstance(b.value, (int, float)):
            return False
        if a.source.source_id == b.source.source_id:
            return False
        if a.source.url and b.source.url and _host(a.source.url) == _host(b.source.url):
            return False
        tol = float(self.rules.get("corroboration_tolerance", 0.10))
        den = max(abs(a.value), abs(b.value), 1e-12)
        return abs(a.value - b.value) / den <= tol

    # ---- consistency of the file itself
    def validate(self) -> list:
        """Problems in the registry file as plain sentences; [] when it is consistent."""
        out = []
        for key, r in self.inputs.items():
            ids = list(r.primary) + list(r.alternates) + [i for o in r.regions.values() for k, v in o.items()
                                                          if k != "max_age_days" for i in v]
            for i in ids:
                if i not in self.sources:
                    out.append(f"input {key} names source {i!r}, which is not defined under sources")
            if not self.order(key)[0] and not self.order(key)[1]:
                out.append(f"input {key} has no enabled source")
            for code in r.regions:
                if len(code) != 2 or not code.isalpha():
                    out.append(f"input {key} has region {code!r}; use an ISO 3166 alpha-2 code")
            if r.max_age_days is not None and (not isinstance(r.max_age_days, int) or r.max_age_days <= 0):
                out.append(f"input {key} has max_age_days {r.max_age_days!r}; use a positive whole number")
        for sid, s in self.sources.items():
            if s.tier not in (1, 2, 3):
                out.append(f"source {sid} has tier {s.tier}; use 1, 2 or 3")
            if s.access == "paid" and s.enabled:
                out.append(f"source {sid} is paid and enabled; paid sources need the owner's approval first")
            for d in s.domains:
                if any(_on(d.lower(), b) for b in self.blocked):
                    out.append(f"source {sid} lists {d}, which is on the blocklist")
                if any(_on(d.lower(), c) for c in self.cross_check):
                    out.append(f"source {sid} lists {d}, which is cross-check only")
            if sid in RESERVED_SOURCES and sid != "statements":
                out.append(f"source id {sid} is reserved")
        for d in self.cross_check:
            if any(_on(d, b) for b in self.blocked):
                out.append(f"{d} is both cross-check only and blocked")
        return out


def load(path: str | Path | None = None) -> Registry:
    p = Path(path) if path else DEFAULT_PATH
    with open(p, encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return Registry(data, str(p))


def load_for_user() -> Registry:
    """The bundled registry with the user's connected data vendors switched on (none: the plain registry)."""
    reg = load()
    try:
        from meshpool_harness import marketdata
        return reg.licensed(marketdata.source_ids())
    except Exception:  # noqa: BLE001 - a connector problem must never stop a valuation
        return reg
