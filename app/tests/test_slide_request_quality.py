"""Release report, Nov 2026: "Make a slide that shows the TAM, SAM, and SOM, like a final slide of the market for SME
lending in Egypt" came back as a PNG drawn with Python. Over about 15 rounds the text overlapped, some of it was gray,
and the replies said "no overlaps" and "no gray text". The user's rule "no gray text ever" was kept only briefly, and
check crops were left in the user's folder.

Each test here fails on the code before the fix:
1. office_intent did not know "a slide" (singular), so the deck engine never ran; routing.json had no "slide", so the
   request was classed as research (because of "market"). The same gap for "a pptx", "an exhibit", "a one-pager".
2. The deck brief made "a slide" a 10-slide deck.
3. A picture where a slide was asked for, a picture's gray text under a chat rule, and a reply that says "no overlaps"
   while a check found overlaps all went through.
4. "no gray text ever" was not held for the chat, not passed to the deck engine and not checked in the .pptx.
5. Check pictures stayed in the project folder.

No network and no paid model."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ASK = "Make a slide that shows the TAM, SAM, and SOM, like a final slide of the market for SME lending in Egypt"
FOLLOW = ("Have you looked at the image? There's still a lot of overlapping text. I said I don't want any gray text "
          "ever. The part on the right doesn't make sense. The arrows don't make sense. The funnel still doesn't look "
          "good")


# ---------- 1. the request is a deck job ------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    ASK,
    "Create one slide summarizing our Q3 results",
    "I need a slide on our hiring plan",
    "Make a title slide for the offsite",
    "Turn these notes into a slide",
    "Make a pptx about our roadmap",
    "Create a ppt on our sales strategy",
    "Make an exhibit showing market share by competitor",
    "Make a one-pager on our product for investors",
    "Write a one-page summary of the market for the board",
])
def test_new_slide_and_short_deliverables_get_the_engines(text):
    from meshpool_harness.office_intent import engines_wanted, office_work, styled_deliverable
    assert styled_deliverable(text) and engines_wanted(text) and office_work(text), text


@pytest.mark.parametrize("text", [
    "add a slide-in animation to the sidebar component",
    "Add a bar chart of revenue to slide 3 of deck.pptx",
    "I want a chart on slide 3 of deck.pptx",
    "I need a chart for the slide in deck.pptx",
    "Write speaker notes for this slide",
    "What is a good slide count for a 10 minute talk?",
    "Write a python function that parses a slide number",
    "fix the slides carousel",
    "Draft Exhibit B to the agreement",
    "Write exhibit 3 for the contract",
    "Make a landing page for my bakery",
])
def test_edits_code_and_questions_stay_out(text):
    from meshpool_harness.office_intent import styled_deliverable
    assert not styled_deliverable(text), text


def test_the_user_prompt_is_routed_as_documents_not_research():
    from meshpool_harness import harness_router as H
    cat, hits = H.classify(ASK)
    assert cat == "documents" and "slide" in hits, (cat, hits)
    assert H.classify("add a slide-in animation to the sidebar component")[0] == "code"
    assert H.classify("fix the slides carousel")[0] == "code"
    assert H.classify("Make an exhibit showing market share by competitor")[0] == "documents"


def test_hrouter_reads_exhibits_and_one_pagers_as_documents():
    from meshpool_harness.hrouter import signals as S
    assert S.families("Make an infographic of our hiring funnel").get("docs")
    assert S.families("Write a one-page summary for the board").get("docs")


def test_capabilities_and_the_note_say_a_slide_is_a_pptx():
    from meshpool_harness import capabilities as CAP
    assert CAP.needs(ASK) == ["presentation"]
    assert CAP.needs("Make an exhibit showing market share by competitor") == ["presentation"]
    assert CAP.needs("Write a one-page summary of the market for the board") == ["document"]
    assert CAP.needs("Draft Exhibit B to the agreement") == []
    from meshpool_harness import chat_text as CHAT
    for note in (CAP.note(["presentation"]), CHAT.file_note(["presentation"])):
        assert "never a picture drawn with code" in note and "convert_document" in note
        assert "—" not in note
    assert "never a picture" not in CAP.note(["spreadsheet"])


# ---------- 2. one slide is one slide ---------------------------------------------------------------------------------
def test_the_brief_makes_a_slide_one_slide():
    from engines.forge.brief import complete, settled, slide_count
    assert slide_count(ASK) == 1
    assert settled(ASK)["slides"]
    assert "10 slides" not in complete(ASK, None, {})
    assert slide_count("Make a 10-slide pitch deck") == 10
    assert slide_count("Make a deck with a slide on pricing") is None
    assert slide_count("Add a chart to slide 3") is None


# ---------- 4. a style rule holds for the chat ------------------------------------------------------------------------
def test_chat_rule_is_found_kept_and_said_each_turn(tmp_path, monkeypatch):
    from meshpool_harness import chat_rules as CR
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    assert CR.detect(FOLLOW) == ["no_gray_text"]
    for t in ("no grey text please", "Never use gray fonts", "Make all the text black, not gray"):
        assert CR.detect(t) == ["no_gray_text"], t
    for t in ("Use a gray background with white text", "Is the text gray?", "don't make the background gray, keep the text"):
        assert CR.detect(t) == [], t
    (tmp_path / "runs" / "sessions" / "c1").mkdir(parents=True)

    def write(cid, **kw):
        p = tmp_path / "runs" / "sessions" / cid / "meta.json"
        m = json.loads(p.read_text()) if p.exists() else {}
        m.update(kw)
        p.write_text(json.dumps(m))
    assert CR.remember("c1", FOLLOW, write) == ["no_gray_text"]
    assert CR.remember("c1", "Now make the funnel wider", write) == ["no_gray_text"], "the rule holds on later turns"
    assert CR.for_chat("c1") == ["no_gray_text"]
    assert "gray" in CR.note(["no_gray_text"]) and CR.note([]) == ""
    assert CR.for_chat("../etc") == []


def test_learning_gate_reads_ever_and_i_said():
    from meshpool_harness import learn as L
    assert L.worth_a_look("I said I don't want any gray text ever.")
    assert not L.worth_a_look("Have you ever been to Egypt?")
    assert not L.worth_a_look("Write an email to Sam about the meeting tomorrow")


def test_the_deck_engine_gets_the_chat_rule(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_jobs as OJ
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    d = tmp_path / "runs" / "sessions" / "c9"
    d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps({"chat_rules": ["no_gray_text"]}))
    seen = {}
    monkeypatch.setattr(OJ, "new_job", lambda engine, request, *a, **k: seen.setdefault("r", request) and "j1")
    OJ.start("slides", ASK, [], tmp_path, scope="c9")
    assert seen["r"].endswith("Style rule from the user: no gray text anywhere.")
    seen.clear()
    OJ.start("sheets", "a budget", [], tmp_path, scope="c9")
    assert "gray" not in seen["r"]


def _deck_with(tmp_path, runs):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    for i, (txt, rgb) in enumerate(runs):
        tb = s.shapes.add_textbox(Inches(1), Inches(1 + i), Inches(6), Inches(0.5))
        r = tb.text_frame.paragraphs[0].add_run()
        r.text = txt
        r.font.color.rgb = RGBColor.from_string(rgb)
    p = tmp_path / "deck.pptx"
    prs.save(p)
    return str(p)


def test_no_gray_text_is_parsed_checked_and_fixed_in_the_pptx(tmp_path):
    from engines.forge import requested as RQ
    assert RQ.parse(ASK + "\nStyle rule from the user: no gray text anywhere.") == {"no_gray_text": True}
    assert RQ.parse(ASK) == {}
    p = _deck_with(tmp_path, [("USD 10.8 bn", "111111"), ("Sources: CBE, FRA", "6B7280"),
                              ("A 5% share of the non-bank market", "334155"), ("Navy is a colour", "14304F")])
    grays = RQ.gray_text(p)
    assert [g["text"] for g in grays] == ["Sources: CBE, FRA", "A 5% share of the non-bank market"]
    fails = RQ.check(p, {"no_gray_text": True})
    assert fails and fails[0]["rule"] == "P28" and "gray" in fails[0]["message"]
    assert RQ.check(p, {}) == []                             # no rule, no gray check
    done = RQ.enforce(p, {"no_gray_text": True})
    assert any("gray text" in d for d in done)
    assert RQ.gray_text(p) == [] and RQ.check(p, {"no_gray_text": True}) == []
    theme, _ = RQ.look({"no_gray_text": True})
    assert theme["accent6"] == RQ.GRAY_TEXT_FIX              # the muted text colour is not a gray
    kept = RQ.merge({"template": "company.potx"}, {"no_gray_text": True})
    assert kept.get("template") == "company.potx", "the rule alone keeps the company master"


# ---------- 3. checks a deck or picture cannot slip past --------------------------------------------------------------
def test_p33_text_across_a_slanted_edge_and_text_that_does_not_stand_out(tmp_path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches, Pt
    from engines.forge import visual_check as VC
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    band = s.shapes.add_shape(MSO_SHAPE.TRAPEZOID, Inches(2), Inches(1), Inches(6), Inches(1.8))
    band.name = "Funnel TAM"
    band._element.spPr.xpath("./a:xfrm")[0].set("flipV", "1")          # wide at the top: a funnel band
    tb = s.shapes.add_textbox(Inches(2.1), Inches(1.9), Inches(5.8), Inches(0.8))
    tb.text_frame.word_wrap = True
    r = tb.text_frame.paragraphs[0].add_run()
    r.text = "All bank credit reaching MSMEs today: about EGP 588 bn, roughly 7% of all bank credit"
    r.font.size = Pt(16)
    p = tmp_path / "funnel.pptx"
    prs.save(p)
    got = [f for f in VC.check(str(p)) if f["rule"] == "P33"]
    assert got and got[0]["check"] == "text_crosses_shape" and "Funnel TAM" in got[0]["message"]

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    band = s.shapes.add_shape(MSO_SHAPE.TRAPEZOID, Inches(2), Inches(1), Inches(6), Inches(1.8))
    band._element.spPr.xpath("./a:xfrm")[0].set("flipV", "1")
    band.fill.solid()
    band.fill.fore_color.rgb = RGBColor(0x0F, 0x6E, 0x64)
    band.text_frame.text = "TAM"
    band.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
    band.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    p2 = tmp_path / "ok.pptx"
    prs.save(p2)
    assert [f for f in VC.check(str(p2)) if f["rule"] == "P33"] == [], "a short label inside the band is fine"
    band.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(0x2A, 0x7A, 0x70)
    prs.save(p2)
    low = [f for f in VC.check(str(p2)) if f["rule"] == "P33"]
    assert low and low[0]["check"] == "low_contrast"


def _draw(path, color, w=1920, h=1080):
    from PIL import Image, ImageDraw, ImageFont
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    y = 60
    for size in (64, 40, 28, 20, 16):
        try:
            f = ImageFont.truetype(font, size)
        except OSError:
            f = ImageFont.load_default(size=size)
        d.text((100, y), "The market we are going after, sized from lending data 2025", font=f, fill=color)
        y += size * 2
    d.polygon([(300, 600), (900, 600), (800, 800), (400, 800)], fill=(220, 235, 240), outline=(15, 110, 100), width=3)
    d.line((1000, 100, 1000, 900), fill=(150, 150, 150), width=2)       # a gray rule is not gray text
    d.rectangle((100, 900, 700, 1000), fill=(128, 128, 128))           # nor is a gray bar
    d.ellipse((1500, 100, 1600, 200), outline=(140, 140, 140), width=3)  # nor a gray ring
    im.save(path)
    return str(path)


def test_gray_text_is_measured_in_a_picture(tmp_path):
    from meshpool_harness import imgcheck as IC
    assert IC.gray_text(_draw(tmp_path / "black.png", (17, 17, 17))) == []
    got = IC.gray_text(_draw(tmp_path / "gray.png", (107, 114, 128)))
    assert got and got[0]["x0"] < 0.1 and got[0]["y1"] < 0.5
    assert IC.gray_text_lines(tmp_path / "gray.png")[0].startswith("gray.png: text in gray at the top")
    assert IC.gray_text(tmp_path / "missing.png") == []


def test_a_picture_where_a_slide_was_asked_for_is_the_wrong_kind():
    from meshpool_harness.agent import claims as CL
    # build the .pptx, with whichever way the chat has: the model's own script or the engine (owner, 26 Dec 2026)
    assert "build that" in CL.wrong_kind([ASK], ["/p/egypt_tam_sam_som.png"])
    assert CL.wrong_kind([ASK, FOLLOW], ["/p/egypt_tam_sam_som.png"]), "the follow-up turn still asks for a slide"
    assert CL.wrong_kind([ASK], ["/p/egypt.png", "/p/egypt.pptx"]) == "", "a deck with a picture export is fine"
    assert CL.wrong_kind([ASK + " and give it to me as a PNG"], ["/p/egypt.png"]) == "", "a picture asked for"
    assert CL.wrong_kind(["Make an image of the TAM, SAM, SOM funnel"], ["/p/f.png"]) == ""
    assert CL.wrong_kind(["Make a landing page for my bakery"], ["/p/hero.png"]) == ""


def test_a_reply_that_contradicts_a_check_is_caught():
    from meshpool_harness.agent import claims as CL
    found = ["[overlap] slide.png: the value USD 1.9 bn overlaps the name Serviceable Available Market",
             "slide.png: text in gray at the bottom left (about 5% to 53% across, 83% to 91% down)"]
    reply = ("This is a clean, McKinsey-style slide now: no overlaps, no gray text, and every element sits where it "
             "should.")
    pairs = CL.contradicted(reply, found)
    assert [p[0] for p in pairs] == ["nothing overlaps", "there is no gray text"]
    assert "Do not say it holds" in CL.nudge(pairs) and "—" not in CL.nudge(pairs)
    assert CL.contradicted("The layout is clean now: no overlaps.", []) == []
    assert CL.contradicted("I moved the chip above the label.", found) == []
    assert CL.contradicted("Text no longer overlaps the funnel.", ["Spacing is even and nothing collides: Slide 1: "
                                                                    "TAM text overlaps Funnel"]) != []


def test_check_pictures_are_told_apart_from_the_deliverable(tmp_path):
    from meshpool_harness.agent import claims as CL
    names = ["egypt_sme_lending_tam_sam_som.png", "check_crop.png", "slide_left_half.png", "logo.png"]
    for n in names:
        (tmp_path / n).write_bytes(b"\x89PNG\r\n\x1a\n")
    reply = "The slide is saved as `egypt_sme_lending_tam_sam_som.png`."
    got = sorted(p.name for p in CL.scratch_pictures([tmp_path / n for n in names], reply))
    assert got == ["check_crop.png", "slide_left_half.png"], got
    assert CL.scratch_pictures([tmp_path / "check_crop.png"], "Done.") == [], "nothing named: nothing is moved"


# ---------- 3 and 5 in the agent's loop -------------------------------------------------------------------------------
PNG_SCRIPT = r'''
import sys
from PIL import Image, ImageDraw
im = Image.new("RGB", (800, 450), "white")
d = ImageDraw.Draw(im)
for i in range(6):
    d.text((40, 40 + 30 * i), "TAM USD 10.8 bn, all bank credit reaching MSMEs " * 2, fill=(107, 114, 128))
im.save("egypt_sme_lending_tam_sam_som.png")
im.crop((0, 0, 400, 225)).save("check_crop.png")
'''


def test_a_drawn_png_for_a_slide_goes_back_with_the_wrong_kind_and_gray_text(tmp_path, monkeypatch):
    """The agent draws the slide as a PNG, looks at it itself, and says there is no gray text: the look still runs
    (its own view is not a check), says the file is the wrong kind and where the gray text is, the check crop leaves
    the project folder, and the claim is caught."""
    from tests.test_look_review import Model, _env, agent, call, journal, reviews, say, text_of  # noqa: F401
    from meshpool_harness.agent import look as L
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_MCP": str(tmp_path / "none.json"),
                 "MESHPOOL_API_KEY": "k", "MH_LOOK_REVIEW": "1", "MH_LOOK_REVIEWER": "0", "MH_GRADER": "0",
                 "MH_SLIDE_GUARD": "0"}.items():           # the backstop: the picture is drawn, the look flags it
        monkeypatch.setenv(k, v)
    from meshpool_harness import config as C
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    C.ensure_home()
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setattr(L, "render_doc", lambda path, out_dir, tag="r1", request="": {
        "findings": [], "shots": [], "text": "[picture]\nTAM USD 10.8 bn"})
    exe = sys.executable.replace("\\", "/")                 # the agent's shell is bash, which eats a backslash
    cmd = f"{exe} - <<'EOF'\n{PNG_SCRIPT}EOF"

    def draw(names):
        if "exec_command" in names:
            return call("exec_command", {"cmd": cmd}, "d1")
        if "bash" in names:
            return call("bash", {"command": cmd}, "d1")
        return call("shell", {"command": ["bash", "-lc", cmd]}, "d1")
    claim = ("The slide is saved as egypt_sme_lending_tam_sam_som.png. It is clean now: no overlaps, no gray text.")
    m = Model(monkeypatch, [draw, claim, claim, claim, claim, claim])
    a, ev = agent(proj)
    journal(a, proj)
    a.chat_rules = ["no_gray_text"]
    a.send(ASK + "\n\nI don't want any gray text ever.")
    looks = [text_of(x) for x in reviews(a)]
    assert looks, "the look ran on the picture the turn drew"
    assert "A slide is a .pptx" in looks[0] and "build that" in looks[0]
    assert "text in gray" in looks[0]
    assert not (proj / "check_crop.png").exists(), "the check crop left the user's folder"
    assert (proj / "egypt_sme_lending_tam_sam_som.png").exists(), "the deliverable stays"
    tools = {t["function"]["name"] for t in m.bodies[0].get("tools") or []}
    assert "office_task" in tools or any(n.endswith("make_deck") for n in tools), sorted(tools)
    nudges = [text_of(x) for x in a.messages if x.get("role") == "user"
              and text_of(x).startswith("[meshpool] Your reply contradicts")]
    assert nudges and "there is no gray text" in nudges[0], "the claim over a gray-text finding is caught"


def test_the_agents_own_view_of_a_picture_is_not_the_look(tmp_path):
    """doc_target: after view_output on a picture the turn drew, the look still runs; after make_deck or check_deck
    on a deck, it does not (the engine's own check rendered and measured it)."""
    import types
    from meshpool_harness.agent import look as L
    png, pptx = tmp_path / "slide.png", tmp_path / "deck.pptx"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    pptx.write_bytes(b"PK")
    steps = [{"tool": "exec_command"}, {"tool": "mcp__meshpool_browser__view_output"}]
    a = types.SimpleNamespace(trace=steps, root=str(tmp_path))
    assert L.doc_target(a, {"trace0": 0}, [png])["file"] == str(png)
    a.trace = [{"tool": "exec_command"}, {"tool": "mcp__meshpool_office__check_deck"}]
    assert L.doc_target(a, {"trace0": 0}, [pptx]) is None
    a.trace = [{"tool": "exec_command"}, {"tool": "mcp__meshpool_browser__view_output"}]
    assert L.doc_target(a, {"trace0": 0}, [pptx]) is None, "a document the agent viewed is left as before"


def test_a_hand_built_deck_gets_measured_layout_findings(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from engines.forge import visual_check as VC
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])

    def box(x, y, text, size=28):
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(4), Inches(0.6))
        r = tb.text_frame.paragraphs[0].add_run()
        r.text = text
        r.font.size = Pt(size)
    box(1, 1, "USD 1.9 bn", 40)
    box(1.2, 1.1, "Serviceable Available Market")
    box(7, 4, "A note far away")
    p = tmp_path / "hand.pptx"
    prs.save(p)
    got = VC.layout_findings(str(p))
    assert got and "overlaps" in got[0] and "USD 1.9 bn" in got[0], got
    assert "far away" not in " ".join(got)


