"""A failed model call in plain words, for the person reading the chat, the terminal or a Work result.

The transports (agent/core.py, core/wire.py, core/chatgpt.py) raise errors whose text starts with a status ("HTTP 0:",
"meshpool HTTP 502:", "chatgpt HTTP 400:"), because the retry policy (core/client.classify_error) reads that text.
That text is not for people: it can hold a raw JSON error body, an HTML page, a Python exception or the bytes repr of
an empty reply. This module turns it into what went wrong, the service's own words, where (host and model) and what
to do next. It only reads the text the failed call already holds: it never sends a request.

Keys never reach the result: the caller's key is cut out (endpoint.redact_key) and any other key-like text is hidden
(redact.redact)."""
from __future__ import annotations

import ast
import contextlib
import html
import json
import re


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


_STATUS = re.compile(r"^\s*(?:meshpool |chatgpt )?HTTP (\d{1,3})\b:?\s*", re.I)
_TAIL = re.compile(r"\s*\[(?:retry-after(?:-ms)?|request id|rate limit(?:ed)?)[^\]]*\]", re.I)
_TAGS = re.compile(rf"{_TAIL.pattern}|\s*\[(?:code|type): [\w.-]+\]", re.I)      # and what core/wire.py adds to a streamed error; not for people
_REASON = {400: "bad request", 401: "unauthorized", 402: "payment required", 403: "forbidden", 404: "not found",
           405: "method not allowed", 407: "proxy sign-in required", 408: "request timeout", 409: "conflict",
           413: "request too large", 415: "unsupported media type", 422: "unprocessable request",
           429: "too many requests", 500: "internal server error", 502: "bad gateway", 503: "service unavailable",
           504: "gateway timeout"}


def _redact(text: str, key: str = "") -> str:
    from meshpool_harness.core import endpoint as EP
    from meshpool_harness.redact import redact
    out = EP.redact_key(str(text or ""), key)
    if "_" in str(key or ""):                            # a code is shown as words (_readable_code), so a key like one is too
        out = EP.redact_key(out, " ".join(key.replace("_", " ").split()))
    return redact(out)


_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_SCRUB = (
    (re.compile(r"\b(?:Team|Team[ _]?id|User|User[ _]?id|Key[ _]?alias|Org(?:anization)?|Customer)\s*[=:]\s*\S+", re.I), ""),
    (re.compile(r"\b(?:Current cost|Max budget|Spend|Budget|Cost|Soft budget)\s*[=:]\s*-?(?:[$€£]|[A-Z]{3})?\s?-?\d[\d.,]*(?:e-?\d+)?(?:\s?(?:USD|EUR|GBP|EGP|AED|SAR)\b\.?)?", re.I), ""),
    (re.compile(r"\b(?:API[ _]?)?Key\s*=\s*\S+", re.I), ""),
    (re.compile(r"\s*\[?(?:request[ _-]?id|req[ _-]?id|trace[ _-]?id)\s*[=:]?\s*[\w-]+\]?\.?", re.I), ""),
    (re.compile(_UUID), ""),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{6,}"), "[hidden]"),
)


def scrub(text: str, key: str = "") -> str:
    """text with what only the gateway's operator needs taken out: team, user and key ids, UUIDs, cost and budget
    figures, request ids and keys. For the Details fold under a short error, where the service's own words are still
    useful but its internal numbers are not."""
    s = _redact(str(text or ""), key)
    for rx, sub in _SCRUB:
        s = rx.sub(sub, s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\s+([,.;:)])", r"\1", s)
    s = re.sub(r"([,;:])(\s*[,;:])+", r"\1", s)
    s = re.sub(r"(?:,|;)\s*$", "", s.strip())
    return s.strip()


def out_of_credit(host: str = "") -> str:
    """The one plain sentence for a key whose account has no credit left (HTTP 402, or 429 "budget exceeded")."""
    if _meshpool_host(host):
        return "Your meshpool account is out of credit. Add credit at meshpool.ai, then press Try again."
    return (f"Your account with {host} is out of credit. Add credit there, or choose another model or key in Settings, "
            "then press Try again.")


_MODEL_MONTH = re.compile(r"monthly_allowance_exceeded|month(?:['\u2019]s|ly) allowance for\b", re.I)
_OWN_MONTH = re.compile(r"used your monthly (?:allowance|budget)(?! for\b)", re.I)          # the person's own limit, not one model's
_ADD_CREDIT = re.compile(r"\b(?:add|buy|top up)\b.{0,20}\bcredits?\b", re.I)
_ASK_ADMIN = re.compile(r"\b(?:ask|contact|talk to|speak (?:to|with)|see) (?:your |an |the )?"
                        r"(?:(?:workspace|team|company|org(?:ani[sz]ation)?|account|tenant|billing) )?admin|"
                        r"\badmin can (?:raise|top up|add)", re.I)
