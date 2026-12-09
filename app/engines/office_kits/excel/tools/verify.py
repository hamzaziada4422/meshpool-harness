#!/usr/bin/env python3
"""verify: recompute a modelkit DCF or LBO in plain Python from its inputs JSON and compare with the workbook.

usage: verify.py dcf INPUTS.json MODEL.xlsx [--recalc PATH_TO_recalc.py]
       verify.py lbo INPUTS.json MODEL.xlsx [--recalc PATH_TO_recalc.py]

For the DCF it flips the scenario selector in temporary copies, recalculates each, and checks the
headline outputs of every scenario. A clean recalc proves formulas evaluate; this proves they are right.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile
import kitenv
kitenv.need("openpyxl")
kitenv.use_soffice()

from openpyxl import load_workbook

TOL = 1e-6


def recalc(path, script):
    out = subprocess.run([sys.executable, script, path, "120"], capture_output=True, text=True).stdout
    res = json.loads(out[out.index("{"):])
    if res.get("status") != "success" or res.get("total_errors", 0):
        raise SystemExit(f"recalc failed on {path}: {res}")


def find_row(ws, label, col="A"):
    for row in ws.iter_rows(min_col=1, max_col=1):
        c = row[0]
        if isinstance(c.value, str) and c.value.strip() == label:
            return c.row
    raise KeyError(label)


# ---------------- DCF ----------------
def dcf_python(inp, sc):
    s = inp["scenarios"][sc]
    N = len(s["growth"])
    tax, stub, mid = inp["tax_rate"], inp.get("stub", 1.0), 1 if inp.get("mid_year", True) else 0
    w = inp["wacc"]
    ke = w["rf"] + w["beta"] * w["erp"] + w.get("crp", 0) + w.get("size", 0)
    wacc = (1 - w["debt_weight"]) * ke + w["debt_weight"] * w["kd"] * (1 - tax)
    rev, nwc = inp["base_revenue"], inp["base_nwc"]
    pv = 0.0
    for i in range(N):
        rev *= 1 + s["growth"][i]
        ebitda = rev * s["ebitda_margin"][i]
        da = rev * s["da_pct"][i]
        ebit = ebitda - da
        nopat = ebit - max(ebit, 0) * tax
        capex = rev * s["capex_pct"][i]
        new_nwc = rev * s["nwc_pct"][i]
        fcff = nopat + da - capex - (new_nwc - nwc)
        nwc = new_nwc
        t_end = stub + i
        t = (t_end - (stub / 2 if i == 0 else 0.5)) if mid else t_end
        pv += fcff * (stub if i == 0 else 1) / (1 + wacc) ** t
    g, m = inp["terminal"]["g"], inp["terminal"]["exit_multiple"]
    df_tv = 1 / (1 + wacc) ** (stub + N - 1)
    tv_g, tv_m = fcff * (1 + g) / (wacc - g), ebitda * m
    b = inp["bridge"]
    net = b["debt"] + b.get("leases", 0) - b["cash"] + b.get("nci", 0) + b.get("other", 0)
    ev_g, ev_m = pv + tv_g * df_tv, pv + tv_m * df_tv
    return {"wacc": wacc, "ev_g": ev_g, "ev_m": ev_m,
            "ps_g": (ev_g - net) / inp["shares"], "ps_m": (ev_m - net) / inp["shares"]}


def verify_dcf(inp, xlsx, script):
    names = list(inp["scenarios"])
    tmp = tempfile.mkdtemp()
    ok = True
    for k, sc in enumerate(names, 1):
        p = os.path.join(tmp, f"s{k}.xlsx")
        shutil.copy(xlsx, p)
        wb = load_workbook(p)
        ws = wb["Inputs"]
        ws.cell(row=find_row(ws, "Scenario selector (1, 2 or 3)"), column=2).value = k
        wb.save(p)
        recalc(p, script)
        v = load_workbook(p, data_only=True)
        M = v["Model"]
        got = {"wacc": M["B37"].value, "ev_g": M["B48"].value, "ev_m": M["B49"].value, "ps_g": M["B58"].value, "ps_m": M["B59"].value}
        chk = v["Checks"]
        allpass = [c.value for c in chk["C"] if isinstance(c.value, (int, float))][-1]
        exp = dcf_python(inp, sc)
        for key in exp:
            d = abs(got[key] - exp[key])
            rel = d / max(1.0, abs(exp[key]))
            flag = "ok" if rel < TOL else "MISMATCH"
            ok &= flag == "ok"
            print(f"{sc:<6} {key:<5} workbook {got[key]:>14.6f}  python {exp[key]:>14.6f}  {flag}")
        print(f"{sc:<6} checks sheet all pass: {allpass}")
        ok &= allpass == 1
    shutil.rmtree(tmp)
    return ok


# ---------------- LBO ----------------
def lbo_python(inp):
    N = inp["hold_years"]
    op = inp["operating"]
    e0 = inp["base_ebitda"]
    ev = e0 * inp["entry_multiple"]
    uses = ev * (1 + inp.get("fees_pct", 0.02)) + inp.get("min_cash", 0)
    orig = [t["x_ebitda"] * e0 for t in inp["tranches"]]
    bal = orig[:]
    equity = uses - sum(orig)
    rev, nwc, cash = inp["base_revenue"], inp["base_nwc"], inp.get("min_cash", 0)
    mn, tax = inp.get("min_cash", 0), inp["tax_rate"]
    for i in range(N):
        rev *= 1 + op["growth"][i]
        ebitda = rev * op["ebitda_margin"][i]
        da = rev * op["da_pct"][i]
        interest = sum(b * t["rate"] for b, t in zip(bal, inp["tranches"]))
        cash_int = cash * inp.get("cash_rate", 0)
        pbt = ebitda - da - interest + cash_int
        ni = pbt - max(pbt, 0) * tax
        new_nwc = rev * op["nwc_pct"][i]
        fcf = ni + da - rev * op["capex_pct"][i] - (new_nwc - nwc)
        nwc = new_nwc
        mand = [min(b, o * t.get("amort", 0)) for b, o, t in zip(bal, orig, inp["tranches"])]
        avail = max(cash + fcf - mn - sum(mand), 0)
        sweeps = []
        for b, m_, t in zip(bal, mand, inp["tranches"]):
            s = min(b - m_, avail) if t.get("sweep") else 0.0
            avail -= s
            sweeps.append(s)
        cash = cash + fcf - sum(mand) - sum(sweeps)
        bal = [b - m_ - s for b, m_, s in zip(bal, mand, sweeps)]
    exit_eq = ebitda * inp["exit_multiple"] - sum(bal) + cash
    return {"equity_in": equity, "exit_equity": exit_eq, "moic": exit_eq / equity, "irr": (exit_eq / equity) ** (1 / N) - 1}


def verify_lbo(inp, xlsx, script):
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "l.xlsx")
    shutil.copy(xlsx, p)
    recalc(p, script)
    v = load_workbook(p, data_only=True)
    R = v["Returns"]
    got = {"equity_in": R["B10"].value, "exit_equity": R["B9"].value, "moic": R["B11"].value, "irr": R["B12"].value}
    exp = lbo_python(inp)
    ok = True
    for key in exp:
        rel = abs(got[key] - exp[key]) / max(1.0, abs(exp[key]))
        flag = "ok" if rel < TOL else "MISMATCH"
        ok &= flag == "ok"
        print(f"{key:<12} workbook {got[key]:>14.6f}  python {exp[key]:>14.6f}  {flag}")
    allpass = [c.value for c in v["Checks"]["C"] if isinstance(c.value, (int, float))][-1]
    print(f"checks sheet all pass: {allpass}")
    shutil.rmtree(tmp)
    return ok and allpass == 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["dcf", "lbo"]); ap.add_argument("inputs"); ap.add_argument("xlsx")
    ap.add_argument("--recalc", default=os.environ.get("XLSX_RECALC") or (
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "third_party", "xlsx", "recalc.py")
        if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "third_party", "xlsx", "recalc.py"))
        else "/mnt/skills/public/xlsx/scripts/recalc.py"))
    a = ap.parse_args()
    inp = json.load(open(a.inputs))
    ok = (verify_dcf if a.kind == "dcf" else verify_lbo)(inp, a.xlsx, a.recalc)
    print("VERIFIED" if ok else "FAILED")
    sys.exit(0 if ok else 1)