def test_the_engine_builds_one_slide_with_no_cover_for_a_slide(monkeypatch, tmp_path):
    """A live build of the user's prompt (make_deck with slides=1) planned a cover and two content slides: the engine
    asked for at least 3. One slide asked for is that slide alone."""
    from engines.forge import engine as FE
    seen = {}

    def fake_build(brief, out, n, **k):
        seen.update(n=n, brief=brief)
        raise SystemExit
    monkeypatch.setattr("engines.forge.build.build", fake_build)
    monkeypatch.setattr(FE, "brand_from", lambda task, files=None: ({}, None))
    with pytest.raises(SystemExit):
        FE.solve(ASK, workdir=str(tmp_path), task_id="t")
    assert seen["n"] == 1
    from engines.forge.build import bookends, no_cover
    assert no_cover(seen["brief"]) and not bookends(seen["brief"])["closing"], "no cover and no closing slide"
    with pytest.raises(SystemExit):
        FE.solve("Make a 6 slide deck on pricing for the board", workdir=str(tmp_path), task_id="t")
    assert seen["n"] == 6 and not no_cover(seen["brief"])


def test_an_edited_deck_read_as_text_is_still_looked_at_and_overflow_is_measured(tmp_path):
    """Live run of the fix: after edit_office_file lengthened a card's text, the agent only read the text back
    (read_document) and the line ran out of its card. Reading text is not a look at a deck's layout."""
    import types
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from engines.forge import visual_check as VC
    from meshpool_harness.agent import look as L
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(0.8))
    tb.text_frame.word_wrap = True
    tb.text_frame.auto_size = None
    r = tb.text_frame.paragraphs[0].add_run()
    r.text = ("Microfinance portfolio served about 5m clients in Dec 2025. SOM widens to US$5.6bn if bank lending "
              "to small firms counts")
    r.font.size = Pt(20)
    p = tmp_path / "edited.pptx"
    prs.save(p)
    got = VC.layout_findings(str(p))
    assert any("does not fit" in x for x in got), got
    a = types.SimpleNamespace(trace=[{"tool": "mcp__meshpool_office__edit_office_file"},
                                     {"tool": "mcp__meshpool_office__read_document"}], root=str(tmp_path))
    assert L.doc_target(a, {"trace0": 0}, [p])["file"] == str(p)


