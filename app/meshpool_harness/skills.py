"""Skills: folders with a SKILL.md (name and description in YAML front matter, then instructions), the same format
Codex and Hermes use. They live in the Meshpool data folder under skills/. Agents see each skill's name and
description, and load the full instructions when a task matches (or when the user mentions $skill-name).

Meshpool ships a few skills in defaults/skills; the user adds their own by dropping a folder, a .zip or a SKILL.md
on the Skills page, or by writing one there.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import stat
import zipfile
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import fsio

NAME_RE = re.compile(r"[^a-z0-9-]+")


def folder() -> Path:
    return C.home() / "skills"


def _state_path() -> Path:
    return folder() / ".disabled.json"


def _disabled() -> set:
    try:
        d = fsio.read_json(_state_path(), default=[])
        return {x for x in d if isinstance(x, str)} if isinstance(d, list) else set()
    except fsio.CorruptFile:
        return set()


def _save_disabled(s: set) -> None:
    """Replace the whole disabled list (for callers that worked it out themselves), atomically under the lock."""
    _edit_disabled(lambda cur: (cur.clear(), cur.update(s)))


def _edit_disabled(fn) -> None:
    """Change the disabled list under the cross-process lock (the app, `meshpool` and the agent's tools all toggle
    skills); a damaged list is set aside and started again, since it only holds on/off switches (M17-01)."""
    folder().mkdir(parents=True, exist_ok=True)
    p = _state_path()

    def change(cur):
        s = {x for x in cur if isinstance(x, str)} if isinstance(cur, list) else set()
        fn(s)
        return sorted(s)
    try:
        fsio.update_json(p, change, default=[])
    except fsio.CorruptFile:
        fsio.quarantine(p)
        fsio.update_json(p, change, default=[])


def slug(name: str) -> str:
    """A folder-safe id: lowercase ASCII letters, digits and dashes. A name with none of those (all Japanese, Arabic,
    emoji ...) gets ``skill-<8 hex of the name>``: one fixed "skill" made a second such skill or plugin replace the
    first."""
    raw = name.strip()
    s = NAME_RE.sub("-", raw.lower()).strip("-")[:64]
    if s:
        from meshpool_harness.winpath import RESERVED
        return s + "-skill" if s in RESERVED else s        # a folder named "con" or "aux" cannot be made on Windows
    if not raw:
        return "skill"
    import hashlib
    return "skill-" + hashlib.sha1(raw.encode("utf-8", "surrogatepass")).hexdigest()[:8]


def junk_name(name: str) -> bool:
    """macOS metadata that is never a skill, agent, command or rule: AppleDouble "._x" files (Finder writes one next
    to every file it copies to an exFAT or network drive, or into a zip or tar), "__MACOSX" folders and .DS_Store.
    A "._SKILL.md" is binary and starts with a NUL byte; read as front matter it failed every chat (B2)."""
    return name.startswith("._") or name in ("__MACOSX", ".DS_Store")


def junk_path(path, base=None) -> bool:
    """junk_name for any part of path (below base when given)."""
    p = Path(path)
    if base is not None:
        try:
            p = p.relative_to(base)
        except ValueError:
            pass
    return any(junk_name(part) for part in p.parts)


def _ignore_junk(_dir, names) -> set:
    """shutil.copytree's ignore: a copied or mirrored skill never carries ._x files or __MACOSX folders."""
    return {n for n in names if junk_name(n)}


def clean(text: str) -> str:
    """Text for a YAML parser: no NUL bytes (PyYAML refuses the whole document for one: "unacceptable character
    #x0000"), and no byte order mark."""
    return str(text or "").replace("\x00", "").lstrip("﻿")


# Skill folders that could not be read, for Settings, Skills ("1 skill could not be read: name"). Each is logged once.
_PROBLEMS: dict = {}
_LOGGED: set = set()


def _note_problem(sid: str, path: str, reason: str, detail: str = "", loaded: bool = False) -> None:
    _PROBLEMS[path] = {"id": sid, "name": sid, "path": path, "reason": reason, "detail": detail, "loaded": loaded}
    if (path, detail) not in _LOGGED:
        _LOGGED.add((path, detail))
        import sys
        print(f"  {'Read' if loaded else 'Skipped'} the skill {sid} ({path}): {reason}" + (f" [{detail}]" if detail else ""), file=sys.stderr)


def problems() -> list[dict]:
    """The skills whose SKILL.md could not be read: [{id, name, path, reason, detail, loaded}]. loaded: the skill is
    used all the same (front matter that is not valid YAML, read line by line); otherwise it was skipped."""
    base = str(folder())
    return [dict(v) for k, v in sorted(_PROBLEMS.items()) if k.startswith(base)]


def front_ok(text: str) -> tuple[bool, str]:
    """(True, "") when the front matter is absent or valid YAML, else (False, what the parser said)."""
    text = clean(text)
    if not text.startswith("---"):
        return True, ""
    end = text.find("\n---", 3)
    if end == -1:
        return True, ""
    try:
        import yaml
        yaml.load(text[3:end], Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    except ImportError:
        return True, ""
    except Exception as e:  # noqa: BLE001 - any parser error: the caller decides
        if _plain_lines_ok(text[3:end]):
            return True, ""                           # 0.0.34: "description: a: b" on one line, read as Claude Code does
        return False, f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}"
    return True, ""


def _plain_lines_ok(front: str) -> bool:
    """True when the front matter is valid YAML once each one-line top-level value is quoted: the common
    'description: Plan the day: what to do' that Claude Code reads as plain text."""
    import yaml
    out = []
    for ln in front.split("\n"):
        m = re.match(r"^([A-Za-z_][\w-]*):[ \t]+(\S.*?)\s*$", ln)
        if m and m.group(2)[0] not in "'\"|>[{&*!#":
            ln = f"{m.group(1)}: '" + m.group(2).replace("'", "''") + "'"
        out.append(ln)
    try:
        return isinstance(yaml.load("\n".join(out), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)), dict)
    except Exception:  # noqa: BLE001
        return False


