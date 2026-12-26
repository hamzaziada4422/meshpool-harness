"""The MD's gate for Word documents (engines/review/doc_md.py) and the router (doc_kinds.py)."""
import re

import pytest
from docx import Document

from engines.review import doc_kinds as K
from engines.review import doc_md as D


def make(tmp_path, items, name="d.docx"):
    d = Document()
    for kind, val in items:
        if kind == "h":
            d.add_heading(val[1], level=val[0])
        elif kind == "p":
            d.add_paragraph(val)
        elif kind == "t":
            t = d.add_table(rows=len(val), cols=len(val[0]))
            for i, r in enumerate(val):
                for j, c in enumerate(r):
                    t.cell(i, j).text = c
    p = tmp_path / name
    d.save(str(p))
    return str(p)


GOOD = [("h", (0, "Memo: expand the Cairo warehouse")),
        ("p", "To: Board. From: Finance. Date: 3 December 2026. Subject: warehouse."),
        ("h", (1, "Recommendation")),
        ("p", "We recommend approving the Cairo warehouse expansion at a cost of $4.2m, which pays back in 3.1 years (Source: finance model, Nov 2026)."),
        ("h", (1, "Costs")),
        ("t", [["Item", "Cost ($m)"], ["Building", "3.0"], ["Racking", "1.2"], ["Total", "4.2"]]),
        ("p", "Source: contractor quotes, October 2026."),
        ("h", (1, "Next steps")),
        ("p", "Board approves by 15 December; Operations signs the contract by 31 December.")]


def rules(res):
    return {f["rule"] for f in res["fails"]}


def test_a_sound_memo_passes(tmp_path):
    r = D.grade(make(tmp_path, GOOD), request="write a memo to the board")
    assert r["kind"] == "memo" and r["passed"], D.fix_text(r)


def test_total_that_does_not_add_up_fails(tmp_path):
    items = [x for x in GOOD]
    items[5] = ("t", [["Item", "Cost ($m)"], ["Building", "3.0"], ["Racking", "1.2"], ["Total", "5.0"]])
    assert "W7" in rules(D.grade(make(tmp_path, items), kind="memo"))


def test_unsourced_figures_fail(tmp_path):
    items = [("h", (1, "Summary")), ("p", "We recommend entry. The market is $9bn and grows 14% a year."),
             ("p", "Margins reach 31% by 2028 and customers double.")] + [("p", "word " * 40)]
    assert "W5" in rules(D.grade(make(tmp_path, items), kind="report"))


def test_placeholder_and_markdown_leak_fail(tmp_path):
    items = GOOD + [("p", "Contact [Name] about **this** TBD.")]
    r = D.grade(make(tmp_path, items), kind="memo")
    assert "W3" in rules(r)


def test_answer_not_first_fails_and_user_request_does_not_change_the_rule_for_others(tmp_path):
    items = [("h", (0, "Annual review")), ("p", "Founded in 1990 the company has grown through many phases. " * 6),
             ("p", "History continues here with more background and context for readers. " * 6),
             ("h", (1, "Findings")), ("p", "Sales moved.")]
    assert "W2" in rules(D.grade(make(tmp_path, items), kind="report"))


def test_same_metric_two_values_fails(tmp_path):
    items = GOOD + [("p", "Revenue in 2025 was $4.2m (Source: ledger)."), ("p", "Revenue in 2025 was $5.1m (Source: ledger).")]
    assert "W6" in rules(D.grade(make(tmp_path, items), kind="memo"))


def test_dangling_reference_and_empty_section(tmp_path):
    items = GOOD + [("p", "See Table 7 for the breakdown."), ("h", (1, "Appendix")), ]
    r = rules(D.grade(make(tmp_path, items), kind="memo"))
    assert "W16" in r and "W4" in r


def test_a_short_note_is_not_held_to_structure(tmp_path):
    r = D.grade(make(tmp_path, [("p", "Meeting moved to 3pm on Thursday.")]), kind="report")
    assert r["passed"]


def test_unreadable_file_is_unchecked_not_failed(tmp_path):
    p = tmp_path / "x.docx"
    p.write_text("nope")
    r = D.grade(str(p))
    assert r.get("unchecked") and not r["fails"]


def test_router_kinds():
    assert K.classify("write a memo to the board", "word") == "memo"
    assert K.classify("a proposal for the client", "word") == "proposal"
    assert K.classify("monthly budget", "excel") == "budget"
    assert K.classify("investment committee update", "deck") == "board"
    assert K.classify("hello", "word") == "document"
    assert K.office_of("a.xlsx") == "excel"


def test_every_demand_names_a_gate_that_exists():
    """A rubric demand with no gate behind it is a wish (DCF rubric 9.1, MD 5.8): each names a real rule or is 'judge'."""
    src = open(D.__file__, encoding="utf-8").read()
    for kind in K.KINDS:
        for text, gate in K.demands(kind):
            if gate.startswith("doc_md:"):
                assert re.search(r'"%s"' % gate.split(":")[1], src), (kind, text, gate)
            else:
                assert gate in ("sheets", "forge", "judge"), (kind, text, gate)


def test_open_gaps_are_listed_not_hidden():
    assert K.open_gaps("contract") and "lawyer" in K.open_gaps("contract")[0]
    assert "Every figure" in K.brief("memo") or "figure" in K.brief("memo")


