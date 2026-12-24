"""G6: what was found while the export was built, on top of the contract in test_share_export.py: what is taken out of a
text and what stays, the way the chat stands after corrections, formulas in a PDF, pictures from a camera, a Word file
that Word opens without a repair."""
from __future__ import annotations

import base64
import io
import re
import sys
import zipfile
from pathlib import Path

import pytest
from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent))

from share_support import ask, chat, down, one, png  # noqa: E402,F401
from test_share_export import BIG, MATHML, RICH, got, needs_office, save, soffice  # noqa: E402,F401
from test_ws09_turns import A  # noqa: E402,F401

SCHEMAS = Path(__file__).resolve().parents[1] / "engines/office_kits/deck/third_party/pptx/scripts/office/schemas/ISO-IEC29500-4_2016/wml.xsd"


@pytest.mark.parametrize("text,want", [
    ("Saved to /home/sara/x/a.csv.", "Saved to a.csv."), ("in /home/sara now", "in ~ now"), ("/Users/sara/My Documents/plan b.xlsx", "plan b.xlsx"),
    (r"C:\Users\Sara Khan\Desktop\a.docx", "a.docx"), (r"at C:\Users\Sara.", "at ~"), (r"\\files\share\team\a.docx", "a.docx"),
    ("file:///Users/sara/My%20notes.html", "My%20notes.html"), ("~/Documents/a.txt", "a.txt"), ("/mnt/c/Users/sara/a.txt", "a.txt"),
    ("cat /etc/hosts and /api/v1/home", "cat /etc/hosts and /api/v1/home"), ("https://x.example/home/sara/a", "https://x.example/home/sara/a"),
    ("and/or 1/2 km/h 24/12/2026", "and/or 1/2 km/h 24/12/2026"), ("Use a:b or A: yes", "Use a:b or A: yes"), ("data/costs.csv", "data/costs.csv"),
    ("Keep /tmp free", "Keep /tmp free"),
    # after a colon, after an option of one letter, right after an Arabic word, a small drive letter
    ("docker run -v /home/sara/data:/home/sara/out app", "docker run -v data:out app"), ("PATH=/usr/bin:/home/sara/.local/bin", "PATH=/usr/bin:bin"),
    ("الملف:/home/sara/عمل/x.csv", "الملف:x.csv"), ("Saved to:/srv/work/acme/x.csv", "Saved to:x.csv"), ("gcc -I/home/sara/inc -L/srv/work/acme/lib", "gcc -Iinc -Llib"),
    (r"d:\clients\acme\x.xlsx", "x.xlsx"), ("d:/clients/acme/x.xlsx", "x.xlsx"), ("/c/Users/sara/x.txt", "x.txt"),
    (r"print('x:\n\tname\n')", r"print('x:\n\tname\n')"), (r"f:\mathbb{R} \to Y", r"f:\mathbb{R} \to Y"), ("http://localhost:3000/home/users", "http://localhost:3000/home/users"),
    ("redirect:/home", "redirect:/home")])
def test_folders_go_and_words_stay(text, want):
    from meshpool_harness.share_read import Cleaner
    assert Cleaner(["/srv/work/acme"]).text(text).rstrip(".") == want.rstrip(".")


