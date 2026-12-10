"""Live run 10 Dec 2026: a TAM/SAM/SOM slide printed "40,000,000,000 EUR annual revenue / spend by 2030", the fit pass
then cut the figure off the row and kept its label, and the slide sized nothing."""
from engines.forge.diagrams.sizing import _not_share, _shown, _val


def shown(v, unit, dec=0):
    return _shown(_val({"value": v}), {"value": v}, unit, dec)


def test_a_tier_figure_reads_as_written_or_short():
    assert shown("€40bn", "EUR annual revenue / spend by 2030") == "€40bn"
    assert shown(40e9, "EUR annual revenue / spend by 2030") == "EUR 40bn"
    assert shown(80e6, "annual revenue in euros by 2030") == "€80m"
    assert shown(4583, "pools") == "4,583 pools"
    assert shown(12.4, "US$bn", 1) == "US$12.4bn"


def test_a_basis_that_starts_with_the_share_is_not_said_twice():
    assert _not_share("20% of TAM; public and destination charging", 1) == "Public and destination charging"
    assert _not_share("46% of TAM", 1) == ""
    assert _not_share("Hardware and software", 0) == "Hardware and software"


def test_the_fit_pass_cuts_a_line_without_a_figure_before_the_figure():
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import fit as FT
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    tb = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(2))
    tf = tb.text_frame
    tf.text = "TAM All European charging value pools"
    for t in ("€40bn", "Hardware installation electricity services software and operations across all of Europe"):
        tf.add_paragraph().text = t
    FT._cut_text(tb, 8, [])
    assert "€40bn" in tb.text_frame.text
