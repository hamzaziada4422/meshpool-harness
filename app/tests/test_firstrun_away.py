"""First-run starters from file names only, the samples folder, and While you were away."""
import json
import os
import time

import pytest

from meshpool_harness import assistant as A
from meshpool_harness import away
from meshpool_harness.ui import firstrun_api as FR


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    (tmp_path / "user").mkdir()
    yield tmp_path


def test_starters_come_from_real_file_names_and_never_read_contents(tmp_path, monkeypatch):
    d = tmp_path / "user" / "Meshpool Projects" / "work"
    d.mkdir(parents=True)
    (d / "Q3_sales.xlsx").write_bytes(b"not really a workbook")
    (d / "meeting-notes.docx").write_bytes(b"not really a document")
    (d / ".hidden.xlsx").write_bytes(b"x")
    opened = []
    real = open
    monkeypatch.setattr("builtins.open", lambda f, *a, **k: (opened.append(str(f)), real(f, *a, **k))[1])
    r = FR.scan(str(d))
    assert r["files"] == 2
    labels = {s["prompt"] for s in r["starters"]}
    assert "Check the numbers in Q3_sales.xlsx." in labels and "Turn meeting-notes.docx into an action plan." in labels
    assert not any(x.endswith((".xlsx", ".docx")) for x in opened)


def test_a_folder_the_user_never_gave_is_not_scanned(tmp_path):
    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / "a.xlsx").write_bytes(b"x")
    assert FR.scan(str(other)) == {"files": 0, "starters": []}


def test_empty_folder_gives_no_starters_and_samples_are_copied(tmp_path):
    d = tmp_path / "user" / "Meshpool Projects" / "empty"
    d.mkdir(parents=True)
    assert FR.scan(str(d))["starters"] == []
    s = FR.samples()
    assert sorted(s["files"]) == sorted(FR.SAMPLES) and "one slide" in s["prompt"]
    assert FR.samples()["files"] == s["files"]                      # again: nothing duplicated or lost


def _task_with_run(text, tid="t1", only=True, ts=None):
    sid = "chat-" + tid + str(int(time.time() * 1000) % 1000000)
    t = A.add_task("Brief", "Do the brief", "daily", only_on_change=only)
    return t, sid


def test_while_you_were_away_reports_changes_only(monkeypatch):
    t = A.add_task("Price watch", "Check the price", "daily", only_on_change=True)
    replies = {"s1": "The price is 10 dollars today. Nothing else moved.",
               "s2": "The price is 10 dollars today. Nothing else moved.",
               "s3": "The price jumped to 14 dollars and the supplier changed the delivery terms."}
    assert t["only_on_change"] is True and t["name"] == "Price watch"
    monkeypatch.setattr(away, "last_reply", lambda sid: replies[sid])

    def run(sid, ts):
        rows = A.tasks()
        for r in rows:
            r["last_thread"], r["last_run"] = sid, ts
        A._save_tasks(rows)
    run("s1", time.time())
    r1 = away.report(with_cards=False)
    assert len(r1["runs"]) == 1 and "10 dollars" in r1["runs"][0]["line"]       # first run: reported
    away.mark_seen()
    time.sleep(0.01)
    run("s2", time.time())
    r2 = away.report(with_cards=False)
    assert r2["runs"] == [] and r2["quiet"] == ["Price watch"] and r2["empty"]    # same result: silence
    away.mark_seen()
    time.sleep(0.01)
    run("s3", time.time())
    r3 = away.report(with_cards=False)
    assert len(r3["runs"]) == 1 and "14 dollars" in r3["runs"][0]["line"]


def test_a_task_without_the_option_always_reports(monkeypatch):
    A.add_task("Daily brief", "Do it", "daily")
    monkeypatch.setattr(away, "last_reply", lambda sid: "Same text every day, nothing new today.")
    for sid in ("a", "b"):
        rows = A.tasks()
        for r in rows:
            r["last_thread"], r["last_run"] = sid, time.time()
        A._save_tasks(rows)
        assert len(away.report(with_cards=False)["runs"]) == 1
        away.mark_seen()
        time.sleep(0.01)


def test_the_option_is_stored_and_updatable():
    t = A.add_task("X", "Y", "daily", only_on_change=True)
    assert A.tasks()[0]["only_on_change"] is True
    A.update_task(t["id"], only_on_change=False)
    assert A.tasks()[0]["only_on_change"] is False
    assert A.add_task("Z", "W", "daily")["only_on_change"] is False


def test_allowed_fails_closed_when_the_check_breaks(tmp_path, monkeypatch):
    """A folder is never allowed because the check itself raised (it used to come back allowed)."""
    d = tmp_path / "user" / "somewhere"
    d.mkdir(parents=True)
    from meshpool_harness.ui import workbench as W

    def boom():
        raise RuntimeError("projects file unreadable")
    monkeypatch.setattr(W, "projects", boom)
    assert FR._allowed(str(d)) is None
    assert FR._allowed(str(d), picked=True) is None


