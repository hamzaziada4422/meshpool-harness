"""The end-of-turn review loop of a deliverable turn, after the Edita run (docs/dev/EDITA_RUN_PLAN.md, phase 1).

The owner's Edita DCF chat (Dec 11, 2026, $8.97) had a usable workbook at step 62 and patched it for 230 more steps:
check_workbook stayed at "8 passed, 4 did not pass" across 25 rebuilds, the value per share never moved, the review
rounds asked for hardcode cleanup, print layout and a cover while nothing asked whether the valuation made sense, the
agent took up four of its own offers, and it reported "all checks pass" from a Checks sheet it wrote itself after the
check budget ran out. This module holds the parts that stop that:

- Review order (stage_of): every finding of a finish check has a stage, substance -> integrity -> hygiene ->
  presentation. A later stage's findings are not sent back while an earlier stage fails (MH_REVIEW_ORDER=0 off).
- Deliver first: once the deliverable opens, recalculates and passes substance and integrity, polish (hygiene,
  presentation) gets MH_POLISH_ROUNDS send-backs per turn (default 1). What is left then is under "Checked" in the footer.
- Loop breaker (note_rebuild, fingerprint): after each rebuild of a deliverable, its main output values and the last
  checker pass count. When neither changed across MH_REBUILD_STALL rebuilds in a row (default 5; 0 off), building
  stops and the model says what is blocked, with the file as it stands.
- Consent (hands_back): a reply that asks the user to choose, or offers a next step, ends the turn. The nudges that
  push a reply on do not fire on it, and a send-back for a real defect says not to take up the offer.
- The reply (_review_closing): it says what the file is and what the person must know or do, never a check or a count of
  checks (filereply.py). "All checks pass" over a file with something still wrong is taken out; a real problem is said.

ReviewLoopMixin is mixed into agent.core.Agent; the hooks in core.py are one line each."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from meshpool_harness.agent import after_build as AB
from meshpool_harness.core.swallowed import swallowed

STAGES = ("substance", "integrity", "hygiene", "presentation")
POLISH = frozenset({"hygiene", "presentation"})
CHECK_TOOLS = ("check_workbook", "check_deck", "check_document")
_OFFICE = (".xlsx", ".xlsm", ".pptx", ".docx")


def order_on() -> bool:
    return os.environ.get("MH_REVIEW_ORDER", "1") != "0"


def _int_env(key: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(key, str(default)) or 0))
    except ValueError:
        return default


def polish_rounds() -> int:
    """Polish send-backs (hygiene, presentation) a turn may make on its own once the deliverable works."""
    return _int_env("MH_POLISH_ROUNDS", 1)


def stall_after() -> int:
    """Rebuilds in a row that change neither the main results nor the checker count before building stops; 0 off."""
    return _int_env("MH_REBUILD_STALL", 5)


# ---------- the review order --------------------------------------------------------------------------------------
# forge's Excel rules (engines/forge/rules.yaml): errors, checks, circularity, balance, tie-outs, recomputation and signs
# are integrity; typed numbers, literals, consistency, the diff and macros are hygiene; formatting is presentation
_RULE_STAGE = {"X0": "integrity", "X3": "integrity", "X4": "integrity", "X5": "integrity", "X6": "integrity",
               "X7": "integrity", "X12": "integrity", "X14": "integrity",
               "X1": "hygiene", "X2": "hygiene", "X8": "hygiene", "X9": "hygiene", "X11": "hygiene", "X13": "hygiene",
               "X10": "presentation", "P22": "integrity", "P13": "hygiene"}
# engines/forge/ooxml_check: the file opens without a repair prompt
_RULE_STAGE.update(dict.fromkeys(("opens", "zip", "xml_syntax", "schema", "content_type", "broken_relationship",
                                  "duplicate_shape_id", "slide_ids", "table_grid", "office_value"), "integrity"))
# the DCF MD rubric (engines/valuation/dcf_md.py ITEMS) by key: does the valuation make sense is substance
_DCF_STAGE = {"errors": "integrity", "deck_ties": "integrity",
              "sources": "hygiene", "beta_source": "hygiene", "live_formulas": "hygiene", "research_sourced": "hygiene",
              "sens_wacc_g": "hygiene", "sens_wacc_exit": "hygiene", "scenarios": "hygiene",
              "structure": "presentation", "football_complete": "presentation", "reference_depth": "presentation"}
_SHEETS_HYGIENE = {"hardcoded_number"}
_INTEGRITY = re.compile(
    r"#(?:REF|VALUE|DIV/0|NAME|N/A|NUM|NULL)|\berror (?:values?|cells?)\b|\bformula errors?\b|\bcircular|"
    r"\bdo(?:es)?(?: not|n.t) (?:tie|balance|open)\b|\bnot tying\b|\btie[- ]?outs?\b|\bchecks? (?:sheet|tab|rows?)\b|"
    r"\bcan(?:not|.t) fail\b|\bplugs?\b|\brepair prompt|\bcorrupt|\bunreadable\b|\bno (?:cached )?values?\b|"
    r"\bbroken (?:formula|link|reference)s?\b|\bsign errors?\b|\bplaceholders?\b", re.I)
_HYGIENE = re.compile(
    r"\bhard[- ]?cod|\btyped[- ]?in\b|\btyped (?:numbers?|values?|figures?|constants?)\b|\bliterals?\b|"
    r"\bconstants? (?:inside|in) (?:a |the )?formula|\binput cells?\b|\bnamed (?:inputs?|ranges?|cells?)\b|"
    r"\blabell?ed (?:inputs?|cells?)\b|\bsource column\b|\b(?:no|missing|without) (?:a )?sources?\b|\bunsourced\b|"
    r"\blive formulas?\b|\bmacros?\b|\bblue (?:font|inputs?)\b|\bcolou?r convention\b|\binconsistent formulas?\b", re.I)
_PRESENTATION = re.compile(
    r"\bprint|\bpage (?:setup|layout|breaks?|edges?|width)\b|\bfit to (?:page|width)\b|\blayout|\bcover\b|\btitles?\b|"
    r"\bbullets?\b|\bfonts?\b|\btypeface|\bcolou?rs?\b|\bnumber formats?\b|\bformatt|\bfrozen\b|\bfreez|"
    r"\bcolumn widths?\b|\bwrap|\bcut off\b|\bwhitespace\b|\bspacing\b|\balign|\bstyl(?:e|ing)\b|\breadab|\bslides?\b|"
    r"\bheader rows?\b|\bparenthes|\blegends?\b", re.I)
_SUBSTANCE = re.compile(
    r"\bmarket (?:price|gap|value|cap)\b|\bimplied\b|\bev ?/ ?ebitda\b|\bmultiples?\b|\bdiscount rate|\bwacc\b|"
    r"\bcost of (?:equity|capital|debt)\b|\brisk[- ]free\b|\bcountry risk\b|\bterminal\b|\bgordon\b|\bper[- ]share\b|"
    r"\bequity value\b|\benterprise value\b|\bfair value\b|\bvaluation\b|\bundervalu|\bovervalu|\bupside\b|"
    r"\bdownside\b|\birr\b|\bmoney multiple\b|\bmoic\b|\brevenue\b|\b(?:ebitda|operating|gross|net) margins?\b|"
    r"\bgrowth\b|\bsanity\b|\bimplausib|\bunrealistic\b|\bnot credible\b|\bdouble[- ]?count|\binflation\b|"
    r"\bcurrenc|\bexchange rate\b|\bdevaluation\b|\bdilut|\bshare count\b|\bnet debt\b|\bbridge\b|\brecommend|"
    r"\banswer", re.I)


def stage_of(rule: str = "", text: str = "", default: str = "hygiene") -> str:
    """The review stage of one finding: by its rule when the rule is known, else by its words. Words go integrity,
    hygiene, presentation, then substance: "the cover must show the value per share" is about the cover, "hardcoded
    WACC" about a typed number, and only a finding about the figures themselves is substance."""
    r = str(rule or "").strip()
    key = r.split(":", 1)[1] if ":" in r else r
    if r in _RULE_STAGE:
        return _RULE_STAGE[r]
    if re.fullmatch(r"P\d+", r):
        return "presentation"                     # the deck rules are layout and wording, P13 and P22 above aside
    if r.lower().startswith("dcf:"):
        return _DCF_STAGE.get(key, "substance")
    if r.startswith("sheets:"):
        return "hygiene" if key in _SHEETS_HYGIENE else _text_stage(text, "integrity")
    if r == "md:source_missing":
        return "hygiene"
    return _text_stage(text, default)


