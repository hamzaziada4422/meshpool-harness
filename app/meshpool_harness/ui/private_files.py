"""Which data files beside a web page hold keys or passwords, so that the preview does not give them to the page
(preview_site.py). The page can read what it gets and send it anywhere, and nobody is asked first.

A name is read as words: my-passwords, prodSecrets, "API key 2" and token_github all say what is inside, wherever the
telling word is. The same word in an ordinary name does not count: design-tokens, secret-santa, password-reset,
answer-key. Some key files have a name that says nothing (Google calls one <project>-1a2b3c.json), so what is inside is
looked at too, for the shapes only a real key has."""
from __future__ import annotations

import re

_WORD = re.compile(r"[^\W\d_]+")
_HUMP = re.compile(r"(?<=[a-z\d])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
# These say whose it is or which copy, never what it is: token-prod and github_token_old are both a token.
_ASIDE = frozenset("""my our the all list main default root prod production dev development staging stage test testing live
    local old new copy final backup bak example sample github gitlab bitbucket google gcp aws azure openai anthropic claude gemini
    stripe paypal slack telegram discord twilio sendgrid firebase supabase vercel netlify cloudflare npm pypi huggingface hf""".split())
# Private wherever they are in the name.
_ALWAYS = re.compile(
    r"\b\w*(secrets|credentials?|passwd|passcodes?|passphrases?)\b"
    r"|\b(\w*api|ssh|secret|private|access|encryption|signing) ?keys?\b|\b(client|consumer|app) ?secret\b"
    r"|\b(api|access|auth|refresh|bearer|session) ?tokens?\b|\bid (rsa|dsa|ecdsa|ed)\b"
    r"|\bservice ?accounts?\b|\badminsdk\b|\b(recovery|backup) ?codes?\b|\b(seed|recovery|secret) ?phrases?\b"
    r"|\b(keychain|keystore|kubeconfig|keepass|lastpass|bitwarden)\b|\bكلم(ة|ه|ات) (ال)?(سر|مرور)\b")
_PASSWORD = re.compile(r"\b\w*passwords?\b")
_ABOUT_PASSWORDS = re.compile(r"\b(forgot|forgotten|reset|change|strength|policy|rules|generator|checker|meter|tips|common)\b")
# Private when the name ends with it: secret-santa and key-figures are something else.
_LAST = re.compile(r"\b\w*(secret|tokens?)$|\b(keys?|cookies|logins|dotenv)$|^(auth|oauth)$")
_ORDINARY = re.compile(
    r"\b(design|colou?rs?|themes?|styles?|spacing|typography|fonts?|figma|ui|brand|css|dark|light|semantic|components?|primitives?"
    r"|radius|shadows?|special|added|answers?|piano|music|public|shortcuts?|keyboard|hot|arrow|legend|translations?|sort|recipes?)\b")
_FOLDER = re.compile(r"secrets?|credentials?|private[-_ ]?keys?", re.I)
# Example keys from a manual (AWS prints AKIA...EXAMPLE) are not keys.
_INSIDE = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY|\bsk-(?:ant|proj|or|svcacct)-[\w-]{20}|\bsk-[A-Za-z0-9]{32}|\b[sr]k_live_[A-Za-z0-9]{16}"
    rb"|\bgh[pousr]_[A-Za-z0-9]{36}|\bgithub_pat_\w{40}|\bxox[abprs]-[A-Za-z0-9-]{20}|\bAKIA(?![0-9A-Z]*EXAMPLE)[0-9A-Z]{16}\b")


def _words(name: str) -> list:
    return [w.lower() for w in _WORD.findall(_HUMP.sub(" ", name))]


def private_name(name: str, ext: str) -> bool:
    """Whether a data file's name (without ext, its last ending) says that it holds keys or passwords."""
    words = _words(name)
    text = " ".join(words)
    if _ALWAYS.search(text) or (_PASSWORD.search(text) and not _ABOUT_PASSWORDS.search(text)):
        return True
    left = [w for w in words if w not in _ASIDE]
    if left[-1:] == ["env"]:                          # a copy of .env (env.txt, prod.env.txt); a page's own settings are in env.json
        return ext != ".json" or len(words) > 1
    return bool(_LAST.search(" ".join(left))) and not _ORDINARY.search(text)


def private_folder(name: str, data: bool) -> bool:
    """Whether a folder's name says so. A folder about passwords can hold pages, so then only its data files count."""
    if _FOLDER.fullmatch(name):
        return True
    text = " ".join(_words(name))
    return data and bool(_ALWAYS.search(text) or text == "keys" or re.search(r"\b\w*passwords\b", text))


def private_inside(data: bytes) -> bool:
    return bool(_INSIDE.search(data))