# ---- "Only tell me when something changed" ----------------------------------------------------------------------------
_ROW = "- INV-{0} supplier {0}: {1} EUR, due in 3 weeks"
_OPEN = "The open invoices:\n" + "\n".join(_ROW.format(2600 + i, i * 113 + 17) for i in range(1, 31))
_LONG = "All is quiet in the folder. " * 200                            # 5,600 characters: more than what used to be kept
DAY1, DAY2 = (time.mktime((2026, 12, d, 17, 41, 0, 0, 0, -1)) for d in (30, 31))


def _told(monkeypatch, first, second, ts=(DAY1, DAY2), twice=False):
    """Two runs of one task with these reports: is the person told about the second?"""
    t = A.add_task("Watch", "Look", "daily", only_on_change=True)
    away._save({"seen": 1.0, "results": away._state().get("results", {})})
    for sid, text, ran in (("d1", first, ts[0]), ("d2", second, ts[1])):
        rows = A.tasks()
        for r in rows:
            r["last_thread"], r["last_run"] = sid, ran
        A._save_tasks(rows)
        monkeypatch.setattr(away, "last_reply", lambda _sid, text=text: text)
        got = away.report(with_cards=False)
        if twice:
            got = away.report(with_cards=False)
    A.delete_task(t["id"])
    return bool(got["runs"])


@pytest.mark.parametrize("first, second", [
    ("The balance is 41,919.22 EUR. No payment is overdue. Berrow Foods owes 3,700 EUR, Aldgate Linen owes 1,100 EUR.",
     "The balance is 1,919.22 EUR. No payment is overdue. Berrow Foods owes 3,700 EUR, Aldgate Linen owes 1,100 EUR."),
    (_OPEN, _OPEN + "\n" + _ROW.format(2631, 900) + ", OVERDUE"),
    ("رصيد الحساب ٤١٩١٩ جنيه ولا توجد فواتير متأخرة", "رصيد الحساب ١٩١٩ جنيه وفاتورة النيل متأخرة"),
    ("Остаток на счёте 41 919 евро, просроченных счетов нет", "Остаток на счёте 1 919 евро, один счёт просрочен"),
    (_LONG + "Nothing is overdue.", _LONG + "INV-2631 is overdue."),
    ("| Invoice | Paid | Open |\n|---|---|---|\n| 2601 | 300 | |", "| Invoice | Paid | Open |\n|---|---|---|\n| 2601 | | 300 |"),
    ("The next train leaves at 08:05.", "The next train leaves at 08:15."),
    ("The rent is due on 5 January 2027.", "The rent is due on 6 January 2027."),
    ("There are 30 open invoices, 1:0 for us.", "There are 31 open invoices, 1:0 for us."),
    ("In December 30 invoices came.", "In December 31 invoices came."),
    # the day or the time of the run, and the news itself
    ("The last payment from Berrow Foods came in on 30 December 2026.", "The last payment from Berrow Foods came in on 31 December 2026."),
    ("The newest file in the folder is from 2026-12-30.", "The newest file in the folder is from 2026-12-31."),
    ("Latest filing of Alder plc: annual report, 30/12/2026.", "Latest filing of Alder plc: annual report, 31/12/2026."),
    ("آخر دفعة وصلت يوم ٣٠ ديسمبر ٢٠٢٦", "آخر دفعة وصلت يوم ٣١ ديسمبر ٢٠٢٦"),
    ("Next train strike:\n30.12.2026", "Next train strike:\n31.12.2026"), ("30.12.2026", "31.12.2026"),
    ("## Next strike: 30.12.2026\nBuses run.", "## Next strike: 31.12.2026\nBuses run."),
    ("Your slot at the visa office is on Wednesday, 30 December at 17:50.", "Your slot at the visa office is on Thursday, 31 December at 17:45."),
    ("The next train leaves at 17:42.", "The next train leaves at 17:52."),
])
def test_any_other_figure_name_date_or_line_is_a_change(monkeypatch, first, second):
    assert _told(monkeypatch, first, second)
    assert not _told(monkeypatch, second, second)


@pytest.mark.parametrize("first, second", [
    ("## Wednesday, 30 December 2026\n**4.20 EUR**", "Thursday, 31 December 2026\n4.20 EUR"),
    ("2026-12-30T17:42:10\n\nNo news.", "2026-12-31T17:41:55\n\nNo news."),
    ("**30.12.2026, 5:44 PM**\n54 Rechnungen", "**31.12.2026, 5:41 pm**\n54 Rechnungen"),
    ("الأربعاء ٣٠ ديسمبر ٢٠٢٦، ٥:٤٢ م\nلا جديد", "الخميس ٣١ ديسمبر ٢٠٢٦، ٥:٤٣ م\nلا جديد"),
])
def test_a_first_line_with_only_the_time_and_date_of_the_run_is_no_change(monkeypatch, first, second):
    assert not _told(monkeypatch, first, second)


