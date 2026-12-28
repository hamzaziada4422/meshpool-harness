"""The sign-in path speaks the chosen language: first run, the banner on the home page, the account page, the progress
and error lines, and what the server says about a sign-in. In 0.0.47 to 0.0.51 those texts were English in the code, so
an Arabic first run opened with "Sign in to meshpool"."""
from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest

from meshpool_harness.core import errtext as ET
from meshpool_harness.core import meshpool_signin as MS
from meshpool_harness.ui import server as SV

UI = Path(SV.__file__).parent
STR = {lang: json.loads((UI / "strings" / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("en", "ar")}
# every function on the sign-in path: (file, its first line up to the name)
PATH = [("app.js", "async function api("), ("app.js", "const onbSteps ="), ("app.js", "function showOnboarding("),
        ("app.js", "function mpSignIn("), ("app.js", "function permStep("), ("app.js", "function keyNote("),
        ("app.js", "function setupStep("), ("settings.js", "function capLine("), ("settings.js", "function billingText("),
        ("settings.js", "async function providerPage("), ("shell.js", "function paintAccount(")]
def _body(name: str, head: str) -> str:
    src = (UI / name).read_text(encoding="utf-8")
    i = src.index("\n" + head) + 1
    end = src.index("\n", i) if head.startswith("const") else src.index("\n}\n", i)
    return src[i:end]


def _literals(js: str) -> list[str]:
    """Every string in a piece of UI code, the ones inside ${...} too. A hole in a template reads as \x00."""
    out, i, n = [], 0, len(js)

    def code(i, stop):                                  # code up to the "}" that closes a ${...}, or the end
        depth, prev = 0, "("
        while i < n:
            c = js[i]
            if js.startswith("//", i):
                i = js.find("\n", i) if "\n" in js[i:] else n
                continue
            if js.startswith("/*", i):
                i = js.index("*/", i) + 2
                continue
            if c in "\"'":
                j = i + 1
                while js[j] != c:
                    j += 2 if js[j] == "\\" else 1
                out.append(js[i + 1:j])
                i = j
            elif c == "`":
                i = template(i + 1)
            elif c == "/" and prev in "(,=:[!&|?{};":     # a regular expression, not a division
                i = re.compile(r"/(?:[^/\\\[\n]|\\.|\[(?:[^\]\\]|\\.)*\])+/").match(js, i).end() - 1
            elif c == "{":
                depth += 1
            elif c == "}":
                if stop and not depth:
                    return i
                depth -= 1
            if not js[i].isspace():
                prev = js[i]
            i += 1
        return i

    def template(i):
        text = ""
        while js[i] != "`":
            if js.startswith("${", i):
                i, text = code(i + 2, True) + 1, text + "\x00"
            else:
                text, i = text + js[i], i + 1
        out.append(text)
        return i

    code(i, False)
    return out


def hard_coded(js: str) -> list[str]:
    """User-visible English left in a piece of UI code: a sentence or a capitalised word in a string, the text around
    tags, and the attributes people see or hear."""
    out = []
    for s in _literals(js):
        seen = re.findall(r"(?:aria-label|placeholder|title|data-tip)=\"([^\"]*)\"", s)
        parts = [x for x in re.split(r"<[^>]*>|^[^<>]*>|<[^>]*$", s) if x] if re.search(r"[<>]", s) else [s]
        for x in parts + seen:
            x = re.sub(r"\s+", " ", x.replace("\x00", " ")).strip(" .,:·")
            if x in ("meshpool", "Content-Type", "X-Meshpool-Token", "Enter", "POST") or re.search(r"[#\[\]=/]|https?:", x):
                continue
            if re.match(r"[A-Z][a-z]", x) or re.search(r"[a-z]{2,} (?:[a-z]{1,12} )+[a-z]{2,}", x):
                if not (x.islower() and re.fullmatch(r"[\w -]*-[\w -]*", x)):        # class names: "credit onb-status"
                    out.append(x)
    return sorted(set(out))


@pytest.mark.parametrize("name,head", PATH, ids=[h.split("(")[0].split()[-1].strip("=") or h for _, h in PATH])
def test_no_hard_coded_english_on_the_sign_in_path(name, head):
    assert hard_coded(_body(name, head)) == []


def test_the_banner_and_the_sign_in_buttons_elsewhere_go_through_the_strings():
    comp = next(ln for ln in (UI / "composer.js").read_text(encoding="utf-8").splitlines() if '{id: "key", show:' in ln)
    assert hard_coded(comp) == []
    for f in sorted(UI.glob("*.js")):                      # the wording of meshpool's own sign-in is nowhere in the code
        src = f.read_text(encoding="utf-8")
        for s in ("Sign in with meshpool<", "Sign in to meshpool", "Sign in with your meshpool", "You are signed in",
                  "Finish signing in on the page", 'type="button">Sign in again'):
            assert s not in re.sub(r"(?m)//.*$", "", re.sub(r"/\*.*?\*/", "", src, flags=re.S)), (f.name, s)


def test_the_scan_sees_english_when_it_is_there():
    assert hard_coded("x = `<p>${a ? `<b>${n}</b> before your first message.` : \"\"}</p>`;") == ["before your first message"]
    assert hard_coded("return `Added ${a}. New chats work in ${b}.`;") == ["Added . New chats work in"]
    assert hard_coded('say("The sign-in was cancelled.", true);') == ["The sign-in was cancelled"]
    assert hard_coded("x.innerHTML = `<h1>Sign in to meshpool</h1><p>${T('a.b')}</p>`;") == ["Sign in to meshpool"]
    assert hard_coded('b.innerHTML = `<button aria-label="Go back">${ICON.x}</button>`;') == ["Go back"]


def test_every_key_on_the_path_exists_in_both_languages_and_keeps_the_name_latin():
    used = set()
    for f in UI.glob("*.js"):
        used |= set(re.findall(r"['\"]((?:signin|net|onb)\.\w+)['\"]", f.read_text(encoding="utf-8")))
    assert used and not [k for k in used if k not in STR["en"] or k not in STR["ar"]]
    for k, en in STR["en"].items():
        if k.startswith(("signin.", "net.")):
            ar = STR["ar"][k]
            assert re.search(r"[\u0600-\u06ff]", ar), k
            assert ("meshpool" in ar) == ("meshpool" in en), k                         # the name stays, in Latin letters
            assert set(re.findall(r"\{\w+\}", ar)) == set(re.findall(r"\{\w+\}", en)), k
            assert not re.search(r"ميش|مشبول|[—–]", ar), k


def _arabic(monkeypatch):
    monkeypatch.setattr(SV, "ui_lang", lambda: "ar")


def test_every_answer_of_the_sign_in_service_has_words_in_arabic(monkeypatch):
    says = [MS.OFF, MS.NOT_SET_UP, MS.NOT_INVITED, MS.DENIED, MS.EXPIRED, MS.STALE, MS.NO_KEY, MS.UNREACHABLE,
            MS.NOT_READY_PROD, MS.NOT_READY, MS._error_words({"error": "server_error"}, 500), MS.NO_SEAT, MS.API_KEYS_DISABLED,
            MS.KEY_LIMIT_REACHED, MS.WORKSPACE_NOT_READY, MS._error_words({}, 502),
            "meshpool signed you in, but the key did not work: " + MS.UNREACHABLE]
    says += re.findall(r'LAST\.update\(status="\w+", message="([^"]+)"', inspect.getsource(MS))
    says += [SV._key_refused("meshpool", "https://llm.meshpool.ai/v1", "zz")]
    assert len(says) >= 16
    for s in says:
        assert SV.signin_words(s) == s                                                  # English: exactly as before
    _arabic(monkeypatch)
    for s in says:
        got = SV.signin_words(s)
        assert re.search(r"[\u0600-\u06ff]", got) and "{" not in got, s
        assert not re.search(r"\b(the|your|sign|not)\b", got, re.I), got
    assert "HTTP 502" in SV.signin_words(MS._error_words({}, 502))                        # the technical part is kept
    assert SV.signin_words("Something else.") == "Something else."                        # unknown words pass through


def test_the_app_and_the_callback_page_answer_in_arabic(monkeypatch):
    _arabic(monkeypatch)
    monkeypatch.setattr(MS, "enabled", lambda: True)
    monkeypatch.setattr(MS, "status", lambda: {"status": "error", "message": MS.NOT_INVITED})
    st, r = SV.signin_action({"action": "status"})
    assert st == 200 and r["message"] == STR["ar"]["signin.srv_not_invited"]
    monkeypatch.setattr(MS, "check_ready", lambda: (_ for _ in ()).throw(MS.SigninError(MS.UNREACHABLE)))
    st, r = SV.signin_action({"action": "start"})
    assert r["detail"] == STR["ar"]["signin.srv_unreachable"] and r["service_error"] is True
    monkeypatch.setattr(MS, "enabled", lambda: False)
    assert SV.signin_action({"action": "start"})[1]["error"].startswith("تسجيل الدخول باستخدام meshpool")
    page = SV.signin_page(False, MS.STALE)
    assert 'dir="rtl"' in page and STR["ar"]["signin.srv_stale"] in page and STR["ar"]["signin.srv_not_done"] in page
    assert "Sign-in did not finish" not in page


def test_the_chat_error_for_an_ended_sign_in_matches_its_string():
    assert STR["en"]["signin.ended"] == ET.SIGNIN_ENDED      # app.js swaps this sentence for the chosen language's