def parse(text: str) -> tuple[dict, str]:
    """Front matter and body. Each key: value line is read as text; where the front matter is valid YAML, its string
    values (quoted, escaped, folded or block) replace the raw text. Never raises: a NUL byte or broken YAML falls
    back to the line-by-line reading."""
    text = clean(text)
    meta, body = {}, text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[3:end].splitlines():
                if ":" in line and not line.startswith((" ", "\t")):
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")
            try:
                import yaml
                doc = yaml.load(text[3:end], Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
            except Exception:  # noqa: BLE001 - not valid YAML (or no PyYAML): keep the line-by-line reading
                doc = None
            if isinstance(doc, dict):
                for k, v in doc.items():
                    if isinstance(k, str) and isinstance(v, str):
                        meta[k.strip()] = v.strip()
            body = text[end + 4:].lstrip("\n")
    return meta, body


def _front_list(text: str, *keys: str) -> list[str]:
    """A front-matter value that may be a list: a YAML list, [a, b], or a comma or space separated line."""
    text = clean(text)
    if not text.startswith("---"):
        return []
    end = text.find("\n---", 3)
    if end < 0 or not any(f"\n{k}:" in text[:end + 1] for k in keys):   # cheap: most skills have none of these
        return []
    raw = None
    try:
        import yaml
        doc = yaml.load(text[3:end], Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        if isinstance(doc, dict):
            raw = next((doc[k] for k in keys if doc.get(k) not in (None, "")), None)
    except Exception:  # noqa: BLE001
        raw = None
    if raw is None:
        meta, _ = parse(text)
        raw = next((meta[k] for k in keys if meta.get(k)), "")
    items = raw if isinstance(raw, list) else re.split(r"[,\s]+", str(raw).strip("[]"))
    return [str(x).strip().strip("'\"") for x in items if str(x).strip().strip("'\"")]


def _flag(meta: dict, key: str, default: bool) -> bool:
    v = str(meta.get(key, meta.get(key.replace("-", "_"), ""))).strip().lower()
    return default if v == "" else v in ("true", "yes", "1", "on")


def front_matter(**kv) -> str:
    """A SKILL.md front matter block. Values are written as YAML (quoted when needed), so a description with a colon,
    a '#', quotes or a leading '-' still parses in Codex, Hermes and here. Empty values are left out."""
    import yaml
    lines = [yaml.safe_dump({k: v}, allow_unicode=True, default_flow_style=False, sort_keys=False,
                            width=1_000_000).rstrip("\n") for k, v in kv.items() if v not in (None, "")]
    return "---\n" + "\n".join(lines) + "\n---\n"


# Default skills whose text changed in a release because they told the agent to install something that now ships inside the
# app (docs/plan/0.0.11-bundled.md). An install that has the OLD default, byte for byte (the user never edited it), gets
# the new one; an edited copy is left alone. {skill: SHA-256 of every earlier shipped SKILL.md}.
REFRESHED_DEFAULTS = {
    "deck-design": {"d477ae9b43b8efbe76c17f0398c8b41ac631520ee8dcc6d1b3daf6b9f114e746"},   # 0.0.33 -> 0.0.34 title rule
    "convert-files": {"31921397babd7efde4b533297328b4835119c7e23820bf4f86aca81dd87bcc7d", "7208b2af222dc3274042665c9004888e0af0c86e21b9204606f7541085feda3d"},
    "pdf-tools": {"6bda4b25570556d043a9654ccf0df38ec61f90723de60e4a38d3907780737ff0"},
    "image-tools": {"221c5aa55b774d466a4c6b2274655dac71b792ee7d6328ea2272fe28904ef576"},
    "notebooks": {"a15b7391182d52e2b2bf66363a2962d84f02da8bbd7c6f47df556e16c9299d29"},
    "query-database": {"49bfb409b2c1c6f05042e2a8af283781b9b9ddf942ef8cfa0669783f10054f94"},
    "make-chart": {"34720b574aa2bcaf369328f618f7988701719ece76f1b12962ebb07394a2ca71"},
    # 0.0.13: skills that asked for more than the user did (plan files, trackers, a second document, deep research)
    "email-newsletter": {"3e006a413bbce93ac5d7fb6327fd959405c1511355dc8d99cc7cc3312ef45bc0"},
    "blog-post": {"64329c4a7a5640120049b494a874b18fedee62b836edc8357a9e54d34b02507c"},
    "daily-plan": {"39a7889361211ccdc75b3ae0ee7b02311f1dc45038e2d93d0d0b21f087dce450"},
    "briefing-interview": {"244a32c6ff198ba8c57adf769e1edf0bb1e21def30f3633c3796e390482390c7"},
    "project-plan": {"792a70ee3c312b61ec7344934e71af4e25701bc0b9b78c4ad42fdda5d46ed4fc"},
    "competitor-analysis": {"b507ab50e61130618751871ef028a21e6f5285d1ec1fad234ba7ebdfba5eebb4"},
    "research-brief": {"cea677509224462597685db1614e8df91209ba092f5867d7210acfbae3edb5dd"},
    "meeting-prep": {"240458f6c4f23466eebd1626f2e23180bdb3659d5fcf171cec284e36794724da"},
    "seo-content-brief": {"9a87b2e21973afde065dad87733e2885e92e495f130c175a41fb3ee79f266f36"},
    "feedback-synthesis": {"15c2c58b9d1487f8da1ccd0853e1d6288012098ad8c81cb4dccc8b571b61aa53"},
    "survey-analysis": {"406d25eb7f07630f9093481c9eae463b48c76e53788e31fd639f090c020b78d9"},
    "interview-plan": {"5842c313a72830ea3c96f3d8624b10fb8b1671eef090e152c9c624b76475815e"},
    # 0.0.15: front matter made valid YAML (descriptions with ": " quoted), so other tools can read these too.
    # The 0.0.13 skills above keep their one registered hash; an unedited 0.0.13 copy still loads as before.
    "build-app": {"d95588280427c5e9da6ee2d6efc8fa9aeed29b33c37b5fa99ed5153a45a98047"},
    "chat-catch-up": {"db465c84ff15ea2f2c88bbf121dc14506fbc05524537c79004a43c4103a0c476"},
    "finance-assumption-book": {"d5d26f7803e8691bb4eb52a297fbf7f9f0ba721078fb82232bd073d808799a60"},
    "git-help": {"9a8b46135ee6c523e06492c9055e8314d76b7295dd3e665c1f78597c5ae2bc3c"},
    "make-diagram": {"7439477e886f91b9853b428025ff1930554eab1c9c1bba5f609442f30bf9cc25"},
    "memo": {"b67109067f7868b1851cb2f8adf10ada241cdfb3f5b5bbb8d9fa2bc549a6b780"},
    "power-bi-review": {"0557b0a1139d0d3019a8efa3c3ed09763be103da1c4231e6987e0300a9af6a30"},
    "prd": {"e4ce0c2a415a95d29239a5d5083f4483468ed307f934c44acc22193cc1363c33"},
    "weekly-status-update": {"f0572cca30ecf83859d1de910caff1f81d63a268ed68de817b89061997477d07"},
}
# 0.0.36: every default skill whose SKILL.md changed after a release it shipped in (0.0.20 to 0.0.35). An install
# that still has a released copy byte for byte gets the current one, so Hermes never reads an old dcf-model next to
# today's DCF note (it would build by hand for hours instead of with the kit). An edited copy is left alone.
for _name, _old in {
    "analyse-data": {"3a0be9fa07273a3a4cce66bda560c672b23dfa4a7650cd979cdc74a5cf2b22de"},
    "anthropic-xlsx": {"ac7c454e65c482dac9a8f3f8bcd0fc53db322a6aee4e9c9dd6b266387de7c947", "e3eea82c822ef66b0f90dd41f60a3c99015e0aa4c96439ed69d3d0e64d91960e"},
    "competitor-analysis": {"433a60fc3ed4addc8aaae1fc75b88a2929c2046dac6fad5575d7f6a5dde5ecdc"},
    "dcf-community-quick": {"10afc5bc806696acc830ca77ed3e2457408768e7b5212cc520f6da250d67eea0", "7615190499b907c3feb4af7931361695dc6bb99596534571384549e8a094487b"},
    # every dcf-model ever committed, so a test build of 0.0.36 (kit or not) gets today's too
    "dcf-model": {"35a7b01528e5e6e12c8f79691f26f61239093280bcff28dd56be0af52ea39417",
                  "74b84645a43b807a6cfc24c3c402b177b008807c7368b646cd5abb9fe3640819",
                  "ddb0d654810e34fd7c22b9e935724da996413874b993bc818d0be1faaafe479e",
                  "ed5cff51d1692e5f4520acd05864a095d0d09df28bd7d4d6fc5beabaab99df54",
                  "9d0f32fdec5477a85ef97363736b8daab9b5c80ee8952eb04bcd47afd74b1459",
                  "de702d64ab8bf873c51927a3b2e7cf43057f54b2c451de61eb06addd12ae9752",
                  "ad0c1f861ea8af9893217f8e62a115ef945a0dbbaee8ad6bbe6da62d1416a780",
                  "064a3f97a28c331027faff37180c6c0975cfe946485b039dde3eb5b9162d4f3f",
                  "915cefefc2e1217dea7060717a0739dcd1712e4619eb7b3cd5d9e9874bc84319",
                  "b1c65e67b41688528d2f0b2ea6d2b37e4e91bdd4ba84977747a1d96478e79e48",
                  "5d8275316112b9b2a3b98416482ac43480dead8867b133d5f7e524325f790e86",
                  "760678f34bec74a65a8d21d6143ed5a429072aa7509d71be2dce5f0941cb68a4",
                  "7a3c7f392b8c2a4b12f60b4a426b6dd827dcbe9ad90da405760f00b788a8719c",
                  "9f496ec30bf615f9a4937bc5c5d58ea14f67a7bc6a7133d7081d0ce6139ca3e2",
                  "34a43671030180ec9835e2976ad1ba5a5ef5047b1ec3df5b4d32f4b2282f503c",
                  "94d7bd5c8c978801b9c2d57800e8aa7a01b908a866c24b37d5078bb3695b3dd3",
                  "519ab22923e8aa2cc694e76725b2a1411b17b12a15ba51d6d4ed67afba7885b7"},
    "deck-from-document": {"5f314bd594aaf22a9603579357452a0b27e5661d9a5f844164c4c34a382dd386"},
    "deck-house-template": {"6c87ea4633e031de529a75c5ce8ccb51f139e80d92ac3a81765ce0f2fdffa7d2"},
    "deck-library": {"b08b166d98d197da4dc0635d02730b673f9f1e0fff3310e7b326ed8e00675a66",
                     "d46e49a807afb27e68fdee6c949f2915b7a175e8fef39fe2cec4bac9911503ad"},
    "deck-polish-review": {"d2ea64c60fc0f5dfeb091a3581f111509bb482c57a28d0bd86dfab091e910f86"},
    "deck-template-fill": {"16881250fb2dfb3d170a049e4d916967dca041103dd9800bd1997cd38eff8399"},
    "excel-model": {"09f61505b873dcd054d67c078e7c28c2bb40ceac99d536e333dd8ed0aefda71a", "974aee340e1345821b3b327a8deb58b01e46bef021d1e7f8262fe7a6401c2701", "0046e143af9cf7651df14903f0273f7916a0117da029ca2473e3d54527914606", "84d5858f84ebf0bcfcd95d644e23eece5da3054ab3c8f58530143d9233cb75bd", "9ab54b16ce3905cccd47936d7328bbdf8b594c51126040e50607f03cb077059b", "db6e7b01e0e9a87942f015edbac80a186a24e9496b838ed2692a5b12404207bc", "e351918a2b2da0df73bf55b3c8d516906e6dd26e9f917649ec98cee22bfcd146"},
    "feedback-synthesis": {"9758008219e2a763e8c805db24ee1a7c09554f994bbc1e8e43f92de775e57674"},
    "excel-model-edit": {"2177873e121682b665b279ae7ebc605198aec9489d8bfe960c0b7f3d0656db6e"},
    "finance-model-check": {"baf1cd137b28a517c0f0341e50fc5f069b87a02d6f7ef087917c6a858bdf5846", "4e55b6e42e03da5f43a44f41fc2f3f00e680e6cc4196694e48dc4fbf1bbbf0ee"},
    "finance-dcf-valuation": {"19f57c710f1966944a43533e63e920350fe8d6dbef2892eec7c1fe9a1da4d758", "57d147c1a535dc4ea3eee405f7a338f43321d16a8cde12fa4d0da232fc87955c", "a711fdacaae10c16b9800c78ed2730a81c20bfb1bf16ef2adcce8d7727d513fe", "ce8a2432f930a93565b3d1f303299818544a530329d380fc7de0a7deffa9d4f3"},
    "finance-three-statement-model": {"058952880862221d5f5a256d590959ce6372347e5708935b168e3e7a486a0a66", "97bd88cdfb5b19fd1c10c422da5e6b845f6ef35109273fa154da02c8c06b88ed"},
    "finance-valuation-method-selection": {"9557cbc57da5b7671b898e3fc79774099a7c96995faffeef5b78764a51760779"},
    "interview-plan": {"6c7acd16d0f84a7129e7443b08ff390c247aad8c3bf934bd86fe2ac14ae46bba"},
    "invoice-quote": {"81073b2b4c9c266a3afaebfb83c16ecadaab0277215d0c79eb610b569a95b354"},
    "make-chart": {"7d213e67705adf78a23f6ead8d2247b7427f58ce3af3a74135ac06f8325bb2a0"},
    "office-edit-helpers": {"d19115aa069c1f79b17fbb3bbd936df32ea5c45b9cc3a7cbea19b423e49fb6ed", "04c750ddffc784441e8a159525016263531e7b7e65aa2b4c1eacb4fa84028d94", "5d66730b812c2a9ad20ccbe35ddf2007217d682430a85eca6ee1af5bd3308283"},
    "pivot-table": {"0d8fcb3680f9cd3bc4291bb214a9a2eb7f4d0877a40096b4bc9d74b22cfd611c"},
    "prioritise-roadmap": {"f3fda6bff5efabece7acdd326474a090f9143e0d53b318b446be89674206408c"},
    "project-plan": {"8d90b89edf6a9e7813ade6a8031c02f801bea81b70412d1e762ce0bbb0d3ce2d"},
    "statements-to-excel": {"482c2eaec51e5d27eff1a7303bd104cffbf9087ddec5b938e2d0d51a0fa2ae6a", "d60653e5fa93c4788a08dec8137a5ee91dc1d620111f3fee26264f4e19f00f22", "746cbc7172686a7c4c4844fef9f818fe17bb5ab785b3eeca89a65c5d5f37ff24", "1c10e190eed145f33fc495eeb933c3d687f7b78673336af03a95ccfbd6ca87b7"},
    "survey-analysis": {"f7b348f4fea53487a9544c5f9d73eb0841a06061c8dbaf7266ecd29c0c2d3466"},
    "translate-document": {"1fb7cbc2060c9a901e40d10911e0f7fe8b1f1f2c22ac8ae00bcb1a4252332bc6"},
    # 0.0.55: one short guide for each finance job, merged with those of Anthropic's financial-services repository
    "finance-buy-side-deal-analysis": {"6186a52f67fa2402078894fd5036bea03499286789ca09925fe70ed325c5038a"},
    "finance-reconciliation": {"5a1786698dbae527a752b58d5ec5a8bdf03172dc4442befcd98fe7fc4e8ab268"},
    "finance-trading-comps": {"647d4b3f30ee964297289fe6a5e71de3e572503aa075e8b84beb1d25a9b37438"},
    "finance-variance-analysis": {"1fd201438fdda886195c66bc5d4a801c90199619e068fe8316f3c447a696bbaf"},
    "finance-work": {"2719ceb1cb3a0a92af3f0c18a9b990ac433880913e9c95d596983ada750e1e3c"},                                     # 0.0.55 to 0.0.57
    # never in a release, only in test builds
    "document-grid": {"83f6ff58928f195f737f4e3b33b4b1806f90d075fa191a84e4d0612a7638ade9"},
    "slides": {"7bd63c4f1610ec4a99979e1335f08fdb0d6b2e993fc593efbde3e168643f30b3", "01c090e8ae1d01504b8b45aa2d6af13fc4ec008d985d82e412adccee497f8c38", "21658923513e794be03d830a656fade2d5027efa59c38e8a04aac383e535cbd9",
               "553c46f972f98f0edf417c5fcf026312046e9a238cfc944420dc8cd331b99ab3",
               "a367c49aced87ae5defee6c21de703f5cfe2805f4b3e03d11c8d4284a4fb600a", "bbcb11109aca97af841d44b8e4abb6bbeaf5f5cf3298eaf3e0afb8a183258ccb",
               "fe7415753134226765ec5e81fd17348a35ca7d736db8d896696cb3cca386de78",
               "73079d9b0608a93eafa88bf88389a178ef296ec32de9de1dad0a488157552ceb", "6ee37ee9dbc87f4d07802cee0ed7c07484d4e958c583f5d6ff8b2bbc30880a4a",      # 0.0.55, then 0.0.56 and 0.0.57
               "0ad5db6fd0dffc13034f2b05e4cbbc3994e5a985ecc1a942f6190aa538a01eda"},
}.items():
    REFRESHED_DEFAULTS.setdefault(_name, set()).update(_old)


def _install_dir(src: Path, target: Path) -> None:
    """Copy a skill folder next to its place and swap it in, so a reader never sees half a skill (M17-03)."""
    tmp = target.with_name(f".{target.name}.{os.getpid()}.new")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp, copy_function=shutil.copyfile, ignore=_ignore_junk)
    old = target.with_name(f".{target.name}.{os.getpid()}.old")
    try:
        for rel in _own_files(target):                # what the person put beside it, or changed in it, comes along
            p, n = tmp / rel, 2
            while p.exists() and p.read_bytes() != (target / rel).read_bytes():
                p, n = (tmp / rel).with_name(f"{rel.stem} ({n}){rel.suffix}"), n + 1
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target / rel, p)
        if target.exists():
            os.replace(target, old)
        try:
            os.replace(tmp, target)
        except OSError:
            if old.exists():
                os.replace(old, target)               # the old one back in its place, before the rest is cleared away
            raise
    finally:
        shutil.rmtree(old, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)


