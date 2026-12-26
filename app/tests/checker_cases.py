"""Slides the checker's rules are measured on (test_checker_precision.py): varied subjects, short and long text, Arabic,
each a page a partner would pass, and the ways to spoil them. No test deck's words here: the rules must hold on pages
nobody tuned them on."""
from __future__ import annotations

import copy


def src(text, *ids):
    return {"text": text, "prov": list(ids)}


def pt(lead, bullet, *ids):
    return {"lead": lead, "bullets": [bullet], "prov": list(ids)}


def step(action, detail, owner, timing, *ids, **kw):
    return {"action": action, "detail": detail, "owner": owner, "timing": timing, "prov": list(ids), **kw}


def chart(kind, cats, vals, unit, *ids, name="Value", dec=0, hi=None):
    return {"kind": kind, "categories": cats, "series": [{"name": name, "values": vals, "prov": list(ids)}], "unit": unit,
            "decimals": dec, "highlight_categories": [hi or cats[-1]]}


SLIDES = {
    # ---- endings and openings
    "end_ward": {"archetype": "closing", "title": "Open the day ward in March and staff it from the night rota", "steps": [
        step("Approve $2.4M for the ward", "Covers 18 beds, the lift and six months of agency cover.", "Finance director", "January 2027", "F1"),
        step("Move 14 nurses to days", "The night rota keeps 22 nurses, above the safe level.", "Head of nursing", "February 2027", "F2"),
        step("Open 18 beds", "Start with planned surgery and add short stays after six weeks.", "Ward manager", "March 2027", "F1")]},
    "end_trip": {"archetype": "closing", "title": "Four things must happen before the class trip leaves", "steps": [
        step("Collect 126 consent forms", "No form, no seat: the coach list closes a week before.", "Class teachers", "2 May"),
        step("Book three coaches", "Each holds 49 with a spare seat for a first aider.", "School office", "9 May"),
        step("Brief 12 helpers", "One adult for every ten pupils, with a phone list.", "Trip lead", "16 May"),
        step("Pack first aid and lunches", "Nine pupils have allergies and get marked boxes.", "Kitchen", "20 May")]},
    "end_choir": {"archetype": "closing", "title": "The choir can sing in Vienna if five jobs finish by June", "steps": [
        step("Raise 9,500 euros", "Two concerts and a raffle cover the gap.", "Treasurer", "April", "F3"),
        step("Rent a rehearsal hall", "The church is closed for repairs.", "Chair", "March"),
        step("Learn the Brahms", "Eleven rehearsals are left.", "Conductor", "May"),
        step("Book 38 train seats", "Groups over 30 pay 60% of the fare.", "Secretary", "March", "F3"),
        step("Send the programme", "The hall prints it four weeks ahead.", "Conductor", "May")]},
    "end_ar": {"archetype": "closing", "title": "نبدأ التوسع في الرياض وجدة خلال الربع الأول", "steps": [
        step("اعتماد ميزانية 12.5 مليون ريال", "تغطي الميزانية فتح ستة فروع والتوظيف.", "المدير المالي", "يناير 2027", "F4"),
        step("توقيع عقود الإيجار", "ثلاثة مواقع في الرياض وثلاثة في جدة.", "مدير العمليات", "فبراير 2027", "F4"),
        step("تدريب 85 موظفا", "يبدأ التدريب قبل الافتتاح بستة أسابيع.", "الموارد البشرية", "مارس 2027", "F4")]},
    "sum_club": {"archetype": "executive_summary", "title": "The club can afford a new stand if season tickets hold", "points": [
        pt("Matches already sell out", "19 of 23 home games were full last season", "F5"),
        pt("A 4,200-seat stand pays back in nine years", "It earns $3.1M a year at 85% full", "F6"),
        pt("Debt stays inside the league limit", "Borrowing peaks at 48% of income against a 60% limit", "F7"),
        pt("The risk is relegation", "Income would fall by $5.6M in the first year", "F7")]},
    "sum_ar": {"archetype": "executive_summary", "title": "خفض استهلاك المياه ممكن خلال عامين دون استثمار كبير", "points": [
        pt("التسرب هو السبب الأكبر", "يضيع 23% من المياه قبل وصولها إلى المنازل", "F8"),
        pt("الإصلاح أرخص من التحلية", "تكلفة المتر المكعب 1.4 ريال مقابل 3.9 ريال", "F8"),
        pt("النتائج سريعة", "ينخفض الهدر إلى 15% خلال 18 شهرا", "F9")]},
    "sum_minus": {"archetype": "executive_summary", "title": "Bakery waste halved after the evening price cut", "points": [
        pt("Less bread is thrown away", "Waste fell from 11.6% to 5.4% of loaves", "F10"),
        pt("Sales held", "Evening sales rose by 240 loaves a week", "F10"),
        pt("The till shows it", "Margin is up $1,150 a week", "F11")],
        "metrics": [{"value": "-53%", "label": "waste since May", "prov": ["F10"]},
                    {"value": "$1,150", "label": "more margin a week", "prov": ["F11"]}]},
    "cover_figure": {"archetype": "cover", "title": "A $3.1M stand for Harbour Rovers", "subtitle": "Paper for the members' meeting",
                     "date": "June 2026"},
    # ---- bridges: the axis is cut, so each total carries two break strokes
    "bridge_energy": {"archetype": "waterfall_bridge", "title": "Heat pumps make most of the saving in the school's energy bill",
        "subtitle": "Energy cost, $ thousand", "source": src("Energy bills and supplier quotes", "F12"),
        "chart": {"kind": "waterfall", "categories": ["2025 bill", "Heat pumps", "Lights", "Timers", "2027 bill"],
                  "series": [{"name": "Cost", "values": [486, -38, -14, -9, 425], "prov": ["F12"]}], "unit": "$K", "decimals": 0},
        "takeaway": {"text": "The bill falls by $61K, and heat pumps give $38K of it", "prov": ["F12"]},
        "bullets": [{"text": "Lights and timers cost little and can start now", "prov": ["F12"]}]},
    "bridge_staff": {"archetype": "waterfall_bridge", "title": "Hiring in the kitchen outweighs the desks we lost",
        "subtitle": "Staff at year end", "source": src("Payroll, December", "F13"),
        "chart": {"kind": "waterfall", "categories": ["2024", "Kitchen", "Service", "Office", "2025"],
                  "series": [{"name": "Staff", "values": [212, 21, 9, -12, 230], "prov": ["F13"]}], "unit": "", "decimals": 0},
        "takeaway": {"text": "The group ends the year with 230 people, 18 more than before", "prov": ["F13"]},
        "bullets": [{"text": "The kitchen took 21 of the 30 new posts", "prov": ["F13"]}]},
    "bridge_clinic": {"archetype": "waterfall_bridge", "title": "Shorter visits free more time than new staff would add",
        "subtitle": "Patients a week", "source": src("Clinic diary, 12 weeks", "F14"),
        "chart": {"kind": "waterfall", "categories": ["Today", "Shorter visits", "Text reminders", "Saturday", "Plan"],
                  "series": [{"name": "Patients", "values": [940, 85, 40, 60, 1125], "prov": ["F14"]}], "unit": "", "decimals": 0},
        "takeaway": {"text": "Three changes add 185 patients a week", "prov": ["F14"]},
        "bullets": [{"text": "Reminders cut missed visits, now one in nine", "prov": ["F14"]}]},
    # ---- a road drawn down the page: its spine is a 2 pt line
    "road_museum": {"archetype": "grid", "title": "The museum moves in three stages and never closes", "layout": "full", "look": "minimal",
        "parts": [{"type": "timeline", "heading": "Moving plan", "milestones": [
            {"date": "2026", "label": "Pack the store rooms and build the new racks"},
            {"date": "2027", "label": "Move 40% of the paintings and open the north wing"},
            {"date": "2028", "label": "Move the rest and close the old store"}]}], "source": src("Museum moving plan", "F15")},
    "road_garden": {"archetype": "grid", "title": "The town garden grows from one bed to a park in three years", "layout": "full", "look": "minimal",
        "parts": [{"type": "timeline", "heading": "Planting plan", "milestones": [
            {"date": "2026", "label": "Clear the plot and plant the first 60 trees"},
            {"date": "2027", "label": "Lay paths and open the play corner"},
            {"date": "2028", "label": "Plant the orchard and hand over to volunteers"}]}], "source": src("Garden trust plan", "F16")},
    # ---- pages whose words quote more than their own chart
    "bar_library": {"archetype": "bar_takeaway", "title": "Children borrow almost half of all books", "subtitle": "Loans by group, thousand, 2025",
        "chart": chart("bar", ["Children", "Adults", "Students", "Over 65"], [184, 121, 63, 32], "K", "F17", name="Loans", hi="Children"),
        "takeaway": {"text": "Children take 184K of 400K loans, 46% of the total", "prov": ["F17"]},
        "bullets": [{"text": "The children's room is only 210 square metres", "prov": ["F18"]},
                    {"text": "No other group borrows more than 125K books", "prov": ["F17"]}],
        "source": src("Library loan records, 2025", "F17", "F18")},
    "trend_farm": {"archetype": "column_trend", "title": "Milk per cow rose for the fourth year", "subtitle": "Litres per cow per day",
        "chart": chart("column", ["2022", "2023", "2024", "2025"], [24.1, 25.3, 26.2, 27.4], "", "F19", name="Litres", dec=1),
        "takeaway": {"text": "Each cow gives 3.3 litres more than in 2022", "prov": ["F19"]},
        "bullets": [{"text": "Feed costs $6.80 a cow a day", "prov": ["F20"]},
                    {"text": "The herd is 310 cows, 45 fewer than in 2022", "prov": ["F20"]}],
        "source": src("Farm records", "F19", "F20")},
    "arg_bus": {"archetype": "exhibit_argument", "title": "Late buses are a depot problem, not a traffic problem", "title_right": "Two fixes come first",
        "exhibit": {"title": "Causes of late departures", "unit": "% of late buses, May"},
        "chart": chart("bar", ["Depot", "Traffic", "Crew"], [58, 27, 15], "%", "F21", name="Share", hi="Depot"),
        "blocks": [{"text": "**1,340 buses** left late in May", "bullets": ["The depot caused 58% of them"]},
                   {"text": "Repairs start too late in the day", "bullets": ["Only 6 of 41 mechanics work before 05:00"]}],
        "callout": {"bullets": ["Move 12 mechanics to the early shift", "Aim for 400 late buses by October"]},
        "source": src("Depot log, May", "F21", "F22")},
    "arg_blood": {"archetype": "exhibit_argument", "title": "Two age groups give 71% of the blood", "title_right": "The gap is among the young",
        "exhibit": {"title": "Donations by age", "unit": "% of donations, 2025"},
        "chart": chart("bar", ["18 to 29", "30 to 44", "45 to 59", "60 and over"], [17, 33, 38, 12], "%", "F23", name="Share", hi="45 to 59"),
        "blocks": [{"text": "The service needs **5,600 donations** a week", "bullets": ["It collects 5,150, a gap of 450"]},
                   {"text": "People under 30 give 17%", "bullets": ["They are 24% of the adults in the region"]}],
        "source": src("Blood service returns, 2025", "F23", "F24")},
    "grid_shop": {"archetype": "grid", "title": "Two of the four shops earn $1.9M of the $2.6M profit", "layout": "halves", "look": "minimal",
        "parts": [{"type": "chart", "heading": "Profit by shop, $M", "chart": chart("bar", ["Harbour", "Station", "Old town", "Airport"],
                   [1.2, 0.7, 0.4, 0.3], "$M", "F25", name="Profit", dec=1, hi="Harbour")},
                  {"type": "text", "heading": "What it means", "bullets": ["Rent at the airport is $480K a year", "The Harbour shop serves 1,900 people a day",
                   "A second Harbour till costs $35K"]}], "source": src("Shop accounts, 2025", "F25", "F26")},
    "bar_tram": {"archetype": "bar_takeaway", "title": "The tram is the cheapest way to move people across town", "subtitle": "Cost per trip, $",
        "chart": chart("bar", ["Tram", "Bus", "Metro", "Taxi"], [1.4, 1.9, 2.6, 11.5], "$", "F27", name="Cost per trip", dec=1, hi="Tram"),
        "takeaway": {"text": "A tram trip costs $1.4 against $1.9 by bus", "prov": ["F27"]},
        "bullets": [{"text": "Line 4 would need $318M over six years", "prov": ["F28"]},
                    {"text": "It would carry 74K people a day", "prov": ["F28"]}], "source": src("Transport office", "F27", "F28")},
    "trend_gifts": {"archetype": "column_trend", "title": "Gifts passed $5M after monthly giving began", "subtitle": "Gifts, $M",
        "chart": chart("column", ["2022", "2023", "2024", "2025"], [3.2, 3.6, 4.5, 5.2], "$M", "F32", name="Gifts", dec=1),
        "takeaway": {"text": "Gifts rose by $2.0M in three years", "prov": ["F32"]},
        "bullets": [{"text": "8,400 people now give every month", "prov": ["F33"]},
                    {"text": "At this pace gifts would reach $7.2M in 2027", "prov": ["F33"]}], "source": src("Charity accounts", "F32", "F33")},
    "tiles_app": {"archetype": "grid", "title": "The app is used more often by fewer people", "layout": "halves", "look": "minimal",
        "parts": [{"type": "stats", "heading": "October", "items": [{"value": "41K", "label": "people a month", "prov": ["F29"]},
                   {"value": "9.2", "label": "visits each", "prov": ["F29"]}, {"value": "4.6", "label": "store rating", "prov": ["F30"]}]},
                  {"type": "text", "heading": "What changed", "bullets": ["Half of the people who left had not opened it since May",
                   "Those who stayed open it twice as often as a year ago"]}], "source": src("App figures, October", "F29", "F30")},
    "table_ar": {"archetype": "table_focus", "title": "نما عدد الزوار في كل المدن عدا المدينة الساحلية", "subtitle": "الزوار بالألف",
        "table": {"columns": ["المدينة", "2024", "2025"], "rows": [["الرياض", "1,240", "1,510"], ["جدة", "980", "1,120"], ["الدمام", "430", "395"]], "prov": ["F31"]},
        "takeaway": {"text": "أضافت الرياض 270 ألف زائر", "prov": ["F31"]},
        "bullets": [{"text": "افتتح متحفان جديدان في الرياض", "prov": ["F31"]}], "source": src("هيئة السياحة", "F31")},
    "words_only": {"archetype": "text_matrix", "title": "Good shifts start with a handover and end with a list", "columns": ["When", "What helps"],
        "rows": [{"label": "Start", "cells": ["The last shift says what is still open"]}, {"label": "Middle", "cells": ["One person answers the phone"]},
                 {"label": "End", "cells": ["The open jobs go on one list"]}]},
}

