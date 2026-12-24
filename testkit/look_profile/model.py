"""The test model for Sara's pictures: mock_llm.py plus the answers her live chats need. A job that keeps running (it reads
two files and then thinks for half an hour) and two steps that ask first: a delete and a copy outside the folder.
Usage: python3 testkit/look_profile/model.py PORT LOGFILE"""
from pathlib import Path

MOCK = Path(__file__).resolve().parents[1] / "mock_llm.py"
RULE = '''    if "final report for harbourline" in u:
        if step < 2 and _read_doc(names):
            return ("tool", _read_doc(names), {"path": ("Savings tracker.xlsx", "Interview notes.docx")[step]})
        time.sleep(1800)
        return ("text", "The first draft is ready.")
    if "clear out the old zip files" in u:
        if step == 0 and _run(names, "true"):
            return _run(names, "rm 'Steering group papers.zip' 'Weekly savings summary 11 December.md'")
        return ("text", "I left both files where they are.")
    if "in my downloads" in u:
        if step == 0 and _run(names, "true"):
            return _run(names, "cp 'Steering group papers.zip' ~/Downloads/")
        return ("text", "I did not copy the file.")
'''
HELP = '''

def _read_doc(names):
    return next((n for n in names if n.endswith("read_document")), None)


def plan(messages, tools):'''
ANCHOR = '    if "office table demo" in u:'
src = MOCK.read_text(encoding="utf-8")
assert src.count("\n\ndef plan(messages, tools):") == 1 and src.count(ANCHOR) == 1
exec(compile(src.replace("\n\ndef plan(messages, tools):", HELP, 1).replace(ANCHOR, RULE + ANCHOR, 1), str(MOCK), "exec"), {"__name__": "__main__", "__file__": str(MOCK)})