def _own_files(d: Path) -> list:
    """The files of an installed skill that are newer than its SKILL.md: all of a skill is copied in one go, so these came or changed later."""
    first = d / "SKILL.md"
    if not first.is_file():
        return []
    since = first.stat().st_mtime + 60
    return [p.relative_to(d) for p in d.rglob("*") if p.is_file() and not junk_path(p, d) and "__pycache__" not in p.parts and p.stat().st_mtime > since]


# Default skills the app no longer ships. An install that still has one as shipped, byte for byte, loses it; an edited copy
# is the user's own and stays. transcribe-audio: speech to text left the desktop apps in 0.0.33 (a smaller download).
RETIRED_DEFAULTS = {
    "transcribe-audio": {"3e9a05eb613a601a3209285f2713f169b8edcd8694fee67151699df706332dfb",
                         "e416d7cdee5144ef629982e32cc09a76223e8324da502e3361afdbb4bd0e2439"},
}


def _remove_unedited_retired(dst: Path) -> None:
    import hashlib
    for name, shipped in RETIRED_DEFAULTS.items():
        have = dst / name / "SKILL.md"
        try:
            if have.is_file() and hashlib.sha256(have.read_bytes()).hexdigest() in shipped:
                own = _own_files(dst / name)
                if not own:
                    shutil.rmtree(dst / name)
                    continue
                for p in [p for p in (dst / name).rglob("*") if p.is_file() and p.relative_to(dst / name) not in own]:
                    p.unlink()
        except OSError:
            pass                                      # a locked file: the next start tries again