_COMPANY = re.compile(r"\b(?:company|workspace|team) (?:has|have) (?:used|run out|reached)", re.I)
_FREE_MODEL = "A free model may still work: pick one in the model list."
_THINK_BUDGET = re.compile(r"(?:thinking|reasoning|token|output)[ _.-]*budget\w*|budget[_ ]tokens", re.I)
# a quota for each minute or second is a rate limit, and a disk quota is not about the account
_QUOTA_GONE = re.compile(r"(?<!disk )quota.{0,12}(?:exceeded|exhausted|used up|reached)|exceeded your (?:current )?quota", re.I | re.S)
# (Gemini names it in one word: GenerateRequestsPerMinutePerProjectPerModel)
_RATE = re.compile(r"\bper[ _-]?(?:min|sec)\b|per[ _-]?(?:minute|second(?!ary))|\b[rt]pm\b|rate[ _-]?limit", re.I)
_LIMIT_REACHED = re.compile(
    r"budget (?:has been )?exceeded|budget_exceeded|exceeded[_ ]?budget|max budget (?:for|of|has|reached)|"
    r"budget or (?:quota|credit)|quota or credit|"
    r"insufficient[_ ](?:credits?|balance|funds|quota)|quota[_ ]exhausted|"
    r"out of (?:credits?|quota)|no credit(?! card|s? (?:was|were|is|are|has been) (?:charged|used|taken))|wallet is empty|wallet_empty|credit balance is too low|"
    r"billing[_ ](?:hard[_ ]limit|not[_ ]active|limit)|"
    r"monthly[_ ]allowance[_ ]exceeded|month(?:(?:\\?'|\u2019|\\u2019)s|ly) allowance|"
    r"used (?:this|your) month(?:(?:\\?'|\u2019|\\u2019)s|ly) (?:allowance|budget)|"
    r"wait until next month|spending limit set for you|"
    r"\b(?:company|workspace|team) (?:has|have) (?:used|run out|reached) (?:its|their) (?:available )?(?:credit|budget)",
    re.I,
)


_NOT_CHECKED = re.compile(r"(?:could not|couldn't|cannot|unable to|failed to) (?:check|verify|read|load|get)|unavailable", re.I)


def limit_reached(text: str) -> bool:
    """True when text describes a spent credit, budget or monthly allowance limit (not a rate limit or a task's own
    spending limit). Recognises the service's sentences and codes, HTTP 402, and limit_words/out_of_credit output.
    "Ask your admin" alone is not one: a person with no seat is told that too, and must not pass as signed in."""
    t = str(text or "")
    if not t:
        return False
    codes = [int(m.group(1) or m.group(2)) for m in _CODE.finditer(t)]       # a wrapped error can name an earlier try's code first
    if 402 in codes:
        return True
    if codes and codes[0] >= 500 and _NOT_CHECKED.search(t):
        return False
    from meshpool_harness.core.endpoint import UNSURE_429
    t = _THINK_BUDGET.sub(" ", without_links(t).replace(UNSURE_429, " "))
    return bool(_LIMIT_REACHED.search(t) or (_QUOTA_GONE.search(t) or "add credit" in t.lower()) and not _RATE.search(t))


def limit_kind(text: str) -> str:
    """Whose limit is reached: "model" (the month of one model, the others still work), "company" (its credit or budget),
    "person" (a limit the workspace admin set for them) or "" (nothing says so: the account's own credit)."""
    t = _readable(str(text or ""))
    if _MODEL_MONTH.search(t) and not _OWN_MONTH.search(t):
        return "model"
    if _COMPANY.search(t):
        return "company"
    return "person" if _ASK_ADMIN.search(t) or _OWN_MONTH.search(t) and not _ADD_CREDIT.search(t) else ""


def _saved_key() -> str:
    try:
        from meshpool_harness import providers as PV
        return PV.key() or ""
    except Exception as _e:  # noqa: BLE001 - no key is known: the patterns still apply
        swallowed(_e, "core.errtext._saved_key")
        return ""


def _meshpool_host(host: str) -> bool:
    """No host, meshpool.ai or a name under it, in any case and with or without a port."""
    name = re.sub(r"^\w+://", "", str(host or "").strip().lower())
    name = re.split(r"[/:]", name, maxsplit=1)[0].rstrip(".")
    return not name or name == "meshpool.ai" or name.endswith(".meshpool.ai")


_LINK = re.compile(r'"[^"]*(?:url|link|href)"\s*:\s*"[^"]*"|https?:(?:\\?/){2}[^\s"\'<>]+', re.I)


def without_links(text: str) -> str:
    """text with links taken out: the address of a help page can name another error than the one that happened."""
    return _LINK.sub(" ", text)


def _readable(body: str) -> str:
    """body without the parts nobody reads: links, whose address can name another error, and what a page hides."""
    if is_html(body):
        body = re.sub(r"<!--.*?-->|<(script|style)[^>]*>.*?</\1>|<[^>]+>", " ", body, flags=re.I | re.S)
    return without_links(body)


# how agent/core.py names a 200 that is not a model reply, before the body it got
_NO_REPLY = re.compile(r"^(?:but not a model reply|the endpoint answered without a model reply|the endpoint sent an unreadable "
                       r"reply|the model endpoint sent no usable reply)\s*:?\s*\(?", re.I)


