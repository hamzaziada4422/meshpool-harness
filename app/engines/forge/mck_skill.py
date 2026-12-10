"""The hire-your-mck skill (defaults/skills/hire-your-mck, MIT, Brian Lee), preloaded in every deck build.

Its slide principles (the author's B rules, the A rules measured on public consulting decks, general practice), its
writing style (titles, phrasing, units, density) and its decision audit join the engine's house style, so every writer
prompt (storyline, slides, revisions, added slides) follows them without the user asking. What belongs to the skill's
own renderer (its JSON spec checks, themes, fonts, sources workbook, interactive checkpoints) is left out: this
engine draws with its own layouts and runs its own checks.

MH_MCK_SKILL=0 turns it off.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2] / "defaults" / "skills" / "hire-your-mck"

# Lines that only make sense with the skill's own checker or renderer.
_DROP_LINE = re.compile(r"^\s*(?:QA\b|QA \(LLM\)|Renderer:|`QA` says|If principles conflict|- \*\*[ABG]\*\* = |"
                        r"- \*\*V-05 |- \*\*Grades\*\*)")
_KEEP_STYLE = ("Titles (action titles)", "Phrasing", "Units", "Unit line", "Body copy", "Density (A-12)",
               "Conclusion devices")


def enabled() -> bool:
    return os.environ.get("MH_MCK_SKILL", "1") != "0"


def _read(rel: str) -> str:
    try:
        return (SKILL_DIR / rel).read_text(encoding="utf-8")
    except OSError:
        return ""


def _sections(md: str, level: str = "## ") -> dict[str, str]:
    """{heading: body} for each section at this level."""
    out, head, buf = {}, None, []
    for ln in md.splitlines():
        if ln.startswith(level) and not ln.startswith(level + "#"):
            if head is not None:
                out[head] = "\n".join(buf).strip()
            head, buf = ln[len(level):].strip(), []
        elif head is not None:
            buf.append(ln)
    if head is not None:
        out[head] = "\n".join(buf).strip()
    return out


def _clean(text: str) -> str:
    """Drop the checker's and renderer's lines; strip the QA tails written on the rule's own line."""
    lines = []
    for ln in text.splitlines():
        if _DROP_LINE.match(ln):
            continue
        ln = re.sub(r"\s+QA(?: \(LLM\))?:.*$", "", ln)
        ln = re.sub(r";? ?check\.py (?:fails|warns on|tests) [^.;]*", "", ln)     # the skill's own checker
        lines.append(ln)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _principles() -> str:
    sec = _sections(_read("references/principles.md"))
    keep = [k for k in sec if k.startswith(("B ·", "A ·", "G ·", "V ·"))]
    return "\n\n".join(f"{k}\n{_clean(sec[k])}" for k in keep)


def _style() -> str:
    sec = _sections(_read("references/style.md"))
    return "\n\n".join(f"{k}\n{_clean(sec[k])}" for k in _KEEP_STYLE if k in sec)


def _audit() -> str:
    md = _read("SKILL.md")
    m = re.search(r"### Step 2b[^\n]*\n(.*?)(?=\n### )", md, re.S)
    if not m:
        return ""
    body = m.group(1)
    # the skill's subagent and spec fields: in this engine the audit is the writer's own pass, recorded in the storyline
    body = re.sub(r"\s*If you can start a subagent.*?without it\.\s*", "\n\n", body, flags=re.S)
    body = body.replace("at Checkpoint 3, or in the delivery note if no placeholders remain", "in the delivery note")
    return body.strip()


def _never() -> str:
    md = _read("SKILL.md")
    m = re.search(r"\n## Never\n(.*)$", md, re.S)
    if not m:
        return ""
    return "\n".join(ln for ln in m.group(1).strip().splitlines()
                     if "themes" not in ln.lower() and "data_point" not in ln)


@lru_cache(maxsize=1)
def block() -> str:
    """The skill's rules as one block for the writer prompts ("" when off or when the skill is not installed)."""
    if not enabled():
        return ""
    parts = [p for p in (_principles(), _style()) if p]
    if not parts:
        return ""
    audit, never = _audit(), _never()
    return ("Consulting deck skill (hire-your-mck, preloaded for every deck). Where it differs from the house style "
            "above on layout, look, title length or what the renderer draws, the house style wins: it matches this "
            "engine. On the storyline, the titles' logic, the evidence and the decision, these rules apply. Names "
            "in backticks are the skill's own spec fields: apply the rule with this engine's archetypes and facts.\n\n"
            + "\n\n".join(parts)
            + (f"\n\nDecision audit (before the slides are written; the deck shows its results, not the audit):\n{audit}"
               if audit else "")
            + (f"\n\nNever:\n{never}" if never else ""))
