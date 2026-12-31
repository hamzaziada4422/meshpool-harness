"""More of the panel, the marks, the timeline and the steps: other inputs that would break the same way, and right pages that must stay silent."""
import pytest

from deck_look import IDS, SIDES, Colours, circles, faint, named, opened, right, save, saying, shapes, tables
import deck as D
from deck import Deck

YEARS, LOSS = ["2023", "2024", "2025", "2026"], {"Loss": [2.1, 3.4, 5.2, 9.1]}


# ------------------------------------------------------------------------------------------------------------ the timeline
@pytest.mark.parametrize("keys", [(), (0,), (2,), (0, 2)])
@pytest.mark.parametrize("main", ["1F6F68", "F2C200", "E8EEF7"])
def test_the_accent_is_on_the_key_dates_or_on_all_and_every_date_can_be_read(tmp_path, keys, main):
    d = Deck(colors={"main": main})
    p = d.page("The lease ends in June, and the bank decides before", source="Lease contract")
    p.timeline(p.body, *[(when, what, "", "key") if i in keys else (when, what) for i, (when, what) in
                         enumerate((("12 May", "Bank agrees"), ("June", "Lease ends"), ("July", "Keys go back")))])
    assert save(d, tmp_path / "t.pptx")[0] == []
    assert [s.shape.fill.fore_color.theme_color for s in named(p.slide, "Timeline marker")] == [D.MAIN if not keys or i in keys else D.MUTED for i in range(3)]
    assert faint(opened(tmp_path / "t.pptx")) == []