def limit_words(raw: str, host: str = "", key: str = "", quote: bool = True) -> str:
    """The sentence for a spent limit. The raw text starts with "QUOTA: " and then a status and body.
    A model's monthly allowance keeps the service's words. A seat's limit and a company's credit tell the person to ask
    their workspace admin. An empty wallet, HTTP 402 with nothing clearer, or a body that cannot be read keep
    today's out-of-credit sentence. `key` (else the saved one) is cut out of the service's words; quote=False leaves
    them out. Never raises."""
    try:
        text = str(raw or "")
        if text.startswith("QUOTA:"):
            text = text[6:].lstrip()
        status, rest = parse(text)
        body = _outside_body(rest if status is not None else text)
        words = re.sub(r"^(?:HTTP\s*)?[45]\d\d\b[^:.]{0,40}:\s*", "", _NO_REPLY.sub("", said(body)))
        words = " ".join(re.sub(r"</?[a-z!][^>]*(?:>|$)", " ", words, flags=re.I).split())       # a page cut inside a tag
        kind = limit_kind(f"{said(body)} {_readable(body)}")            # the body too: the short form can end before the sentence
        mesh = _meshpool_host(host)
        free = f" {_FREE_MODEL}" if mesh else ""
        if kind == "model":
            sentence = scrub(words, key or _saved_key()) if quote else ""
            if not re.search(r"\w", sentence):
                sentence = "This month's allowance for this model is used."
            if re.search(r"(?<!feel )\bfree\b", sentence, re.I):
                free = ""                          # the service names its free model itself
            if sentence[-1:] not in ".!?":
                sentence += "."
            return f"{sentence} Switch to another model to go on, or wait until next month.{free}"
        if kind == "company":
            add = ", or add it at meshpool.ai if that is you" if mesh else ""
            return f"Your company has used its credit or budget. Ask your workspace admin to add more{add}.{free}"
        if kind == "person":
            return f"The spending limit set for you is reached. Ask your workspace admin to raise it.{free}"
        return out_of_credit("" if mesh else host)
    except Exception as exc:                       # a body that cannot be read must still yield a sentence
        swallowed(exc, "core.errtext.limit_words")
        return out_of_credit(host)


def _one_line(text: str, n: int = 220) -> str:
    t = " ".join(str(text or "").split())
    if len(t) <= n:
        return t
    cut = t[:n - 1]
    sp = cut.rfind(" ")
    return (cut[:sp] if sp > n // 2 else cut).rstrip(" ,;:") + "…"


def _untagged(t: str) -> str:
    return re.sub(r"<[^>]+>", " ", t).strip()


def _html_text(body: str) -> str:
    """The title of an HTML page, else its first heading, else its visible text."""
    for rx in (r"<title[^>]*>(.*?)</title>", r"<h1[^>]*>(.*?)</h1>"):
        m = re.search(rx, body, re.I | re.S)
        if m and _untagged(m.group(1)):
            return html.unescape(_untagged(m.group(1)))
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body, flags=re.I | re.S)
    return html.unescape(_untagged(text)).strip()


def is_html(body: str) -> bool:
    return bool(re.match(r"\s*(?:<!doctype html|<html|<head|<body|<\?xml|<h1|<title)", str(body or ""), re.I))


_BARE_CODE = re.compile(r"(?:[a-z]+\d{0,2}|\d{1,4})(?:_(?:[a-z]+\d{0,2}|\d{1,4}))*")       # words: a key mixes letters and digits


def _is_bare_code(text: str) -> bool:
    """A service code: lower case letters, digits and underscores, with no spaces."""
    return bool(_BARE_CODE.fullmatch(str(text or "").strip()))


def _readable_code(text: str) -> str:
    """A bare code as words: gateway_path_not_exposed becomes gateway path not exposed."""
    words = " ".join(str(text or "").replace("_", " ").split())
    return words or str(text or "").strip()


def _sentence_beside_code(d: dict) -> str:
    """The sentence next to a bare error code, under message, detail or error_description."""
    for k in ("message", "detail", "error_description"):
        v = d.get(k)
        if isinstance(v, str) and v.strip() and not _is_bare_code(v):
            return v
        if isinstance(v, (dict, list)):
            m = _from_json(v if isinstance(v, dict) else {"detail": v})
            if m and not _is_bare_code(m):
                return m
    return ""


def _from_json(d) -> str:
    """The message in an error body of any common shape: OpenAI {"error": {"message"}}, {"error": "text"}, LiteLLM and
    FastAPI {"detail": "text" | [{"msg", "loc"}]}, Azure and gateways {"message": ...}, Anthropic {"type": "error",
    "error": {...}}, Gemini [{"error": {...}}], OpenRouter's {"error": {"metadata": {"raw": ...}}}.
    A body whose error is a bare code keeps the sentence beside it, or the code as words."""
    if isinstance(d, list):
        return next((m for m in (_from_json(x) for x in d) if m), "")
    if isinstance(d, str):
        return d
    if not isinstance(d, dict):
        return ""
    err = d.get("error")
    if isinstance(err, str) and err.strip() and _is_bare_code(err):
        # the first key is the code; the person needs the sentence, or the code as words, never the raw token
        return _sentence_beside_code(d) or _readable_code(err)
    for k in ("error", "detail", "message", "msg", "error_description", "title"):
        v = d.get(k)
        if isinstance(v, dict):
            m = _from_json(v)
            raw = (v.get("metadata") or {}).get("raw") if isinstance(v.get("metadata"), dict) else None
            if isinstance(raw, (dict, list)):
                raw = _from_json(raw)
            elif isinstance(raw, str) and raw.strip()[:1] in ("{", "["):
                try:                                 # OpenRouter passes the provider's own JSON body on as text
                    raw = _from_json(json.loads(raw)) or raw
                except ValueError:
                    pass
            if m and isinstance(raw, str) and raw.strip() and raw.strip() not in m:
                m += f" ({raw.strip()})"
            if m:
                return m
        elif isinstance(v, list) and v:
            parts = []
            for x in v[:3]:
                if isinstance(x, dict) and (x.get("msg") or x.get("message")):
                    loc = x.get("loc") if isinstance(x.get("loc"), (list, tuple)) else [x.get("loc") or ""]
                    loc = ".".join(str(p) for p in loc if p != "body")
                    parts.append((f"{loc}: " if loc else "") + str(x.get("msg") or x.get("message")))
                elif isinstance(x, str):
                    parts.append(x)
            if parts:
                return "; ".join(parts)
        elif isinstance(v, str) and v.strip():
            return v
    return ""