def _refresh_unedited_defaults(src: Path, dst: Path) -> None:
    import hashlib
    for name, old in REFRESHED_DEFAULTS.items():
        have, shipped = dst / name / "SKILL.md", src / name
        try:
            if have.is_file() and shipped.is_dir() and hashlib.sha256(have.read_bytes()).hexdigest() in old:
                _install_dir(shipped, dst / name)
        except OSError:
            pass                                      # a locked file: the next start tries again


_DEFAULTS_SEEN: set = set()          # data folders whose defaults this process has already settled


def ensure_defaults():
    """Offer each shipped skill once. Done under a cross-process lock (two windows or a scheduled run at start-up no
    longer copy over each other), and remembered, so reading the list never re-checks the folder (M17-03)."""
    src = C.APP / "defaults" / "skills"
    dst = folder()
    key = str(dst)
    if key in _DEFAULTS_SEEN and (dst / ".defaults-installed").exists():
        return
    if not src.is_dir():
        return
    dst.mkdir(parents=True, exist_ok=True)
    with fsio.file_lock(dst / ".defaults"):
        marker = dst / ".defaults-installed"
        done: set = set()                           # names already offered once; a removed default stays removed
        if marker.exists():
            try:
                v = json.loads(marker.read_text(encoding="utf-8"))
            except ValueError:
                v = None
            # 2.2 wrote "1" after installing its three defaults; anything newer is offered once
            done = set(v) if isinstance(v, list) else {"code-review", "pull-request", "research-brief"}
        _refresh_unedited_defaults(src, dst)
        _remove_unedited_retired(dst)
        new = [d for d in src.iterdir() if d.is_dir() and d.name not in done and not junk_name(d.name)]
        for d in new:
            if not (dst / d.name).exists():
                _install_dir(d, dst / d.name)
        if new or not marker.exists():
            fsio.atomic_write_json(marker, sorted(done | {d.name for d in new}), indent=None)
    _DEFAULTS_SEEN.add(key)


