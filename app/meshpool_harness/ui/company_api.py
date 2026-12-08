"""Settings > Company: the company look decks are built in (engines/forge/brand.py), behind /api/company/*.

    GET  /api/company                      profiles, the active one, the colour roles
    POST /api/company/learn    {paths, name?}       learn from uploaded decks (paths from /api/upload); saved, active
    POST /api/company/save     {profile, active?}   edits from the form
    POST /api/company/activate {id | null}          the profile new decks use (null: the Meshpool look)
    POST /api/company/delete   {id}
    POST /api/company/style    {name | null}        the style pack (engines/forge/styles.py) new decks use when no
                                                    company look is active; stored as "style" in the brand index
    GET  /api/company/skill?id=            the company skill of a profile (counts, colours, slide types, notes)
    POST /api/company/skill    {id}                 rebuild it from the stored master
    POST /api/company/skill/ask {id, kind, key|spec} one keyed lookup: slide_type, layout, part, chart, icon, library, plan
    POST /api/company/logo?id=&name=  <image bytes>
    POST /api/company/sample   {id}                 a three-slide sample deck in the look, no model call
    POST /api/company/sample-path {id}              where the sample deck is (the page opens it in its own viewer)

The server routes every /api/company path here after its token check; handle() returns (status, payload).
"""
from __future__ import annotations

import base64
import re
from pathlib import Path
from urllib.parse import parse_qs, unquote

SAMPLES = "company-sample"                     # runs/<SAMPLES>/out/, served by the /files route


def _view(p: dict) -> dict:
    """A profile for the browser: the logo inlined (it is small), no server paths."""
    out = {k: v for k, v in p.items() if k not in ("logo", "template", "rules_text", "skill")}
    out["skill_summary"] = _skill_summary(p)
    out["has_master"] = bool(p.get("template") and Path(p["template"]).exists())
    logo = p.get("logo")
    if logo and Path(logo).exists() and Path(logo).stat().st_size < 3_000_000:
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif"}.get(Path(logo).suffix.lower(),
                                                                                    "image/png")
        out["logo_data"] = f"data:{mime};base64," + base64.b64encode(Path(logo).read_bytes()).decode()
    return out


def _skill_summary(p: dict) -> dict | None:
    from engines.forge import company_skill as CS
    sk = CS.for_profile(p)
    return sk.summary() if sk else None


def state() -> dict:
    from engines.forge import brand as B
    ps = B.profiles()
    from engines.forge import styles as ST
    style = B._index().get("style")
    return {"active": ps["active"], "profiles": [_view(p) for p in ps["profiles"]],
            "styles": ST.listing(), "style": style if style in ST.names() else None,
            "roles": [{"key": k, "label": lb, "use": use} for k, lb, use in B.ROLES]}


def _uploads_only(paths: list) -> list[str]:
    """Learn only from files the app's upload route wrote (runs/_uploads), never from an arbitrary path."""
    from meshpool_harness.ui import server as S
    base = S.UPLOADS.resolve()
    out = []
    for p in paths or []:
        rp = Path(str(p)).resolve()
        if base in rp.parents and rp.is_file():
            out.append(str(rp))
    if not out:
        raise ValueError("Upload the decks first.")
    return out


def _sample_dir() -> Path:
    from meshpool_harness.ui import server as S
    d = S.RUNS / SAMPLES / "out"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sample_path(prof: dict) -> Path:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", prof.get("name") or "company").strip("-")[:40] or "company"
    return _sample_dir() / f"{slug}-sample-deck.pptx"