def said(body, key: str = "") -> str:
    """The service's own words in a reply body (JSON of any common shape, an HTML page, plain text), one line, keys
    hidden. "" when the body says nothing (empty, or JSON without a message)."""
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8", "replace")
    if isinstance(body, (dict, list)):
        return _one_line(_redact(_from_json(body), key))
    s = _TAGS.sub("", str(body or "")).strip()
    m = re.fullmatch(r"b(['\"])(.*)\1", s, re.S)                  # a bytes repr from a reply that could not be read
    if m:
        s = m.group(2).encode("utf-8", "replace").decode("unicode_escape", "replace").strip()
    if not s:
        return ""
    if s[0] in "{[":
        try:
            return _one_line(_redact(_from_json(json.loads(s)), key))
        except ValueError:                                           # a body cut to length: pick the message out
            found = re.findall(r'"(?:message|detail|msg|error)"\s*:\s*"((?:[^"\\]|\\.)*)', s)
            if found:
                txt = next((x for x in found if x.strip() and not _is_bare_code(x)), "") or _readable_code(found[0])
                with contextlib.suppress(ValueError):
                    txt = json.loads('"' + txt + '"')
                return _one_line(_redact(txt, key))
            return ""
    if is_html(s):
        return _one_line(_redact(_html_text(s), key), 160)
    return _one_line(_redact(s, key))


def _quote(text: str) -> str:
    return f'The service said: "{text.rstrip(".")}."' if text else ""


def _net_reason(text: str) -> tuple[str, str]:
    """(what happened, what to do) for a connection that failed before any reply."""
    low = text.lower()
    if re.search(r"certificate verify failed|certificate_verify_failed|self[- ]signed certificate|"
                 r"unable to get local issuer|certificate has expired|hostname mismatch|ssl: wrong_version_number", low):
        return ("its security certificate could not be checked (often a company network or antivirus that inspects "
                "secure connections)",
                "If your company or antivirus inspects traffic, ask IT for its root certificate and set SSL_CERT_FILE "
                "to that file; otherwise check the endpoint address (https:// for a secure server).")
    if re.search(r"tunnel connection failed: 407|proxy authentication required", low):
        return ("the proxy asked for a sign-in (407 proxy authentication required)",
                "Put your proxy user name and password in HTTPS_PROXY (http://user:password@proxy:port), or ask your "
                "IT team which proxy to use.")
    if re.search(r"tunnel connection failed|proxy", low):
        m = re.search(r"tunnel connection failed: ([^)>\]]+)", text, re.I)
        return (f"the proxy would not connect to it ({m.group(1).strip()})" if m else "the proxy refused the connection",
                "Check the HTTPS_PROXY setting, or ask your IT team whether this address is allowed.")
    if re.search(r"name or service not known|nodename nor servname|getaddrinfo failed|name resolution|"
                 r"no address associated|errno -[235]\b|errno 1100[14]\b", low):
        return ("its name could not be found (DNS lookup failed)",
                "Check the endpoint address in Settings for typing mistakes, and your internet connection.")
    if re.search(r"connection refused|errno 111\b|errno 61\b|winerror 10061", low):
        return ("nothing answered at that address (connection refused)",
                "Check the endpoint address and port in Settings; a local server (Ollama, LM Studio) must be running.")
    if re.search(r"network is unreachable|no route to host|errno 101\b|errno 113\b|winerror 1005[01]", low):
        return ("this computer has no network route to it", "Check your internet connection or VPN.")
    if re.search(r"timed out|timeout", low):
        return ("it did not answer in time", "Try again in a moment; if it keeps happening, check the endpoint address "
                                            "and your connection.")
    if re.search(r"remote end closed|connection reset|connection aborted|broken pipe|incompleteread", low):
        return ("the connection was closed before the reply arrived", "Try again in a moment.")
    if "did not come back" in low:
        return ("it did not answer when it was checked again", "Check the network and the endpoint address in "
                                                                "Settings.")
    return ("the connection failed", "Check the network and the endpoint address in Settings.")


