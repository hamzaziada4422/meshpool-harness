"""testkit/mock_llm.py, plus one answer for the first-run sample (firstrun_api.SAMPLE_PROMPT): it writes a summary file,
then says so. Run as: python mock_llm_sample.py PORT LOG (used by test_ui_teams_profile.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import mock_llm as M  # noqa: E402

_plan = M.plan


def plan(messages, tools):
    names = {t["function"]["name"] for t in tools or []}
    sysmsg = str(messages[0].get("content", "")) if messages else ""
    users = [i for i, m in enumerate(messages) if m["role"] == "user"]
    if users and not sysmsg.startswith(("You are the INDEPENDENT REVIEWER", "You are a reviewer")):
        c = messages[users[-1]]["content"]
        text = (c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))).lower()
        if "summarize q3_sales.xlsx in one slide" in text and names:
            step = len([m for m in messages[users[-1] + 1:] if m["role"] == "tool"])
            if step == 0:
                return M._write(names, "Q3_summary.md", "# Q3 sales\n\nNorth beat target. South is behind.\n"
                                                        "Next step: review South pricing.\n")
            return ("text", "I made **Q3_summary.md** with the headline, the region behind target and one next step.")
    return _plan(messages, tools)


M.plan = plan

if __name__ == "__main__":
    M.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), M.H).serve_forever()
