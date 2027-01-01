"""What is provably wrong when a turn ends, told to the model in one message.

Every check here reads the files or the turn's own calls and names the file, the place and what stands there. They used
to go back one after the other, each as a round of its own, so a deck with one bad page and a wrong figure in the reply
cost three rounds and the person watched the answer come and go. Now they are gathered first and go back together, once
(app_notes.FAULT). A second message is only for a page or a cell that is still broken and for a file that is still not
there. What is left after that is said to the person in one plain sentence, by the check it belongs to."""
from __future__ import annotations

import os
import re

from meshpool_harness.agent import app_notes as NOTE
from meshpool_harness.agent import sendback as SB
from meshpool_harness.core.swallowed import swallowed

TOLD_AT_MOST = 2
# the reply itself is wrong: it is not kept as the good answer of an earlier round (review_loop._keep_draft)
OF_THE_WORDS = ("file not there", "reply language", "steps failed", "no file made", "only their file", "figure in the reply", "left behind")


def _c():
    from meshpool_harness.agent import core
    return core


def _own_check_failed(cmds: list) -> bool:
    """The model's own assert failed and no check has passed since (SpreadsheetBench sb-374-31, invoices_fx): an earlier
    throwaway assert, then a fix and a passing check, is a finished job."""
    def checks(c):
        return re.search(r"\bassert\b|\bcheck|\bverify|\bpytest\b", str(c.get("cmd", "")), re.I)
    bad = [i for i, c in enumerate(cmds) if c.get("code") not in (0, None)
           and ("AssertionError" in str(c.get("tail", "")) or re.search(r"\bassert\b", str(c.get("cmd", ""))))]
    return bool(bad) and not any(c.get("code") == 0 and checks(c) for c in cmds[bad[-1] + 1:])


