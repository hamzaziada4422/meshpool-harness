"""Route a request to a harness spec, a language pack, a lane and a backend agent.

Stage 0, signals (signals.py), decides most requests for free. Stage 1, a single JSON-only call on the cheapest model,
runs only when the signals disagree or say nothing and a client is given. The backend agent (Meshpool Code, Pi,
Codex...) is then picked by harness_router from the benchmark table for the spec's category: quality first, then
cost, then time.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from dataclasses import asdict, dataclass, field

from meshpool_harness import pace as PACE

from . import profiles as PROF
from . import signals as S
from .packs import PACKS
from .specs import SPECS, get


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


_SMALLTALK = re.compile(r"^\s*(?:hi|hello|hey|yo|thanks?(?: you)?(?: so much)?|thx|ty|ok(?:ay)?|cool|great|nice|"
                        r"awesome|perfect|got it|sounds good|lgtm|good (?:morning|afternoon|evening))\W*$", re.I)
PRIORITY = ["docs", "data", "browser", "automation", "research", "code", "writing"]   # tie-break between families
CONFIDENT = 0.6
MAX_CLASSIFY_CHARS = 8000


@dataclass
class Route:
    spec: str                         # chat, code.debug, research, ...
    family: str                       # chat, code, research, data, docs, browser, automation, general
    sub: str = ""                     # debug, build, ... for code
    variant: str = ""                 # the kind of debug or build job: syntax, test, exception, regression, perf...
    language: str = ""                # a pack id when one applies
    lane: str = "task"                # chat (answer fast), task, deep
    difficulty: str = "normal"        # easy | normal | hard
    base: str = "work"                # built-in profile that runs it: code | work
    confidence: float = 1.0
    reason: str = ""
    used_model_call: bool = False
    signals: dict = field(default_factory=dict)
    ms: float = 0.0
    profile: str = ""                 # the harness profile this route runs under (profiles.py); "" = not resolved
    settings: dict = field(default_factory=dict)   # that profile's complete settings (engine, plan, review, ...)
    harness: str = ""                 # the agent harness the scorecard picks (harness_select.py); "" = not asked
    harness_reason: str = ""          # why; set only when MH_HARNESS_ROUTER=1
    category: str = ""                # the classifier's category for that pick
    decision_id: str = ""             # the routing log's id for this pick (harness_select.log_outcome)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def label(self) -> str:
        """Short text for the chat's route chip: "Debug · Python"."""
        parts = [get(self.spec).name]
        if self.variant:
            parts.append({"perf": "Performance", "cli": "CLI", "api": "API", "ui": "UI"}.get(
                self.variant, self.variant.capitalize()))
        if self.language:
            parts.append({"typescript": "TypeScript", "javascript": "JavaScript", "csharp": "C#", "cpp": "C++"}.get(
                self.language, self.language.capitalize()))
        return " · ".join(parts)

    @property
    def chip(self) -> str:
        """The route chip's text: the label plus the harness profile when it is not the default "full"."""
        return self.label + (f" [{self.profile}]" if self.profile and self.profile != "full" else "")

    @property
    def engine(self) -> str:
        """Which bundled agent the profile asks for: meshpool (wired), pi or hermes (exposed for the app)."""
        return (self.settings or {}).get("engine") or "meshpool"


