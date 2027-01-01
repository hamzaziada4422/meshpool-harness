"""Item QR, from the review: a file that cannot be opened is said in a real turn, in the language of the chat, with the real
checks reading the file (the other turn tests stand in for them), and the model is told what to put right."""
from __future__ import annotations

import pytest

import test_file_replies_0052 as T
from meshpool_harness import office_finish as OF
from meshpool_harness.agent import core
from turn_step import step

REAL = OF.check_file


@pytest.mark.parametrize("name,ask,reply,said", [
    ("Board.pptx", "Make the file for the board", "The deck gives three options with costs and one ask at the end.", "Board.pptx may not open properly in Office."),
    ("Budget.xlsx", "Make the file for the board", "The budget gives three options with costs and one total at the end.", "Budget.xlsx may not open properly in Office."),
    ("Board.pptx", "Make the deck for the board", "The deck gives three options with costs and one ask at the end.", "Board.pptx may not open properly in Office."),
    ("Budget.xlsx", "Make the budget for the board", "The budget gives three options with costs and one total at the end.", "Budget.xlsx may not open properly in Office."),
    ("عرض.pptx", "اعمل عرضًا لمجلس الإدارة", "العرض فيه ثلاثة خيارات مع التكلفة وطلب واحد في النهاية.", "قد لا يُفتح الملف «عرض.pptx» بشكل سليم في Office."),
    ("مذكرة.docx", "اكتب مذكرة عن انتقال المكتب", "المذكرة صفحة واحدة وتعلن الانتقال يوم 19 مارس 2027.", "قد لا يُفتح الملف «مذكرة.docx» بشكل سليم في Office."),
])
def test_a_file_that_cannot_be_opened_is_said(tmp_path, monkeypatch, name, ask, reply, said):
    send = core.Agent.send

    from meshpool_harness import checks as CK
    CK.begin("broken-file")

    def broken(self, text, *a, **k):
        monkeypatch.setattr(OF, "check_file", REAL)
        post = self._post

        def write(*x, **kk):
            out = post(*x, **kk)
            with step(self):
                (tmp_path / "Work" / name).write_bytes(b"hello" * 200)
            return out
        self._post = write
        return send(self, text, *a, **k)
    monkeypatch.setattr(core.Agent, "send", broken)
    a, final, live, disk, _ = T._turn(tmp_path, monkeypatch, ask, name, [reply] * 8, [])
    assert final.startswith(reply) and said in final
    assert T._shown(live) == T._shown(disk) == [final]
    foot = CK.footer("", CK.summary("broken-file"), reply=[final, ""])[0]
    CK.end("broken-file")
    assert "all good" not in foot                                 # the line under it does not say the opposite
    back = [str(m["content"]) for m in a.messages if m.get("role") == "user" and "Before you finish" in str(m.get("content"))]
    assert back and all(("not a readable Office file" in b or "not a valid Office file" in b) and "could not look" not in final and not T.CODES.search(b) for b in back)