# Chart pages that misquote their own chart: the page's words and the chart cite the same fact and name the same thing
MISQUOTES = [
    ("Children", "Children borrow 209K books a year", ["Children", "Adults", "Students", "Over 65"], [184, 121, 63, 32], "K", "Loans"),
    ("Harbour", "The Harbour shop earns $1.6M", ["Harbour", "Station", "Old town", "Airport"], [1.2, 0.7, 0.4, 0.3], "$M", "Profit"),
    ("Depot", "The depot causes 73% of late buses", ["Depot", "Traffic", "Crew"], [58, 27, 15], "%", "Share"),
    ("2025", "Output reached 341 tonnes in 2025", ["2022", "2023", "2024", "2025"], [241, 253, 262, 274], "", "Tonnes"),
    ("Oslo", "Oslo visitors spend $147 a day", ["Oslo", "Bergen", "Tromso"], [112, 95, 88], "$", "Spend a day"),
    ("Rye", "Rye takes 55% of the fields", ["Rye", "Wheat", "Oats"], [47, 34, 19], "%", "Share of fields"),
    ("Night", "The night shift fixes 640 lamps", ["Night", "Day", "Weekend"], [512, 377, 140], "", "Lamps fixed"),
    ("Year 3", "Members reach 9,700 in year 3", ["Year 1", "Year 2", "Year 3"], [4200, 6100, 8300], "", "Members"),
    ("Paper", "Paper is 44% of the waste", ["Paper", "Food", "Glass", "Other"], [36, 31, 18, 15], "%", "Share of waste"),
    ("North", "Rent in the north is $27.50", ["North", "Centre", "South"], [21.4, 38.9, 24.2], "$", "Rent per metre"),
]


def misquoting() -> list[dict]:
    out = []
    for i, (hi, said, cats, vals, unit, name) in enumerate(MISQUOTES, 1):
        f = f"F{i}"
        dec = 1 if any(v != int(v) for v in vals) else 0
        out.append({"archetype": "bar_takeaway", "title": said, "subtitle": name, "chart": chart("bar", cats, vals, unit, f, name=name, dec=dec, hi=hi),
                    "title_prov": [f], "takeaway": {"text": said, "prov": [f]},
                    "bullets": [{"text": "The order of the bars has not changed since last year", "prov": [f]}],
                    "source": src("Own records", f)})
    return out


def misquote_facts() -> list[dict]:
    """What the files of those pages say: the figures the charts were drawn from."""
    return [{"id": f"F{i}", "text": "; ".join(f"{name} {c}: {v} {unit}" for c, v in zip(cats, vals))} for i, (_hi, _said, cats, vals, unit, name) in enumerate(MISQUOTES, 1)]


def slides(*names) -> list[dict]:
    return [dict(copy.deepcopy(SLIDES[k]), id=f"s{i}", node=f"n{i}") for i, k in enumerate(names, 1)]