def _decide(text: str, files: list[str], workdir: str | None, kind: str) -> Route:
    text = S.cap_text(text)
    files = files or []
    err = S.pasted_error(text)
    langs = S.languages_in(text, files)
    fams = S.families(text, files)
    repo = S.is_repo(workdir)
    pace = PACE.classify(text, bool(files))
    lane = {"quick": "chat", "deep": "deep"}.get(pace, "task")
    papers = not err and S.only_documents(text, files, workdir)
    if papers:
        fams.pop("code", None)            # "class", "test", "commit" about documents: no code to work on
    sig = {"error": err, "languages": langs, "families": fams, "repo": repo, "pace": pace}

    fam, why, conf = "", "", 0.5
    if err:
        fam, why, conf = "code", f"a pasted {err} error", 0.95
    elif kind != "code" and not files and S.snippet_request(text):
        fam, why, conf, lane = "chat", "a request for a short snippet", 0.85, "chat"
    elif _SMALLTALK.match(text or "") and not files:
        fam, why, conf, lane = "chat", "a greeting or thanks", 0.9, "chat"
    elif kind == "code" and not papers:
        other = {k: v for k, v in fams.items() if k not in ("code", "research")}
        if repo or langs or any(S.EXT_LANG.get(Path(f).suffix) for f in files):
            other.pop("docs", None)        # "the sales report is wrong" in a code project is code, not a document
            other.pop("automation", None)  # "the daily job runs at the wrong time": the code's domain, not a schedule
        top = max(other, key=other.get) if other else ""
        no_code = not (repo or langs or fams.get("code") or any(S.EXT_LANG.get(Path(f).suffix) for f in files))
        if top and no_code and (top == "writing" or (top == "docs" and re.search(r"\battached\b", text or "", re.I))):             # translate / draft / summarise in a Code chat, with nothing about code
            fam, why, conf = top, f"{top} words, no code in the request", 0.7
        elif top and other[top] >= 2 and other[top] > fams.get("code", 0) + 1:
            fam, why, conf = top, f"{top} words in a Code chat", 0.7
        else:
            fam, why, conf = "code", "Code mode", 0.8 if (fams.get("code") or langs or repo) else 0.6
    elif fams:
        ranked = sorted(fams, key=lambda f: (-fams[f], PRIORITY.index(f)))
        fam = ranked[0]
        gap = fams[fam] - (fams[ranked[1]] if len(ranked) > 1 else 0)
        conf = min(0.95, 0.6 + 0.1 * fams[fam] + 0.05 * gap)
        why = f"{fam} words ({fams[fam]:g})"
        if fam == "code" and not (langs or repo or files) and lane == "chat":
            fam, why = "chat", "a quick question about code"
    elif papers and lane != "chat":
        fam, why, conf = "docs", "only documents in hand", 0.7
    else:
        fam, why, conf = ("chat", "a short question", 0.75) if lane == "chat" else ("general", "no strong signal", 0.45)

    sub, language, var = "", "", ""
    if fam == "code":
        sub, _ = S.code_sub(text, bool(err))
        if lane == "chat" and sub == "build" and not err:
            sub = "explain"
        best = max(langs, key=langs.get) if langs else ""
        language = err or best or (S.project_language(workdir) or "")
        language = language if language in PACKS else ""
        spec = f"code.{sub}"
        var = S.variant(sub, text)
    elif fam in ("chat", "writing"):
        spec, fam = "chat", "chat"
        if lane == "task" and not files:
            lane = "chat"             # rewriting or drafting text needs no agent loop
    elif fam in SPECS:
        spec = fam
    else:
        spec = "general"
    deep_research = bool(re.search(r"\b(sources|citations?|cite|report|landscape|due diligence|literature|deep dive|"
                                   r"compare|comparison|in[- ]depth|thorough)\b", text or "", re.I))
    if lane == "chat" and (spec == "general" or (spec == "research" and not deep_research)):
        spec = "chat"                 # a quick lookup: the chat spec answers and uses one search when needed
    elif lane == "chat" and spec in ("research", "docs", "data", "automation", "browser"):
        lane = "task"                 # a named deliverable or a sourced study is not a quick answer

    if lane == "chat" and (kind != "code" or papers) and _asks_deliverable(text):
        # a deck, paper, memo or model asked for is never a quick chat answer: the chat lane has no office engines,
        # so "Should Ferrari acquire Pirelli? A board paper for Ferrari's CEO, at most 15 pages ..." (pace "quick",
        # three research words) came back as a chat reply with no file, run after run (staging stress, Dec 2026)
        lane = "task"
        if spec == "chat":
            spec, fam = "docs", "docs"
            why = "a named deliverable (deck, paper, memo or model)"
    n = len((text or "").split())
    difficulty = ("easy" if lane == "chat" or (n <= 25 and not files) else
                  "hard" if lane == "deep" or n > 250 or len(files) > 3 or len([v for v in fams.values() if v]) > 2
                  else "normal")
    return Route(spec=spec, family=fam if fam in ("chat", "code") or fam in SPECS else "general", sub=sub,
                 variant=var if fam == "code" else "",
                 language=language, lane=lane, difficulty=difficulty, base=get(spec).base, confidence=round(conf, 2),
                 reason=why, signals=sig)


def _asks_deliverable(text: str) -> bool:
    try:
        from meshpool_harness.office_intent import styled_deliverable
        return styled_deliverable(text or "")
    except Exception:  # noqa: BLE001 - routing must never fail a task
        return False


def _ask_model(text: str, files: list[str], client, model: str) -> tuple[str, float] | None:
    ids = sorted(SPECS)
    prompt = ("Classify the request into exactly one harness id. Ids: " + ", ".join(ids) + ". code.* is software work "
              "in a project (debug = something is broken, build = new code, refactor, review, test, terminal = "
              "install/config/devops, explain = questions about code). chat = a question or rewrite answerable "
              "without files. Reply with JSON only: {\"id\": \"...\", \"confidence\": 0-1}.\n"
              f"Request: {text[:1500]}\nAttached: {', '.join(files) or 'none'}")
    try:
        resp = client.chat(model=model, messages=[{"role": "user", "content": prompt}], max_tokens=40,
                           temperature=0.0, task_id="router", role="router",
                           extra={"response_format": {"type": "json_object"}})
        txt = resp["choices"][0]["message"].get("content") or "{}"
        d = json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
        sid = str(d.get("id", ""))
        return (sid, float(d.get("confidence", 0.5))) if sid in SPECS else None
    except Exception:  # noqa: BLE001 - routing must never fail a task
        return None


