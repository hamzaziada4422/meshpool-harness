"""Read a scanned page with the chat model (a vision model): the primary reader for hard pages.

    ok, why = usable()                       # the setting is on, a key is saved and the model takes pictures
    page = read_page(jpeg_bytes, hint="")    # {"title", "units", "columns", "rows": [{"label", "values": [printed strings]}], ...}

One page per call, temperature 0. The model is asked to copy every value as a printed string; the numbers are parsed
here (numnorm), never by the model. Answers are cached on disk by image hash, so a page is read once. The page is sent
to the model the user chose; the Settings line says so ("Double-check scanned pages with your model").
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import threading
import time
import urllib.request

from meshpool_harness.core.swallowed import swallowed

PROMPT = (
    "You are reading one scanned page of a financial report. Transcribe it. Return ONLY one JSON object:\n"
    '{"rotation": 0, "title": "<page title as printed>", "units": "<unit line as printed, e.g. SAR \'000 or بآلاف الريالات, or empty>",\n'
    ' "columns": ["<column header as printed>", ...],\n'
    ' "rows": [{"label": "<row label as printed>", "values": ["<value as printed>", ...], "note": "<note number or empty>"}]}\n'
    "Rules:\n"
    "- rotation: how many degrees clockwise this page must be turned to read upright (0, 90, 180 or 270). Read it anyway.\n"
    "- columns: the headers of the number columns, in the order the columns appear starting from the column NEAREST the labels "
    "(so for a right-to-left Arabic page the first column is the rightmost number column; for English it is the leftmost). "
    "Do not list the label column or a note-number column.\n"
    "- values: one entry per column in that same order. Copy each value EXACTLY AS PRINTED, as a string: keep parentheses, minus "
    "signs, dashes, commas, full stops and every digit. Do not compute, add up, round, convert units or fix anything. A blank cell is null. "
    "A dash is the string \"-\".\n"
    "- In Arabic text the mark ٬ is a thousands separator and ٫ is a decimal mark; copy them as printed, with the Arabic digits as printed.\n"
    "- Include every row that has a label or numbers, in page order, including totals and section headings (headings have null values). "
    "If a line has no label, use an empty label.\n"
    "- If a number is hidden or not legible, give your best reading in the string and add the key \"doubt\": true on that row.\n"
    "- Page text that is not a table (paragraphs, notes) goes into \"text\": one string, or leave it out.")

ROW_PROMPT = (
    "This is an enlarged part of a scanned financial statement page. Read the rows shown. Return ONLY JSON in the same form: "
    '{"columns": [...], "rows": [{"label": "...", "values": ["<as printed>", ...]}]}. '
    "Columns start from the column nearest the labels. Copy every value exactly as printed, as strings, keeping brackets, minus signs, "
    "commas and every digit. Do not compute or fix anything. ٬ is a thousands separator and ٫ a decimal mark. A blank cell is null.")

_TRANSPORT = {"fn": None}              # tests replace it: fn(body: dict) -> dict (a chat completions reply)
_LOCK = threading.Lock()
STATS = {"calls": 0, "cached": 0}


def set_transport(fn) -> None:
    _TRANSPORT["fn"] = fn


def setting_on() -> bool:
    """Settings, Features: "Double-check scanned pages with your model" (MH_SCAN_VISION, on by default)."""
    from meshpool_harness import config as C
    v = os.environ.get("MH_SCAN_VISION") or C.read().get("MH_SCAN_VISION") or "1"
    return str(v).strip() != "0"


def model_name() -> str:
    from meshpool_harness import config as C
    from meshpool_harness import providers as PV
    from meshpool_harness.providers import DEFAULT_MODEL as _DM
    m = os.environ.get("MH_SCAN_MODEL") or os.environ.get("MH_MODEL") or C.read().get("MH_MODEL") or _DM
    return PV.split(m)[1]


def usable() -> tuple[bool, str]:
    """(True, "") when pages can go to the model; else (False, why) in plain words."""
    if _TRANSPORT["fn"]:
        return True, ""
    if os.environ.get("MH_VISION", "1") == "0":
        return False, "pictures are switched off"
    if not setting_on():
        return False, "you turned off double-checking scanned pages with your model (Settings, Features)"
    from meshpool_harness import providers as PV
    from meshpool_harness.core import modelcaps as MC
    if not PV.key() and not os.environ.get("MESHPOOL_API_KEY"):
        return False, "no model is set up yet"
    base, model = PV.key_base(), model_name()
    if not MC.vision_ok(base, model):
        return False, "the model you chose cannot look at pictures"
    return True, ""


def _refuses_pictures(e, base: str, model: str) -> bool:
    """The endpoint said that this model takes no pictures. It is remembered, so the next page is not sent and the person is told."""
    from meshpool_harness.core import client as CL
    from meshpool_harness.core import modelcaps as MC
    try:
        said = e.read(4000).decode("utf-8", "replace")
    except Exception as x:  # noqa: BLE001 - an answer without a body says nothing
        swallowed(x, "visionread._refuses_pictures")
        return False
    if CL.classify_error(f"HTTP {e.code}: {said}") != "vision":
        return False
    MC.learn_no_vision(base, model)
    return True


def _post(body: dict) -> dict:
    fn = _TRANSPORT["fn"]
    if fn:
        return fn(body)
    from meshpool_harness import providers as PV
    from meshpool_harness.core import endpoint as EP
    base, key = PV.key_base(), PV.key() or "x"
    url, out, hdrs = EP.chat_request(base, key, body)
    req = urllib.request.Request(url, data=json.dumps(out).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **hdrs})
    last = None
    for attempt in range(3):
        try:
            with EP.urlopen(req, timeout=240) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            code = getattr(e, "code", 0)
            if code in (400, 404, 415, 422) and _refuses_pictures(e, base, str(body.get("model") or "")):
                raise RuntimeError("the model you chose cannot look at pictures") from None
            if code in (400, 401, 403, 404):
                break
            time.sleep(2 + attempt * 3)
    swallowed(last, "visionread._post")
    raise RuntimeError("the model could not read the page")


def _cache_path(key: str):
    from meshpool_harness import config as C
    return C.home() / "cache" / "scanread" / (key + ".json")


def _json_of(text: str) -> dict | None:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    for cand in (t, (re.search(r"\{.*\}", t, re.S) or [None])[0] if re.search(r"\{.*\}", t, re.S) else None):
        if not cand:
            continue
        try:
            d = json.loads(cand.replace("{{", "{").replace("}}", "}") if cand.startswith("{{") else cand)
            return d if isinstance(d, dict) else None
        except ValueError:
            continue
    return None


TITLE_PROMPT = (
    "This is the top part of one page of a financial report (scanned; English or Arabic). Return ONLY JSON: "
    '{"title": "<the page heading as printed>", "kind": "income|balance|cashflow|equity|notes|other", '
    '"table": true if the page holds a table of numbers}. income = statement of profit or loss / income statement / '
    "قائمة الدخل; balance = statement of financial position / balance sheet / قائمة المركز المالي; cashflow = statement of "
    "cash flows / قائمة التدفقات النقدية; equity = statement of changes in equity; notes = notes to the financial statements.")


def read_page(jpeg: bytes, hint: str = "", rows_only: bool = False, cache: bool = True) -> dict:
    """The model's transcription of one page picture. Raises RuntimeError when the model cannot be reached."""
    prompt = (ROW_PROMPT if rows_only else PROMPT) + (f"\nContext: {hint}" if hint else "")
    d = ask_json(jpeg, prompt, cache)
    d.setdefault("rows", [])
    d.setdefault("columns", [])
    return d


def ask_json(jpeg: bytes, prompt: str, cache: bool = True, need_rows: bool = True) -> dict:
    model = model_name() if not _TRANSPORT["fn"] else "test"
    key = hashlib.sha256(jpeg + prompt.encode() + model.encode() + b"v1").hexdigest()
    cp = _cache_path(key)
    if cache and os.environ.get("MH_DOC_CACHE", "1") != "0":
        try:
            d = json.loads(cp.read_text(encoding="utf-8"))
            STATS["cached"] += 1
            return d
        except (OSError, ValueError):
            pass
    body = {"model": model, "temperature": 0, "max_tokens": 12000,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}]}]}
    d = None
    for attempt in range(2):
        STATS["calls"] += 1
        rep = _post(body)
        try:
            txt = rep["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            txt = ""
        d = _json_of(txt)
        if d and (isinstance(d.get("rows"), list) or not need_rows):
            break
        d = None
    if d is None:
        raise RuntimeError("the model's answer for this page could not be understood")
    if cache and not _TRANSPORT["fn"] and os.environ.get("MH_DOC_CACHE", "1") != "0":
        try:
            cp.parent.mkdir(parents=True, exist_ok=True)
            cp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return d