class FinishFaultsMixin:
    def _finish_faults(self, g: dict, final: str, turn: dict, tools_off: bool) -> tuple[bool, str]:
        """(True, final) when the faults went back to the model, else (False, final with the plain sentences for the
        person that belong to what is left)."""
        if self._folder_away():                 # every check below reads the folder, and one asked for the person's file to be made again
            from meshpool_harness.agent.picture_rule import say
            self._folder_gone = True
            line = "\n\n" + say(self, "work.folder_away")
            self._add_note(final + line, line)
            return False, final + line
        n = g.get("faults_n", 0)
        may = n < TOLD_AT_MOST and not tools_off
        found: list = []                       # (name, text) in the order they are told
        gone = self._claimed_not_there(g, final, tools_off)
        if gone and may:
            found.append(("file not there", "Your reply says " + ", ".join(gone[:5]) + (" was" if len(gone) == 1 else " were")
                          + " made, but no such file exists on disk (checked). Do not say a file exists until you have checked "
                          "it. Make it now with the right tool and check that it exists and is not empty, or say plainly that "
                          "it was not made and why."))
        if may:
            for name, once, check in (("reply language", True, self._wrong_language_fault), ("steps failed", True, self._failed_steps_fault),
                                      ("no file made", True, self._no_file_fault), ("only their file", True, self._only_theirs_fault), ("own check failed", True, self._own_check_fault),
                                      ("formula error", False, self._formula_fault), ("request's terms", True, self._terms_fault),
                                      ("figures", True, self._book_figures_fault), ("left behind", True, self._left_behind_fault)):
                if once and n:
                    continue
                try:
                    with _c()._only_ours(lambda p: self._not_ours(p, g.get("t0", 0))):
                        text = check(g, final)
                except (_c().Interrupted, KeyboardInterrupt, _c().usage.BudgetExceeded):
                    raise
                except Exception as e:  # noqa: BLE001 - a check that cannot run finds nothing and never stops a turn
                    swallowed(e, f"finish_faults.{name}")
                    text = ""
                if text:
                    found.append((name, text))
        # these three keep their own record of the turn (the files before a repair, the figures said before), so they run
        # at every reply, also when nothing can be sent any more
        n0 = len(self.messages)
        more, final = self._office_finish_gate(g, final, tools_off)
        if more:
            found = [x for x in found if x[0] != "formula error" or not self._gate_names_errors(g)]
            found.append(("office file", self._taken_back(n0)[0]))
        pictures: list = []
        if not self._pace_wrapped:
            more, seen = self._file_look(g, final, turn)
            if more:
                text, pictures = self._taken_back(n0)
                found.append(("page", text))
            elif not found:
                final = seen
        more, seen = self._figures_gate(g, final)
        if more:
            found.append(("figure in the reply", self._taken_back(n0)[0]))
        elif not found:
            final = seen
        if found and may:
            g["faults_n"] = n + 1
            if g.get("look") and not any(name == "page" for name, _ in found):
                g.pop("look")                    # the repair is looked at as a new file is; a page that was told keeps its round
            if not any(name in OF_THE_WORDS for name, _ in found):
                self._keep_draft(g, final)
            self._tell_faults(found, pictures)
            self.emit({"type": "review_round", "round": n + 1, "faults": [name for name, _ in found]})
            return True, final
        for name, text in found:                 # nothing more is sent: it stands in the turn's log
            self._trace_note("app_note", f"fault, not sent again | {name} | {' '.join(text.split())[:400]}")
        if gone:
            line = "\n\n(" + ", ".join(f'"{n}"' for n in gone[:5]) + (" was" if len(gone) == 1 else " were") + " not saved: there is no such file on your computer.)"
            final += line
            self._add_note(final, line)
        for x in self._left_behind(g, final) if g.get("left_behind") else []:      # it was told once and still stands
            line = f"\n\n{x['file']} still shows {x['shows']}, not {x['new']}."
            final += line
            self._add_note(final, line)
        if line := g.pop("photo_line", ""):       # a figure from a picture still in dispute: shown, not only kept in the log
            final += line
            self._add_note(final, line)
        return False, final

    @staticmethod
    def _gate_names_errors(g: dict) -> bool:
        """The check of the file has named the broken cells already."""
        rep = getattr(g.get("office_gate"), "report", None) or {}
        return any(x["rule"] in ("X5", "sheets:error_literal", "sheets:formula_error") for f in rep.get("files") or [] for x in f["fails"])

    def _taken_back(self, n0: int) -> tuple[str, list]:
        """The message a check has just put into the talk, taken out again: (its words, its pictures)."""
        words, pictures = [], []
        for m in self.messages[n0:]:
            c = m.get("content")
            for p in c if isinstance(c, list) else [{"type": "text", "text": c}]:
                if p.get("type") == "text":
                    words.append(NOTE.bare(p.get("text")))
                else:
                    pictures.append(p)
        del self.messages[n0:]
        return "\n".join(words), pictures

    def _tell_faults(self, found: list, pictures: list) -> None:
        from meshpool_harness.office_finish import REPLY_AGAIN
        texts = [NOTE.bare(text).replace(REPLY_AGAIN, "").replace(SB.WHOLE, "").strip() for _, text in found]
        said = NOTE.note(self, NOTE.FAULT, ", ".join(name for name, _ in found), "\n\n".join(texts) + "\n" + REPLY_AGAIN)
        self.messages.append({"role": "user", "content": [{"type": "text", "text": said}, *pictures] if pictures else said})

    # ---- the checks --------------------------------------------------------------------------------------------------
    def _claimed_not_there(self, g: dict, final: str, tools_off: bool) -> list:
        """The files the reply says were made and that are not on disk (core/deliver.py)."""
        if os.environ.get("MH_FILE_CLAIM_CHECK", "1") == "0" or tools_off or self.plan or not final.strip():  # a plan names what it will make; 0 lets a reply name a file that is not on disk
            return []
        from meshpool_harness.agent import picture_rule as PRULE
        from meshpool_harness.core import deliver as DL
        asked = next((str(m.get("content") or "") for m in reversed(self.messages) if m.get("role") == "user"
                      and not str(m.get("content") or "").startswith("[meshpool]")), "")
        wrote = sorted(getattr(self.ws, "turn_files", None) or set())
        wrote += self._office_made_by_script(wrote, self._GATE_EXT + (".pdf",))
        from meshpool_harness import config as C
        box = next(iter(C.upload_roots(self.id)), None) if getattr(self, "id", "") else None     # this chat's attachments
        made, theirs = DL.verified(wrote, self.root)[0], []
        cp = getattr(self, "checkpoint", None)            # "third.txt is deleted", as asked, went back as a file to make
        as_left = cp.turn_left() if cp is not None else {}
        gone = DL.claims_missing(final, self.root, made, asked, turn=as_left)
        if gone:
            given = DL.given_names((DL.strings(m.get("content")) for m in self.messages if m.get("role") == "user"), box)
            given -= {DL._loose(str(w)) for w in wrote}
            calls = "\n".join(DL.strings(m.get("tool_calls")) for m in self.messages if m.get("tool_calls"))
            left = DL.claims_missing(final, self.root, made, asked, float(getattr(self, "_turn_started", None) or 0), given=given, calls=calls, turn=as_left)
            theirs = [n for n in gone if n not in left]
        g["only_theirs"] = theirs if theirs and not (made or final.rstrip().endswith(("?", "\u061f"))) and DL.claims_missing(
            final, self.root, made, asked, turn=as_left, named=False) else []
        gone = [n for n in gone if n not in theirs]       # the person's own file is there, wherever it is kept
        return [] if PRULE.said(self, g, final, gone) else gone        # "fox.png" was sent back for that, and the line says it

    def _only_theirs_fault(self, g: dict, final: str) -> str:
        """A file was asked for, the only one the reply names is the person's own, and the turn saved none."""
        from meshpool_harness import file_net as FN
        names = g.get("only_theirs") or []
        if self.plan or not names or not FN.missing(FN.wanted(getattr(self, "_asked_text", "") or ""), []) \
                or _c()._office_written_since(self.root, g.get("t0", 0)):
            return ""
        return (f"The person asked for a file, and this turn has saved none. {', '.join(names[:3])} is the file they gave you, and it "
                "is as it was. Save the file they asked for now, or say plainly that nothing was saved and why.")

    def _wrong_language_fault(self, g: dict, final: str) -> str:
        """An English request got its final reply in Chinese: a character count, no model call."""
        if self._pace_wrapped or getattr(self, "_is_grader", False) or os.environ.get("MH_FINISH_CHECK", "1") == "0":
            return ""
        from meshpool_harness import replytext as RT
        wrong = RT.wrong_language(self._user_texts(), final)
        if not wrong:
            return ""
        g["lang_nudged"] = len(self.messages)
        return RT.language_nudge(*wrong)

    def _failed_steps_fault(self, g: dict, final: str) -> str:
        """Every call of the turn failed, or an office step failed and was not done again, under a reply that says the
        work is done."""
        c = _c()
        if (self.plan or self._pace_wrapped or getattr(self, "_is_grader", False) or os.environ.get("MH_FINISH_CHECK", "1") == "0"
                # 0: at the end of an office turn no message about steps that failed, words that changed or a file check that failed
                or (self._office_direct() and os.environ.get("MH_OFFICE_FINISH_CHECK", "1") == "0") or not c.claims_done(final)):
            return ""
        steps = list(getattr(self, "_turn_steps", None) or [])
        if steps and not any(steps):
            return c.FAILED_STEPS_NUDGE
        from meshpool_harness.agent.look import says_unchecked
        items = c.failed_steps(getattr(self, "_turn_office_fails", None))
        return c.UNCHECKED_NUDGE.format(items="\n- ".join(items)) if items and not says_unchecked(final) else ""

    def _no_file_fault(self, g: dict, final: str) -> str:
        """A deck, paper, report or model was asked for, the whole thing stands in the chat, and there is no file."""
        c = _c()
        if (self.plan or self._pace_wrapped or g.get("made") or getattr(self, "goal_active", False) or getattr(self, "_delegate_depth", 0)
                or getattr(self, "reports_to_agent", False) or os.environ.get("MH_FINISH_CHECK", "1") == "0"
                or len(final) <= 1200 or final.rstrip().endswith(("?", "؟")) or not self._turn_ask_is_own(g)):
            return ""
        office = self._office_makers()
        if not office or not self._asks_styled_file() or c._office_written_since(self.root, g["t0"]):
            return ""
        g["file_nudged"] = len(self.messages)
        return c.FILE_NUDGE.format(tools=", ".join(office))

    def _own_check_fault(self, g: dict, final: str) -> str:
        if not self._office_direct() or os.environ.get("MH_OFFICE_FINISH_CHECK", "1") == "0" \
                or not _own_check_failed(self.ws.commands[g.get("cmds0", 0):]):
            return ""
        return ("Your own check failed and no check has passed since. The job is not done: change the file so it does what the "
                "request asks, save it and check again. If the request really cannot be met, say exactly why in one line.")

    def _formula_fault(self, g: dict, final: str) -> str:
        """Zero Excel errors on every route (9 Dec 2026): a workbook of this turn is recalculated, and a formula that comes
        out as an error value goes back."""
        if os.environ.get("MH_OFFICE_FINISH_CHECK" if self._office_direct() else "MH_XLSX_ERROR_SCAN", "1") == "0":
            return ""
        return _c()._formula_result_miss(getattr(self, "_asked_text", ""), self.root, g.get("t0", 0), getattr(self, "checkpoint", None))

    def _terms_fault(self, g: dict, final: str) -> str:
        """The request's own terms (so many slides, a total row, the template's format), on the direct office route; and on
        Codex's request too: text hidden from every reader that goes by the paragraphs, slides deleted but left in the file."""
        c, direct = _c(), self._office_direct()
        if not (direct or getattr(self, "office_c171", False)) or os.environ.get("MH_OFFICE_FINISH_CHECK", "1") == "0":
            return ""
        from meshpool_harness.agent.honesty import attached
        ask, root, t0 = getattr(self, "_asked_text", ""), self.root, g.get("t0", 0)
        there = getattr(getattr(self, "checkpoint", None), "was_there", None)

        def drawn(check):                                     # a deck the turn only copied or renamed has its faults from before
            with c._only_ours(lambda p: self._not_ours(p, t0) or bool(there) and there(p, unchanged=True)):
                return check()
        chat = str(getattr(getattr(self, "mcp", None), "chat", "") or "") or str(getattr(self, "id", "") or "")
        checks = [lambda: c._slide_count_miss(ask, root, t0), lambda: c._total_row_miss(ask, root, t0),
                  lambda: c._template_format_miss(ask, root, t0), lambda: drawn(lambda: c._off_slide_miss(root, t0, chat, attached(self.messages))),
                  lambda: c._unchanged_output_miss(ask, root, t0), lambda: c._volatile_date_miss(ask, root, t0)] if direct else []
        checks += [lambda: c._docx_hidden_text_miss(ask, root, t0), lambda: drawn(lambda: c._pptx_orphan_slides_miss(root, t0))]
        return "\n\n".join(x for x in (check() for check in checks) if x)

    def _book_figures_fault(self, g: dict, final: str) -> str:
        """Rows against the data they came from, a PDF older than its document, a chart with nothing in it. A figure of a
        document that matches no cell may come from somewhere else: that one is an opinion."""
        if os.environ.get("MH_FIGURES_CHECK", "1") == "0":
            return ""
        off = [r for r in _c()._check_figures(self.root, g.get("t0", 0), getattr(self, "checkpoint", None), self.messages) if r["off"]]
        maybe = [f"{r['doc']}: {', '.join(r['off'][:8])}" for r in off if r.get("kind", "figures_match") == "figures_match"]
        NOTE.note(self, NOTE.OPINION, "figures of a document in no cell", "; ".join(maybe))
        other = [r for r in off if r.get("kind", "figures_match") != "figures_match"]
        proved = [x for r in other if not r.get("maybe") for x in r["off"][:6]]
        said = ["These do not check out: " + "; ".join(proved[:10]) + ". Fix what is wrong."] if proved else []
        return " ".join(said + [x for r in other if r.get("maybe") for x in r["off"]])       # what could not be compared says so itself

    def _left_behind(self, g: dict, final: str) -> list:
        from meshpool_harness.agent import left_behind as LB
        if self.plan or os.environ.get("MH_FIGURES_CHECK", "1") == "0":
            return []
        try:
            return [x for x in LB.find(self.root, getattr(self, "checkpoint", None)) if not LB.told(final, x)]
        except (OSError, ValueError, KeyError) as e:
            swallowed(e, "finish_faults.left_behind")
            return []

    def _left_behind_fault(self, g: dict, final: str) -> str:
        """A figure changed in one file of this chat that its other files still show ("use 9% instead", three files)."""
        left = g["left_behind"] = self._left_behind(g, final)
        if not left:
            return ""
        return ("A figure you changed in this turn still stands in other files of this chat:\n- "
                + "\n- ".join(f"{x['file']} shows {x['shows']}; {x['in']} has {x['new']} now." for x in left[:6])
                + "\nChange it there too, with everything worked out from it. If a file should stay as it is, say so in your reply, "
                "by its name and with the figure it still shows.")

    def _file_look(self, g: dict, final: str, turn: dict) -> tuple[bool, str]:
        """What is measured on the drawn pages of a file of this turn (agent/look.py). A web page has its own look."""
        from meshpool_harness.agent import look as LOOK
        if LOOK.kind_of(self, g) == "web":
            return False, final
        return LOOK.gate(self, g, final, turn=turn, announce_round=False)