_REPORT = """## Supplier folder check, {0}

I looked at every file in the folder "Supplier invoices 2026" and compared it with the list from the last run.

- Invoices in the folder: 54
- Overdue: 3 (Berrow Foods, Aldgate Linen and Marsh Dairy)
- Total still to pay: EUR 18,420.50
- New files since the last run: none

| Supplier | Open | State |
|---|---|---|
| Berrow Foods | 3,700 | reminded |
| Aldgate Linen | 1,100 | not reminded |

Nothing has changed. The three overdue invoices are the same ones as before, and no reminder letter has come in for any of them."""
_SAME = _REPORT.format("30 December 2026")
_BERICHT = """# Lieferantenordner, {0}

Ich habe alle Dateien im Ordner mit der Liste vom letzten Lauf verglichen und dabei keine neue Rechnung gefunden.

- Rechnungen im Ordner: 54
- Davon offen: 18.420,50 EUR

Es hat sich nichts geändert, die drei offenen Rechnungen sind dieselben wie beim letzten Mal, und es kam auch keine Mahnung dazu."""
_AR = """## فحص مجلد الموردين، {0}

راجعت كل الملفات في مجلد فواتير الموردين وقارنتها بالقائمة من المرة السابقة ولم أجد أي فاتورة جديدة في المجلد هذه المرة.

- عدد الفواتير: ٥٤
- المبلغ المتبقي: ١٨٤٢٠ جنيه

لم يتغير شيء منذ آخر فحص، والفواتير الثلاث المتأخرة هي نفسها، ولم يصل أي خطاب تذكير بخصوص أي منها."""


@pytest.mark.parametrize("first, second", [
    (_SAME, _REPORT.format("31 December 2026")), (_SAME, _REPORT.format("31 December 2026, 17:43")),
    (_SAME, _REPORT.format("Thursday, 31 December 2026")), (_BERICHT.format("30. Dezember 2026"), _BERICHT.format("31. Dezember 2026")),
    (_AR.format("الأربعاء ٣٠ ديسمبر ٢٠٢٦"), _AR.format("الخميس ٣١ ديسمبر ٢٠٢٦")),
    (_SAME, _SAME.replace("are the same ones as before", "are still the same as before")),                    # other words
    (_SAME, _SAME.replace("\n- ", "\n* ").replace("54", "**54**")), (_SAME, _SAME.replace("| Berrow Foods |", "|  Berrow Foods  |")),
    (_SAME, _SAME.replace("- Invoices in the folder: 54\n", "").replace("\n- New", "\n- Invoices in the folder: 54\n- New")),       # rows in another order
])
def test_the_same_result_said_a_little_differently_is_no_change(monkeypatch, first, second):
    """A nine-line report was told every day because its heading had the date, or because one word was another."""
    assert not _told(monkeypatch, first, second)


@pytest.mark.parametrize("was, now", [
    ("18,420.50", "18,920.50"), ("54", "55"), ("Marsh Dairy", "Marsh Linen"), ("| 3,700 |", "| -3,700 |"), ("18,420.50", "(18,420.50)"),
    ("| not reminded |", "| reminded |"), ("| 1,100 | not reminded |", "| | not reminded 1,100 |"),
    ("| Berrow Foods | 3,700 | reminded |\n", ""), ("any of them.", "any of them. The last payment came in on 31 December 2026."),
    ("Supplier folder check", "Supplier folder check for Cairo"), ("- New files since the last run: none", "- [ ] ask Berrow"),
])
def test_one_figure_name_date_or_row_in_a_long_report_is_a_change(monkeypatch, was, now):
    assert was in _SAME
    assert _told(monkeypatch, _SAME, _SAME.replace(was, now))
    assert _told(monkeypatch, _SAME.replace(was, now), _SAME)


def test_looking_twice_gives_the_same_answer(monkeypatch):
    assert not _told(monkeypatch, "54 invoices, none overdue.", "54 invoices, none overdue.", twice=True)
    assert _told(monkeypatch, "54 invoices, none overdue.", "54 invoices, one overdue.", twice=True)


def test_a_result_an_older_version_saved_is_still_compared(monkeypatch):
    t = A.add_task("Watch", "Look", "daily", only_on_change=True)
    rows = A.tasks()
    rows[0]["last_thread"], rows[0]["last_run"] = "d2", DAY2
    A._save_tasks(rows)
    for old, new, told in (("54 invoices, none overdue.",) * 2 + (False,), (_LONG[:4000], _LONG + "One is overdue.", True)):
        away._save({"seen": 1.0, "results": {t["id"]: {"sid": "d1", "text": old, "ts": DAY1}}})
        monkeypatch.setattr(away, "last_reply", lambda _sid, new=new: new)
        assert bool(away.report(with_cards=False)["runs"]) is told