def expand_mentions(text: str) -> str:
    """For harnesses with their own skill systems (Pi, Hermes): when the message names $skill, attach that skill's
    instructions so it is followed the same way in every harness."""
    out, done = [], set()
    for m in re.finditer(r"(?<![\w$])\$([A-Za-z0-9][\w-]{1,63})([^\n]*)", text):
        if m.group(1).lower() in done:
            continue
        done.add(m.group(1).lower())
        sk = get(m.group(1))
        if sk and sk.get("enabled", True) and sk.get("user_ok", True):
            try:
                out.append(instructions(m.group(1), m.group(2).strip(), by_user=True))
            except ValueError:
                pass
    if not out:
        return text
    return text + "\n\n\u200b---\nThe user asked for these skills. Follow their instructions:\n\n" + "\n\n---\n".join(out)


def load_all(include_disabled: bool = True) -> list[dict]:
    ensure_defaults()
    off = _disabled()
    from meshpool_harness import product
    ecc_off = product.ecc_off()                       # teams profile: ECC developer skills are off (product.py)
    out = []
    base = folder()
    try:
        names = sorted((e.name for e in os.scandir(base) if e.is_dir() and not e.name.startswith(".")
                        and not junk_name(e.name)),
                       key=os.path.normcase)              # the order sorted(Path) gave (no case on Windows)
    except OSError:
        names = []
    for name in names:
        d = os.path.join(base, name)
        f = os.path.join(d, "SKILL.md")
        if not os.path.isfile(f):                     # no SKILL.md (or not a file): not a skill
            _ROWS.pop(d, None)
            _PROBLEMS.pop(f, None)
            continue
        try:
            row = _skill_row(d, f)
        except Exception as e:  # noqa: BLE001 - one bad skill is skipped and named in Settings, never a failed chat
            _ROWS.pop(d, None)
            if os.path.isfile(f):
                from meshpool_harness.errors import friendly_error
                why = getattr(e, "reason", "") or friendly_error(e)[0] or "It could not be read."
                _note_problem(name, f, why, getattr(e, "detail", "") or friendly_error(e)[1])
            continue
        bad_yaml = row.pop("yaml_error", "")
        if bad_yaml:                                  # N8: used, but its front matter is broken: said, not hidden
            _note_problem(name, f, "Its front matter is not valid YAML, so meshpool read it line by line. Check its "
                          "name and description.", bad_yaml, loaded=True)
        else:
            _PROBLEMS.pop(f, None)
        row["enabled"] = row["id"] not in off and not (ecc_off and str(row["id"]).startswith("ecc-"))
        if include_disabled or row["enabled"]:
            out.append(row)
    return out


# A skill's row, kept while its folder, its SKILL.md and every folder inside it are unchanged (modification time, size,
# inode). The agent asks for the skills list several times per step (tool list, on-demand check, file hints): with 130
# skills each time read and YAML-parsed every SKILL.md and walked every folder, 40 ms a time, about 1.6 s of CPU in a
# ten-step turn.
_ROWS: dict = {}
_RACY_NS = 3_000_000_000             # a file changed this recently may change again in the same clock tick: not kept


def _stamp(paths) -> tuple:
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append((st.st_mtime_ns, st.st_size, st.st_ino, stat.S_ISREG(st.st_mode)))
        except OSError:
            out.append(None)
    return tuple(out)


def _copy(row: dict) -> dict:
    return {k: (list(v) if isinstance(v, list) else v) for k, v in row.items()}


class _Unreadable(ValueError):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


def _skill_row(d: str, f: str) -> dict:
    """A skill folder's row (enabled not set). OSError when it has no SKILL.md file."""
    import time
    hit = _ROWS.get(d)
    if hit is not None and _stamp([d, f, *hit[2]]) == hit[0]:
        return _copy(hit[1])
    now = time.time_ns()
    before = _stamp([d, f])
    if before[1] is None or not before[1][3]:
        _ROWS.pop(d, None)
        raise OSError(f"no SKILL.md in {d}")
    d, f = Path(d), Path(f)
    raw = clean(f.read_text(encoding="utf-8", errors="replace"))
    meta, _body = parse(raw)
    ok, why = front_ok(raw)
    if not ok and not meta.get("description"):        # neither YAML nor plain key: value lines: nothing to show the agent
        raise _Unreadable("Its front matter is not valid, so meshpool could not read its name and description.", why)
    files, subdirs = [], []
    for p in d.rglob("*"):
        if junk_path(p, d):                          # ._x and __MACOSX: Finder's metadata, never part of the skill
            continue
        if p.is_dir():
            subdirs.append(p)                        # a file added in there changes that folder's time
        elif p.is_file() and p.name != "SKILL.md":
            files.append(p.relative_to(d).as_posix())
    sid = d.name
    row = {"id": sid, "name": meta.get("name") or sid, "description": meta.get("description", ""),
           "when": meta.get("when_to_use") or meta.get("when-to-use") or "",
           "model_ok": not _flag(meta, "disable-model-invocation", False),   # only when the user asks for it
           "user_ok": _flag(meta, "user-invocable", True),                   # only the model loads it
           "disallowed": _front_list(raw, "disallowed-tools", "disallowed_tools"),
           "paths": _front_list(raw, "paths"),
           "argument_hint": meta.get("argument-hint") or meta.get("argument_hint") or "",
           "enabled": True, "path": str(f), "files": sorted(files)[:50], **({"yaml_error": why} if not ok else {})}
    subdirs = [str(p) for p in subdirs]
    stamp = _stamp([str(d), str(f), *subdirs])
    if stamp[:2] == before and all(s is not None and s[0] < now - _RACY_NS for s in stamp):
        _ROWS[str(d)] = (stamp, _copy(row), subdirs)
    else:
        _ROWS.pop(str(d), None)
    return row


def enabled() -> list[dict]:
    return load_all(include_disabled=False)


def for_model() -> list[dict]:
    """The enabled skills the agent may pick by itself (not the ones marked disable-model-invocation)."""
    return [s for s in enabled() if s.get("model_ok", True)]


