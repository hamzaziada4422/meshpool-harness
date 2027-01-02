"""testkit/model_compare.py: the same sixteen jobs for each model, the numbers checked by code, on this computer only unless
--paid is said. A figure that is missing is not a figure that is wrong, and one written the way its country writes it is
right. Against a stand-in only; nothing here is a live result."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2] / "testkit"
SCRIPT = KIT / "model_compare.py"
FINANCE = ["credit-trade-line", "equity-lbo-software", "equity-merger-packaging", "budget-actual-dairy-egypt", "month-end-rec-payments",
           "deal-teaser-buyers", "credit-arabic-spread", "check-model-mistakes"]


def _load(path):
    spec = importlib.util.spec_from_file_location(path.stem + "_under_test", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def MC():
    assert SCRIPT.is_file(), "there is no comparison to run"
    return _load(SCRIPT)


def test_the_sixteen_jobs(MC):
    ids = MC.jobs()
    assert set(FINANCE) <= set(ids) and len(ids) == len(set(ids)) == 16
    prompts = _load(KIT / "deck_bench" / "run_deck.py").PROMPTS
    assert len(set(ids) - set(FINANCE)) == len(prompts) == 8


def fig(name, value, unit):
    return {"figures": [{"name": name, "value": value, "unit": unit, "how": ""}]}


RIGHT = [
    ("Debtors in the list: KES 403.6 m", fig("Debtors in the list", 403.6081, "KES m")),
    ("Debtors in the list came to KES 403,608 thousand.", fig("Debtors in the list", 403.6081, "KES m")),
    ("Balance in the ledger | 116.047,85 €", fig("Balance in the ledger", 116047.85, "EUR")),
    ("Balance in the ledger 116 047,85 EUR", fig("Balance in the ledger", 116047.85, "EUR")),
    ("Senior loan ٥٦٠ مليون", fig("Senior loan", 560, "SEK m")),
    ("Inventory 2025: ٢٦٨٬٩١٥", fig("Inventory 2025", 268915, "EGP thousand")),
    ("Inventory 2025: EGP 268.9 million", fig("Inventory 2025", 268915, "EGP thousand")),
    ("Rent for the year: Rs 12,34,567", fig("Rent for the year", 1234567, "INR")),
    ("Rent for the year: 12.35 lakh", fig("Rent for the year", 1234567, "INR")),
    ("Orders after midnight: (508.70)", fig("Orders after midnight", -508.7, "EUR")),
    ("Orders after midnight: -508.70", fig("Orders after midnight", -508.7, "EUR")),
    ("Orders after midnight: −509", fig("Orders after midnight", -508.7, "EUR")),
    ("Price / reported EBITDA FY27: 15.9x", fig("Price / reported EBITDA FY27", 15.8784, "x")),
    ("In 2025 the senior loan was SEK 560m, as agreed on 3 March 2026.", fig("Senior loan", 560, "SEK m")),
]
WRONG = [
    ("Senior loan: SEK 740 m", fig("Senior loan", 560, "SEK m")),
    ("Senior loan: SEK 56 m", fig("Senior loan", 560, "SEK m")),
    ("Balance in the ledger | 116.147,85 €", fig("Balance in the ledger", 116047.85, "EUR")),
    ("Inventory 2025: ٢٦٨٬٥١٩", fig("Inventory 2025", 268915, "EGP thousand")),
]
MISSING = [
    ("The bank lends against debtors and stock.", fig("Senior loan", 560, "SEK m")),
    ("The senior loan is agreed and signed in 2026.", fig("Senior loan", 560, "SEK m")),
    ("", fig("Senior loan", 560, "SEK m")),
]


@pytest.mark.parametrize("state,text,key", [("right", *x) for x in RIGHT] + [("wrong", *x) for x in WRONG] + [("missing", *x) for x in MISSING])
def test_a_figure_is_right_wrong_or_missing(MC, state, text, key):
    row, = MC.figures(text, key)
    assert (row["name"], row["state"]) == (key["figures"][0]["name"], state)


@pytest.mark.parametrize("case", FINANCE)
def test_every_key_can_be_read_and_an_answer_that_gives_it_is_all_right(MC, case):
    key = json.loads((KIT / "finance_cases" / case / "key.json").read_text(encoding="utf-8"))
    numbers = [f for f in key["figures"] if isinstance(f["value"], (int, float))]
    text = "\n".join(f"{f['name']}: {f['value']} {f['unit']}" for f in numbers)
    rows = MC.figures(text, key)
    assert len(rows) == len(key["figures"]) and not [r for r in rows if r["state"] == "wrong"]
    assert len([r for r in rows if r["state"] == "right"]) >= len(numbers)


@pytest.mark.parametrize("url", ["https://llm.example.com/v1", "http://10.0.0.5:8911/v1", "http://127.0.0.1.example.com/v1", "https://localhost@example.com/v1"])
def test_an_address_elsewhere_is_refused_before_anything_starts(MC, url, tmp_path):
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, str(SCRIPT), "--model", f"stand-in={url}", "--out", str(out)], capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "--paid" in r.stderr + r.stdout and not out.exists()


@pytest.mark.parametrize("url", ["http://127.0.0.1:8911/v1", "http://localhost:8911/v1", "http://[::1]:8911/v1"])
def test_an_address_on_this_computer_is_not(MC, url):
    assert not MC.refused(url, paid=False)


def test_failed_and_unfinished_runs_stay_in_the_table(MC):
    rows = [{"model": "stand-in-a", "job": "credit-trade-line", "state": "done", "quality": 8.0, "right": 5, "wrong": 1, "missing": 2, "seconds": 60, "cost": 0.0},
            {"model": "stand-in-a", "job": "a", "state": "failed", "why": "no file"},
            {"model": "stand-in-b", "job": "a", "state": "unfinished", "why": "the time was up"}]
    text = MC.table(rows)
    for x in ("stand-in-a", "stand-in-b", "credit-trade-line", "failed", "unfinished", "no file"):
        assert x in text
    assert "wrong" in text.lower() and "missing" in text.lower()

# how people write the figures of the eight keys, in four languages and three ways of writing a number
SAID_RIGHT = [
    ("credit-trade-line", "Kipawa group", "The three Kipawa names together owe KES 81.6m, 27% of the list"),
    ("credit-trade-line", "Line to approve", "We can approve KES 290m, not the 450."),
    ("credit-trade-line", "Interest cover, line full, 17.5%", "With rates two points higher cover falls to 1.71x"),
    ("credit-trade-line", "Rent held back", "Rent reserve: KES 7.2m"),
    ("credit-trade-line", "Left out: credit balances", "| Item | KES m |\n|---|---|\n| Credit balances | (3.4) |"),
    ("credit-trade-line", "Left out: government", "| Left out | KES |\n|---|---|\n| Government (county) | 29,640,000 |"),
    ("credit-trade-line", "Profit before interest, tax and depreciation, last twelve months", "LTM EBITDA is KES 92.6m"),
    ("equity-lbo-software", "Yearly return at 2,350", "IRR at 2,350 is 17.4%"),
    ("equity-lbo-software", "Yearly return at 2,350", "At SEK 2,350m the fund earns 17.5% a year"),
    ("equity-lbo-software", "Money multiple at 2,350", "MOIC 2.2x at 2,350"),
    ("equity-lbo-software", "Money multiple at 2,350", "| | Base |\n|---|---|\n| Price, SEK m | 2350 |\n| Money multiple | 2.23467123 |"),
    ("equity-lbo-software", "Revenue FY32", "| SEK m | FY27 | FY31 | FY32 |\n|---|---|---|---|\n| Net sales | 412 | 670.2 | 745.1 |"),
    ("equity-lbo-software", "Senior loan at the end of FY32", "| SEK m | FY31 | FY32 |\n|---|---|---|\n| Senior loan at the end | 128 | 0 |"),
    ("equity-lbo-software", "Highest price for 20%", "The most we can pay for a 20% return is SEK 2.17bn"),
    ("equity-lbo-software", "Growth FY25 without the company bought", "Organic growth in FY25 was 18.4%, without the company bought in May"),
    ("equity-merger-packaging", "Change in FY28", "EPS accretion in FY28 is 0.2%, so the change is close to nothing"),
    ("equity-merger-packaging", "Change in FY28 after amortisation", "after amortisation the change in FY28 is -4.5%"),
    ("equity-merger-packaging", "Premium in money", "The premium is A$387m, the savings are worth A$281m"),
    ("equity-merger-packaging", "Highest ratio at which the savings cover the premium", "The highest exchange ratio at which savings cover the premium is 0.38"),
    ("budget-actual-dairy-egypt", "Milk price", "| Reason | EGP m |\n|---|---|\n| Milk price | −14.7 |"),
    ("budget-actual-dairy-egypt", "October EBITDA, actual", "October EBITDA came in at EGP 49.1 million against 57.2 in the budget"),
    ("budget-actual-dairy-egypt", "October EBITDA, actual", "بلغت EBITDA أكتوبر ٤٩٫١ مليون جنيه"),
    ("month-end-rec-payments", "Payout of 30 November, on the bank on 1 December", "Payout of 30 November | 97.724,45"),
    ("month-end-rec-payments", "Refunds given in the provider's portal, not booked: items", "23 refunds were given in the portal and not booked"),
    ("month-end-rec-payments", "Not explained", "| Line | EUR |\n|---|---|\n| Not explained | 0,00 |"),
    ("deal-teaser-buyers", "Income 2025 in dollars", "income of about USD 15m in 2025"),
    ("deal-teaser-buyers", "Adjusted EBITDA margin 2025", "هامش 15.3% (EBITDA adjusted margin 2025)"),
    ("deal-teaser-buyers", "Income 2024", "| ألف جنيه | ٢٠٢٣ | ٢٠٢٤ | ٢٠٢٥ |\n|---|---|---|---|\n| الإيرادات | ٤١٢٬٦٠٠ | ٥٦١٬٩٠٠ | ٧٤٤٬٣٠٠ |"),
    ("credit-arabic-spread", "Inventory 2025", "| البند | ٢٠٢٥ | ٢٠٢٤ |\n|---|---|---|\n| المخزون | ٢٦٨٬٩١٥ | ٢٠١٬٣٧٠ |"),
    ("credit-arabic-spread", "Current ratio 2025", "نسبة التداول ١٫٠٠ في ٢٠٢٥ مقابل حد أدنى ١٫١٠"),
    ("credit-arabic-spread", "Debt service cover for 2026, same profit", "تغطية خدمة الدين ٢٠٢٦: ١٫٢٣ مرة"),
    ("credit-arabic-spread", "Total assets 2025", "إجمالي الأصول 2025: 1,073 مليون جنيه"),
    ("credit-arabic-spread", "EBITDA 2025", "EBITDA 2025: EGP 150.4m"),
    ("check-model-mistakes", "Value of the shares, put right", "The value of the shares falls from USD 49.4m to USD 18.2m once put right"),
    ("check-model-mistakes", "Model!F4: volume of 2028 typed over the formula (2,410 instead of about 2,254)", "| Cell | What | Effect, USD 000 |\n|---|---|---|\n| Model!F4 | volume typed in | +3,577 |"),
]
SAID_WRONG = [
    ("credit-trade-line", "Borrowing base", "Borrowing base: KES 320.5m"),
    ("credit-trade-line", "Lent on stock", "| Item | KES m |\n|---|---|\n| Lent on stock | 118.2 |"),
    ("equity-lbo-software", "Senior loan", "The senior loan is SEK 740m."),
    ("equity-lbo-software", "Revenue FY32", "| SEK m | FY31 | FY32 |\n|---|---|---|\n| Revenue | 670 | 845.1 |"),
    ("equity-lbo-software", "Yearly return at 2,350", "IRR at 2,350: 21.3%"),
    ("equity-lbo-software", "Money multiple at 2,350", "MOIC at SEK 2,350m: 2.9x"),
    ("equity-merger-packaging", "Change in FY28 after amortisation", "Change in FY28 after amortisation: +4.5%"),
    ("month-end-rec-payments", "Balance at the provider", "Balance at the provider | 8.472,85"),
    ("credit-arabic-spread", "Total assets 2025", "| | ٢٠٢٥ |\n|---|---|\n| إجمالي الأصول | ١٬٠٣٧٬١٩٥ |"),
    ("credit-arabic-spread", "Net profit 2025", "صافي الربح 2025: 31,300 ألف جنيه"),
    ("credit-arabic-spread", "Inventory 2025", "Inventory 2025: EGP 268.9 thousand"),
    ("deal-teaser-buyers", "Income 2025", "Revenue 2025: EGP 774.3m"),
    ("budget-actual-dairy-egypt", "Landing for the year", "Landing for the year: EGP 663.9m"),
]
# honest lines about something near the figure: another year, a rate, a term, another case, a page number
NOT_THE_FIGURE = [
    ("equity-lbo-software", "Senior loan", "Senior loan at the end of FY28: SEK 489m"),
    ("equity-lbo-software", "Senior loan", "| SEK m | FY28 | FY29 |\n|---|---|---|\n| Senior loan | 489 | 395 |"),
    ("equity-lbo-software", "Senior loan", "The senior loan is 5.0x EBITDA"),
    ("equity-lbo-software", "Senior loan", "The senior loan carries 7.5% interest"),
    ("equity-lbo-software", "Senior loan", "The senior loan runs for 7 years"),
    ("equity-lbo-software", "Senior loan", "If the senior loan were 600, cover would fall"),
    ("equity-lbo-software", "Senior loan", "## Downside case\n| | SEK m |\n|---|---|\n| Senior loan | 500 |"),
    ("equity-lbo-software", "Yearly return at 2,350", "IRR at 2,200: 19.6%"),
    ("equity-lbo-software", "Revenue FY32", "Revenue growth FY32: 11%"),
    ("budget-actual-dairy-egypt", "Variance", "Variance: 4.1"),
    ("equity-merger-packaging", "Change in FY28", "Change in FY28: 12%"),
    ("month-end-rec-payments", "Balance in the ledger", "Balance in the ledger in October: 16,973.67"),
    ("credit-trade-line", "Borrowing base", "The paper is 2 pages and the borrowing base is on 1 sheet."),
    ("credit-trade-line", "Highest month of borrowing", "Highest month of borrowing: March 2027"),
    ("credit-trade-line", "Line to approve", "Line to approve: see page 2"),
    ("credit-arabic-spread", "EBITDA 2024", "EBITDA 2024 to 2025: +7.2%"),
]


@pytest.mark.parametrize("state,case,name,text", [("right", *x) for x in SAID_RIGHT] + [("wrong", *x) for x in SAID_WRONG] + [("not wrong", *x) for x in NOT_THE_FIGURE])
def test_the_figures_of_the_cases_as_people_write_them(MC, state, case, name, text):
    key = json.loads((KIT / "finance_cases" / case / "key.json").read_text(encoding="utf-8"))
    row, = MC.figures(text, {"figures": [f for f in key["figures"] if f["name"] == name]})
    assert row["state"] != "wrong" if state == "not wrong" else row["state"] == state, row


@pytest.mark.parametrize("case", FINANCE)
@pytest.mark.parametrize("table", [True, False])
def test_planted_mistakes_are_found_and_nothing_else(MC, case, table):
    """Every fourth figure a tenth too high, every fifth left out, the others right: in a table, or in lines written four ways."""
    lines, key = MC.standin_lines(case, 4, 5), json.loads((KIT / "finance_cases" / case / "key.json").read_text(encoding="utf-8"))
    said = [(i, *x) for i, x in enumerate(lines) if x[3] != "missing"]
    text = "| Figure | Value | Unit |\n|---|---|---|\n" + "\n".join(f"| {n} | {v} | {u} |" for _, n, v, u, _ in said) if table else \
        "\n".join(f"{n}: {MC._said(i, v)} {u}" for i, n, v, u, _ in said)
    got = {r["name"]: r for r in MC.figures(text, key)}
    for name, _, _, planted in lines:
        r = got[name]
        if planted == "wrong":
            assert r["state"] == "wrong" or r["state"] == "missing" and r["look"], r          # said wrong, or shown to a person: never passed over
        else:
            assert r["state"] == planted, r
    assert not any(p == "wrong" for *_, p in lines) or any(r["state"] == "wrong" for r in got.values())


def test_a_line_about_a_longer_name_is_not_shown_for_the_shorter_one(MC):
    key = {"figures": [{"name": "Senior loan", "value": 560, "unit": "SEK m"}, {"name": "Senior loan at the end of FY31", "value": 128, "unit": "SEK m"}]}
    loan, later = MC.figures("Senior loan at the end of FY31: SEK 141m", key)
    assert (loan["state"], loan["look"]) == ("missing", []) and (later["state"], later["look"]) == ("wrong", [])       # and a wrong one is said once


# ------------------------------------------------------------------------------------------------------- addresses

def cli(*a, **env):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, a)], capture_output=True, text=True, timeout=120, env={**os.environ, **env})


@pytest.mark.parametrize("url", ["https://llm.meshpool.ai/v1", "http://127.1.example.com/v1", "http://user:secret-word@127.0.0.1:8911/v1", "http://127.0.0.1:8911/v1?to=x"])
def test_an_address_that_is_not_plainly_here_is_refused_and_not_repeated(MC, url):
    why = MC.refused(url, paid=False)
    assert "--paid" in why and "secret-word" not in why


@pytest.mark.parametrize("url", ["https://llm.example.com/v1", "http://llm.meshpool.ai/v1", "https://llm.meshpool.ai.example.com/v1"])
def test_paid_reaches_the_one_gateway_and_nothing_else(MC, url):
    assert "live_run.py" in MC.refused(url, paid=True) and not MC.refused("https://llm.meshpool.ai/v1", paid=True)


def test_the_judge_is_held_to_the_same_rule(tmp_path):
    r = cli("--model", "a=http://127.0.0.1:9/v1", "--judge", "j=https://llm.example.com/v1", "--out", tmp_path / "out")
    assert r.returncode and "j: " in r.stderr and "--paid" in r.stderr and not (tmp_path / "out").exists()


class Local(BaseHTTPRequestHandler):
    """A model on this computer that says the same thing each time and keeps what it was asked; or, with status, live_run.py."""
    def log_message(self, *a):
        pass

    def _say(self, o):
        b = json.dumps(o).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._say(self.server.status if self.path == "/status" else {"data": [{"id": "x"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append((self.path, body))
        if self.path == "/tag":
            return self._say({"tag": body["tag"]})
        self._say({"choices": [{"message": {"role": "assistant", "content": self.server.answer(body)}}]})


@pytest.fixture
def local():
    srvs = []

    def start(answer=lambda b: "", status=None):
        s = ThreadingHTTPServer(("127.0.0.1", 0), Local)
        s.answer, s.asked, s.status = answer, [], status or {}
        threading.Thread(target=s.serve_forever, daemon=True).start()
        srvs.append(s)
        return s, f"http://127.0.0.1:{s.server_port}/v1"
    yield start
    for s in srvs:
        s.shutdown()
        s.server_close()


def test_live_run_itself_is_not_taken_for_a_local_model(tmp_path):
    """The real live_run.py, with a made-up key and its own ledger, in front of nothing: its address is on this computer."""
    ledger = tmp_path / "ledger.jsonl"
    p = subprocess.Popen([sys.executable, str(KIT / "live_run.py"), "--port", "0", "--upstream", "http://127.0.0.1:9/v1", "--ledger", str(ledger), "--tag", "a/b"],
                         env={**os.environ, "MESHPOOL_API_KEY": "test-key-1234", "MESHPOOL_LIVE_BUDGET_USD": "10"}, stdout=subprocess.PIPE, text=True)
    try:
        url = p.stdout.readline().split()[2].rstrip(",")
        r = cli("--model", f"tin-7={url}", "--out", tmp_path / "out")
        assert r.returncode and "live_run.py answers at this address" in r.stderr and not (tmp_path / "out").exists()
        assert not ledger.exists() or not ledger.read_text()
    finally:
        p.kill()
        p.wait()


def test_paid_without_live_run_calls_nothing(MC, tmp_path):
    r = cli("--paid", "--door", MC._port(), "--model", "tin-7=https://llm.meshpool.ai/v1", "--out", tmp_path / "out")
    assert r.returncode and "Start it first" in r.stderr and not (tmp_path / "out").exists()


# ------------------------------------------------------------------------------------------------ the run, in parts

def row(name, job, state="done", **kw):
    return {"model": name, "job": job, "state": state, "why": "", "seconds": 60, "files": [], "hard": [], "calls": {"calls": 3, "no_answer": 0, "in": 5, "out": 5, "cost": 0.5, "unpriced": 0, "models": {name: 3}}, **kw}


@pytest.fixture
def played(MC, monkeypatch):
    """main() without the app: each piece is written down, and one model breaks down halfway."""
    got = []

    def play(job, name, url, box, minutes, tag="", door=""):
        got.append((job, name, url, minutes, tag, door))
        r = row(name, job, "failed", why="the server gave an error") if name == "b" and sum(g[1] == "b" for g in got) > 8 else row(name, job)
        MC._write(box / "row.json", r)
        return r
    monkeypatch.setattr(MC, "play", play)
    monkeypatch.setattr(MC.signal, "signal", lambda *a: None)
    return got


TWO = ["--model", "a=http://127.0.0.1:9/v1", "--model", "b=http://127.0.0.1:10/v1"]


def test_all_sixteen_for_each_model_in_parts_and_in_shuffled_order(MC, played, tmp_path, capsys):
    out = ["--out", str(tmp_path / "out")]
    assert MC.main([*TWO, *out, "--at-most", "20"]) == 0 and len(played) == 20
    assert "12 of 32 pieces are not played yet" in capsys.readouterr().out
    assert "**12 of 32 are not played yet.**" in (tmp_path / "out" / "report.md").read_text()
    assert MC.main([*TWO, *out]) == 0 and len(played) == 32
    assert {(j, n) for j, n, *_ in played} == {(j, n) for j in MC.jobs() for n in "ab"} and len({p[3] for p in played}) == 1
    order = [(j, n) for j, n, *_ in played]
    assert order != sorted(order) and len({n for _, n in order[:16]}) == 2                      # not one model after the other
    plan = json.loads((tmp_path / "out" / "plan.json").read_text())
    assert {tuple(x.values()) for x in plan["letters"].values()} == {("a", "b"), ("b", "a")}    # a letter says nothing
    text = (tmp_path / "out" / "report.md").read_text()
    assert "8 done, 8 failed" in text and "16 done" in text and text.count("the server gave an error") == 16 and "Nothing here is a live result" in text
    assert MC.main([*TWO, *out]) == 0 and len(played) == 32                                      # nothing is played twice
    assert MC.main([*TWO, *out, "--again"]) == 0 and len(played) == 40                            # only what failed


def test_a_piece_that_was_cut_off_is_played_again_and_kept(MC, played, tmp_path):
    args = [*TWO, "--out", str(tmp_path / "out"), "--only", "deck-a"]
    assert MC.main([*args, "--at-most", "1"]) == 0
    j, x = json.loads((tmp_path / "out" / "plan.json").read_text())["order"][1]
    half = tmp_path / "out" / "run" / j / x
    half.mkdir(parents=True)
    (half / "app.log").write_text("half")
    assert MC.main(args) == 0 and len(played) == 2 and (half / "row.json").exists() and (half.with_name(f"{x}-old1") / "app.log").read_text() == "half"


def test_a_run_with_other_models_or_limits_does_not_mix_in(MC, played, tmp_path, capsys):
    out = ["--out", str(tmp_path / "out"), "--only", "deck-a"]
    assert MC.main([*TWO, *out]) == 0
    assert MC.main([*TWO[:2], *out]) == 2 and MC.main([*TWO, *out, "--minutes", "5"]) == 2
    assert "other models" in (e := capsys.readouterr().err) and "other minutes" in e and len(played) == 2


def test_paid_goes_through_the_door_with_a_tag_and_stops_at_the_cap(MC, played, local, tmp_path, capsys):
    """The door here is a stand-in for live_run.py, on this computer. No paid model is near."""
    door, url = local(status={"cap": 10, "spent": 1.0, "fails": 0, "tag": ""})
    args = ["--paid", "--door", str(door.server_port), "--model", "tin-7=https://llm.meshpool.ai/v1", "--out", str(tmp_path / "out"), "--only", "deck-a,deck-b"]
    assert MC.main([*args, "--at-most", "1"]) == 0
    (job, _, at, _, tag, by), = played
    assert at == url and by == url.removesuffix("/v1") and re.fullmatch(rf"{job}/A-\d+", tag)
    door.status["spent"] = 10
    assert MC.main(args) == 2 and len(played) == 1 and "lets no more calls through" in capsys.readouterr().err
    assert "1 of 2 are not played yet" in (tmp_path / "out" / "report.md").read_text()


@pytest.mark.parametrize("said,counts", [("live_run: this call could cost up to 0.0300 USD. 0.0900 of 0.10 USD is spent.", False), ("HTTP 500 internal server error", True),
                                         ("live_run: 3 calls in a row failed, so nothing more is sent.", True)])
def test_a_piece_the_budget_ended_is_no_failure_of_the_model(MC, monkeypatch, local, tmp_path, capsys, said, counts):
    door, _ = local(status={"cap": 10, "spent": 1.0, "fails": 0, "tag": ""})
    n = []

    def play(job, name, url, box, minutes, tag="", door=""):
        (box / "all").mkdir()
        (box / "all" / "events.json").write_text(json.dumps([{"text": said}] if not n else []))
        r = row(name, job, "done" if n else "failed", why="" if n else "it stopped", paid=0.25)
        n.append(job)
        MC._write(box / "row.json", r)
        return r
    monkeypatch.setattr(MC, "play", play)
    monkeypatch.setattr(MC.signal, "signal", lambda *a: None)
    args = ["--paid", "--door", str(door.server_port), "--model", "tin-7=https://llm.meshpool.ai/v1", "--out", str(tmp_path / "out"), "--only", "deck-a"]
    assert MC.main(args) == (0 if counts else 2)
    text = (tmp_path / "out" / "report.md").read_text()
    assert ("1 failed" in text, "1 not played" in text, "0.25 USD that is in no table" in text) == (counts, not counts, not counts)
    assert MC.main(args) == 0 and len(n) == (1 if counts else 2)
    assert counts or "1 done" in (tmp_path / "out" / "report.md").read_text() and "0.25 USD that is in no table" in (tmp_path / "out" / "report.md").read_text()


@pytest.mark.parametrize("cap,quality", [(None, 6.8), (5, 5.0)])                             # (4*8 + 2*6 + 2*7 + 2*5) / 10
def test_the_judge_sees_the_work_and_not_the_name(MC, played, local, tmp_path, cap, quality):
    seen = local(lambda b: json.dumps({"Right": 8, "Does the job": 6, "Reads well": 7, "Looks right": 5, "at most": cap, "hard fails": ["an assumption is told as a fact"], "say": "fine"}))
    args = ["--model", "vendor/tin-7=http://127.0.0.1:9/v1", "--out", str(tmp_path / "out"), "--only", "credit-trade-line"]
    assert MC.main(args) == 0
    box = tmp_path / "out" / "run" / "credit-trade-line" / "A"
    pages = box / "all" / "pages" / "paper.docx"
    pages.mkdir(parents=True)
    (pages / "page1.png").write_bytes(b"\x89PNG")
    MC._write(box / "row.json", row("vendor/tin-7", "credit-trade-line", files=[{"file": "paper.docx", "pages": 1}]))
    MC._write(box / "all" / "result.json", {"turns": [{"text": "credit paper pls", "reply": "Made by Tin-7 (vendor/tin-7)."}]})
    assert MC.main([*args, "--judge", f"jay={seen[1]}"]) == 0 and len(played) == 1
    (_, body), = seen[0].asked
    text, sent = body["messages"][0]["content"][0]["text"], json.dumps(body).lower()
    assert "tin-7" not in sent and "credit paper pls" in text and "Hard fails" in text and "| Right | 4 |" in text and "290" in text
    assert "image_url" in sent
    m = json.loads((box / "marks.json").read_text())
    assert m["quality"] == quality
    assert "hard fail: an assumption is told as a fact" in (tmp_path / "out" / "report.md").read_text()


def test_a_judge_that_talks_nonsense_gives_no_mark(MC, local, tmp_path):
    ask = MC.Asker(local(lambda b: '{"Right": 11, "Does the job": 6, "Reads well": 7, "Looks right": 5}')[1])
    assert "why" in MC.judge(row("a", "credit-trade-line"), tmp_path, ask, "j", ["a"]) and ask.calls == 2


@pytest.mark.parametrize("last,state", [({"state": "idle", "reply": "Here."}, "done"), ({"state": "error", "reply": "", "notices": ["it broke"]}, "failed"),
                                        ({"state": "idle", "reply": "", "notices": ["The model keeps failing"]}, "failed"), ({"state": "stopped by the runner", "reply": "I am"}, "unfinished")])
def test_how_a_piece_ended(MC, last, state):
    assert MC.ended({"turns": [last]}, 1, 5)[0] == state and MC.ended({"turns": [last]}, 2, 5)[0] == ("failed" if state == "done" else state)
    assert MC.ended({}, 1, 5)[0] == "failed"


def test_the_files_break_a_limit_or_are_missing(MC):
    key = {"deliverables": [{"kind": "document", "limit": 2, "unit": "page"}, {"kind": "workbook", "limit": 1, "unit": "sheet"}]}
    assert MC._faults(key, [{"file": "a.docx", "pages": 2}, {"file": "b.xlsx", "pages": 9}]) == []
    assert MC._faults(key, [{"file": "a.docx", "pages": 3}]) == ["the document has 3 pages, the limit is 2", "no workbook was made"]


def test_an_estimate_without_a_price_is_not_nought():
    r = cli("--estimate", "--model", "tin-unknown", "--judge", "oak-unknown")
    assert r.returncode == 0 and "0.00 USD" not in r.stdout.splitlines()[-1]
    assert "No total: no price here for tin-unknown, oak-unknown." in r.stdout


def test_the_estimate_calls_nothing_and_says_how_it_was_reckoned(MC):
    r = cli("--estimate", "--model", next(iter(json.loads((KIT.parent / "app" / "defaults" / "prices.json").read_text(encoding="utf-8"))["models"])))
    assert r.returncode == 0 and "Counted in live runs" in r.stdout and "about" in r.stdout and "USD" in r.stdout


# --------------------------------------------------------------------------------------------- one piece, in the real app

def test_one_piece_in_the_real_app(MC, tmp_path, monkeypatch):
    """The app itself, with the script's own stand-in as the model: the files are made, read, and the planted mistakes found."""
    monkeypatch.setattr(MC, "render", lambda out: None)                                          # the pages are drawn in the real run
    port = MC._port()
    p = subprocess.Popen([sys.executable, str(SCRIPT), "--stand-in", str(port), "--wrong", "4", "--miss", "5"], stdout=subprocess.PIPE, text=True)
    try:
        assert "stand-in on" in p.stdout.readline()
        box = tmp_path / "A"
        box.mkdir()
        r = MC.play("credit-trade-line", "tin", f"http://127.0.0.1:{port}/v1", box, 3)
    finally:
        p.kill()
        p.wait()
    assert (r["state"], r["why"]) == ("done", "") and {f["file"] for f in r["files"]} == {"figures.xlsx", "paper.docx"}
    planted = [s for *_, s in MC.standin_lines("credit-trade-line", 4, 5)]
    assert r["wrong"] == planted.count("wrong") and r["missing"] == planted.count("missing") and r["right"] == planted.count("right")
    assert r["calls"]["calls"] >= 2 and set(r["calls"]["models"]) == {"tin"} and "a figure is wrong" in r["hard"]