def handle(method: str, u, body: bytes) -> tuple[int, dict]:
    import json
    from engines.forge import brand as B
    path = u.path.rstrip("/")
    if method == "GET":
        if path == "/api/company":
            return 200, state()
        if path == "/api/company/skill":
            return _skill_get(parse_qs(u.query).get("id", [""])[0])
        return 404, {"error": "Not found."}
    data = {}
    if path != "/api/company/logo" and body:
        data = json.loads(body.decode("utf-8"))
    if path == "/api/company/skill":
        return _skill_rebuild(str(data.get("id") or ""))
    if path == "/api/company/skill/ask":
        return _skill_ask(data)
    if path == "/api/company/learn":
        prof = B.learn(_uploads_only(data.get("paths")), name=(data.get("name") or None))
        prof = B.save(prof, activate=True)                # just learned: new decks use it (one click to undo)
        return 200, {**state(), "learned": prof["id"]}
    if path == "/api/company/save":
        got = data.get("profile") or {}
        old = B.get(got.get("id", "")) if got.get("id") else None
        if got.get("id") and not old:
            raise ValueError("That company profile no longer exists.")
        prof = dict(old or {"logo": None, "template": None, "template_mode": "forge"})
        for k in ("name", "footer", "colors", "fonts", "template_mode"):
            if k in got:
                prof[k] = got[k]
        if got.get("remove_logo"):
            prof["logo"], prof["logo_on_master"] = None, False
        prof = B.save(prof, activate=data.get("active"))
        return 200, {**state(), "saved": prof["id"]}
    if path == "/api/company/activate":
        ix = B._index()
        pid = data.get("id")
        if pid and pid not in ix.get("profiles", {}):
            raise ValueError("That company profile no longer exists.")
        ix["active"] = pid or None
        B._write_index(ix)
        return 200, state()
    if path == "/api/company/style":
        from engines.forge import styles as ST
        name = data.get("name") or None
        if name and name not in ST.names():
            raise ValueError(f"Unknown style. Choose one of: {', '.join(ST.names())}.")
        ix = B._index()
        if name:
            ix["style"] = name
        else:
            ix.pop("style", None)
        B._write_index(ix)
        return 200, state()
    if path == "/api/company/delete":
        B.delete(str(data.get("id") or ""))
        return 200, state()
    if path == "/api/company/logo":
        q = parse_qs(u.query)
        B.set_logo(q.get("id", [""])[0], unquote(q.get("name", ["logo.png"])[0]), body)
        return 200, state()
    if path in ("/api/company/sample", "/api/company/sample-path"):
        prof = B.get(str(data.get("id") or ""))
        if not prof:
            raise ValueError("Save the company first.")
        out = _sample_path(prof)
        if path == "/api/company/sample-path":
            if not out.exists():
                raise ValueError("Build the sample deck first.")
            from meshpool_harness.ui import server as S        # the page opens it in its own viewer
            runs = S.RUNS.resolve()
            return 200, {"ok": True, "root": str(runs), "path": out.resolve().relative_to(runs).as_posix()}
        from meshpool_harness.ui import server as S
        res = B.sample_deck(prof, str(out))
        return 200, {"ok": True, "file": out.name, "errors": res.get("errors") or [],
                     "url": f"/files/{SAMPLES}/{out.name}?t={S.TOKEN}"}
    return 404, {"error": "Not found."}


# ------------------------------------------------------------------ the company skill
def _profile(pid: str) -> dict:
    from engines.forge import brand as B
    prof = B.get(pid) if pid else (B.active())
    if not prof:
        raise ValueError("Add the company master first.")
    return prof


def _skill_get(pid: str) -> tuple[int, dict]:
    from engines.forge import company_skill as CS
    prof = _profile(pid)
    sk = CS.for_profile(prof)
    if not sk:
        return 200, {"id": prof["id"], "built": False}
    return 200, {"id": prof["id"], "built": True, **sk.summary()}


def _skill_rebuild(pid: str) -> tuple[int, dict]:
    from engines.forge import brand as B
    from engines.forge import company_skill as CS
    prof = _profile(pid)
    if prof.get("template") and not Path(prof["template"]).exists():
        raise ValueError("The stored master is missing; add the company master again.")
    ix_active = B._index().get("active")
    prof = B.save(CS.build_for_profile(prof), activate=(ix_active == prof["id"]) or None)
    return 200, {"id": prof["id"], "built": True, **CS.for_profile(prof).summary()}


_ASK = {"slide_type": "slide_type", "layout": "layout", "part": "part", "chart": "chart", "library": "library"}


def _skill_ask(data: dict) -> tuple[int, dict]:
    from engines.forge import company_skill as CS
    sk = CS.for_profile(_profile(str(data.get("id") or "")))
    if not sk:
        raise ValueError("The company skill is not built yet.")
    kind, key = str(data.get("kind") or ""), data.get("key")
    rtl = bool(data.get("rtl"))
    if kind == "plan":
        return 200, {"answer": sk.plan(dict(data.get("spec") or {}), rtl)}
    if kind == "icon":
        return 200, {"answer": sk.icon(str(key or ""))}
    if kind == "layout":
        return 200, {"answer": sk.layout(key, rtl)}
    if kind in _ASK:
        return 200, {"answer": getattr(sk, _ASK[kind])(key)}
    raise ValueError("Ask for one of: plan, icon, layout, slide_type, part, chart, library.")