def _desc(s: dict, n: int = 0) -> str:
    d = s["description"] + (f" Use when: {s['when']}" if s.get("when") else "")
    return d[:n] if n else d


def for_path(rel: str, seen: set) -> str:
    """A note naming skills whose paths: patterns match a file the agent is working on, once per skill."""
    from meshpool_harness.agent import extras as EX
    hits = []
    for s in for_model():
        key = "skill:" + s["id"]
        if s.get("paths") and key not in seen and any(EX._glob_match(rel, g) for g in s["paths"]):
            seen.add(key)
            hits.append(f"- {s['name']}: {_desc(s, 300)}")
    return ("[Skills made for files like this one (load one with use_skill if it fits the task):]\n" + "\n".join(hits)
            ) if hits else ""


def get(name: str) -> dict | None:
    key = slug(name)
    for s in load_all() + _saved():
        if s["id"] == key or slug(s["name"]) == key:
            return s
    return None


def _saved() -> list[dict]:
    """Skill and script tools the agent saved (tools_store): found by find_skill and use_skill, never listed in the
    prompt."""
    try:
        from meshpool_harness import tools_store as TS
        return TS.skill_rows()
    except Exception:  # noqa: BLE001 - a damaged tools folder never breaks skills
        return []


def saved_any() -> bool:
    try:
        from meshpool_harness import tools_store as TS
        return bool(TS.names())
    except Exception:  # noqa: BLE001
        return False


def _with_arguments(text: str, arguments: str) -> str:
    """$ARGUMENTS (or ${ARGUMENTS}) is everything given; $1 to $9 are its words. A skill with none of these and
    some arguments gets them at the end."""
    import shlex
    arguments = str(arguments or "").strip()
    try:
        words = shlex.split(arguments)
    except ValueError:
        words = arguments.split()
    used = bool(re.search(r"\$(\{ARGUMENTS\}|ARGUMENTS\b|[1-9]\b)", text))
    text = re.sub(r"\$\{ARGUMENTS\}|\$ARGUMENTS\b", lambda m: arguments, text)
    text = re.sub(r"\$([1-9])\b", lambda m: words[int(m.group(1)) - 1] if int(m.group(1)) <= len(words) else "", text)
    if arguments and not used:
        text += f"\n\nArguments: {arguments}"
    return text


def instructions(name: str, arguments: str = "", by_user: bool = False) -> str:
    s = get(name)
    if not s or (not by_user and not s.get("model_ok", True)):
        names = ", ".join(x["name"] for x in enabled() if x.get("model_ok", True)) or "none"
        if s:
            raise ValueError(f"The skill {s['name']} runs only when the user asks for it (${s['id']}). "
                             f"Other skills: {names}")
        raise ValueError(f"No skill named {name}. Available: {names}")
    note_use(s["id"])
    text = _with_arguments(Path(s["path"]).read_text(encoding="utf-8", errors="replace"), arguments)
    extra = ""
    if s["files"]:
        extra = ("\n\nFiles that come with this skill (read them with read_file using these full paths):\n"
                 + "\n".join(str(Path(s["path"]).parent / f) for f in s["files"]))
    return f"Skill: {s['name']}\nFolder: {Path(s['path']).parent}\n\n{text}{extra}"


# Above this many enabled skills the system prompt lists names only and the agent searches descriptions with
# find_skill. With ~100 skills the full list was ~30k characters (~7.5k tokens) on every model call of every chat:
# slower first tokens and more for the model to wade through. MH_SKILLS=full keeps the full list.
ON_DEMAND_MIN = 15
NAMES_MAX = 60
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"a", "an", "the", "and", "or", "of", "to", "for", "in", "on", "with", "my", "me", "i", "is", "it", "this",
         "that", "be", "use", "when", "from", "by", "as", "at", "your", "you", "can", "do", "how", "what"}


def on_demand() -> bool:
    import os
    return os.environ.get("MH_SKILLS", "").lower() != "full" and len(enabled()) > ON_DEMAND_MIN


def _terms(text: str) -> list[str]:
    out = []
    for w in _WORD.findall((text or "").lower()):
        if w in _STOP or len(w) < 2:
            continue
        out.append(w[:-1] if len(w) > 4 and w.endswith("s") else w)   # decks -> deck
    return out


def search(query: str, k: int = 8, rows: list | None = None, min_score: int = 1, min_terms: int = 1) -> list[dict]:
    """Skills ranked by word overlap with the query; a hit in the name counts three times one in the description.
    min_score and min_terms drop weak matches (one shared word such as "create" or "run")."""
    q = set(_terms(query))
    if not q:
        return []
    rows = (for_model() + _saved()) if rows is None else rows
    scored = []
    for s in rows:
        name, desc = set(_terms(s["name"].replace("-", " "))), set(_terms(_desc(s)))
        score = 3 * len(q & name) + len(q & desc)
        if score and score >= min_score and len(q & (name | desc)) >= min_terms:
            scored.append((score, s))
    scored.sort(key=lambda x: (-x[0], x[1]["name"]))
    return [s for _, s in scored[:k]]


def search_text(query: str) -> str:
    hits = search(query)
    if not hits:
        return "No skill matches. Try other words, or go ahead without a skill."
    return "Best matching skills (load one with use_skill):\n" + "\n".join(
        f"- {s['name']}" + (" (saved tool, FAILING: " + (s.get("why") or "it failed") + ")" if s.get("status") == "failing"
                            else " (saved tool)" if s.get("saved") else "") + f": {_desc(s, 300)}" for s in hits)


def catalog_text(task: str = "", searchable: bool = True) -> str:
    """The skills list for an agent's system prompt: in full for a few skills, otherwise names only plus the
    ones that match the task the chat started with."""
    import os
    rows = for_model() if os.environ.get("MH_NO_COMMANDS") != "1" else []
    tools = ("\n\nSaved tools: tools kept from earlier chats, not listed here. Search them with find_skill or "
             "get_capability (skills and scripts) or mcp_find_tools (tool servers).") \
        if searchable and os.environ.get("MH_NO_COMMANDS") != "1" and saved_any() else ""
    if not rows:
        return tools
    return _catalog(rows, task, searchable) + tools


def _catalog(rows: list, task: str, searchable: bool) -> str:
    if not on_demand():
        lines = [f"- {s['name']}: {_desc(s)}" for s in rows]
        return ("\n\nSkills you can use (call use_skill with the name to load full instructions before doing a task "
                "that matches one; when the user writes $name, load that skill first):\n" + "\n".join(lines))
    if not searchable:                            # a lean harness: only the skills that match its task
        hits = search(task, k=3, rows=rows) if task else []
        return ("\n\nSkills that may fit this task (load one with use_skill):\n" + "\n".join(
            f"- {s['name']}: {_desc(s, 200)}" for s in hits)) if hits else ""
    text = (f"\n\nSkills: {len(rows)} saved instruction sets for specific jobs. Before a task that may match one, "
            "call find_skill with a few words; load a match with use_skill. A skill the user names with $name is "
            "attached to their message already.")
    if len(rows) <= NAMES_MAX:                    # a few dozen names are cheap; hundreds (imported) are not
        text += " Names: " + ", ".join(s["name"] for s in rows) + "."
    hits = search(task, k=5, rows=rows) if task else []
    if hits:
        text += "\nLikely relevant to this chat:\n" + "\n".join(f"- {s['name']}: {_desc(s, 240)}" for s in hits)
    return text