def reason(raw: str) -> str:
    """Why a probe or call failed, a few plain words for a status line ("nothing answered at that address ...")."""
    status, rest = parse(raw)
    if status in (None, 0):
        return _net_reason(rest)[0]
    return f"{status} {_REASON.get(status, '')}".strip()


def _where(host: str, model: str) -> str:
    return f"{host or 'the endpoint'}" + (f" (model {model})" if model else "")


# what agent/core.py adds to a failure it retried (and its "QUOTA: " marker): not part of the service's reply
_AGENT_NOTE = re.compile(r"\s*\(the endpoint answers small requests[^)]*\)\s*$|^QUOTA:\s*")


def parse(raw: str) -> tuple[int | None, str]:
    """(status or None, the text after the status prefix) of a transport error text."""
    m = _STATUS.match(str(raw or ""))
    if not m:
        return None, str(raw or "")
    return int(m.group(1)), str(raw)[m.end():]


def explain(raw: str, *, host: str = "", model: str = "", key: str = "") -> str:
    """The whole message for a model call that failed: what happened (with host and model), the service's own words
    and the next step. A text that is already plain words (no status prefix) is kept, with any raw body inside it
    replaced by the service's words."""
    raw = _AGENT_NOTE.sub("", str(raw or ""))
    status, rest = parse(raw)
    where = _where(host, model)
    if status is None:
        return _clean_inline(raw, key)
    rest_l = rest.lower()

    # a 200 that is not a model reply (an error body, a web page, nothing at all)
    m = _NO_REPLY.match(rest)
    if status == 200 or m:
        body = rest[m.end():] if m else rest
        body = re.sub(r"\)\s*$", "", body) if m and rest[m.end() - 1:m.end()] == "(" else body
        if re.fullmatch(r"\s*(?:b''|b\"\"|no choices|no message|not a json object)?\s*", body, re.I):
            return (f"{where} answered, but the reply was empty: no model text came back. Check the endpoint address in "
                    "Settings (it usually ends in /v1) and that the model is loaded, then send your message again.")
        if re.match(r"\s*blocked by a content filter", body, re.I):
            return (f"{where} blocked this reply with its content filter and sent nothing back. Rephrase the request, "
                    "or pick another model in Settings.")
        if re.match(r"\s*error:\s*", body, re.I):
            body = re.sub(r"^\s*error:\s*", "", body, flags=re.I)
        text = said(body, key)
        if is_html(body) or (body.startswith("b'") and "<" in body):
            page = f' ("{text}")' if text else ""
            return (f"{where} sent a web page{page} instead of a model reply. This usually means a sign-in page, a "
                    "company proxy or an address that is not the model API. Check the endpoint address in Settings "
                    "(it usually ends in /v1).")
        return (f"{where} answered without a model reply. {_quote(text) or 'It sent no error message.'} "
                + _next_for(text, 200, host))

    if status == 0:
        if "stream ended before the reply was complete (the reply was empty)" in rest_l:
            return (f"{where} answered, but the reply was empty: no model text came back. Check the endpoint address in "
                    "Settings (it usually ends in /v1) and that the model is loaded, then send your message again.")
        if "stream ended before the reply was complete" in rest_l:
            return (f"The reply from {where} stopped before it was complete: the connection closed in the middle of "
                    "the answer. Send your message again; if it keeps happening, a proxy or the server may be cutting "
                    "long replies.")
        what, todo = _net_reason(rest)
        return f"Couldn't reach {where}: {what}. {todo}"

    text = said(rest, key)
    if status == 407:
        return (f"The proxy between this computer and {where} asked for a sign-in (407 proxy authentication required). "
                "Put your proxy user name and password in HTTPS_PROXY (http://user:password@proxy:port), or ask your "
                "IT team which proxy to use.")
    if text and not _looks_raw(rest) and not is_html(rest):
        # core/wire.py already explained it (endpoint.explain): keep its words, add where it happened
        body = _TAGS.sub("", rest).strip()
        return f"{where}: {_redact(body, key)}"
    reason = _REASON.get(status, "")
    head = f"{where} refused the request ({status}{' ' + reason if reason else ''})."
    if status >= 500:
        head = f"{where} had a problem on its side ({status}{' ' + reason if reason else ''})."
    elif status == 429:
        head = f"{where} is limiting requests (429 too many requests)."
    elif status in (401, 403) and _denied(rest):
        head = f"{where} does not let this account use the model ({status})."
    elif status in (401, 403):
        head = (f"{where} no longer accepts this computer's meshpool sign-in ({status})." if signed_in(host) else
                f"{where} did not accept the API key ({status}{' ' + reason if reason else ''}).")
    return " ".join(x for x in (head, _quote(text), MODEL_DENIED if status in (401, 403) and _denied(rest)
                                else _next_for(text, status, host)) if x)


_PERMANENT = re.compile(
    r"model\b.{0,60}(?:not found|does not exist|doesn't exist|unknown|invalid|not available|not supported)|"
    r"(?:invalid|unknown|unsupported|no such) model|model_not_found|deployment ?not ?found|"
    r"api.?key|unauthori[sz]ed|authenticat|invalid token|bad token|forbidden|permission denied|"
    r"invalid request|invalid_request|malformed|field required|must not be empty|unrecognized request argument", re.I)