def _text_stage(text: str, default: str) -> str:
    t = str(text or "")
    for stage, rx in (("integrity", _INTEGRITY), ("hygiene", _HYGIENE), ("presentation", _PRESENTATION),
                      ("substance", _SUBSTANCE)):
        if rx.search(t):
            return stage
    return default


def earliest(stages) -> str:
    """The first stage in review order among `stages` ("" for none)."""
    got = set(stages)
    return next((s for s in STAGES if s in got), "")


def finding_lines(text: str, limit: int = 8) -> list[str]:
    """The finding lines of a send-back message ("- ..." items). A message without any has no findings: its sentences
    are meshpool's instructions to the model, and they were listed to the user as points not fixed yet."""
    lines = [ln.strip()[2:].strip() for ln in _words(text).splitlines() if ln.strip().startswith(("- ", "* "))]
    return [ln[:240] for ln in lines[:limit] if ln]


def _words(text) -> str:
    if isinstance(text, list):
        text = " ".join(p.get("text", "") for p in text if isinstance(p, dict) and p.get("type") == "text")
    return str(text or "")


def stage_of_lines(lines: list, default: str) -> str:
    return earliest(stage_of("", ln, default) for ln in lines) or default


def stage_of_message(text, default: str) -> str:
    """The stage of a send-back message: from its findings, else from its first two sentences."""
    first = re.split(r"(?<=[.!?])\s+", re.sub(r"\[[^\]]*\]\s*", "", _words(text)).strip())[:2]
    return stage_of_lines(finding_lines(text) or [s for s in first if s], default)


# ---------- consent: a reply that hands the turn back to the user ------------------------------------------------------
# "Shall I proceed?" alone asks leave to go on with the task the user gave (in Full access AUTO_GO answers it); a choice
# ("Which do you want?") or an offer of more work ("Want me to add a second valuation case?") is the user's to answer.
_GO_ON_ONLY = re.compile(r"(?i)^\W*(?:(?:shall|should|can|may) I|(?:do you )?want me to|would you like me to)\s+"
                         r"(?:go ahead|proceed|continue|keep going|carry on|move on)(?: (?:with|to) [^?]{1,60})?\W*$")
