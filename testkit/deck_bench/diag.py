"""Why a cold deck got no researched facts: research gates, network, SEC list, identify() on prompt a. One model call.

    python3 -P diag.py OUT.json
"""
from __future__ import annotations

import json
import os
import sys
import time


def main() -> int:
    out: dict = {"proxy_env": sorted(k for k in os.environ if "proxy" in k.lower())}
    from engines.forge import research as RS
    from engines.forge import critics as CR
    from engines.forge.build import MODEL
    from engines.forge.common import load_rules
    from meshpool_harness.core.client import LiveClient
    from meshpool_harness import offline as OFF
    rules = load_rules()
    client = LiveClient("deckbench-diag")
    out["internet_off"] = OFF.blocked()
    out["network_ok"] = RS.network_ok()
    try:
        from meshpool_harness import office_runtime as OR
        out["soffice"] = OR.resolve() if hasattr(OR, "resolve") else "?"
    except Exception as e:  # noqa: BLE001
        out["soffice"] = f"error {e}"
    out["allowed"] = RS.allowed(client, rules, "deck on autodesk for our IC, should we own it", None)
    models = CR.text_models(CR.settings(rules)) or [MODEL]
    out["models"] = models
    from engines.research import dossier as D
    t = time.time()
    raw = None
    try:
        r = client.chat(model=models[0], messages=[{"role": "system", "content": D.IDENTIFY},
                                                   {"role": "user", "content": "deck on autodesk for our IC, should we own it"}],
                        max_tokens=2500, temperature=0.1, task_id="diag-identify",
                        extra={"response_format": {"type": "json_object"}})
        msg = ((r or {}).get("choices") or [{}])[0]
        raw = {"finish": msg.get("finish_reason"), "content": str((msg.get("message") or {}).get("content"))[:1500]}
    except Exception as e:  # noqa: BLE001
        raw = {"error": f"{type(e).__name__}: {str(e)[:400]}"}
    out["identify_raw_json_mode"] = raw
    out["identify"] = D.identify("deck on autodesk for our IC, should we own it", client, models, "diag")
    out["identify_s"] = round(time.time() - t, 1)
    try:
        out["sec_guess"] = D.sec_guess("deck on autodesk for our IC, should we own it")
    except Exception as e:  # noqa: BLE001
        out["sec_guess"] = f"error {e}"
    try:
        xf = RS.xbrl_facts(["Autodesk"], 1)
        out["xbrl_facts"] = [f["text"][:160] for f in xf[:5]] + [f"... {len(xf)} total"]
    except Exception as e:  # noqa: BLE001
        out["xbrl_facts"] = f"error {type(e).__name__}: {e}"
    try:
        mf = RS.market_facts([("Autodesk", "ADSK")], 1)
        out["market_facts"] = [f["text"][:160] for f in mf[:3]]
    except Exception as e:  # noqa: BLE001
        out["market_facts"] = f"error {type(e).__name__}: {e}"
    try:
        from engines.research.library import Corpus
        c = Corpus("/tmp/mh-diag-corpus")
        hits = c.search_and_read(['"Autodesk" fiscal 2026 results revenue'], per_query=4, max_new=2)
        out["web_search"] = {"read": len(hits) if hasattr(hits, "__len__") else str(hits)[:200],
                             "failures": [str(x)[:200] for x in c.failures[-5:]]}
    except Exception as e:  # noqa: BLE001
        out["web_search"] = f"error {type(e).__name__}: {str(e)[:300]}"
    from meshpool_harness.core import usage as U  # noqa: F401
    open(sys.argv[1], "w").write(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, default=str)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
