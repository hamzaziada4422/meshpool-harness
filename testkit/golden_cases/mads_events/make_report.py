"""Rebuilds Report1_reconstructed.docx: the MADS events list, reconstructed from the figures visible in two renders of a customer's
run (16 events, 823 recorded attendances). It stands in for the customer's own file. Run: python make_report.py"""
from pathlib import Path
from docx import Document

EVENTS = [  # name, description, attendees, collaboration, media coverage
    ("Finomics", "Flagship finance and economics conference with outside speakers", "200+", "Partner-hosted", "Internal newsletter only"),
    ("Mathematics of Music seminar", "Seminar on the mathematics of rhythm and harmony, slightly over room capacity", "93", "Partner-hosted (School of Music)", "Internal newsletter only"),
    ("Research Competition sign-ups", "Student research competition; sign-ups only, submissions not yet counted", "85", "MADS-run", "Internal newsletter only"),
    ("Industry Talk #2", "Second industry talk with an outside speaker", "70", "Outside speaker", "Internal newsletter only"),
    ("Industry Talk #1", "First industry talk, no formal collaboration", "60", "MADS-run", "Internal newsletter only"),
    ("Curve Stitching Workshop", "Hands-on workshop, room capped at 50 and full", "50", "MADS-run", "Internal newsletter only"),
    ("Alumni Dinner", "Networking dinner with alumni", "50", "Partner-hosted (Alumni Engagement)", "Internal newsletter only"),
    ("Actuarial Case Competition finals", "Case competition final round", "40", "Partner-hosted (SOA)", "External coverage"),
    ("GAP Workshop", "Niche workshop, room capped at 40 and full", "40", "MADS-run", "Internal newsletter only"),
    ("MADS Orientation", "Start-of-year orientation for new members", "40", "MADS-run", "Internal newsletter only"),
    ("Board Game Night #1", "Social night, first edition", "35", "MADS-run", "Internal newsletter only"),
    ("CineMADS", "Film night", "25", "MADS-run", "Internal newsletter only"),
    ("MADS Study Cafe", "Informal study session, no cap", "20", "MADS-run", "Internal newsletter only"),
    ("Board Game Night #2", "Social night, second edition, same format", "15", "MADS-run", "Internal newsletter only"),
    ("SOA Regional Symposium", "Regional symposium run by the SOA; MADS supported", "attendance not recorded (large reach)", "Partner-run, MADS supported", "External coverage"),
    ("Beltone AI Hackathon", "AI hackathon run by Beltone; MADS supported", "attendance not recorded (large reach)", "Partner-run, MADS supported", "External coverage"),
]


def main(out: Path | None = None) -> Path:
    d = Document()
    d.add_heading("MADS events report 2026", 1)
    d.add_paragraph("Every event the Mathematics, Actuarial and Data Science Association ran or supported this year. Attendance is as reported; "
                    "figures marked + are lower bounds.")
    t = d.add_table(rows=1, cols=5)
    for c, h in zip(t.rows[0].cells, ("Event", "Description", "Attendees", "Collaboration type", "Media coverage")):
        c.text = h
    for row in EVENTS:
        for c, v in zip(t.add_row().cells, row):
            c.text = v
    out = out or Path(__file__).with_name("Report1_reconstructed.docx")
    d.save(str(out))
    return out


if __name__ == "__main__":
    print(main())
