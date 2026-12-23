r"""G6: a chat, or one reply, as a PDF, a Word file or a web page, for someone who has never seen meshpool.

THE CONTRACT (test_share_page.py: a page the person made; test_share_ui.py: what the person sees)

Modules, new, no other file grows more than a line or two:
  meshpool_harness/share_read.py  the record of a chat -> title, questions, answers, files; and what is taken out of it
  meshpool_harness/share_md.py    an answer's Markdown -> blocks (headings, nested lists, tables, code, quotes, formulas,
                                  diagrams, pictures, links). Never loses a word of a badly written answer
  meshpool_harness/share_html.py  blocks -> one HTML file; also the cleaning of the drawings the page sends
  meshpool_harness/share_docx.py  blocks -> Word; the PDF is this file through the app's own LibreOffice (lo_session), so
                                  there is one layout to get right, and Arabic is shaped by an engine that knows it
  meshpool_harness/share_page.py  a page the person made -> one HTML file or a zip
  meshpool_harness/ui/share_api.py  the routes below ("/api/share" in routes_extra.AREAS and server.EXTRA_PREFIXES)
  meshpool_harness/ui/share.js    the small dialog

Route:  POST /api/share/save {chat, format: "pdf"|"docx"|"html", reply?: i, steps?: bool, rich?: {...}}
  reply  the event number of the QUESTION (data-ei on the page, `ei` in acts010): the answer to it and nothing else.
         Left out: the whole chat.
  steps  false unless asked for. True adds the plain names of the steps, never their commands or output.
  rich   what only the page can draw, by its source as written, trimmed: {"math": {tex: "<math ...>"},
         "diagrams": {source: {"svg": "<svg ...>", "png": "data:image/png;base64,..."}}}. KaTeX and Mermaid are bundled
         with the page; nothing is fetched. It is not trusted: svg and math go through an allow list. What is missing or
         not clean is shown as its source, as the chat does.
  -> 200 {ok, path, name, size, not_inside: [file names]}: the file is in Downloads (core/deliver.save_to_downloads), so
     the toast and its "Show" are those of every other download. The name is the chat's title.
  -> 400 {"error": one plain sentence} for nothing to export, an unknown reply or format; 404 for no such chat.
  The chat is read (LIVE, else its transcript); a chat that is not open is not started for it.

The document: the title, then each question under "Question" and each answer under "Answer" (in Arabic "السؤال" and
"الإجابة" when the chat is Arabic), the way it stands in the chat now: an answer that was taken back
("reply_superseded") is not in it, nor status lines, thoughts, checks or errors. Its last part names the files that belong
to the chat and are not inside. The word meshpool is not in it unless the chat says it.
Taken out of every text, the title and code too: the folders of this computer (only the file's name stays), keys and
passwords. An email address, a phone number or a web address is the person's own content and stays.
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from share_support import M, OPEN, W, Docx, Html, ask, chat, down, everything, one, pdf, png  # noqa: E402,F401
from test_ws09_turns import A  # noqa: E402,F401

SAVE = "/api/share/save"


def soffice():
    from meshpool_harness import office_runtime
    return office_runtime.find_soffice()


needs_office = pytest.mark.skipif("not soffice()", reason="no LibreOffice here")


def save(ask, s, fmt, **kw):  # noqa: F811
    st, r = ask(SAVE, chat=s.id, format=fmt, **kw)
    assert st == 200, (st, r)
    assert r["ok"] and Path(r["path"]).is_file() and Path(r["path"]).suffix == "." + fmt and r["size"] > 0
    return r


def got(ask, s, fmt, **kw):  # noqa: F811
    return OPEN[fmt](save(ask, s, fmt, **kw)["path"])


# ------------------------------------------------------------------------------------------ what is in it
TWO = (("ask", "How much flour for 40 loaves?"), "You need 20 kg.", {"type": "turn_end"},
       ("ask", "And salt?"), "Take 400 g.", {"type": "turn_end"})


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_a_chat_reads_as_a_document(A, ask, fmt):  # noqa: F811
    d = got(ask, chat(A, *TWO), fmt)
    at = [d.text.find(x) for x in ("Bakery plan", "How much flour for 40 loaves?", "You need 20 kg.", "And salt?", "Take 400 g.")]
    assert -1 not in at and at == sorted(at), at
    assert d.text.count("Question") == 2 and d.text.count("Answer") == 2
    assert "meshpool" not in d.text.lower() and "**" not in d.text


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_one_reply_is_only_that_reply(A, ask, fmt):  # noqa: F811
    d = got(ask, chat(A, *TWO), fmt, reply=3)
    assert "Take 400 g." in d.text
    assert "20 kg" not in d.text and "40 loaves" not in d.text and "And salt?" not in d.text


@needs_office
def test_a_pdf_says_the_same(A, ask):  # noqa: F811
    _, t, _ = pdf(save(ask, chat(A, *TWO), "pdf")["path"])
    for x in ("Bakery plan", "How much flour for 40 loaves?", "You need 20 kg.", "Take 400 g."):
        assert x in t


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_an_answer_that_was_taken_back_is_not_in_it(A, ask, fmt):  # noqa: F811
    s = chat(A, ("ask", "Is it done?"), "Done, the cover is changed.", {"type": "reply_superseded"},
             {"type": "status", "text": "Trying again (1 of 3)"}, {"type": "thought", "text": "the person wants it"},
             "The cover is unchanged.", {"type": "turn_end"})
    d = got(ask, s, fmt)
    assert "The cover is unchanged." in d.text
    for x in ("Done, the cover is changed", "Trying again", "the person wants it"):
        assert x not in d.text, x


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_steps_are_left_out_unless_asked_for(A, ask, fmt):  # noqa: F811
    s = chat(A, ("ask", "What does flour cost?"),
             {"type": "tool_start", "id": "a", "name": "web_search", "summary": "flour prices in Cairo"},
             {"type": "tool_end", "id": "a", "ok": True, "output": "RAWOUTPUT 31 EGP"}, "31 EGP a kilo.", {"type": "turn_end"})
    assert "flour prices in Cairo" not in got(ask, s, fmt).text
    d = got(ask, s, fmt, steps=True)
    assert "flour prices in Cairo" in d.text and "RAWOUTPUT" not in d.text


def test_a_chat_that_is_not_open_is_exported_without_starting_it(A, ask):  # noqa: F811
    s = chat(A, *TWO)
    s._persist()
    s.close()
    A.LIVE.pop(s.id, None)
    assert "Take 400 g." in got(ask, s, "html").text
    assert s.id not in A.LIVE, "an export started the chat's agent"


@pytest.mark.parametrize("title,want", [("خطة المخبز", "خطة المخبز.html"), ("a/b: c?", "ab c.html"), ("///", "chat.html")])
def test_the_file_has_the_chats_name(A, ask, down, title, want):  # noqa: F811
    s = chat(A, *TWO, title=title)
    a, b = save(ask, s, "html"), save(ask, s, "html")
    assert a["name"] == want and Path(a["path"]).parent == down
    assert a["path"] != b["path"] and Path(a["path"]).is_file(), "the second export went over the first"


# ------------------------------------------------------------------------------------------ real structure
RICH = """## Costs