def permanent_200(raw: str) -> bool:
    """A 200 that carried an error body whose words name a cause a retry cannot fix (an unknown model, a refused key,
    a malformed request). Waiting and sending the same request again only delays the message by half a minute."""
    status, rest = parse(_AGENT_NOTE.sub("", str(raw or "")))
    if status != 200 and not re.match(r"(?:the endpoint answered without a model reply|the model endpoint sent no "
                                       r"usable reply \(error:)", rest, re.I):
        return False
    words = said(re.sub(r"^.*?reply\s*(?:\(error:)?:?\s*", "", rest, count=1), "") or rest
    codes = re.findall(r'"(?:error|code|type)"\s*:\s*"([a-z0-9_]+)"', rest)        # said() leaves a code beside a sentence out
    return any(_PERMANENT.search(x) for x in (words, *codes))


def for_terminal(text: str, one_shot: bool = False) -> str:
    """The same message for the terminal: it has no Settings page, and a one-shot run (meshpool -p) has no chat to
    send "continue" in."""
    t = str(text or "")
    t = t.replace(_KEY_NEXT, "Run `meshpool login` to change it.")
    t = re.sub(r"\b(Check the (?:network and the )?endpoint address(?:, key and model)? in Settings)\.",
               r"\1; `meshpool check --live` tests it.", t)
    t = re.sub(r"\b[Oo]pen Settings in the app\b", "run `meshpool setup`", t)
    t = re.sub(r"\bin [Ss]ettings\b", "with `meshpool setup` (or in the settings file)", t)
    # the Try again button is the app's
    t = re.sub(r': press Try again( then)?, or send "continue", to\b', lambda m: f':{m.group(1) or ""} send "continue" to', t)
    t = t.replace("then press Try again", "then send your message again")
    t = re.sub(r"\bPress Try again\b", "Send a message to try again", t)
    if one_shot:
        t = re.sub(r'\b[Ss]end "continue"(?: in a moment)?', lambda m: ("R" if m.group(0)[0] == "S" else "r")
                   + "un the command again with -c", t)
        t = re.sub(r"\b([Ss])end (?:your|a) message (?:again|to try again)", lambda m: ("R" if m.group(1) == "S"
                   else "r") + "un the command again", t)
    return t


def detail(raw: str, *, host: str = "", model: str = "", key: str = "") -> str:
    """A short line for after a plain message: status, host, model and the service's own words, keys hidden."""
    raw = _AGENT_NOTE.sub("", str(raw or ""))
    status, rest = parse(raw)
    if status is None:
        m = re.search(r"(?:meshpool |chatgpt )?HTTP \d{3}:", raw)     # "The endpoint rejected the key. HTTP 401: {...}"
        if not m:
            return _one_line(_clean_inline(raw, key), 160)
        status, rest = parse(raw[m.start():])
    where = (host or "the endpoint") + (f", model {model}" if model else "")
    if status == 0:
        what, _ = _net_reason(rest)
        if "stream ended before the reply was complete" in rest.lower():
            what = "the reply stream ended early"
        return f"{where}: {what}"
    if status == 200:                                        # an error body on a 200: the words, not the code
        body = re.sub(r"^(?:but not a model reply|the endpoint answered without a model reply)\s*:?\s*", "", rest,
                      flags=re.I)
        text = said(body, key)
        return f"{where} answered without a model reply" + (f"; the service said: {text}" if text else "")
    text = said(rest, key)
    code = f"HTTP {status}" + (f" {_REASON[status]}" if status in _REASON else "")
    if "(an error event in the reply stream)" in rest:      # core/wire.py: the stream named no status
        code, text = "an error event in the reply", text.replace(" (an error event in the reply stream)", "")
    wait = re.search(r"\[retry-after:\s*([\d.]+)\s*\]", rest)
    tail = f"; it asked to wait {_secs(float(wait.group(1)))}" if wait else ""
    return f"{code} from {where}" + (f"; the service said: {text}" if text else "") + tail


def _secs(s: float) -> str:
    return f"{int(s)} s" if s < 120 else f"{round(s / 60)} min" if s < 7200 else f"{s / 3600:.1f} h"


def _looks_raw(rest: str) -> bool:
    s = _TAGS.sub("", rest).strip()
    return not s or s[0] in "{[<" or s.startswith("b'")


# The app has no field for a key (0.0.47: signing in makes one), so its way out is Sign in again.
_KEY_NEXT = "Open Settings, Account and models, and press Sign in again."
KEY_REJECTED = ("The model service did not accept the API key saved on this computer. " + _KEY_NEXT + " If you use a key of "
                "your own, check that it is still valid. Then send your message again.")
SIGNIN_ENDED = ("Your meshpool sign-in on this computer has ended. Press Sign in again (or open Settings, meshpool "
                "account), then send your message again.")


MODEL_DENIED = ("This model is not enabled on your account. Pick another model in the model menu, then send your "
                "message again.")


def _denied(text: str) -> bool:
    """A 401/403 that says the account may not use this model (meshpool's model_not_enabled): the sign-in and key are
    fine, so it is never worded as a sign-in that ended or a key to change (0.0.51)."""
    from meshpool_harness.core.client import model_denied
    return model_denied(text)


