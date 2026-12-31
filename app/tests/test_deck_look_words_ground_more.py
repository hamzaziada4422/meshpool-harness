"""More of the common ground: other inputs that break the same way as those of test_deck_look_words_ground.py, and right ones that
must raise nothing."""
import pytest
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches

from deck_look import IDS, SIDES, faint, items, named, opened, plain, right, save, shapes, words_over_words
import deck as D
from deck import Box, Deck


@pytest.fixture(autouse=True)
def _a_screen():
    Deck()


# ------------------------------------------------------------------------------------------------------ a day and its month
@pytest.mark.parametrize("text,held", [("Sept. 5 at the latest", "Sept.\u00a05"), ("on November 28, 2026", "November\u00a028"), ("le 1er mars", "1er\u00a0mars"),
                                       ("am 3. Oktober", "3.\u00a0Oktober"), ("في ٢٨ نوفمبر", "٢٨\u00a0نوفمبر"), ("في 4 تشرين الأول", "4\u00a0تشرين"),
                                       ("from 12-14 May on", "14\u00a0May"), ("**28 November** is late", "28\u00a0November")])
def test_a_day_stays_with_its_month_however_it_is_written(text, held):
    assert held in D._held(text)


@pytest.mark.parametrize("text", ["32 May", "1.5 May", "In May 2026", "10 aprons", "3 octaves", "a May 12% above April", "ثلاثة آب"])
def test_what_is_no_day_is_left_alone(text):
    assert D._held(text) == text
