"""Brand and copy rules for text people read. Extend SCOPE with more paths or globs (for example "README.md": for
markdown, the whole file is checked instead of string literals)."""
import re
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
ROOT = Path(__file__).resolve().parents[2]

SCOPE_JS = [UI / "*.js", UI / "index.html"]           # string literals are checked
SCOPE_TEXT = [ROOT / "README.md"]                                      # whole files are checked, e.g. ROOT / "README.md"

# Capital-M Meshpool that must stay: on-disk names and download files. Matched inside the literal.
ALLOW_BRAND = ("Meshpool.dmg", "Meshpool.exe", "Meshpool.app", "Meshpool.ico", "Meshpool Projects", "Meshpool outputs",
               "X-Meshpool", "Meshpool-")           # old folder names, file names and the header name: identifiers, not display text
# Real acronyms, file types and key names. Four or more capital letters.
ALLOW_CAPS = {"HTTP", "HTTPS", "JSON", "HTML", "UUID", "ASCII", "JPEG", "HEIC", "SVGZ", "CSV", "DOCX", "XLSX", "PPTX",
              "ESCAPE", "ENTER", "TAB", "GIF", "SQL", "YAML", "TOML", "HOME", "MESHPOOL", "OPENAI", "AZURE", "PATH",
              "POST", "HEAD", "DELETE", "PATCH", "GET", "UTF", "WEBM", "ISO", "TODO", "NOTE", "OFF",
              "SKILL", "README",            # file names SKILL.md and README
              "INPUT", "TEXTAREA",          # DOM tag names compared in code
              "NULL", "TRUE", "FALSE",      # the editor's list of language keywords to colour
              "YYYY"}                       # the date format the memory page asks for
# __MESHPOOL_TOKEN__ style placeholders in index.html and settings key names (MH_X, MESHPOOL_X) are identifiers.
IDENT = re.compile(r"__[A-Z_]+__|\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b")


def literals(src: str) -> list[str]:
    """Text of strings in quotes and template literals (the code inside ${...} is dropped, its own strings are kept).
    Comments and regex literals are skipped."""
    out: list[str] = []
    n = len(src)

    def code(i: int, stop_at_brace: bool) -> int:
        depth, prev = 0, ""
        while i < n:
            c = src[i]
            if c == "/" and src[i + 1:i + 2] == "/":
                j = src.find("\n", i); i = n if j < 0 else j
            elif c == "/" and src[i + 1:i + 2] == "*":
                j = src.find("*/", i + 2); i = n if j < 0 else j + 2
            elif c == "/" and (prev == "" or prev in "(,=:[!&|?{};+-*%<>~^" or src[:i].rstrip().endswith("return")):
                j, cls = i + 1, False
                while j < n and (cls or src[j] != "/") and src[j] != "\n":
                    cls = (src[j] == "[") or (cls and src[j] != "]")
                    j += 2 if src[j] == "\\" else 1
                i, prev = j + 1, ")"
            elif c in "\"'":
                j, buf = i + 1, []
                while j < n and src[j] != c and src[j] != "\n":
                    buf.append(src[j:j + 2] if src[j] == "\\" else src[j]); j += 2 if src[j] == "\\" else 1
                out.append("".join(buf)); i, prev = j + 1, ")"
            elif c == "`":
                i = template(i + 1); prev = ")"
            else:
                if c == "{":
                    depth += 1
                elif c == "}":
                    if stop_at_brace and depth == 0:
                        return i + 1
                    depth -= 1
                if not c.isspace():
                    prev = c
                i += 1
        return i

    def template(i: int) -> int:
        buf = []
        while i < n and src[i] != "`":
            if src[i] == "\\":
                buf.append(src[i:i + 2]); i += 2
            elif src[i] == "$" and src[i + 1:i + 2] == "{":
                buf.append(" "); i = code(i + 2, True)
            else:
                buf.append(src[i]); i += 1
        out.append("".join(buf))
        return i + 1

    code(0, False)
    return out


def html_text(src: str) -> list[str]:
    src = re.sub(r"<!--.*?-->", "", src, flags=re.S)
    parts = re.findall(r">([^<]+)<", src) + re.findall(r'(?:title|alt|placeholder|aria-label)="([^"]*)"', src)
    for m in re.findall(r"<script[^>]*>(.*?)</script>", src, flags=re.S):
        parts += literals(m)
    return parts


def texts(path: Path) -> list[str]:
    s = path.read_text(encoding="utf-8")
    return html_text(s) if path.suffix == ".html" else literals(s)


def problems(text: str) -> list[str]:
    bad = []
    t = text
    for a in ALLOW_BRAND:
        t = t.replace(a, "")
    if "Meshpool" in t:
        bad.append("capital-M Meshpool")
    if "—" in text:
        bad.append("em dash")
    if re.search(r"\d+\s*%[^.\n]{0,25}\b(below|cheaper|discount|off)\b|\b(below|cheaper|discount|off)\b[^.\n]{0,25}\d+\s*%",
                 text, re.I) or re.search(r"\d+\s*(to|-)\s*\d+\s*%\s*(below|cheaper|off)", text, re.I):
        bad.append("hard-coded discount")
    plain = IDENT.sub(" ", re.sub(r"https?://\S+|\$\{[^}]*\}|\\[nrt]", " ", text))
    for w in re.findall(r"\b[A-Z]{4,}\b", plain):
        if w not in ALLOW_CAPS:
            bad.append(f"all caps word {w}")
    return bad


def _files():
    import glob
    out = []
    for g in SCOPE_JS:
        out += sorted(Path(p) for p in glob.glob(str(g)))
    return out


def test_copy_rules_in_ui_strings():
    found = []
    for f in _files():
        for t in texts(f):
            for p in problems(t):
                found.append(f"{f.name}: {p}: {t[:90]!r}")
    assert not found, "\n".join(found[:40])


def test_copy_rules_in_text_files():
    import glob
    found = []
    for g in SCOPE_TEXT:
        for p in sorted(glob.glob(str(g))):
            for line in Path(p).read_text(encoding="utf-8").splitlines():
                # link targets, attributes and code are paths and names, not prose
                prose = re.sub(r"\]\([^)]*\)", "] ", line)
                prose = re.sub(r"\[[^\]\s]+\]|\b(?:href|src|alt)=\"[^\"]*\"|`[^`]*`", " ", prose)
                for pr in problems(prose):
                    found.append(f"{Path(p).name}: {pr}: {line[:90]!r}")
    assert not found, "\n".join(found[:40])


def test_checker_catches_each_rule():
    assert problems("Welcome to Meshpool") == ["capital-M Meshpool"]
    assert problems("saved in Meshpool Projects") == []
    assert problems("10 to 20% below list") == ["hard-coded discount"]
    assert problems("a — b") == ["em dash"]
    assert problems("This is LOUD") == ["all caps word LOUD"]
    assert problems("Press ESCAPE, send JSON") == []
    assert sorted(literals('a("x Meshpool") // "Meshpool"\n/* "Meshpool" */ b(`y ${z("q")}`, /"/.test(s))')) == ["q", "x Meshpool", "y  "]