@pytest.mark.parametrize("text,gone", [
    ("password: **hunter22**", "hunter22"), ("API key: `abcd1234efgh`", "abcd1234efgh"), ("DB_PASSWORD='correct horse'", "correct"),
    ("postgres://bob:s3cr3t@db.example/x", "s3cr3t"), ("Authorization: Bearer abcdefgh12345678", "abcdefgh12345678"),
    ("AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG", "wJalrXUtnFEMI"),
    ("كلمة المرور: hunter22x", "hunter22x"), ("كلمة السر هي Zx9!kkw2", "Zx9"), ("الرقم السري: Zx9!kkw2", "Zx9"), ("**كلمة المرور:** `hunter22x`", "hunter22x"),
    ("كلمة مرور الواي فاي: abc12345", "abc12345"), ("الرقم السري هو 4821", "4821"), ("اسم المستخدم: sara\nكلمة المرور: sunshine", "sunshine"),
    ("The password is Qw7rtyuu.", "Qw7rtyuu"), ("The password for the router is Qw7rtyuu", "Qw7rtyuu"), ("Password hunter22x", "hunter22x"), ("pass: hunter22x", "hunter22x"),
    ("| Password | hunter22x |", "hunter22x"), ("| Service | Password |\n|---|---|\n| Mail | Zx9kkw2pp |", "Zx9kkw2pp"),
    ("| الخدمة | كلمة المرور |\n|---|---|\n| البريد | sunshine |", "sunshine"), ("| Item | Value |\n|---|---|\n| Password | Zx9kkw2pp |", "Zx9kkw2pp"),
    ("service,user,password\nmail,sara,Zx9kkw2pp", "Zx9kkw2pp"), ("Passwords:\n- Mail: Zx9kkw2pp", "Zx9kkw2pp"), ("Password:\n\n```\nhunter22x\n```", "hunter22x"),
    ("password changed from Old1pass to New1pass", "Old1pass"), ("password changed from Old1pass to New1pass", "New1pass"), ("password: Password123!", "123"),
    ("Username: sara\nPassword: sunshine", "sunshine"), ("PIN: 482913", "482913"), ("password: Zx9,kk2;pp", "kk2")])
def test_keys_and_passwords_go(text, gone):
    from meshpool_harness.share_read import Cleaner
    assert gone not in Cleaner().secrets(text)


@pytest.mark.parametrize("text", [
    "max_tokens = 128000", "The token: something that stands for a word", "api_key = os.environ['API_KEY']", "export TOKEN=$TOKEN",
    "password=your-password-here", "Author: Mona Hassan", "The secret of good bread is time", "## Password rules\n\n- 12 letters",
    "interface Login { user: string; password: string; accessToken: string; }", "password: SecretStr\ntoken: Optional[str] = None", "Password: required.",
    "secret_name: my-app-config", "Forgot password: https://x.com/reset", "The secret: patience.", "password VARCHAR(255) NOT NULL", "password: 8-64 characters",
    "The password is 12 characters long", "The token limit is 128000", "password = form1.password", "password1 == password2", "password: z.string().min(8)",
    "Authorization: `Bearer ${token}`", "<Row Key=customerId>", "{password: 'Too short'}", "username: required\npassword: needed", "token: u64",
    "| Field | Type |\n|---|---|\n| password | string |\n| token | uuid4 |", "| Password | Rule |\n|---|---|\n| required | at least 8 characters |",
    "كلمة المرور: مطلوبة", "كلمة المرور يجب أن تكون 12 حرفا", "كلمة السر في النجاح هي الصبر", "postgres://user:password@localhost/db"])
def test_what_only_looks_like_a_key_stays(text):
    from meshpool_harness.share_read import Cleaner
    assert Cleaner().secrets(text) == text


SAY = lambda t, **k: {"type": "assistant", "text": t, "streamed": False, **k}  # noqa: E731


@pytest.mark.parametrize("events,want,gone", [
    ((SAY("Only answer."), {"type": "reply_superseded"}), ["Only answer."], []),                     # nothing took its place: it is the answer
    ((SAY("Only answer."), {"type": "reply_superseded"}, SAY("Let me look.", has_tools=True)), ["Only answer.", "Let me look."], []),
    ((SAY("First draft."), {"type": "review_round"}, SAY("Checked answer.")), ["Checked answer."], ["First draft."]),
    ((SAY("Half promise. I will go on."), {"type": "reply_trim", "text": "Half promise."}), ["Half promise."], ["I will go on"]),
    ((SAY("It is made."), SAY("Made a.csv.", append=True)), ["It is made.", "Made a.csv."], []),
    ((SAY("It is made."), SAY("Checked: looks fine", look=True)), ["It is made."], ["Checked"]),
    ((SAY("Part one."), {"type": "turn_end"}, {"type": "user", "text": "Continue where you left off."}, SAY("Part two.")), ["Part one.", "Part two."], ["Continue where"]),
    ((SAY("Done.\n\nGOAL: DONE"),), ["Done."], ["GOAL"])])