_CHOICE = re.compile(r"(?i)\bwhich\b|\bor\b|\beither\b|\bprefer\b|\brather\b")
# a question that offers work or asks for a choice; "Can you ask me again in a moment?" is neither
_OFFER_Q = re.compile(r"(?i)\b(?:(?:shall|should|can|could|may) (?:I|we)|(?:want|like) me to|would you like|do you want|"
                      r"would you prefer|do you prefer|is that (?:ok|okay|fine|what you want)|ok(?:ay)? to)\b")


def hands_back(final: str) -> str:
    """The sentence of a reply's last two paragraphs that asks the user to choose or offers a next step ("Which do you
    want?", "Want me to add a second valuation case ...?", "Say the word ..."), or "". Such a reply ends the turn."""
    paras = [p for p in re.split(r"\n\s*\n", str(final or "").strip()) if p.strip()]
    tail = " ".join(" ".join(re.sub(r"[*_`#>]", "", p).split()) for p in paras[-2:])
    go_on = False
    for sent in re.split(r"(?<=[.!?])\s+", tail):
        s = sent.strip()
        if not s.endswith(("?", "؟")):
            continue
        if _GO_ON_ONLY.search(s) and not _CHOICE.search(s):
            go_on = True
            continue
        if _CHOICE.search(s) or _OFFER_Q.search(s):
            return s[:200]
    if go_on:
        return ""
    try:
        from meshpool_harness.agent.core import offers_instead
        return offers_instead(final)
    except Exception as e:  # noqa: BLE001 - no offer found is the safe answer
        swallowed(e, "agent.review_loop.hands_back")
        return ""


CONSENT_NOTE = ("\n\nYour reply above ended by asking the user to choose or by offering a next step. Fix only "
                "what this note names. Do not pick an option for the user and do not start the work you offered: that "
                "waits for their answer. End your reply with the same question or offer.")


# ---------- checker results ---------------------------------------------------------------------------------------------
def checker_result(tool: str, out: str, file: str = "") -> dict | None:
    """{"tool", "file", "failed"} of one checker run, read from the first line of its report (engines/forge/findings.py);
    None when it did not run."""
    from engines.forge.findings import counts
    text = str(out or "")
    n = counts(text)
    if n is None:
        return {"tool": tool, "file": file, "failed": 0} if tool == "check_document" and "opens and reads correctly" in text else None
    return {"tool": tool, "file": file, "failed": n["failed"]}


def result_words(res: dict) -> str:
    """"model.xlsx: 4 things to put right", for the model."""
    n = res["failed"]
    return (f"{Path(str(res.get('file') or '')).name or 'the file'}: "
            + (f"{n} thing{'s' if n != 1 else ''} to put right" if n else "nothing to put right"))


_ALL_PASS = re.compile(
    r"(?i)\ball (?:of )?(?:the )?(?:\w+ )?(?:integrity |quality |workbook |model |deck |document )?checks?\b"
    r"[^.!?\n]{0,30}?\b(?:pass|passed|passes|passing|clear|cleared|are green|tie)\b"
    r"|\bpass(?:es|ed)? (?:all|every) (?:\w+ )?checks?\b|\bevery check (?:passes|passed)\b"
    r"|\bno checks? (?:fail|failed|fails)\b")


def correct_claims(final: str, last: dict | None) -> str:
    """The reply without each sentence that says all checks pass, when the last look at the file still found something to put
    right. A Checks sheet the agent wrote itself does not make it so."""
    text = str(final or "")
    if not last or not last.get("failed") or not _ALL_PASS.search(text):
        return text
    from meshpool_harness.filereply import of_theirs
    out = text
    for m in reversed(list(_ALL_PASS.finditer(text))):
        if of_theirs(text[m.end():]):
            continue
        a = max(text.rfind(ch, 0, m.start()) for ch in ".!?\n") + 1
        ends = [i for i in (text.find(ch, m.end()) for ch in ".!?\n") if i >= 0]
        b = (min(ends) + 1) if ends else len(text)
        if text[b - 1:b] == "\n":
            b -= 1
        out = out[:a] + out[b:]
    return re.sub(r"[ \t]{2,}", " ", out).strip()


# ---------- the loop breaker ------------------------------------------------------------------------------------------
_KEY_LABEL = re.compile(r"(?i)value per share|per[- ]share value|equity value|enterprise value|\bev\b|implied (?:share )?"
                        r"(?:price|value)|target price|fair value|intrinsic value|upside|downside|\birr\b|\bmoic\b|"
                        r"money multiple|\bnpv\b|net present value|\bwacc\b|discount rate|terminal value|valuation")
_SUMMARY_SHEET = re.compile(r"(?i)summary|cover|output|dashboard|result")