def signed_in(host: str = "") -> bool:
    """True when this computer gets its meshpool key by signing in (Sign in with meshpool is on, the provider is
    meshpool and the endpoint is meshpool's): a rejected key then means the sign-in ended, not a key to paste."""
    h = (host or "").lower().split(":")[0]
    if h and not (h == "meshpool.ai" or h.endswith(".meshpool.ai")):
        return False
    try:
        from meshpool_harness import providers as PV
        if (PV._cfg("MH_PROVIDER") or "meshpool") != "meshpool":
            return False
        from meshpool_harness.core import meshpool_signin as MS
        return MS.enabled()
    except Exception as _e:  # noqa: BLE001 - never break an error message
        swallowed(_e, "core.errtext.signed_in")
        return False


def key_rejected(host: str = "") -> str:
    """What to say when the endpoint does not accept the key: sign in again when the key came from signing in."""
    return SIGNIN_ENDED if signed_in(host) else KEY_REJECTED


def _next_for(text: str, status: int, host: str) -> str:
    low = (text or "").lower()
    if _denied(text):
        return MODEL_DENIED
    if status in (401, 403) or re.search(r"api.?key|unauthori[sz]ed|authenticat|invalid token|bad token|"
                                         r"permission|forbidden", low):
        if signed_in(host):
            return SIGNIN_ENDED
        return (f"{_KEY_NEXT} If you use a key of your own, check that it is still valid"
                f"{' for ' + host if host else ''}. Then send your message again.")
    if status != 429 and re.search(r"context (?:length|window)|maximum context|prompt is too long|too many tokens|"
                                   r"input is too long|reduce the length of the messages", low):
        return ("The chat is longer than this model can take in one request. Start a new chat for the next step, or "
                "pick a model with a larger context in Settings.")
    if status == 429 or re.search(r"rate.?limit|too many requests|quota", low):
        return "Wait a minute, then send \"continue\"; everything done so far is kept."
    if status == 404 or re.search(r"model\b.{0,60}(?:not found|does not exist|unknown|invalid|not available|not loaded)|"
                                  r"(?:invalid|unknown) model|deployment", low):
        return ("Check the model name and the endpoint address in Settings (the address usually ends in /v1), or "
                "pick another model.")
    if status == 405:
        return "This address does not take chat requests. Check the endpoint address in Settings (it usually ends in /v1)."
    if status >= 500:
        return "Try again in a moment, or pick another model in Settings."
    if status == 200:
        return "Check the endpoint address, key and model in Settings."
    return ("The endpoint did not take the request as sent. Check the model in Settings or pick another one, then "
            "send your message again.")


_INLINE = re.compile(r"(?:meshpool |chatgpt )?HTTP (\d{3}):\s*([\[{<b].*?)(?=\)\s*$|$)", re.S)


def _clean_inline(raw: str, key: str) -> str:
    """A plain message that quotes a raw reply ("... (HTTP 404: {json})"): the raw part becomes the service's words."""
    def sub(m):
        text = said(m.group(2), key)
        code = int(m.group(1))
        return f"HTTP {code}" + (f" {_REASON[code]}" if code in _REASON else "") + (f": {text}" if text else "")
    from meshpool_harness.core import endpoint as EP
    return _INLINE.sub(sub, EP.redact_key(raw, key))      # the service's words are redacted in said()


# ---------- an outside engine's or harness's own error text (Codex, Pi, Hermes, an office engine) --------------------
# They write errors their own way: "unexpected status 404 Not Found: not found, url: http://127.0.0.1:44615/v1/responses",
# "stream disconnected before completion: error sending request for url (...)", "exceeded retry limit, last status:
# 500 Internal Server Error", a JSON-RPC error, a Python exception. None of that is for the person reading the chat.
_URL = re.compile(r"\bhttps?://[^\s)\]>'\"]+", re.I)
_CODE = re.compile(r"\b(?:unexpected status|last status:?|status(?: code)?:?|HTTP(?:/\d(?:\.\d)?)?|error code:?)\s*"
                   r"([1-5]\d\d)\b|\b([45]\d\d) (?:Not Found|Bad Request|Unauthori[sz]ed|Forbidden|Payment Required|"
                   r"Method Not Allowed|Request Timeout|Conflict|Payload Too Large|Unprocessable|Too Many Requests|"
                   r"Internal Server Error|Bad Gateway|Service Unavailable|Gateway Time-?out)\b", re.I)
_REFUSED = re.compile(r"connection refused|errno 111\b|errno 61\b|winerror 10061|econnrefused|actively refused|"
                      r"name or service not known|getaddrinfo|dns error|failed to lookup address|"
                      r"network is unreachable|no route to host", re.I)
_CUT = re.compile(r"connection reset|econnreset|reset by peer|broken pipe|remote end closed|connection aborted|"
                  r"stream disconnected|stream closed before|error sending request|error decoding response|"
                  r"incomplete ?message|unexpected eof|incompleteread", re.I)
