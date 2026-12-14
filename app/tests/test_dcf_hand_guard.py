"""The owner's Edita test (Dec 11): asked for a DCF of Edita, the model called dcf_from_scanned once with only the
output file name, then wrote a 1000-line openpyxl script and patched it ~150 times for 23 minutes. A DCF asked for in
the chat is built with dcf_from_scanned; a workbook script is allowed once the engine has saved one, after three engine
failures, or near the reply's time limit."""
import json

from meshpool_harness.agent.core import Agent
from meshpool_harness.office_intent import valuation_target

ASK = ("Can you make a DCF model in a private equity style because I have a pipe fund and I want to know if I should "
       "invest in Edita, the Egyptian F&B company, or not? Make the DCF model please")
SCRIPT = "cat > build.py <<'EOF'\nimport openpyxl\nwb = openpyxl.Workbook()\nwb.save('Edita_PE_DCF.xlsx')\nEOF"


class _Mcp:
    def __init__(self, names):
        self.names = names

    def schemas(self):
        return [{"function": {"name": f"mcp__meshpool-office__{n}"}} for n in self.names]


def _agent(msgs, tools=("dcf_from_scanned", "read_document")):
    me = Agent.__new__(Agent)
    me.messages = [{"role": "user", "content": m} for m in msgs]
    me.mcp = _Mcp(tools)
    return me


def _call(cmd):
    return {"function": {"name": "shell", "arguments": json.dumps({"command": cmd})}}


def test_a_workbook_script_on_a_dcf_chat_is_sent_to_the_engine():
    me = _agent([ASK, "The model should be 5 years back, 5 years forward, find all of it yourself"])
    why = me._dcf_hand_guard("shell", _call(SCRIPT), {})
    assert why.startswith("Not run") and "dcf_from_scanned" in why


def test_the_script_runs_once_the_engine_saved_a_workbook_or_failed_three_times_or_time_is_short():
    me = _agent([ASK])
    assert me._dcf_hand_guard("shell", _call(SCRIPT), {"dcf_ok": True}) == ""
    assert me._dcf_hand_guard("shell", _call(SCRIPT), {"dcf_fail": 3}) == ""
    assert me._dcf_hand_guard("shell", _call(SCRIPT), {"turn_late": True}) == ""


def test_other_chats_and_chats_without_the_engine_are_left_alone():
    assert _agent(["Sort this sheet by date and add a total row"])._dcf_hand_guard("shell", _call(SCRIPT), {}) == ""
    assert _agent([ASK], tools=("read_document",))._dcf_hand_guard("shell", _call(SCRIPT), {}) == ""
    assert _agent([ASK])._dcf_hand_guard("shell", _call("ls -la"), {}) == ""


def test_the_company_being_invested_in_is_read_from_the_request():
    assert valuation_target(ASK)[0] == "Edita"