def _rounded(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(f"{float(v):.6g}")
    if isinstance(v, str) and v.startswith("#"):
        return v
    return None


def workbook_fingerprint(path, values=None) -> tuple[str | None, dict]:
    """(digest, {label: value} of a few key results) of a workbook's main outputs: single-cell defined names, rows
    labelled with a result (value per share, equity value, IRR, WACC ...) and the numbers on a Summary or Cover sheet,
    else every number. Values are the stored results, with `values` ({(sheet, cell): value}, xl_values.values by
    default) for formulas that have none. (None, {}) when it cannot be read."""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(str(path), data_only=True)
    except Exception as e:  # noqa: BLE001 - an unreadable file has no fingerprint
        swallowed(e, "agent.review_loop.fingerprint")
        return None, {}
    if values is None:
        try:
            from meshpool_harness import xl_values
            values = xl_values.values(path) or {}
        except Exception as e:  # noqa: BLE001
            swallowed(e, "agent.review_loop.fingerprint")
            values = {}

    def val(ws, coord):
        v = ws[coord].value
        return values.get((ws.title, coord)) if v is None else v

    keys, shown = [], {}
    try:
        for name, dn in list(wb.defined_names.items()):
            for sheet, ref in dn.destinations:
                ref = str(ref).replace("$", "")
                if sheet in wb.sheetnames and ":" not in ref:
                    v = _rounded(val(wb[sheet], ref))
                    if v is not None:
                        keys.append((f"name:{name}", v))
        for ws in wb.worksheets:
            summary = bool(_SUMMARY_SHEET.search(ws.title))
            for row in ws.iter_rows(max_row=min(ws.max_row or 0, 80), max_col=min(ws.max_column or 0, 14)):
                label = next((c.value for c in row[:3] if isinstance(c.value, str) and c.value.strip()), "")
                hit = bool(label and _KEY_LABEL.search(label))
                got = 0
                for c in row:
                    v = _rounded(val(ws, c.coordinate))
                    if v is None or (isinstance(c.value, str) and not c.value.startswith("#")):
                        continue
                    if hit and got < 6:
                        keys.append((f"{ws.title}!{label}", v))
                        got += 1
                        if len(shown) < 4 and label not in shown:
                            shown[label.strip()[:40]] = v
                    elif summary:
                        keys.append((f"{ws.title}!{c.coordinate}", v))
        if not keys:                              # no named or labelled result: every number stands for the output
            for ws in wb.worksheets:
                for row in ws.iter_rows(max_row=min(ws.max_row or 0, 400)):
                    for c in row:
                        v = _rounded(val(ws, c.coordinate))
                        if v is not None:
                            keys.append((f"{ws.title}!{c.coordinate}", v))
    finally:
        wb.close()
    if not keys:
        return None, {}
    return hashlib.md5(repr(sorted(keys, key=repr)).encode()).hexdigest(), shown


def document_fingerprint(path) -> tuple[str | None, dict]:
    """(digest of the figures in the text, {}) for a deck or document: the numbers it states are its main output."""
    try:
        from meshpool_harness import docread
        text = docread.extract(Path(path), max_chars=200_000)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "agent.review_loop.fingerprint")
        return None, {}
    nums = re.findall(r"\d[\d,]*(?:\.\d+)?%?", str(text or ""))
    return (hashlib.md5("|".join(nums).encode()).hexdigest() if nums else None), {}


def fingerprint(path) -> tuple[str | None, dict]:
    return (workbook_fingerprint(path) if str(path).lower().endswith((".xlsx", ".xlsm"))
            else document_fingerprint(path))


def note_rebuild(state: dict, file: str, fp, passes) -> int:
    """Book one rebuild of `file`; the count of rebuilds in a row that changed neither its main results (fp) nor how much
    the checker found. A rebuild with neither known counts as a change: no evidence is not proof of no progress."""
    prev = state.get(file)
    known = fp is not None or passes is not None
    same = prev["same"] + 1 if prev is not None and known and prev["fp"] == fp and prev["passes"] == passes else 0
    state[file] = {"fp": fp, "passes": passes, "same": same}
    return same


STALL_NOTE = ("[meshpool] The last {n} rebuilds of {file} changed none of its main results{values}, and what is wrong with it "
              "stayed the same ({checker}). More patching is not converging, so building is off for the rest of this "
              "reply. Do not call a tool. Answer now, in plain words the person would use: what the file is and its main "
              "figures as it stands, what in it is still wrong or missing and why you could not put it right, and what they "
              "can decide or send to get past it. Leave out checks, their counts and the rebuilds.")

_WRITERS = frozenset({"shell", "bash", "bash_many", "exec_command", "run_code", "python", "edit_office_file",
                      "dcf_from_scanned", "make_spreadsheet", "make_deck", "make_document", "revise_slides",
                      "add_slides", "office_task", "office_job_status", "convert_document", "write_stdin"})


_sig = AB.sig
_ADDED = re.compile(r"Added (\d+) slides? to (.+?\.pptx)(?: at slide (\d+))?", re.I)
_SLIDE_NUMS = re.compile(r"\bslides?\s+(\d{1,3}(?:\s*(?:,|and|&|-|to)\s*\d{1,3})*)", re.I)


def other_slides_only(line: str, mine: set) -> bool:
    """True when a finding names slides and none of them is one of `mine` (the slides this turn added). The owner's
    Copilot deck, 15 Dec 2026: one slide was added, and the review kept sending back slide 2's headline, one of the
    user's own slides, so "give me the file now" got three replies."""
    nums: set = set()
    for m in _SLIDE_NUMS.finditer(str(line or "")):
        got = [int(x) for x in re.findall(r"\d{1,3}", m.group(1))]
        if re.search(r"\d\s*(?:-|to)\s*\d", m.group(1)) and len(got) == 2 and got[0] < got[1]:
            got = list(range(got[0], got[1] + 1))
        nums.update(got)
    return bool(nums) and not (nums & set(mine))