def test_the_answer_is_the_one_the_chat_shows(A, ask, events, want, gone):  # noqa: F811
    t = got(ask, chat(A, ("ask", "Is it done?"), *events, {"type": "turn_end"}), "html").text
    assert all(w in t for w in want) and not [g for g in gone if g in t], t
    assert t.count("Question") == 1 and t.count("Answer") == 1


def _schema():
    return etree.XMLSchema(etree.parse(str(SCHEMAS)))


@pytest.mark.skipif(not SCHEMAS.is_file(), reason="the schemas are not in this copy")
@pytest.mark.parametrize("reply", [
    RICH, BIG[:4000], "- ```\n  code\n  ```\n- | a | b |\n  |---|---|\n  | 1 | 2 |\n- > quote\n  > - x\n-", "> - a\n>   1. b\n>\n> ```\n> c\n> ```",
    "[**b** `c` *i*](https://a.example) ~~x~~ H<sub>2</sub>O", "- [x] one\n- [ ] two\n\n5. five\n6. six", "\\(x\\) and $$y$$"])
def test_word_opens_it_without_a_repair(A, ask, reply):  # noqa: F811
    maths = {"x": MATHML.format("<mrow><mo fence='true'>(</mo><mfrac><mi>a</mi><mn>2</mn></mfrac><mo fence='true'>)</mo></mrow><mover accent='true'><mi>v</mi><mo>\u2192</mo></mover>", "x"),
             "y": MATHML.format("<munderover><mo>\u2211</mo><mi>i</mi><mi>n</mi></munderover><mroot><mi>k</mi><mn>3</mn></mroot><mtable><mtr><mtd><mn>1</mn></mtd></mtr></mtable>", "y")}
    with zipfile.ZipFile(save(ask, one(A, reply), "docx", rich={"math": maths})["path"]) as z:
        s = _schema()
        s.validate(etree.fromstring(z.read("word/document.xml")))
        assert not list(s.error_log), [e.message for e in s.error_log][:3]


@needs_office
def test_a_formula_in_a_pdf_is_drawn_or_shown_as_its_source(A, ask):  # noqa: F811
    """The app's LibreOffice has no formula part: a formula of Word's own left a gap in the sentence."""
    import pypdf
    s = one(A, "The area is \\(a^2\\) here.")
    math = {"a^2": MATHML.format("<msup><mi>a</mi><mn>2</mn></msup>", "a^2")}
    url = "data:image/png;base64," + base64.b64encode(png(80, 60)).decode()
    r = pypdf.PdfReader(save(ask, s, "pdf", rich={"math": math, "formulas": [{"tex": "a^2", "display": False, "png": url, "w": 20}]})["path"])
    assert len(r.pages[0].images) == 1 and "a^2" not in r.pages[0].extract_text()
    for bad in ([], [{"tex": "a^2"}], ["x"], [{"tex": "a^2", "png": "data:text/html,x", "w": 1}]):
        assert "a^2" in pypdf.PdfReader(save(ask, s, "pdf", rich={"math": math, "formulas": bad})["path"]).pages[0].extract_text()


def test_a_photo_does_not_say_where_it_was_taken(A, ask):  # noqa: F811
    from PIL import Image
    im, ex = Image.new("RGB", (60, 40), "red"), Image.Exif()
    ex[0x013B], ex[0x0112] = "SARA-THE-OWNER", 6
    im.save(A.PROJ / "photo.jpg", exif=ex)
    src = got(ask, one(A, "![Photo](photo.jpg)"), "html").all("//img/@src")[0]
    raw = base64.b64decode(src.split(",", 1)[1])
    assert b"SARA" not in raw and Image.open(io.BytesIO(raw)).size == (40, 60), "it lies on its side now"