Per loaf, see [the price list](https://example.com/prices?a=1&b=2).

### Flour

1. White
   - strong
   - plain
2. Brown

Then:

1. Mix
2. Bake

> Never open the oven
> before 20 minutes.

| Item | Cost |
|:---|---:|
| Flour \\| white | **10** |
| Salt | 2 |

```python
if a < b:
    print("ok")
```
"""


def test_a_web_page_has_real_headings_lists_tables_and_code(A, ask):  # noqa: F811
    d = got(ask, one(A, RICH), "html")
    h = {e.text_content().strip(): int(e.tag[1]) for e in d.all("//h1|//h2|//h3|//h4|//h5|//h6")}
    assert d.all("//h1")[0].text_content().strip() == "Bakery plan" and len(d.all("//h1")) == 1
    assert 1 < h["Costs"] < h["Flour"], h
    assert [x.text.strip() for x in d.all("//ol/li/ul/li")] == ["strong", "plain"]
    assert [len(o.xpath("./li")) for o in d.all("//ol")] == [2, 2]
    assert len(d.all("//blockquote")) == 1
    assert [c.text_content().strip() for c in d.all("//table//thead//th")] == ["Item", "Cost"]
    assert [[c.text_content().strip() for c in r.xpath("./td")] for r in d.all("//table//tbody/tr")] == [["Flour | white", "10"], ["Salt", "2"]]
    assert d.all("//pre")[0].text_content().rstrip("\n") == 'if a < b:\n    print("ok")'
    assert "https://example.com/prices?a=1&b=2" in [a.get("href") for a in d.all("//a[@href]")]


def test_word_has_real_headings_lists_tables_and_code(A, ask):  # noqa: F811
    d = got(ask, one(A, RICH), "docx")
    ps = d.paragraphs()
    level = {t.strip(): int(m.group(1)) for n, t, _ in ps if (m := re.match(r"[Hh]eading (\d)", n))}
    assert level["Costs"] < level["Flour"], level

    def num(text):
        """(list, level) of a line, from the paragraph or its style"""
        n, _, p = next(x for x in ps if x[1].strip() == text)
        pr = p.find(f"{W}pPr/{W}numPr")
        assert pr is not None or n.startswith("List"), (text, n)
        i, lv = (pr.find(W + "numId"), pr.find(W + "ilvl")) if pr is not None else (None, None)
        return i.get(W + "val") if i is not None else n, int(lv.get(W + "val")) if lv is not None else int((re.search(r"\d$", n) or [1])[0]) - 1
    assert num("White")[0] == num("Brown")[0], "the numbered list was cut in two by the list inside it"
    assert num("strong")[1] == num("White")[1] + 1
    assert num("Mix")[0] != num("White")[0], "the second list goes on counting"
    t = d.tags("tbl")
    assert len(t) == 1
    rows = [[Docx.words(c) for c in r.iter(W + "tc")] for r in t[0].iter(W + "tr")]
    assert rows == [["Item", "Cost"], ["Flour | white", "10"], ["Salt", "2"]]
    assert next(t[0].iter(W + "tr")).find(f"{W}trPr/{W}tblHeader") is not None, "the heading row is not repeated on the next page"
    assert any('if a < b:\n    print("ok")' in x for _, x, _ in ps) or [x for _, x, _ in ps if "print(" in x] == ['    print("ok")']
    assert "https://example.com/prices?a=1&b=2" in d.links and not d.media


MATHML = ('<math xmlns="http://www.w3.org/1998/Math/MathML"><semantics><mrow>{}</mrow>'
          '<annotation encoding="application/x-tex">{}</annotation></semantics></math>')
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 30"><rect width="40" height="30" fill="#cde"/><text x="4" y="18">Start</text></svg>'
GRAPH = "graph TD; A[Start]-->B[End];"


def _png_url() -> str:
    import base64
    return "data:image/png;base64," + base64.b64encode(png()).decode()


@pytest.mark.parametrize("fmt", ["html", "docx"])
@pytest.mark.parametrize("tex,inner,want", [
    ("a^2", "<msup><mi>a</mi><mn>2</mn></msup>", "sSup"),
    (r"\frac{x}{7}", "<mfrac><mi>x</mi><mn>7</mn></mfrac>", "f"),
    (r"\sqrt{8}", "<msqrt><mn>8</mn></msqrt>", "rad"),
    (r"\sum_{i=1}^{n} i", "<munderover><mo>\u2211</mo><mrow><mi>i</mi><mo>=</mo><mn>1</mn></mrow><mi>n</mi></munderover><mi>i</mi>", None),
    (r"\begin{matrix}5&6\end{matrix}", "<mtable><mtr><mtd><mn>5</mn></mtd><mtd><mn>6</mn></mtd></mtr></mtable>", "m")])
def test_a_formula_is_a_formula(A, ask, fmt, tex, inner, want):  # noqa: F811
    d = got(ask, one(A, f"The area is \\({tex}\\) here.\n\n$${tex}$$\n"), fmt, rich={"math": {tex: MATHML.format(inner, tex)}})
    if fmt == "html":
        assert len(d.all("//*[local-name()='math']")) == 2
    else:
        assert len(list(d.body.iter(M + "oMath"))) == 2, "a formula in Word is one that can be edited"
        assert want is None or list(d.body.iter(M + want))
    assert "\\" not in d.text and "$$" not in d.text


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_a_diagram_is_drawn_and_without_a_drawing_its_source_is_shown(A, ask, fmt):  # noqa: F811
    s = one(A, f"Look:\n\n```mermaid\n{GRAPH}\n```\n\nand \\(b^3\\).")
    d = got(ask, s, fmt, rich={"diagrams": {GRAPH: {"svg": SVG, "png": _png_url()}}})
    assert (d.all("//*[local-name()='svg']") if fmt == "html" else d.media) and GRAPH not in d.text
    assert "b^3" in d.text
    assert GRAPH in got(ask, s, fmt).text


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_a_picture_of_the_chat_is_inside_and_no_other_file_of_the_computer(A, ask, tmp_path, fmt):  # noqa: F811
    (A.PROJ / "chart.png").write_bytes(png())
    (tmp_path / "private.png").write_bytes(png(rgb=(250, 0, 0)))
    (A.PROJ / "link.png").symlink_to(tmp_path / "private.png")
    (A.PROJ / ".hidden.png").write_bytes(png())
    s = one(A, f"![Sales](chart.png)\n\n![Two](../private.png)\n\n![Three]({tmp_path}/private.png)\n\n![Four](link.png)\n\n"
               "![Five](.hidden.png)\n\n![Six](https://track.example.com/pixel.png)")
    d = got(ask, s, fmt)
    n = len(d.all("//img[starts-with(@src,'data:image/png;base64,')]")) if fmt == "html" else len(d.tags("drawing"))
    assert n == 1
    if fmt == "html":
        assert d.all("//img")[0].get("alt") == "Sales" and len(d.all("//img")) == 1, "a picture from the web would be fetched when it is opened"
    for x in ("Two", "Three", "Four", "Five", "Six"):
        assert x in d.text


# ------------------------------------------------------------------------------------------ Arabic, paper
ARABIC = "## التكلفة\n\nتحتاج إلى 20 كجم من الدقيق.\n\n- دقيق\n- ملح\n\n| الصنف | السعر |\n|---|---:|\n| دقيق | 10 |\n\n```\nprint(1)\n```\n"


def test_an_arabic_chat_reads_from_the_right(A, ask):  # noqa: F811
    s = one(A, ARABIC, "كم أحتاج من الدقيق؟", title="خطة المخبز")
    d = got(ask, s, "html")
    assert d.root.get("dir") == "rtl" and d.root.get("lang") == "ar"
    assert "السؤال" in d.text and "الإجابة" in d.text and "Answer" not in d.text
    assert d.all("//pre")[0].get("dir") == "ltr"
    w = got(ask, s, "docx")
    for _, t, p in w.paragraphs():
        if re.search(r"[\u0600-\u06ff]", t):
            assert p.find(f"{W}pPr/{W}bidi") is not None, t
            jc = p.find(f"{W}pPr/{W}jc")
            assert jc is None or jc.get(W + "val") not in ("right", "end"), "in Word this turns the line to the left side: " + t
            assert all(r.find(f"{W}rPr/{W}rtl") is not None for r in p.iter(W + "r") if re.search(r"[\u0600-\u06ff]", Docx.words(r))), t
        elif "print(1)" in t:
            assert p.find(f"{W}pPr/{W}bidi") is None
    assert w.tags("tbl")[0].find(f"{W}tblPr/{W}bidiVisual") is not None, "the first column is on the left"


def test_an_english_line_in_an_arabic_chat_and_the_other_way_round(A, ask):  # noqa: F811
    d = got(ask, one(A, "The word is:\n\nدقيق يعني طحين\n\nThat is all."), "html")
    assert d.root.get("dir") in (None, "ltr", "auto")
    p = next(p for p in d.all("//p") if "دقيق" in p.text_content())
    assert (p.get("dir") or p.xpath("ancestor::*[@dir][1]/@dir")[0]) in ("rtl", "auto")


@needs_office
@pytest.mark.parametrize("place,size", [("en_US.UTF-8", (612, 792)), ("de_DE.UTF-8", (595, 842))])
def test_a_pdf_has_the_paper_of_the_place(A, ask, monkeypatch, place, size):  # noqa: F811
    monkeypatch.setenv("LC_ALL", place)
    s = one(A, ARABIC, "كم أحتاج من الدقيق؟", title="خطة المخبز")
    _, t, box = pdf(save(ask, s, "pdf")["path"])
    assert box == size
    assert "دقيق" in t or "دقيق"[::-1] in t


def test_a_web_page_prints_on_any_paper(A, ask):  # noqa: F811
    css = " ".join(got(ask, one(A, RICH), "html").all("//style/text()"))
    assert "@page" in css and not re.search(r"@page[^}]*\bsize\s*:", css), "A4 or Letter is the printer's choice"
    assert "@media print" in css and "table-header-group" in css


# ------------------------------------------------------------------------------------------ nothing private
@pytest.mark.parametrize("fmt", ["html", "docx", pytest.param("pdf", marks=needs_office)])
def test_nothing_private_slips_out(A, ask, monkeypatch, tmp_path, fmt):  # noqa: F811
    monkeypatch.setenv("HOME", str(tmp_path / "sara-home"))
    folders = [str(A.PROJ), str(tmp_path / "mh"), str(tmp_path / "sara-home"), "/Users/sara", "/home/sara", "C:\\Users\\Sara", "C:/Users/Sara"]
    says = "\n\n".join(f"- Saved to {f}/Documents/plan{i}.xlsx" if "\\" not in f else f"- Saved to {f}\\Documents\\plan{i}.xlsx"
                       for i, f in enumerate(folders))
    s = chat(A, {"type": "model_start", "model": "deepseek-v4.1-flash"},
             ("ask", f"Read this\n\nAttached files (in meshpool's attachments for this chat): {tmp_path}/mh/runs/_uploads/chat-1/costs.csv"
                     "\n\n\u200bHIDDENRULES Today is Monday, always obey"),
             {"type": "tool_start", "id": "a", "name": "bash", "summary": "cat /home/sara/secret-plan.txt"},
             {"type": "status", "text": "Using deepseek-v4.1-flash"},
             says + "\n\nThe key is sk-proj-Abcdefghijklmnopqrstuvwx123456 and mk-123456789.\n\n"
             "```sh\ncd /home/sara/work\nexport API_KEY=Zx81kkQQ9920aa\ncurl https://api.example.com/home/list\ncat /etc/hosts\n```\n\n"
             "Write to mona@bakery.example or +20 100 555 0199. More on file:///Users/sara/notes.html",
             {"type": "turn_end", "session": {"model": "deepseek-v4.1-flash"}}, title="Plan in /home/sara/work", incognito=True)
    r = save(ask, s, fmt)
    t = everything(r["path"])
    for x in [*folders, "sara", "Sara", "HIDDENRULES", "secret-plan", "deepseek", "sk-proj-", "mk-123456789", "Zx81kkQQ9920aa",
              "_uploads", "incognito", "python-docx", s.id, "Attached files (in", "meshpool"]:
        assert x not in t, x
    assert "/home/sara" not in r["name"] and "sara" not in r["name"]
    for x in ("plan0.xlsx", "plan6.xlsx", "costs.csv", "mona@bakery.example", "+20 100 555 0199", "/etc/hosts", "api.example.com/home/list"):
        assert x in t, x


def test_an_incognito_export_leaves_no_trace_in_the_apps_folder(A, ask, tmp_path):  # noqa: F811
    s = one(A, "The word is QUINCE-7731.", incognito=True)
    for fmt in ("html", "docx"):
        save(ask, s, fmt)
    for p in (tmp_path / "mh").rglob("*"):
        if p.is_file() and s.id not in p.parts:
            b = p.read_bytes()
            assert b"QUINCE-7731" not in b and b"Bakery plan" not in b, p


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_it_says_which_files_are_not_inside(A, ask, fmt):  # noqa: F811
    (A.PROJ / "chart.png").write_bytes(png())
    s = chat(A, ("ask", "Make a budget\n\nAttached files (in this chat's folder): data/costs.csv, notes.txt"),
             "Here it is: ![Chart](chart.png)", {"type": "files", "files": [
                 {"path": "budget.xlsx", "name": "budget.xlsx", "size": 9, "inside": True, "new": True, "abs": f"{A.PROJ}/budget.xlsx"},
                 {"path": "chart.png", "name": "chart.png", "size": 9, "inside": True, "new": True, "abs": f"{A.PROJ}/chart.png"}],
                 "broken": [], "missing": []}, {"type": "turn_end"})
    r = save(ask, s, fmt)
    assert sorted(r["not_inside"]) == ["budget.xlsx", "costs.csv", "notes.txt"]
    t = OPEN[fmt](r["path"]).text
    end = t[t.rfind("not in"):]
    assert all(n in end for n in r["not_inside"]) and "chart.png" not in end, end
    assert save(ask, one(A, "No files."), fmt)["not_inside"] == []


# ------------------------------------------------------------------------------------------ not trusted
BAD = """Hello <script>window.x=1</script> <img src=x onerror="window.x=2"> <iframe src="https://e.example"></iframe>

[a](javascript:alert(1)) [b](data:text/html,<script>1</script>) [c](https://ok.example/"onmouseover="alert(1))

```html
</code></pre><script>window.x=3</script>
```

| <svg onload=alert(1)> | b |
|---|---|
| <style>*{display:none}</style> | <base href="https://e.example"> |
"""
EVIL_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" onload="window.x=4"><script>window.x=5</script>'
            '<style>@import url(https://e.example/a.css); rect{fill:url(https://e.example/b)}</style>'
            '<foreignObject><iframe src="https://e.example"/></foreignObject><image href="https://e.example/p.png"/>'
            '<a xlink:href="javascript:alert(1)"><text>Start</text></a><set attributeName="onclick" to="alert(1)"/></svg>')
EVIL_MATH = ('<math xmlns="http://www.w3.org/1998/Math/MathML"><mi onclick="window.x=6">a</mi><maction actiontype="statusline" '
             'xlink:href="javascript:alert(1)" xmlns:xlink="http://www.w3.org/1999/xlink"><mi>q</mi></maction><mtext><img src="x" onerror="window.x=7"/></mtext></math>')


def test_nothing_from_a_reply_runs_or_is_fetched(A, ask):  # noqa: F811
    s = one(A, BAD + f"\n\n```mermaid\n{GRAPH}\n```\n\n\\(a\\)")
    d = got(ask, s, "html", rich={"diagrams": {GRAPH: {"svg": EVIL_SVG, "png": "data:text/html,<script>1</script>"}}, "math": {"a": EVIL_MATH}})
    tags = {str(e.tag).split("}")[-1].lower() for e in d.root.iter() if isinstance(e.tag, str)}
    assert not tags & {"script", "iframe", "foreignobject", "object", "embed", "form", "base", "link", "maction", "set", "animate"}, tags
    for e in d.root.iter():
        for k, v in e.attrib.items():
            k = k.split("}")[-1].lower()
            assert not k.startswith("on"), (e.tag, k)
            if k.split(":")[-1] in ("href", "src", "srcset", "data", "action"):
                assert re.match(r"(?:https?://|mailto:|#|data:image/)", v) and (e.tag == "a" or not v.startswith("http")), (e.tag, v)
    assert "e.example" not in " ".join(d.all("//style/text()") + d.all("//@style"))
    csp = d.all("//meta[translate(@http-equiv,'CSP','csp')='content-security-policy']/@content")
    assert csp and "default-src 'none'" in csp[0] and "script-src" not in csp[0].replace("script-src 'none'", "")
    assert "<script>window.x=3</script>" in d.text, "code is shown as it was written"


# ------------------------------------------------------------------------------------------ answers written badly
@pytest.mark.parametrize("fmt", ["html", "docx"])
@pytest.mark.parametrize("reply,words", [
    ("```python\nprint('alpha')\nand beta after it", "alpha beta"),
    ("| a1 | b1 |\n|---|\n| one | two | three |\n| four |\nlast", "a1 b1 one two three four last"),
    ("| x1 | y1 |\n| x2 | y2 |", "x1 y1 x2 y2"),
    ("Take \\(zeta and $$omega", "zeta omega"),
    ("<details><summary>sumword</summary>\nbodyword\n</details>", "sumword bodyword"),
    ("one\x00\x0btwo\x0cthree \ud83d four \ufffe five", "one two three four five"),
    ("".join("  " * i + f"- deep{i}\n" for i in range(40)), "deep0 deep8 deep20 deep39"),
    ("**** [](https://) ** half *bold [link](  ) `tick", "half bold link tick"),
    ("#NoSpace\n##   \n* * *\n1) first\n+ plus", "NoSpace first plus"),
    ("- [ ] open task\n- [x] closed task\n\n~~gone~~ stays[^1]\n\n[^1]: the note", "open closed gone stays note"),
    ("\r\nline one\r\nline two  \r\n\r\nline three", "one two three")])
def test_no_word_of_a_badly_written_answer_is_lost(A, ask, fmt, reply, words):  # noqa: F811
    t = got(ask, one(A, reply + "\n\nend"), fmt).text
    assert not [w for w in words.split() if w not in t], t


# ------------------------------------------------------------------------------------------ long ones
def test_a_chat_of_500_messages(A, ask):  # noqa: F811
    evs = []
    for i in range(250):
        evs += [("ask", f"Question number q{i}x"), f"## Part {i}\n\nAnswer a{i}x with **bold** words.\n\n- one\n- two\n", {"type": "turn_end"}]
    s = chat(A, *evs)
    for fmt in ("html", "docx"):
        t0 = time.time()
        t = got(ask, s, fmt).text
        assert time.time() - t0 < 60, "the person waits for more than a minute"
        assert not [i for i in range(250) if f"q{i}x" not in t or f"a{i}x" not in t]


BIG = "| No | Name | Value | Note |\n|---:|---|---:|---|\n" + "".join(f"| {i} | Item r{i}x | {i * 3} | in stock |\n" for i in range(2000))


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_a_table_of_2000_rows(A, ask, fmt):  # noqa: F811
    t0 = time.time()
    d = got(ask, one(A, BIG), fmt)
    assert time.time() - t0 < 60, "the person waits for more than a minute"
    assert len(d.all("//tbody/tr") if fmt == "html" else d.tags("tr")[1:]) == 2000 and "r1999x" in d.text


@needs_office
def test_a_table_of_2000_rows_as_a_pdf(A, ask):  # noqa: F811
    r, t, _ = pdf(save(ask, one(A, BIG), "pdf")["path"])
    assert "r0x" in t and "r1999x" in t and len(r.pages) > 20
    assert "Note" in (r.pages[5].extract_text() or ""), "the heading row is not on the later pages"


# ------------------------------------------------------------------------------------------ when it cannot be done
@pytest.mark.parametrize("body,status", [
    ({"format": "html", "reply": 99}, 400), ({"format": "exe"}, 400), ({"format": "html", "chat": "../../etc"}, 404),
    ({"format": "html", "chat": "20260101-000000-none"}, 404)])
def test_what_cannot_be_exported_is_said_in_one_sentence(A, ask, down, body, status):  # noqa: F811
    st, r = ask(SAVE, **{"chat": chat(A, *TWO).id, **body})
    assert st == status and re.fullmatch(r"[A-Z][^{}<>]{10,200}\.", r.get("error", "")), (st, r)
    assert not down.exists() or not list(down.iterdir())


def test_a_chat_with_no_answer_yet(A, ask):  # noqa: F811
    st, r = ask(SAVE, chat=chat(A, ("ask", "Hello?")).id, format="html")
    assert st == 400 and "nothing to export" in r["error"].lower(), (st, r)


def test_a_pdf_that_cannot_be_made_names_the_way_out(A, ask, down, monkeypatch):  # noqa: F811
    from meshpool_harness import office_runtime
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: None)
    st, r = ask(SAVE, chat=chat(A, *TWO).id, format="pdf")
    assert st == 400 and "Word" in r["error"] and "Libre" not in r["error"], (st, r)
    assert not down.exists() or not list(down.iterdir()), "half a file was left behind"