def _deck_len(path) -> int:
    try:
        from pptx import Presentation
        return len(Presentation(str(path)).slides)
    except Exception:  # noqa: BLE001
        return 0


def _together(points: list, end: str | None = None):
    """Several points, some with pictures, as one message."""
    from meshpool_harness.agent import sendback as SB
    texts, pictures = [], []
    for c in points:
        parts = [{"type": "text", "text": c}] if isinstance(c, str) else c
        texts.append("\n".join(str(p.get("text") or "") for p in parts if p.get("type") == "text"))
        pictures += [p for p in parts if p.get("type") != "text"]
    text = SB.joined(texts) if end is None else SB.joined(texts, end)
    return [{"type": "text", "text": text}, *pictures] if pictures else text


class ReviewLoopMixin:
    """Mixed into agent.core.Agent (after GuardsMixin): the review order, the polish budget, the loop breaker, consent
    and the reply the person gets. `g` is the turn's state dict of Agent._turn_inner."""

    # ---- review order and the polish budget -------------------------------------------------------------------------
    def _review_allows(self, g: dict, stage: str, lines: list, by_stage: dict | None = None) -> bool:
        """True: send these findings back now. False: they are held for the reply (an earlier stage still fails, or
        the polish round of this turn is spent once the deliverable works). by_stage, from the office gate, replaces
        what is known to fail."""
        st = g.setdefault("review", {"fails": {}, "polish": 0, "held": []})
        mine = self._touched_slides()
        if mine:                                      # slides added to the user's deck: their own slides are not ours
            kept = [ln for ln in lines if not other_slides_only(ln, mine)]
            if len(kept) < len(lines):
                self._trace_note("review", f"left out {len(lines) - len(kept)} finding(s) on slides this turn did not touch")
            if lines and not kept:
                return False
            lines = kept
        if by_stage is not None:
            st["fails"] = {s: list(v) for s, v in by_stage.items() if v}
        if not order_on():
            return True
        earlier = [s for s in STAGES[:STAGES.index(stage)] if st["fails"].get(s)] if stage in STAGES else []
        if earlier or (stage in POLISH and st["polish"] >= polish_rounds()):
            st["held"] += [(stage, ln) for ln in lines if (stage, ln) not in st["held"]]
            self._trace_note("review", f"held {len(lines)} {stage} finding(s)"
                             + (f": {earlier[0]} fails first" if earlier else ": polish is the user's call now"))
            return False
        if stage in POLISH:
            st["polish"] += 1
        return True

    def _touched_slides(self) -> set:
        """The slides this turn added to a deck the user already has (add_slides: "Added 1 slide to deck.pptx at slide
        8"), else an empty set. Findings that name only the user's other slides are not this turn's work."""
        out: set = set()
        try:
            for m in reversed(getattr(self, "messages", None) or []):
                c = m.get("content")
                if m.get("role") == "user" and isinstance(c, str) and "[meshpool]" not in c[:200]:
                    break
                if m.get("role") != "tool" or not isinstance(c, str):
                    continue
                for a in _ADDED.finditer(c):
                    n, at = int(a.group(1)), a.group(3)
                    if at:
                        out.update(range(int(at), int(at) + n))
                    else:
                        total = _deck_len(self._abs(a.group(2)))
                        if total:
                            out.update(range(total - n + 1, total + 1))
        except Exception as e:  # noqa: BLE001 - no filter then
            swallowed(e, "agent.review_loop._touched_slides")
        return out

    @staticmethod
    def _office_deliverable(g: dict) -> bool:
        """This turn wrote an office file the office gate checked: the look at it is presentation review, in order.
        A web page's look checks that the page works and keeps its own two rounds (agent/look.py)."""
        gate = g.get("office_gate")
        return bool(gate is not None and (getattr(gate, "report", None) or {}).get("files"))

    def _send_back_ok(self, g: dict, text: str, default: str) -> bool:
        """A send-back message not yet sent: True when the review order lets it go now."""
        return self._review_allows(g, stage_of_message(text, default), finding_lines(text))

    def _held_back(self, g: dict, stage: str, n0: int, default: str = "") -> bool:
        """A gate just appended a send-back (messages[n0:]): kept when the review order allows it, else taken out (and
        held for the reply). stage "" reads it from the message's finding lines."""
        added = self.messages[n0:]
        sent = [m.get("content") for m in added if m.get("role") == "user"]
        lines = [ln for c in sent for ln in finding_lines(c)]
        default = default or "substance"
        stage = stage or earliest(stage_of_message(c, default) for c in sent) or default
        if self._review_allows(g, stage, lines):
            return False
        del self.messages[n0:]
        return True

    # ---- one message for everything -----------------------------------------------------------------------------------
    _mending = False                                  # the answer went back: its lines are given again, not shown as they come

    def _back(self, g: dict, note: str) -> bool:
        """A point that was found on a finished answer. True: it has gone to the model now (a code job works in rounds). Any other answer
        goes back once in a turn with everything in one message (_send_points): the checks go on, and what comes up after that is said to
        the person."""
        if self.profile == "code":
            self.messages.append({"role": "user", "content": note})
            return True
        if g.get("sent_back"):
            from meshpool_harness import checks as CK
            CK.not_checked("open_point", "whether every point is put right", "one was still open at the end")
        else:
            g.setdefault("points", []).append(note)
        return False

    def _gathered(self, g: dict, n0: int) -> bool:
        """The same for a check that put its message into the chat itself (messages[n0:])."""
        if self.profile == "code":
            return True
        added = [m["content"] for m in self.messages[n0:] if m.get("role") == "user"]
        del self.messages[n0:]
        for note in added:
            self._back(g, note)
        return False

    def _send_points(self, g: dict, final: str) -> bool:
        """Everything the checks found on this answer, sent back once in a turn. The answer stands meanwhile: the model gives the lines that
        change, and they are put into it (sendback.mend)."""
        points = g.pop("points", None)
        if not points or g.get("sent_back"):
            return False
        gate = g.get("office_gate")
        if not getattr(gate, "about_answer", False):      # an answer that was wrong itself is none to go back to
            self._keep_draft(g, final)
        g["sent_back"], g["mend"], self._mending = True, self._own_words(final)[0], True
        if gate is not None:
            gate.sent = gate.waits = True
        self.messages.append({"role": "user", "content": _together(points)})
        return True

    def _along(self, points: list) -> None:
        """The work goes on, for a step is still missing: what was found on the answer so far goes with that message."""
        last = self.messages[-1] if self.messages else {}
        if last.get("role") == "user" and str(last.get("content") or "").startswith("[meshpool]"):
            points = [self.messages.pop()["content"], *points]
        self.messages.append({"role": "user", "content": _together(points, "")})

    def _half_mended(self) -> None:
        """The turn ends while lines of the answer were being given again: half of them are no answer."""
        if self._mending:
            self._partial_text = ""
            self.__dict__.pop("_stream_parts", None)

    def _office_end(self, g: dict, final: str, how: str = "") -> None:
        """The one end of the turn's checks (office_finish.Gate.close), with the answer the person has."""
        from meshpool_harness import office_finish as OF
        try:
            if (not OF.enabled() or self.plan or getattr(self, "_is_grader", False) or getattr(self, "_delegate_depth", 0)
                    or getattr(self, "reports_to_agent", False)):
                return
            if g.get("office_gate") is None and not g.get("made") and not self._tool_msgs_since(g.get("msg0", 0)):
                return                                    # nothing was made and nothing was to be read
            gate = self._office_gate(g)
            gate.reply = self._own_words(final)[0] or gate.reply
            self._with_sources(g, lambda: gate.close(how))
        except Exception as e:  # noqa: BLE001 - a gate never breaks the turn
            swallowed(e, "agent.review_loop._office_end")

    def _ended_early(self, g: dict, how: str) -> str:
        """Stop, the spending limit, an error, or a turn that ends on what it made: the same end as for a finished answer. What it has to say
        goes under the last whole answer; when there is none, the line about the checks says it.
        Returns that answer with the note, "" when there is nothing to add."""
        from meshpool_harness import office_finish as OF
        out = ""
        try:
            self._mending = False
            if not getattr(g.get("office_gate"), "done", False):
                last = self.messages[-1] if self.messages else {}
                had = g.get("mend") or (str(last.get("content") or "") if not how and last.get("role") == "assistant" and not last.get("tool_calls") else "")
                self._office_end(g, had, how)
                gate = g.get("office_gate")
                note = "\n\n".join(x for x in (getattr(gate, "note", ""), getattr(gate, "answer_line", "")) if x)
                if note and had:
                    out = had.rstrip() + "\n\n" + note
                    for m in reversed(self.messages):
                        if m.get("role") == "assistant" and isinstance(m.get("content"), str) and m["content"].strip().startswith(had.strip()):
                            m["content"] = out
                            break
                    self.emit({"type": "reply_trim", "text": out})
                self._beside(g)
            if not getattr(self, "_delegate_depth", 0):
                OF.ended(getattr(self, "dir", None))
        except Exception as e:  # noqa: BLE001 - the turn has ended
            swallowed(e, "agent.review_loop._ended_early")
        return out

    # ---- the reply the person gets ---------------------------------------------------------------------------------------
    def _keep_draft(self, g: dict, final: str) -> None:
        """A finished reply that is sent back because of the file, not of its words: when the next round only repairs or
        complains, this one stands (filereply.settle). With what the files say now, so that a fact the repair changes is
        never said again."""
        from meshpool_harness.filereply import file_facts
        g.setdefault("drafts", []).append((self._own_words(final)[0], file_facts(self.root, self._turn_office(g))))

    def _turn_office(self, g: dict) -> list:
        """The Office files this turn made or changed, by name."""
        rep = getattr(g.get("office_gate"), "report", None) or {}
        return [str(f["file"]) for f in rep.get("files") or []]

    def _own_words(self, final: str) -> tuple[str, str]:
        """(the reply, what meshpool shows apart from it): the look's "Checked: ..." line and the independent check's
        section are under the footer, not part of the answer."""
        text, apart = str(final or ""), ""
        for part in ((getattr(self, "last_review", None) or {}).get("text"), (getattr(self, "last_look", None) or {}).get("line")):
            part = str(part or "").strip()
            if part and "\n\n" + part in text:
                text = text.replace("\n\n" + part, "", 1)
                apart = "\n\n" + part + apart
        return text, apart

    def _review_closing(self, g: dict, final: str) -> str:
        """The reply as the person gets it: what the file is, what they should know, what they must fill in or decide. Talk
        about meshpool's own checks goes, the reply of the good round stands when the last one only repairs or complains,
        and a real problem left in a file is said in their words and language (filereply.py). Never raises."""
        try:
            gate = g.get("office_gate")
            if gate is None or gate.waits or not self._turn_office(g):
                self._office_end(g, final)
            code, files = getattr(self, "profile", "") == "code", self._turn_office(g)
            if getattr(self, "_is_grader", False) or (code and not files):
                return final
            from meshpool_harness import filereply as FR
            said, apart = self._own_words(final)
            now = FR.file_facts(self.root, files) if g.get("drafts") else set()
            asks = self._user_texts() or [getattr(self, "_asked_text", "") or ""]
            # (a chat about the person's own checks, a covenant or a safety list, says "all checks pass" about those)
            out = correct_claims(said, self._checker_now(g)) if files and not FR.subject(asks, files) else said
            alone = FR.settle(out, (), files, str(self.root), asks, code)
            mended = g.get("mend") is not None and final.startswith(g["mend"])
            undone = bool((getattr(g.get("office_gate"), "report", None) or {}).get("kept") or g.get("look_undone"))
            out = FR.settle(out, g.get("drafts") or (), files, str(self.root), asks, code, now, undone, mended)
            settled = out != alone                              # the words of an earlier round stand
            self._office_end(g, out)                            # what is open is held against the text the person gets
            note = str(getattr(g.get("office_gate"), "note", "") or "")
            if note:
                note = g["office_gate"].closing_note(lang if (lang := g["office_gate"].lang) != "en" else FR.language(asks), out)
                out = (out.rstrip() + "\n\n" + note).strip() if note else out
            if line := str(getattr(g.get("office_gate"), "answer_line", "") or ""):
                out = out.rstrip() + "\n\n" + line             # a figure of the answer that still goes against the files
            from meshpool_harness.agent import figures as FG      # the files follow a changed workbook, and one line says so
            cp = getattr(self, "checkpoint", None)
            out = FG.closing(self.id, self.root, out, (cp.turn_written() if cp is not None else None) or files, g.get("t0", 0),
                             cp.own_write if cp is not None else None, FR.language(asks), not self.plan)
            if out == said:
                return final
            out += apart
            self._set_reply(final, out, settled)
            return out
        except Exception as e:  # noqa: BLE001 - the reply stands as written
            swallowed(e, "agent.review_loop._review_closing")
            return final

    def _set_reply(self, final: str, out: str, settled: bool = False) -> None:
        line = str((getattr(self, "last_look", None) or {}).get("line") or "")      # the look's line is not in the history
        own = (lambda t: str(t or "").replace("\n\n" + line, "", 1).strip()) if line else (lambda t: str(t or "").strip())
        for m in reversed(self.messages):                  # the chat shows the reply as corrected
            if m.get("role") == "assistant" and not m.get("tool_calls"):
                if isinstance(m.get("content"), str) and m["content"].strip() == own(final):
                    m["content"] = own(out)
                break
        self.emit({"type": "reply_trim", "text": out, **({"settled": True} if settled else {})})

    # ---- consent ------------------------------------------------------------------------------------------------------
    def _note_hand_back(self, g: dict, final: str) -> None:
        """At a final reply: does it hand the turn back to the user? (the go-on nudges then stay quiet, _nudge_ok)."""
        if os.environ.get("MH_OFFER_ENDS_TURN", "1") == "0":
            g["handed_back"] = ""
            return
        g["handed_back"] = hands_back(final)

    def _keep_offer_pending(self) -> None:
        """A send-back of a reply that asked the user to choose or offered a next step: say not to take the offer up."""
        try:
            prev, note = self.messages[-2], self.messages[-1]
            from meshpool_harness.agent.picture_rule import BACK
            if os.environ.get("MH_OFFER_ENDS_TURN", "1") == "0" or note.get("content") == BACK or \
                    not hands_back(str(prev.get("content") or "")):      # "I'll draw it now. Let me know what you think!" is told to draw it
                return
            c = note.get("content")
            if isinstance(c, str) and CONSENT_NOTE not in c:
                note["content"] = c + CONSENT_NOTE
            elif isinstance(c, list) and not any(CONSENT_NOTE.strip() in str(p.get("text", "")) for p in c
                                                 if isinstance(p, dict)):
                note["content"] = c + [{"type": "text", "text": CONSENT_NOTE.strip()}]
        except (IndexError, AttributeError, TypeError):
            pass

    # ---- the check budget and the checker's result ----------------------------------------------------------------------
    def _look_cap(self) -> int:
        try:
            return int(os.environ.get("MH_OFFICE_LOOK_CAP", "2") or 0)
        except ValueError:
            return 2

    def _office_look_guard(self, short: str, c: dict, g: dict) -> str:
        """Office looks per request on the office route: MH_OFFICE_LOOK_CAP runs of each on one file (Office-7: check_deck
        3-5 times a run), and one more after each rebuild that changed the file since that look (the loop breaker
        bounds the rebuilds). A refused run says what the last result was. Counted per file, and per page of it for
        the tools that take pages, since 0.0.52: the first view_output of a third file, and of pages 17 to 20 of a
        report, was refused as "already ran 2 times"."""
        if short not in self._OFFICE_LOOKS or not self._office_direct():
            return ""
        seen = g.setdefault("office_looks", {})
        path = self._abs(AB.call_path(c))
        at = [(short, path, part) for part in AB.parts(short, c)]
        for k in at:
            seen[k] = seen.get(k, 0) + 1
        cap = self._look_cap()
        if not cap or any(seen[k] <= cap for k in at):
            return ""
        sigs, now = g.get("office_look_sig") or {}, _sig(path)
        if path and any(sigs.get(k) is None or sigs[k] != now for k in at):
            return ""                              # rebuilt since its last look (or never looked at): one more is allowed
        g["rseq"] = g.get("rseq", 0) + 1           # a refusal like the others: the refused-streak guard counts it
        last = g.get("checker_last")
        said = f" What it said last: {result_words(last)}." if last and last.get("tool") == short else ""
        what = "this file" if at[0][2] == "" else "these pages of this file"
        return (f"[meshpool] Not run: {short} already ran {cap} times on {what} and the file has not changed "
                f"since.{said} Put right what it named and rebuild, then look again; or answer now: what the file is, what "
                "the person should know, and what they must fill in or decide.")

    def _abs(self, p: str) -> str:
        if not p:
            return ""
        q = Path(os.path.expanduser(p))
        return str(q if q.is_absolute() else Path(self.root) / q)

    def _check_ran(self, short: str, c: dict, g: dict, out) -> str:
        """After an office look: how much the checker found (for the loop breaker and the claims in the reply), and on the
        office route how often it can still run."""
        try:
            if short not in self._OFFICE_LOOKS:
                return out
            path = self._abs(AB.call_path(c))
            if path:
                g.setdefault("office_look_sig", {}).update(((short, path, part), _sig(path)) for part in AB.parts(short, c))
            if short in CHECK_TOOLS:
                res = checker_result(short, str(out or ""), path)
                if res:
                    res.update(path=path, sig=_sig(path) if path else None)
                    g["checker_last"] = self._checker_last = res
            cap = self._look_cap()
            if self._office_direct() and cap and short in CHECK_TOOLS and not str(out).startswith("[meshpool] Not run"):
                n = (g.get("office_looks") or {}).get((short, path, ""), 0)
                left = max(0, cap - n)
                out = (str(out) + f"\n[meshpool] {short} can run {left} more time{'s' if left != 1 else ''} on this file now, "
                       "and once more after each rebuild that changes it.")
        except Exception as e:  # noqa: BLE001 - the tool's own reply stands
            swallowed(e, "agent.review_loop._check_ran")
        return out

    def _checker_now(self, g: dict) -> dict | None:
        """The last checker result of this turn, else of an earlier turn while its file is unchanged since."""
        last = g.get("checker_last")
        if last:
            return last
        old = getattr(self, "_checker_last", None)
        if old and old.get("path") and _sig(old["path"]) == old.get("sig"):
            return old
        return None

    # ---- the loop breaker ------------------------------------------------------------------------------------------------
    def _deliverables_changed(self, g: dict) -> list:
        """Office files under the project written since the last look (the turn's start at first): one bounded walk.
        Scratch copies (_recalc.xlsx), lock files and hidden folders are left out."""
        from meshpool_harness.agent.core import _recent_files
        seen = g.setdefault("rb_seen", {})
        out = []
        for p in _recent_files(self.root, float(g.get("t0", 0)) - 1, _OFFICE):
            if p.name.startswith(("_", "~$", ".~lock")):
                continue
            s = _sig(p)
            if s is not None and seen.get(str(p)) != s:
                seen[str(p)] = s
                out.append(p)
        return out

    def _watch_rebuilds(self, calls: list, g: dict) -> None:
        """After a step that may have rewritten a deliverable: book each rebuild's main results and the last checker
        findings; past MH_REBUILD_STALL rebuilds in a row with neither changed, building stops (tools off) and the
        model answers with what is blocked."""
        n = stall_after()
        if not n or g.get("build_stalled") or getattr(self, "_delegate_depth", 0) or getattr(self, "_is_grader", False):
            return
        names = {str((c.get("function") or {}).get("name") or "").rsplit("__", 1)[-1] for c in calls}
        if not names & _WRITERS:
            return
        try:
            state = g.setdefault("rebuilds", {})
            last = g.get("checker_last") or {}
            for p in self._deliverables_changed(g):
                fp, shown = fingerprint(p)
                same = note_rebuild(state, str(p), fp, last.get("failed"))
                if same < n:
                    continue
                vals = ", ".join(f"{k} {v:,.4g}" if isinstance(v, float) else f"{k} {v}" for k, v in shown.items())
                g["build_stalled"] = {"file": p.name, "rebuilds": same}
                g["hard_wrap"] = True
                self._trace_note("loop_breaker", f"{p.name}: {same} rebuilds, no change")
                self.messages.append({"role": "user", "content": STALL_NOTE.format(
                    n=same, file=p.name, values=f" ({vals})" if vals else "",
                    checker=result_words(last) if last else "no checker ran")})
                return
        except Exception as e:  # noqa: BLE001 - the breaker never breaks a turn
            swallowed(e, "agent.review_loop._watch_rebuilds")

    def _stalled_final(self, g: dict, final: str) -> str:
        """The reply after the loop breaker stopped the build: no send-back."""
        return self._review_closing(g, self._claims_gate(g, final))