def test_small_black_text_drawn_thin_is_not_gray(tmp_path):
    """The live run's rendered slide: a 9 pt source line, black, drawn about 1.5 px thick, reads gray pixel by pixel.
    Its darkest ink is still near-black, so it is not gray text."""
    from PIL import Image, ImageDraw, ImageFont
    from meshpool_harness import imgcheck as IC
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
    except OSError:
        f = ImageFont.load_default(size=12)
    im = Image.new("RGB", (1536, 864), "white")
    d = ImageDraw.Draw(im)
    for i in range(3):
        d.text((70, 780 + 16 * i), "Source: Central Bank of Egypt (Dec 2025, mid-2026); IFC MSME Finance Gap; Zawya / "
               "Daily News Egypt (Sep 2026)", font=f, fill=(38, 38, 38))
    im.save(tmp_path / "small.png")
    assert IC.gray_text(tmp_path / "small.png") == []
    for i in range(3):
        d.text((70, 100 + 16 * i), "Source: Central Bank of Egypt (Dec 2025, mid-2026); IFC MSME Finance Gap; Zawya / "
               "Daily News Egypt (Sep 2026)", font=f, fill=(107, 114, 128))
    im.save(tmp_path / "small.png")
    assert IC.gray_text(tmp_path / "small.png"), "the same line in gray is found"