def route(text: str, files: list[str] | None = None, workdir: str | None = None, kind: str = "cowork",
          client=None, model: str | None = None, force: str | None = None) -> Route:
    """The route for a new task. force: a spec id the user picked (e.g. from /debug or the route chip)."""
    t0 = time.perf_counter()
    files = files or []
    if text and len(text) > MAX_CLASSIFY_CHARS:    # a huge paste: the start and the end say what is asked
        h = MAX_CLASSIFY_CHARS // 2
        text = text[:h] + "\n" + text[-h:]
    if force and force in SPECS:
        r = _decide(text, files, workdir, kind)
        sp = get(force)
        r.spec, r.base, r.confidence, r.reason = force, sp.base, 1.0, "picked by the user"
        r.family = force.split(".")[0]
        r.sub = force.split(".", 1)[1] if "." in force else ""
    else:
        r = _decide(text, files, workdir, kind)
        if r.confidence < CONFIDENT and client is not None:
            from meshpool_harness import providers as PV
            got = _ask_model(text, files, client, model or S.env_fast_model() or PV.DEFAULT_MODEL)
            r.used_model_call = True
            if got and got[1] >= 0.5:
                sid, c = got
                changed = sid != r.spec
                if changed:
                    r.reason = f"model classification (rules said {r.spec})"
                r.spec, r.confidence, r.base = sid, round(c, 2), get(sid).base
                r.family = sid.split(".")[0]
                r.sub = sid.split(".", 1)[1] if "." in sid else ""
                if changed:                       # the rules' variant, language and lane described the old spec
                    r.variant = S.variant(r.sub, text) if r.family == "code" and r.sub else ""
                    if r.family != "code":
                        r.language = ""
                    if sid == "chat":
                        r.lane = "chat"
                    elif r.lane == "chat" and sid != "chat":
                        r.lane = "task"
    r.profile, r.settings = PROF.resolve(r)
    if os.environ.get("MH_HARNESS_ROUTER") == "1" and not force:
        try:                                    # which agent harness runs it; never fails a task
            from . import harness_select as HS
            h = HS.select(text, workdir, model, files=files, kind=kind, client=client, route=r)
            r.harness, r.harness_reason, r.category = h["harness"], h["reason"], h["category"]
            r.decision_id = h.get("decision_id", "")
            r.used_model_call = r.used_model_call or bool(h["classifier_tokens"])
            if h["profile"] and h["profile"] != r.profile and not PROF.forced():   # the engine runs under the profile the scorecard chose
                r.profile, r.settings = h["profile"], PROF.settings(h["profile"]) or r.settings
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "hrouter.route.route")
    r.ms = round((time.perf_counter() - t0) * 1000, 2)
    return r


def _keys(r: Route) -> list[str]:
    """Spec keys from general to most specific: code.debug, code.debug.perf, code.debug.python, code.debug.perf.python."""
    ks = [r.spec]
    if r.variant:
        ks.append(f"{r.spec}.{r.variant}")
    if r.language:
        ks.append(f"{r.spec}.{r.language}")
        if r.variant:
            ks.append(f"{r.spec}.{r.variant}.{r.language}")
    return ks


def _methods(r: Route) -> str | None:
    """The spec-text set the route's profile selects (None: the built-in texts)."""
    return (getattr(r, "settings", None) or {}).get("methods") or None


def method_summary(r: Route) -> str:
    """One short sentence of the route's method (the first sentence of its spec addon), '' when it has none."""
    from .specs import overrides
    base, ov = get(r.spec).addon, overrides(_methods(r))
    for k in _keys(r):
        if ov.get(k, {}).get("addon") is not None:
            base = ov[k]["addon"]
    m = re.match(r"\s*(.+?(?:[.!?](?=\s)|\n|$))", base or "", re.S)
    return " ".join(m.group(1).split())[:200] if m else ""


def addon(r: Route) -> str:
    """The prompt text a route adds: the spec's method, the sub-subtask's method, the language pack, and any
    data-driven overrides (most specific wins for "addon"; every "addon_extra" adds up)."""
    from .specs import VARIANT_ADDON, overrides
    sp, ov = get(r.spec), overrides(_methods(r))
    base = sp.addon
    for k in _keys(r):
        if ov.get(k, {}).get("addon") is not None:
            base = ov[k]["addon"]
    parts = [base] if base else []
    if r.variant and VARIANT_ADDON.get(f"{r.spec}.{r.variant}"):
        parts.append(VARIANT_ADDON[f"{r.spec}.{r.variant}"])
    if r.language and r.family == "code":
        parts.append(PACKS[r.language].prompt)
    parts += [ov[k]["addon_extra"] for k in _keys(r) if ov.get(k, {}).get("addon_extra")]
    return ("\n\n[Harness: " + r.label + "]\n" + "\n".join(parts)) if parts else ""


def dropped(r: Route) -> set:
    from .specs import overrides
    drop, ov = set(get(r.spec).drop), overrides(_methods(r))
    for k in _keys(r):
        if "drop" in ov.get(k, {}):
            drop = set(ov[k]["drop"])
    return drop


def tools(r: Route) -> list[str]:
    from .specs import overrides
    t, ov = list(get(r.spec).tools), overrides(_methods(r))
    for k in _keys(r):
        if "tools" in ov.get(k, {}):
            t = list(ov[k]["tools"])
    return t
