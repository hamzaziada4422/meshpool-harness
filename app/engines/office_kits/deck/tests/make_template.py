"""Build a small stand-in corporate template: cover, content (title, bullets, table, chart), closing."""
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.dml.color import RGBColor

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
TEAL = RGBColor(0x03, 0x47, 0x3A)

s = prs.slides.add_slide(prs.slide_layouts[0])
s.shapes.title.text = "Presentation title goes here"
s.placeholders[1].text = "Client name | Date"

s = prs.slides.add_slide(prs.slide_layouts[5])
s.shapes.title.text = "Slide title states the key takeaway in one sentence"
tb = s.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(5.6), Inches(2.4))
tf = tb.text_frame; tf.word_wrap = True
for i, t in enumerate(["First supporting point lorem ipsum", "Second supporting point", "Third supporting point"]):
    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
    r = p.add_run(); r.text = t; r.font.size = Pt(16); r.font.color.rgb = TEAL; r.font.name = "Calibri"
tbl = s.shapes.add_table(4, 3, Inches(0.6), Inches(4.3), Inches(5.6), Inches(2.2)).table
for c, h in enumerate(["Option", "Cost", "Owner"]):
    tbl.cell(0, c).text = h
cd = CategoryChartData(); cd.categories = ["A", "B", "C"]; cd.add_series("Series 1", (1, 2, 3))
s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(6.8), Inches(1.6), Inches(5.9), Inches(4.9), cd)

s = prs.slides.add_slide(prs.slide_layouts[0])
s.shapes.title.text = "Thank you"
s.placeholders[1].text = "contact@firm.com"
prs.save("template.pptx")
print("template.pptx")
