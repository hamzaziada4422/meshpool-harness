"""What a checker found, in plain words for the model that repairs the file: what is wrong and where, most serious first.

No rule code, no count of rules and no request to report a check: real runs of 23 December 2026 copied all three into the
reply ("X12 - No checks sheet", "13 of 15 checks pass", "MD check still flags ..."). The first line says how much there is to
put right; counts() reads it back for the parts of meshpool that watch a repair (agent/review_loop.py, core/runtrace.py)."""
from __future__ import annotations

import re

FOR_YOU = ("This list is for you, to repair the file; the person does not see it. In your reply say what the file is, what in "
           "it they should know and what they must fill in or decide. Leave this list and the checking out of it. Only what "
           "you could not put right and they need before they use the file is said there, in their own words and language "
           "(\"the delivery address is still missing\").")
_HEAD = re.compile(r"(?m)^(?:Nothing|(\d+) things?) to put right(?: in the content)?\.(?: (\d+) from the layout\.)?(?: (\d+) smaller\.)?(?: (\d+) not looked at\.)?$")
_CODE = r"(?:md:)?(?:[WXP]\d{1,3}|DCF M\d{1,3})"


def plain(line: str, rule: str = "") -> str:
    """A finding without its rule's code ("[P20] ..." or "... (P20)"). Only the finding's own code goes: in a workbook
    another "(P20)" is a cell."""
    s = str(line or "")
    m = re.match(r"((?:[^\s\[\]][^\[\]]*: )?)\[([^\]]+)\]\s+", s)
    if m:
        rule, s = rule or m.group(2), m.group(1) + s[m.end():]
    if rule:
        return s.replace(f" ({rule})", "")
    return re.sub(r"\s\(" + _CODE + r"\)$", "", s)


def for_reader(line: str) -> str:
    """A finding without the names the code gives things: "ov_ArgumentPanel" is the argument panel."""
    def words(m):
        return re.sub(r"(?<=[a-z])(?=[A-Z])|_|\d+$", " ", m.group(0).removeprefix("ov_")).strip().lower()
    return re.sub(r"\bov_\w+|(?<=archetype ')\w+", words, re.sub(r"\bnode \d[\d.]*(?= )", "this page", line))


def counts(text: str) -> dict | None:
    """{"failed", "smaller", "unseen"} from the first line of a report; None when it is not one."""
    m = _HEAD.search(str(text or "")[:4000])
    if not m:
        return None
    n = [int(x or 0) for x in m.groups()]
    return {"failed": n[0] + n[1], "smaller": n[2], "unseen": n[3]}


def report(res: dict, fails: list, limit: int = 40) -> str:
    """The report of a validator. fails: its failures in the order to fix them."""
    rules = res.get("rules") or {}
    hard = [f for f in fails if rules.get(f.get("rule"), "fail") == "fail" and f.get("severity", "error") == "error"]
    own = [f for f in hard if f.get("fix_scope", "content") == "content"]
    layout = [f for f in hard if f not in own]
    small = [f for f in fails if f not in hard]
    unseen = list(dict.fromkeys(plain(f["message"], f["rule"]) for f in res.get("failures") or []
                                if f.get("status") == "not_run" and f.get("unchecked")))
    head = (f"{len(own)} thing{'s' if len(own) != 1 else ''} to put right." if own else "Nothing to put right in the content." if layout
            else "Nothing to put right.")
    head += (f" {len(layout)} from the layout." if layout else "") + (f" {len(small)} smaller." if small else "") \
        + (f" {len(unseen)} not looked at." if unseen else "")
    lines = [head]
    where = [re.sub(r"^\S+(?: M\d+)? (?:fail|warn): ", "", d) for d in res.get("digest") or []]
    if where:
        lines += ["Every place, by kind:"] + [f"- {d}" for d in where]
    left = limit
    for title, group in (("Put right, in this order:", own), ("Smaller, only if quick:", small),
                         ("From the template or the engine's own layout, a rebuild does not change these:", layout)):
        if group and left > 0:
            lines += [title] + [f"- {plain(f['message'], f['rule'])}" for f in group[:left]]
            if len(group) > left:
                lines.append(f"- and {len(group) - left} more: put those above right and look again to see them.")
            left -= len(group)
    if unseen:
        lines += ["Could not be looked at:"] + [f"- {u}" for u in unseen]
    return "\n".join(lines)