def test_a_picture_the_turn_made_is_shown_as_in_the_chat(A, ask):  # noqa: F811
    (A.PROJ / "poster.png").write_bytes(png())
    f = {"path": "poster.png", "name": "poster.png", "size": 9, "inside": True, "new": True, "abs": f"{A.PROJ}/poster.png"}
    r = save(ask, chat(A, ("ask", "Make a poster"), "Here is your poster.", {"type": "files", "files": [f]}, {"type": "turn_end"}), "html")
    assert "data:image/png" in Path(r["path"]).read_text() and r["not_inside"] == []


def test_a_phone_number_in_arabic_keeps_its_order(A, ask):  # noqa: F811
    d = got(ask, one(A, "للاتصال: +20 100 555 0199 الآن", "كيف أتصل؟"), "html")
    assert d.all("//bdi[@dir='ltr']")[0].text == "+20 100 555 0199"


def test_the_request_can_be_anything(A, ask):  # noqa: F811
    s = one(A, "Hello \\(a\\)")
    for rich in (None, 5, [], {"math": []}, {"math": {"a": 5}}, {"diagrams": {"x": 1}}, {"math": {"a": "<math>" + "<mrow>" * 3000 + "<mi>a</mi>"}}):
        for fmt in ("html", "docx"):
            assert "Hello" in got(ask, s, fmt, rich=rich).text
    for bad in ({"reply": True}, {"reply": "0"}, {"reply": 1}, {"chat": None}, {"chat": 5}):
        st, r = ask("/api/share/save", **{"chat": s.id, "format": "html", **bad})
        assert st in (400, 404) and re.fullmatch(r"[A-Z][^{}<>]{10,200}\.", r["error"]), (bad, st, r)


def test_a_chat_with_logins_paths_and_code(A, ask):  # noqa: F811
    """All of it at once, in the file a colleague opens: what is private is gone and the code is as it was."""
    code = "interface Login {\n  user: string;\n  password: string;\n  accessToken: string;\n}"
    s = one(A, f"كلمة المرور: hunter22x\n\n| Service | Password |\n|---|---|\n| Mail | Zx9kkw2pp |\n\nThe password is Qw7rtyuu.\n\n```ts\n{code}\n```\n\n"
            "```sh\ndocker run -v /home/sara/a:/home/sara/b x\n```", question="كلمة السر هي Zx9!kkw2")
    for fmt in ("html", "docx"):
        t = got(ask, s, fmt).text
        assert not [x for x in ("hunter22x", "Zx9kkw2pp", "Qw7rtyuu", "Zx9!kkw2", "sara") if x in t], t
        assert "password: string; accessToken: string;" in " ".join(t.split()) and "docker run -v a:b x" in t and "Mail" in t


def test_the_dialog_does_not_promise_that_all_passwords_are_gone():
    import json
    d = Path(__file__).resolve().parents[1] / "meshpool_harness/ui/strings"
    en, ar = (json.loads((d / f"{x}.json").read_text(encoding="utf-8"))["share.left_out"] for x in ("en", "ar"))
    assert "recognizes" in en and "before you send" in en and "يتعرف" in ar and "قبل إرساله" in ar


def test_a_long_text_full_of_names_is_quick():
    import time

    from meshpool_harness.share_read import Cleaner
    t, c = time.time(), Cleaner()
    for x in ("password " * 9000, "password:" * 9000, "a_password_" * 5000, "password" + " " * 30000, "| password | b |\n|---|---|\n" + "| x1y2z3 | b |\n" * 5000, "كلمة " * 20000,
              "d:" + "\\nab" * 9000, "token: " + "a-" * 20000):
        c.text(c.secrets(x))
    assert time.time() - t < 15
