"""Results-release tables read from the text layer (0.0.34): segments, volume and price, and the cost view. Fictional
company and figures."""
import openpyxl

from engines.valuation import release_tables as RT

TEXT = """Example Snacks Co results release
Revenue and Gross Profit by Segment
EUR mn 2Q2026 2Q2025 Change 6M2026 6M2025 Change
Crackers
Revenue 120.0 100.0 20.0% 230.0 200.0 15.0%
Gross Profit 40.0 30.0 33.3% 75.0 64.0 17.2%
Juices
Revenue 80.0 90.0 (11.1%) 170.0 180.0 (5.6%)
Gross Profit 20.0 25.0 (20.0%) 40.0 48.0 (16.7%)
Total Revenues* 200.0 190.0 5.3% 400.0 380.0 5.3%
Volumes and Prices by Segment
EUR mn 2Q2026 2Q2025 Change 6M2026 6M2025 Change
Crackers
Packs (mn) 60.0 55.0 9.1% 115.0 110.0 4.5%
Av. Price (EUR) 2.00 1.82 9.9% 2.00 1.82 9.9%
Juices
Packs (mn) 40.0 45.0 (11.1%) 85.0 90.0 (5.6%)
Av. Price (EUR) 2.00 2.00 - 2.00 2.00 -
The company grew its crackers business strongly in the quarter, helped by new flavours and wider distribution.
in EUR mn 6M2026 GAAP Adjustments 6M2026 IFRS
Net Sales 400.0 - 400.0
Direct Materials 200.0 - 200.0
Overheads 40.0 2.0 42.0
Selling & Distribution 30.0 1.0 31.0
General & Admin. 20.0 0.5 20.5
"""


def test_segments_with_negative_growth_keep_their_rows():
    s = RT.segments(RT.parse(TEXT))
    assert s["period"] == "6M2026" and s["prior"] == "6M2025"
    by = {r["name"]: r for r in s["rows"]}
    assert by["Juices"]["revenue"] == 170.0 and by["Juices"]["gp"] == 40.0
    assert by["Juices"]["volume"] == 85.0 and by["Crackers"]["price"] == 2.00
    assert s["total"] == (400.0, 380.0) or list(s["total"]) == [400.0, 380.0]


def test_cost_view_prefers_the_ifrs_column():
    c = RT.mgmt_costs(RT.parse(TEXT))
    assert c["revenue"] == 400.0 and dict(c["lines"])["Overheads"] == 42.0


def test_a_scanned_or_empty_release_gives_nothing():
    assert RT.parse("") == [] and RT.segments([]) is None