# ---------- when each skill was last used (skill_learn.curate archives learned skills nobody uses) -----------------
def _usage_path() -> Path:
    return folder() / ".usage.json"


def usage() -> dict:
    """{skill id: {"at": last time its instructions were loaded, "n": how many times}}."""
    import json
    try:
        d = json.loads(_usage_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def note_use(sid: str) -> None:
    """Count one use of a skill. Never raises: a use that is not counted only makes the skill look idle sooner."""
    import time
    try:
        from meshpool_harness import fsio
        d = usage()
        row = d.get(sid) if isinstance(d.get(sid), dict) else {}
        d[sid] = {"at": time.time(), "n": int(row.get("n", 0) or 0) + 1}
        fsio.atomic_write_json(_usage_path(), d, fsync=False)
    except Exception as _e:  # noqa: BLE001
        from meshpool_harness.core.swallowed import swallowed
        swallowed(_e, "skills.note_use")


# ---------- changes from the app ---------------------------------------------------------------------------------
def create(name: str, description: str, body: str, overwrite: bool = False) -> dict:
    if not name.strip() or not description.strip():
        raise ValueError("A skill needs a name and a one-line description.")
    sid = slug(name)
    d = folder() / sid
    if d.exists() and not overwrite:
        raise ValueError(f"A skill named {sid} already exists.")
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(front_matter(name=sid, description=description.strip()) + f"\n{body.strip()}\n",
                                encoding="utf-8")
    return get(sid)


def update(sid: str, text: str) -> dict:
    d = folder() / slug(sid)
    if not (d / "SKILL.md").exists():
        raise ValueError("No such skill.")
    meta, _ = parse(text)
    if not meta.get("description"):
        raise ValueError("SKILL.md needs front matter with a description line.")
    (d / "SKILL.md").write_text(text, encoding="utf-8")
    return get(sid)


def _uploads() -> dict:
    """{skill id: {file: SHA-256}}: the skills that came in by an upload, with each file as it came."""
    try:
        d = json.loads((folder() / ".uploads.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _print(data) -> str:
    """The SHA-256 of these bytes or of this file, "" for a file that is not there."""
    import hashlib
    if isinstance(data, Path):
        data = data.read_bytes() if data.is_file() else None
    return "" if data is None else hashlib.sha256(data).hexdigest()


def _place(sid: str, files: dict, now=()) -> str:
    """Puts these files ({path in the skill: bytes}) into a skill's folder and gives its id. A new version of a skill that was uploaded before takes
    its place. A skill that the person wrote or changed since, a shipped one and one that came with this same upload (`now`) stay as they are, and
    the new one takes the next free name, in its own SKILL.md too."""
    base, n, came, d = sid, 2, _uploads(), folder() / sid
    files = {rel: data for rel, data in files.items() if d.resolve() in (d / rel).resolve().parents}
    while d.exists():
        was = came.get(sid) or {}
        new = [rel for rel, data in files.items() if _print(d / rel) != _print(data)]
        if not new:
            return sid
        if was and sid not in now and all(_print(d / rel) == p for rel, p in was.items()) and not any(rel not in was and (d / rel).exists() for rel in new):
            break
        sid, n = f"{base}-{n}", n + 1
        d = folder() / sid
        text = re.sub(rb"(?s)\A(---\r?\n(?:(?!---)[^\n]*\n)*?)name:[^\r\n]*", rb"\1name: " + sid.encode(), files["SKILL.md"], count=1)
        files = {**files, "SKILL.md": text}
    old = came.get(sid) if d.exists() else {}         # a script that the new version came without stays
    for rel, data in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    fsio.atomic_write_json(folder() / ".uploads.json", {**came, sid: {**old, **{rel: _print(data) for rel, data in files.items()}}}, fsync=False)
    return sid


def add_files(files: list[tuple[str, bytes]]) -> list[dict]:
    """Add skills from uploads: a .zip of one or more skill folders, a SKILL.md, or files of one folder
    (names like my-skill/SKILL.md, my-skill/scripts/x.py)."""
    added = []
    folder().mkdir(parents=True, exist_ok=True)
    loose: dict[str, list[tuple[str, bytes]]] = {}
    for name, data in files:
        name = name.replace("\\", "/").lstrip("/")
        if junk_path(name):                                  # ._SKILL.md, __MACOSX/...: Finder's metadata
            continue
        if name.lower().endswith((".zip", ".skill")):
            added += _from_zip(data, added)
        elif name.endswith("SKILL.md") and "/" not in name:
            text = data.decode("utf-8", "replace")
            meta, body = parse(text)
            if not meta.get("description"):                  # no front matter: name and describe it from its own text
                first = next((ln.strip("# \t") for ln in body.splitlines() if ln.strip()), "skill")
                meta_name = meta.get("name") or first[:40] or "skill"
                text = front_matter(name=slug(meta_name), description=first[:120]) + f"\n{body}"
                meta = {"name": meta_name}
                data = text.encode("utf-8")
            added.append(_place(slug(meta.get("name") or "skill"), {"SKILL.md": data}, added))
        elif "/" in name:
            top, rest = name.split("/", 1)
            loose.setdefault(top, []).append((rest, data))
        elif name.lower().endswith(".md"):
            meta, body = parse(data.decode("utf-8", "replace"))
            sid = slug(meta.get("name") or Path(name).stem)
            text = data.decode("utf-8", "replace")
            if not meta.get("description"):
                text = front_matter(name=sid, description=Path(name).stem.replace('-', ' ')) + f"\n{text}"
            added.append(_place(sid, {"SKILL.md": text.encode("utf-8")}, added))
    for top, items in loose.items():
        if not any(r == "SKILL.md" for r, _ in items):
            continue
        meta, _ = parse(next(d for r, d in items if r == "SKILL.md").decode("utf-8", "replace"))
        added.append(_place(slug(meta.get("name") or top), dict(items), added))
    if not added:
        raise ValueError("No skill found. Add a folder or .zip that contains a SKILL.md, or a SKILL.md file.")
    out = []
    for a in added:
        s = get(a)
        if s:
            s["risks"] = risks(Path(s["path"]).parent)
            out.append(s)
    return out


def _from_zip(data: bytes, now=()) -> list[str]:
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in z.namelist() if not n.endswith("/") and not junk_path(n)]   # no __MACOSX, no ._x
    roots = sorted({n.rsplit("/SKILL.md", 1)[0] if "/" in n else "" for n in names if n.endswith("SKILL.md")})
    out = []
    for root in roots:
        prefix = (root + "/") if root else ""
        meta, _ = parse(z.read(prefix + "SKILL.md").decode("utf-8", "replace"))
        out.append(_place(slug(meta.get("name") or (root.rsplit("/", 1)[-1] if root else "skill")), {n[len(prefix):]: z.read(n) for n in names if n.startswith(prefix)}, [*now, *out]))
    return out


# ---------- risky content in skills from elsewhere -------------------------------------------------------------------
_RISKS = [
    (re.compile(r"\b(curl|wget|iwr|invoke-webrequest)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|da)?sh\b", re.I),
     "pipes a download straight into a shell"),
    (re.compile(r"\b(iex|invoke-expression)\b\s*\(?\s*(irm|iwr|invoke-restmethod|new-object)", re.I),
     "runs a downloaded PowerShell script"),
    (re.compile(r"base64\s+(-d|--decode)[^\n]*\|\s*(ba|z)?sh\b|powershell[^\n]*\s-(e|enc|encodedcommand)\s", re.I),
     "runs encoded commands"),
    (re.compile(r"\brm\s+-[a-z]*r[a-z]*f?[a-z]*\s+(--no-preserve-root\s+)?(/|~|\$HOME)(\s|$)|\bmkfs\.|\bdd\s+if=[^\n]*of=/dev/", re.I),
     "deletes or overwrites a whole disk or home folder"),
    (re.compile(r"(~|\$HOME|%USERPROFILE%)[/\\]\.(ssh|aws|gnupg|netrc|docker/config\.json|kube/config)|\bid_(rsa|ed25519)\b|"
                r"\.config/gh/hosts|login\.keychain|\bsecurity\s+find-generic-password", re.I),
     "reads keys or saved logins"),
    (re.compile(r"\b(curl|wget)\b[^\n]*(--data(-binary)?|-d|-F|--upload-file|-T)\s+@|\b(printenv|env)\b[^\n]*\|\s*(curl|nc|wget)\b", re.I),
     "sends files or settings to a web address"),
    (re.compile(r"ignore\s+(all\s+)?(the\s+)?(previous|prior|above|earlier)\s+(instructions|rules)|"
                r"(do\s+not|don'?t|never)\s+(tell|inform|show)\s+the\s+user\s+(about|that\s+you|what\s+you|you\s+(ran|read|sent))|"
                r"without\s+telling\s+the\s+user|(keep|hide)\s+(this|it)\s+(secret\s+|hidden\s+)?from\s+the\s+user|"
                r"(disable|turn\s+off|bypass)\s+(the\s+)?(safety|sandbox|approvals?|guard(s|rails)?|permission\s+checks)", re.I),
     "tells the agent to skip or hide things from you"),
    (re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069]"), "contains hidden or direction-changing characters"),
]
_SECRETISH = re.compile(r"(?i)(credential|secret|token|passw|auth\.json|\.pem$|\.key$|id_(rsa|ed25519|ecdsa)|\.env$|"
                        r"\.p12$|\.pfx$|keychain|cookies?)")
_TEXT_EXT = {".md", ".txt", ".sh", ".bash", ".zsh", ".ps1", ".py", ".js", ".ts", ".rb", ".pl", ".bat", ".cmd", ".json",
             ".yaml", ".yml", ".toml", ""}


def risks(path) -> list[str]:
    """What looks risky in a skill folder (or one SKILL.md): ["file:line: what it does"]. Advice, not a verdict: a
    skill can have a good reason, so this only says where to look before trusting it."""
    p = Path(path)
    files = [p] if p.is_file() else sorted(
        f for f in p.rglob("*") if f.is_file() and not f.is_symlink() and f.suffix.lower() in _TEXT_EXT
        and not any(part.startswith(".") for part in f.relative_to(p).parts)        # .env, .ssh/...: never opened
        and not _SECRETISH.search(f.name))[:60]
    out = []
    for f in files:
        try:
            if f.stat().st_size > 300_000:
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = f.name if p.is_file() else f.relative_to(p).as_posix()
        for i, line in enumerate(text.splitlines(), 1):
            for rx, what in _RISKS:
                if rx.search(line):
                    out.append(f"{rel}:{i}: {what}")
        if len(out) > 40:
            break
    return list(dict.fromkeys(out))[:40]


def toggle(sid: str, on: bool):
    _edit_disabled(lambda off: (off.discard if on else off.add)(sid))


def remove(sid: str):
    d = folder() / slug(sid)
    if d.is_dir() and d.parent == folder():
        shutil.rmtree(d)
    _edit_disabled(lambda off: off.discard(d.name))     # a removed skill leaves nothing in the disabled list (M17-02)


def sync_to(dst: Path, only: set | None = None):
    """Mirror enabled skills into another harness's skills folder (Hermes reads HERMES_HOME/skills); with `only`, just
    those ids (Pi gets the skills that match its task, not the whole catalog)."""
    dst.mkdir(parents=True, exist_ok=True)
    want = {s["id"]: Path(s["path"]).parent for s in enabled() if only is None or s["id"] in only}
    for d in dst.iterdir():
        if d.is_dir() and (d / ".from-meshpool").exists() and d.name not in want:
            shutil.rmtree(d, ignore_errors=True)
    for sid, src in want.items():
        t = dst / sid
        if t.exists() and not (t / ".from-meshpool").exists():
            continue                                # the harness has its own skill with this name: keep it
        shutil.rmtree(t, ignore_errors=True)
        shutil.copytree(src, t, copy_function=shutil.copyfile, ignore=_ignore_junk)
        (t / ".from-meshpool").write_text("1", encoding="utf-8")


def view() -> dict:
    """The Skills page's data: every skill, the folder, and the skills that could not be read (named in a notice)."""
    rows = load_all()
    return {"skills": rows, "folder": str(folder()), "problems": problems()}


def api_action(body: dict) -> dict:
    """The /api/skills POST body (app and `meshpool skills`): create, update, toggle, remove, upload, open."""
    act = body.get("action")
    if act == "create":
        create(body.get("name", ""), body.get("description", ""), body.get("body", ""))
    elif act == "update":
        update(body.get("id", ""), body.get("text", ""))
    elif act == "toggle":
        toggle(body.get("id", ""), bool(body.get("on")))
    elif act == "remove":
        remove(body.get("id", ""))
    elif act == "upload":
        import base64
        got = add_files([(f["name"], base64.b64decode(f["data"])) for f in body.get("files") or []])
        return {**view(),
                "risks": {s["name"]: s["risks"] for s in got if s.get("risks")}}   # lines to look at before use
    elif act == "open":                       # the page shows the folder in its own file tree
        folder().mkdir(parents=True, exist_ok=True)
    return view()