def test_make_document_tells_the_builder_what_the_md_would_send_back(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_dest", lambda f, d, e, n=None, **kw: str(tmp_path / "x.docx"))
    msg, err = O.make_document("# Update\n\nBackground first. " * 5 + "\n\nRevenue is $9bn and margins 31%. TBD\n", "x.docx", _clarity=False)
    assert not err and "This document is not done yet" in msg and "TBD" in msg and "[W" not in msg and "MD" not in msg


def test_lessons_reach_the_brief(tmp_path, monkeypatch):
    from engines.review import memory as M
    monkeypatch.setenv("MH_LESSONS_DIR", str(tmp_path))
    (tmp_path / "lessons_docs.md").write_text("- Put the ask in the subject line (2026-12-08)\n")
    assert "subject line" in K.brief("memo")
    assert M.SCOPES["docs"] == "harness:documents"


LETTER = [("p", "Harbour & Lane Ltd, 14 Quay Street, Bristol"), ("p", "3 December 2026"), ("p", "Dear Ms Haddad,"),
          ("p", "We are pleased to renew the maintenance agreement for two years. The annual fee stays at £48,000. " + "It covers every site. " * 25),
          ("p", "The quarterly inspection is £1,200 a visit."), ("p", "Yours sincerely,"), ("p", "Daniel Reed")]


@pytest.mark.parametrize("request_", ["", "write a letter to renew the contract"])
def test_a_letter_is_not_sent_back_for_a_title_and_sources(tmp_path, request_):
    """A letter under a letterhead was graded as an agreement: title, parties, and a source beside its own fee."""
    r = D.grade(make(tmp_path, LETTER), request=request_)
    assert r["kind"] == "letter" and r["passed"], D.fix_text(r)


def test_an_invoice_and_a_form_may_have_empty_cells(tmp_path):
    inv = [("h", (1, "Invoice")), ("p", "Date: 1 December 2026"),
           ("t", [["Item", "Qty", "Price", "Amount"], ["Design", "1", "£2,400", "£2,400"], ["Print", "2", "£420", "£840"],
                  ["", "", "Subtotal", "£3,240"], ["", "", "VAT at 20%", "£648"], ["", "", "Total due", "£3,888"]])]
    r = D.grade(make(tmp_path, inv), request="make an invoice for Kestrel Foods")
    assert r["kind"] == "invoice" and r["passed"], D.fix_text(r)
    form = [("h", (1, "Leave request form")), ("t", [["Full name", ""], ["Department", ""], ["First day", ""]])]
    assert D.grade(make(tmp_path, form))["passed"]


def test_growth_rates_are_not_added_up(tmp_path):
    items = list(GOOD)
    items[5] = ("t", [["Item", "Cost ($m)", "Change"], ["Building", "3.0", "10%"], ["Racking", "1.2", "50%"], ["Total", "4.2", "19%"]])
    assert D.grade(make(tmp_path, items), kind="memo")["passed"]


def test_an_arabic_report_is_not_graded_by_english_words(tmp_path):
    items = [("h", (0, "تقرير الأداء")), ("p", "ارتفعت الإيرادات بنسبة 14% لتصل إلى 22 مليون دولار " + "وجاء النمو من الخليج " * 20), ("p", "بلغ هامش التشغيل 18%.")]
    assert D.grade(make(tmp_path, items), kind="report")["passed"]


def test_only_what_is_wrong_goes_back(tmp_path):
    """26 Dec 2026: a sound one-page proposal was sent back for a purpose, a source beside each figure and the blank cells
    of the rows that name a group. Those are how one house writes, not faults."""
    taste = [("h", (1, "Buy USD 7.65m forward")), ("p", "Cover is under the minimum of 75%. " + "We trade within five days. " * 30),
             ("t", [["Period", "Net", "Trade"], ["Dollars", "", ""], ["0 to 3 months", "5,150", "1,100"], ["4 to 6 months", "5,320", "2,050"]]),
             ("p", "The loss falls from ZAR 62.5m to ZAR 37.9m.")]
    r = D.grade(make(tmp_path, taste), kind="report")
    assert r["fails"] and D.wrong(r) == []
    bad = taste + [("p", "The bank's rate is TBD, see Table 7."), ("h", (1, "Appendix"))]
    assert {f["rule"] for f in D.wrong(D.grade(make(tmp_path, bad), kind="report"))} == {"W3", "W16", "W4"}


def test_a_row_that_names_a_group_is_one_cell_across(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_dest", lambda f, d, e, n=None, **kw: str(tmp_path / f))
    md = ("# Cover\n\n| Period | Covered now | Trade |\n|---|---|---|\n| **Dollars, USD thousand** | | |\n| 0 to 3 months | 3,400 (66%) | 1,100 |\n"
          "| 4 to 6 months | 1,300 (24%) | 2,050 |\n")
    assert not O.make_document(md, "x.docx", _clarity=False)[1] and not O.make_pdf(md, "x.pdf")[1]
    t = Document(str(tmp_path / "x.docx")).tables[0]
    assert t.cell(1, 0)._tc is t.cell(1, 2)._tc and t.cell(1, 0).text == "Dollars, USD thousand"
    assert t.cell(2, 1).paragraphs[0].alignment == 2 and t.cell(3, 2).text == "2,050"      # an amount with its share: right


def test_a_heading_wraps_before_the_labels_under_it():
    from meshpool_harness import mdblocks as M
    rows = [["Period", "Net to cover", "Covered now", "Policy band", "Trade now", "Cover after", "Average rate"],
            ["0 to 3 months", "5,150", "3,400 (66%)", "75 to 100%", "1,100", "87%", "18.01"],
            ["7 to 12 months", "12,000", "0 (0%)", "25 to 50%", "4,500", "38%", "18.42"]]
    w, size, fits = M.fit_columns(rows, 450, lambda t, s, b: len(t) * s * 0.55, 12, (11, 10, 9, 8))
    assert fits and abs(sum(w) - 450) < 1 and size == 11
    assert all(len(r[c]) * size * 0.55 + 12 <= w[c] + 0.01 for r in rows[1:] for c in range(7))