_SLOW = re.compile(r"timed out|timeout|deadline exceeded", re.I)
_RAWISH = re.compile(r"\bunexpected status\b|\bTraceback\b|\b[A-Z]\w*(?:Error|Exception)\b:|\[Errno|\bErrno\b|"
                     r"\bJSON-?RPC\b|\{\s*\"|<html|\bstack ?trace\b|\bpanicked at\b|"
                     # Python's own words without a class name: a budget ended in "'tuple' object has no attribute 'get'"
                     r"\bobject (?:has no attribute|is not (?:subscriptable|iterable|callable)|does not support item)|"
                     r"\b(?:list|string|tuple) index out of range\b|\bunsupported operand type|\bpositional arguments?\b|"
                     r"\bunexpected keyword argument\b|\bis not JSON serializable\b", re.I)


def _code_of(text: str) -> int | None:
    m = _CODE.search(str(text or ""))
    return int(m.group(1) or m.group(2)) if m else None


def is_raw(text: str) -> bool:
    """The text carries what people should not have to read: a URL, a status code, "unexpected status", an exception
    name or a raw body."""
    t = str(text or "")
    return bool(_URL.search(t) or _CODE.search(t) or _RAWISH.search(t))


def engine_failed(text: str) -> bool:
    """An outside engine's error that means the work never started: the model service answered with an HTTP 4xx or 5xx,
    or nothing answered (connection refused, a reset, a name that does not resolve)."""
    t = str(text or "")
    code = _code_of(t)
    return bool((code is not None and 400 <= code < 600) or _REFUSED.search(t) or _CUT.search(t))


def _python_dict(t: str, idx: int) -> tuple[dict | None, int]:
    """The dict a Python client printed at `idx` ({'error': {...}}, single quotes) and where it ends, or (None, idx + 1)."""
    if not re.match(r"\{\s*'", t[idx:idx + 20]):
        return None, idx + 1
    ends = [m.end() for m in re.finditer(r"\}", t[idx:idx + 4000])][-8:]
    for end in reversed(ends):
        try:
            obj = ast.literal_eval(t[idx:idx + end])
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            continue
        return (obj if isinstance(obj, dict) else None), idx + end
    return None, idx + 1


def _outside_body(t: str) -> str:
    """The service body inside an outside engine's error text, without its status prefix or URL suffix."""
    idx, tries = t.find("{"), 0
    while idx != -1 and tries < 20:
        tries += 1
        try:
            obj, end = json.JSONDecoder().raw_decode(t, idx)
        except (ValueError, RecursionError):           # not JSON, or nested too deep to read
            obj, end = _python_dict(t, idx)
        if isinstance(obj, dict) and _from_json(obj):  # a small object of a log line before it says nothing
            return json.dumps(obj, ensure_ascii=False)
        idx = t.find("{", max(end, idx + 1))
    s = _TAIL.sub("", re.sub(r"(?:,?\s*\burl:)?\s*\(?https?://[^\s)]+\)?", "", t, flags=re.I)).strip()
    m = re.search(r"\bthe service said:\s*", s, re.I)
    if m:
        return s[m.end():].strip()
    return re.sub(r"^(?:.*?\b(?:unexpected status|last status:?|status(?: code)?:?|error code:?)\s*\d{3}|"
                  r"(?:(?:meshpool |chatgpt )?HTTP(?:/\d(?:\.\d)?)?\s*)?[45]\d\d\b)[^:\n]*:\s*", "", s, count=1, flags=re.I).strip()


def outside(raw: str) -> tuple[str, str]:
    """(the plain sentence the chat shows, the raw text for its Details fold) for an outside engine's or harness's
    error. A text that is already plain words comes back unchanged, with no details. The plain sentence names no
    engine, URL or status code. Keys never reach either part."""
    t = str(raw or "").strip()
    if not t or not is_raw(t):
        try:                                       # Python's own words without a class name (a YAML or codec message)
            from meshpool_harness.errors import friendly_error
            plain, detail = friendly_error(t)
            if detail:
                return plain, _redact(detail)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "core.errtext.outside")
        return t, ""
    code = _code_of(t)
    low = t.lower()
    limited = False
    if _denied(t):
        plain = MODEL_DENIED
    elif code in (401, 403) or not limit_reached(t) and re.search(r"api.?key|unauthori[sz]ed|invalid.{0,20}token|authenticat", low):
        plain = SIGNIN_ENDED if signed_in() else KEY_REJECTED
    elif limit_reached(t):
        limited = True
        plain = limit_words(t)
    elif code == 429 or re.search(r"rate.?limit|too many requests|quota", low):
        plain = "The model service is limiting requests right now. Wait a minute, then send your message again."
    elif code == 404:
        plain = ("The model service did not recognize the request. Check the model and the endpoint address in Settings, "
                 "or pick another model.")
    elif code is not None and code >= 500:
        plain = "The model service had a problem on its side. Try again in a moment."
    elif code is not None and code >= 400:
        plain = ("The model service refused the request. Check the model in Settings or pick another one, then send your "
                 "message again.")
    elif _REFUSED.search(t):
        plain = ("The model service is not answering. Check that it is running and its address in Settings, then send "
                 "your message again.")
    elif _CUT.search(t):
        plain = "The connection to the model service was cut off. Send your message again."
    elif _SLOW.search(t):
        plain = "The model service did not answer in time. Try again in a moment."
    else:
        plain = "Something went wrong while working on this. Send your message again; the details are below."
    return plain, (scrub(t) if limited else _redact(t))
