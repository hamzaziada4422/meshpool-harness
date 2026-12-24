"""First run in the terminal: the same three steps as the app (key, where to work, bring your setup), then a short
tour, then the session starts.

  meshpool            runs this when there is no API key yet
  meshpool setup      runs it again any time
  meshpool login      only the key step
"""
from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness.agent import brand as B

def _note() -> str:
    from meshpool_harness.core import meshpool_info as MI
    return MI.pricing_note()


KEY_URL = "https://meshpool.ai/auth/signup"          # new users sign up there and create a key
STEPS = 2            # the numbered steps, the same two as the web card: a key, then where it works. Import is optional.


def _p(s: str = "") -> None:
    print(s, flush=True)


def _ask(st, prompt: str, default: str = "") -> str | None:
    try:
        v = input(B.prompt(f"  {st.blue('›')} {prompt}" + (st.dim(f" [{default}]") if default else "") + " ")).strip()
    except (EOFError, KeyboardInterrupt):
        _p()
        return None
    return v or default


def _yes(st, prompt: str, default: bool = True) -> bool | None:
    v = _ask(st, prompt + st.dim(" (Y/n)" if default else " (y/N)"))
    if v is None:
        return None
    return default if not v else v.lower().startswith("y")


def _choose(st, options: list[tuple[str, str]], default: int = 1) -> int | None:
    """Numbered options (label, detail). Returns the 1-based choice."""
    for i, (label, detail) in enumerate(options, 1):
        num = st.blue(f"{i}") if i == default else st.dim(f"{i}")
        _p(f"    {num}  {st.bold(label)}" + (f"  {st.dim(detail)}" if detail else ""))
    _p()
    while True:
        v = _ask(st, "Choose", str(default))
        if v is None:
            return None
        if v.isdigit() and 1 <= int(v) <= len(options):
            return int(v)
        _p(st.amber(f"    Type a number from 1 to {len(options)}."))


def _step(st, n: int | None, title: str, lead: str = "") -> None:
    if n is None:                        # an optional extra, not counted
        _p()
        _p(f"  {st.dim('Optional')}")
        _p(f"  {st.bold(title)}")
        if lead:
            _p(f"  {st.dim(lead)}")
        _p()
        return
    dots = " ".join(st.blue("●") if i <= n else st.dim("○") for i in range(1, STEPS + 1))
    _p()
    _p(f"  {dots}  {st.dim(f'Step {n} of {STEPS}')}")
    _p(f"  {st.bold(title)}")
    if lead:
        _p(f"  {st.dim(lead)}")
    _p()


def _short(p: Path) -> str:
    try:
        return "~/" + str(p.relative_to(Path.home())) if p != Path.home() else "~"
    except ValueError:
        return str(p)


# ---------- step 1: the key ---------------------------------------------------------------------------------------

KEY_ENV = ("MESHPOOL_BASE_URL", "MH_MODEL", "MESHPOOL_API_KEY", "MH_API_KIND", "MH_API_VERSION")


def login_key(st, key: str | None = None, interactive: bool = False, out=None) -> bool:
    """Change the meshpool key from the terminal in one step (`meshpool login`, `/login`): paste it, it is checked with
    one tiny call and saved only when it works, the same request the app's Settings and first run use. Anything a
    custom endpoint left (its address, key header and scheme, a model meshpool does not serve) is cleared with it. With
    no terminal the key is read from standard input, so `meshpool login < key.txt` works too. `out` prints a line (a
    session's own screen for /login); plain print otherwise."""
    say = out or _p
    if key is None:
        if interactive or sys.stdin.isatty():           # /login in a session is always typed at a terminal
            say(st.dim("  Your key stays on this computer, in " + _short(C.config_path())))
            try:
                key = getpass.getpass("  meshpool API key (paste it, then press Enter; it is not shown) > ")
            except (EOFError, KeyboardInterrupt):
                say("")
                return False
        else:
            key = sys.stdin.readline()
    key = (key or "").strip()
    if not key:
        if interactive or sys.stdin.isatty():
            say(st.red("  No key entered. Get one at meshpool.ai, then run meshpool login again."))
        else:                                    # no terminal and nothing on standard input
            say("meshpool login needs a terminal to ask for the key, or the key on standard input "
               "(meshpool login < key.txt). You can also set MESHPOOL_API_KEY=... in the environment.")
        return False
    say(st.dim("  Checking your key..."))
    from meshpool_harness.ui import server as SV
    r = SV.onboard({"provider": "meshpool", "key": key})
    if not r.get("ok"):
        say(st.red("  " + str(r.get("detail") or "The key could not be checked.")))
        return False
    say(st.green("  Saved. meshpool is connected.") if not r.get("no_credit") else
       st.amber("  Saved. Your key works, but your account has no credit left. Add credit at meshpool.ai."))
    from meshpool_harness import provider_setup as PS
    src = PS.key_source()
    if src.get("key_env"):                       # a key the shell sets is used instead of the saved one
        say(st.amber(f"  Note: {src['key_env']} is set in your shell, and meshpool uses it instead of the key saved here. "
                    f"Remove it from your shell profile and open a new terminal."))
    return True


def key_step(st, header: bool = False, n: int | None = None, custom: bool = False) -> bool:
    """Ask for the key, check it with one tiny model call, save it only if it works. With custom, ask for another
    provider's OpenAI-compatible address first. The endpoint, model and key in this process change only when a key is
    saved: a cancel (Ctrl+C, end of input) or failed keys put the old ones back, so a running session never sends the
    old key to the new address."""
    before = {k: os.environ.get(k) for k in KEY_ENV}
    ok = False
    try:
        ok = _key_step(st, header, n, custom)
        return ok
    finally:
        if not ok:
            for k, v in before.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def _check_model(custom: bool) -> str:
    """A model for the key check that the endpoint just entered serves: never a chatgpt: model, which would
    test that sign-in instead of the pasted key."""
    from meshpool_harness import providers as PV
    m = (os.environ.get("MH_MODEL") or "").strip()
    head, sep, bare = m.partition(":")
    if sep and head in PV.PREFIXED:
        from meshpool_harness.providers import DEFAULT_MODEL as _DM
        return bare if custom and bare else _DM
    from meshpool_harness.providers import DEFAULT_MODEL as _DM
    return m or _DM


def _key_title(custom: bool) -> str:
    return "Connect your provider" if custom else "Connect your meshpool account"


def _checking_text(base: str, custom: bool) -> str:
    """The key is checked against the endpoint it was typed for: name that host when it is not Meshpool."""
    from urllib.parse import urlparse
    h = (urlparse(base).hostname or "").lower()
    return f"    Checking your key with {h}..." if custom and h and "meshpool" not in h else "    Checking your key..."


def _key_step(st, header: bool, n: int | None, custom: bool) -> bool:
    from meshpool_harness.cli import ping
    if header:
        _p()
        for row in B.banner(st.depth):
            _p(row)
    title = _key_title(custom)
    where = "Your key stays on this computer, in " + _short(C.config_path())
    if n:
        _step(st, n, title, where)
    elif header:
        _p()
        _p(f"  {st.bold(title)}")
        _p(f"  {st.dim(where)}")
        _p()
    else:
        _p(f"  {st.dim(where)}")
        _p()
    old_base = os.environ.get("MESHPOOL_BASE_URL")
    if custom:
        _p(st.dim("  OpenAI, Anthropic, Azure OpenAI, Groq, Together, Fireworks, Mistral, xAI, DeepSeek, Gemini,"))
        _p(st.dim("  Bedrock, GitHub Models, NVIDIA, Cerebras, Ollama, LM Studio, vLLM, LiteLLM and other servers."))
        _p(st.dim("  Paste the address as your provider shows it; a full Azure call address works too."))
        _p()
        from meshpool_harness import provider_setup as PS
        from meshpool_harness.core import endpoint as EP
        base = _ask(st, "Provider address", old_base if old_base and "meshpool" not in old_base
                    else "https://api.openai.com/v1")
        if not base:
            return False
        try:
            pp = PS.parse(base)
        except PS.SetupError as e:
            _p(st.red(f"  {e}"))
            return False
        os.environ["MESHPOOL_BASE_URL"] = pp.base
        kind, ver = pp.kind, pp.api_version
        _p(st.dim(f"  Recognised: {EP.caps(kind)['label']} at {pp.base}"))
        if EP.is_azure(kind):
            _p(st.dim("  Azure: the model is the deployment name you chose in Azure, and the key is Key 1 or Key 2 "
                      "from Keys and Endpoint."))
            model = _ask(st, "Deployment name", pp.deployment or os.environ.get("MH_MODEL") or "")
            if kind in ("azure-classic", "azure-foundry"):
                ver = _ask(st, "API version", ver or EP.caps(kind)["version"]) or ver
        else:
            model = _ask(st, "Model id", os.environ.get("MH_MODEL") if not (os.environ.get("MH_MODEL") or "").startswith(
                "deepseek-v4") else "gpt-4.1-mini")
        if not model:
            return False
        os.environ["MH_MODEL"] = model
        os.environ["MH_API_KIND"] = "" if kind == "generic" else kind
        os.environ["MH_API_VERSION"] = ver if kind in ("azure-classic", "azure-foundry") else ""
        _p()
    else:
        _p(f"  No key yet? Sign up at {st.blue(KEY_URL)}. {_note()}")
        _p(st.dim("  Copy a key from that page and paste it below."))
        _p()
    reset = {}
    saved_base = (C.read().get("MESHPOOL_BASE_URL") or "").rstrip("/")
    if not custom and saved_base not in ("", "https://llm.meshpool.ai/v1"):
        # Back to the Meshpool key from another provider: its address and model do not apply any more.
        reset = {"MESHPOOL_BASE_URL": "", "MH_MODEL": "", "MH_API_KIND": "", "MH_API_VERSION": ""}
        os.environ["MH_API_KIND"] = os.environ["MH_API_VERSION"] = ""
        os.environ["MESHPOOL_BASE_URL"] = "https://llm.meshpool.ai/v1"
        os.environ.pop("MH_MODEL", None)
    for _ in range(5):
        try:
            key = getpass.getpass(f"  {st.blue('›')} Paste your API key {st.dim('(hidden as you type)')} ").strip()
        except (EOFError, KeyboardInterrupt):
            _p()
            return False
        if not key and custom:
            continue
        if not key:
            _p(st.dim(f"    Get a key at {KEY_URL}, then paste it here. Press Ctrl+C to leave."))
            continue
        os.environ["MESHPOOL_API_KEY"] = key
        _p(st.dim(_checking_text(os.environ["MESHPOOL_BASE_URL"], custom)))
        # the typed endpoint and key, not the saved ones (those win over the environment and went to the new host)
        r = ping(_check_model(custom), base=os.environ["MESHPOOL_BASE_URL"], key=key,
                 kind=os.environ.get("MH_API_KIND", ""), api_version=os.environ.get("MH_API_VERSION", ""))
        if custom and not r["ok"] and (r.get("status") == 404 or "HTTP 404" in r["detail"]) and EP.caps(os.environ.get("MH_API_KIND") or "generic")["wire"] == "openai" \
                and not EP.is_azure(os.environ.get("MH_API_KIND") or "generic"):     # a server that serves /v1 only
            from meshpool_harness import provider_setup as PS
            for cand in PS._candidates(os.environ["MESHPOOL_BASE_URL"])[1:]:
                r2 = ping(_check_model(custom), base=cand, key=key)
                if r2["ok"] or "HTTP 404" not in r2["detail"]:
                    r = r2
                    os.environ["MESHPOOL_BASE_URL"] = cand
                    break
        save = {"MESHPOOL_API_KEY": key, **reset}
        if custom:
            save.update(MESHPOOL_BASE_URL=os.environ["MESHPOOL_BASE_URL"], MH_MODEL=os.environ["MH_MODEL"],
                        MH_API_KIND=os.environ.get("MH_API_KIND", ""), MH_API_VERSION=os.environ.get("MH_API_VERSION", ""))
            save["MH_API_WIRE"] = EP.wire_of(os.environ.get("MH_API_KIND") or EP.detect(os.environ["MESHPOOL_BASE_URL"]))
        meshpool = "https://llm.meshpool.ai/v1"
        if ((save.get("MESHPOOL_BASE_URL", saved_base) or meshpool).rstrip("/") != (saved_base or meshpool)):
            save.update(MH_AUTH_HEADER="", MH_AUTH_SCHEME="")   # the old endpoint's key header is not this one's
        if r["ok"]:
            C.write(save)
            _use("custom" if custom else "meshpool")
            _p(f"    {st.green('✓')} Connected. {r['model']} answered in {r['seconds']} s.")
            return True
        msg = r["detail"]
        # ping() moves the status out of the text ("meshpool HTTP 400: ..." becomes status=400 and the plain words)
        status = int(r.get("status") or 0)
        if not status:
            import re
            m = re.search(r"HTTP (\d{3})", msg)
            status = int(m.group(1)) if m else 0
        if status in (401, 403) or "rejected the API key" in msg:
            _p(st.red("    That key did not work. Check you copied all of it, then paste it again."))
            continue
        if status:
            # The endpoint answered, so the network is fine: a wrong model id or address, or no quota. Do not save it.
            _p(st.red(f"    The endpoint answered with an error (HTTP {status}): {msg[:200]}"))
            _p(st.dim("    Check the model name and address, then try again."))
            continue
        # The key may be fine and the network is the problem: keep it, say what happened.
        C.write(save)
        _use("custom" if custom else "meshpool")
        _p(st.amber(f"    Saved, but meshpool could not reach the model: {msg[:200]}"))
        _p(st.dim("    Check your internet connection. `meshpool check --live` tests it again."))
        return True
    return False                                  # key_step puts the old endpoint, model and key back


def _use(which: str) -> None:
    from meshpool_harness import harnesses as HR
    HR.use_provider(which)


SUBS = {"chatgpt": ("ChatGPT", "ChatGPT Plus, Pro or Business", None)}   # None: the pinned harnesses.CODEX_CLI


def sub_step(st, which: str) -> bool:
    """Sign in to a ChatGPT subscription with the official Codex sign-in, right here."""
    import subprocess
    from meshpool_harness import harnesses as HR
    name, plans, pkg = SUBS[which]
    pkg = pkg or HR.CODEX_CLI                     # one pinned version, never @latest (PA-core-05)
    login = HR.LOGINS[which]
    if HR.signed_in(login):
        _p(f"    {st.green('✓')} You are already signed in to {name} on this computer.")
        _use(which)
        return True
    from meshpool_harness import bundled
    if bundled.packaged():                        # Codex's sign-in is not part of the installed app
        _p(st.amber(f"    Signing in to {name} needs Codex, which is not part of the meshpool app."))
        _p(st.dim("    Sign in once from a terminal with `npm install -g @openai/codex` and `codex login`, then run "
                  "`meshpool setup` again, or choose the meshpool API key."))
        return False
    npx = HR.runner("npx")                        # the bundled Node's npx when there is one, else PATH's
    if not npx:
        _p(st.amber(f"    Signing in to {name} needs Node.js, which is not installed."))
        _p(st.dim("    Install it from https://nodejs.org (the LTS version), then run `meshpool setup` again."))
        return False
    _p(f"  Usage comes out of your {plans} plan. No API key needed.")
    _p()
    _p(st.dim("    Your browser opens for the ChatGPT sign-in. Come back here when it says you are signed in."))
    cmd = [npx, "-y", pkg, "login"]
    if _ask(st, "Press Enter to sign in") is None:
        return False
    try:
        subprocess.run(cmd)
    except (OSError, KeyboardInterrupt):
        pass
    if HR.signed_in(login):
        _p(f"    {st.green('✓')} Signed in to {name}.")
        _use(which)
        return True
    _p(st.red(f"    Not signed in to {name} yet."))
    return False


def _agent_note(st) -> None:
    """Say which agent runs by default, and on what."""
    from meshpool_harness import harnesses as HR
    try:
        h = HR.get(HR.default_for("code"))
    except (KeyError, ValueError):
        return
    _p(f"    {st.green('✓')} Your agent: {h['name']}" + (f", on {h['runs_on']}." if h.get("runs_on") else "."))


def provider_step(st, n: int = 1) -> bool:
    """Step 1: sign in to meshpool (0.0.47). Sign in with meshpool is the only way to connect, as in the app: the
    browser opens (or a device code shows), and the app saves what the sign-in returns. The old key menu below is
    reached only when sign-in is switched off on this computer or the gateway has no sign-in service (a test gateway)."""
    from meshpool_harness.core import meshpool_signin as MS
    if MS.enabled():
        _step(st, n, "Sign in to meshpool", "Your browser opens meshpool's sign-in page. There is nothing to paste.")
        from meshpool_harness import cli_app
        if os.environ.get("MESHPOOL_API_KEY") and _yes(st, "You are already signed in. Keep this sign-in?"):
            _use("meshpool")
            _agent_note(st)
            return True
        rc = cli_app.login_signin([], say=lambda t: _p("  " + t))
        if rc == 0:
            _use("meshpool")
            _agent_note(st)
            return True
        if rc is not None:
            return False
    _step(st, n, "Choose how meshpool runs", "You can change this any time with `meshpool setup`.")
    from meshpool_harness import harnesses as HR
    from meshpool_harness import providers as PV
    cur = HR.provider()
    opts = [("meshpool", "meshpool API key", "recommended: every model on one key, at the prices on meshpool.ai/pricing"),
            ("custom", "Another API key", "OpenAI or any OpenAI-compatible provider"),
            ("chatgpt", "ChatGPT subscription", "your ChatGPT Plus, Pro or Business plan, for meshpool's agents, "
                                                "Pi, Hermes and Codex")]
    opts = [o for o in opts if o[0] in ("meshpool", "custom") or o[0] == cur or PV.signins_on()]
    d = next((i for i, o in enumerate(opts, 1) if o[0] == cur), 1)
    while True:
        c = _choose(st, [(o[1], o[2]) for o in opts], d) if len(opts) > 1 else 1
        if c is None:
            return False
        which = opts[c - 1][0]
        _p()
        if which in SUBS:
            ok = sub_step(st, which)
        else:
            has = bool(os.environ.get("MESHPOOL_API_KEY")) and which == cur
            if has:
                _p(f"    {st.green('✓')} Your key is saved (ends {os.environ['MESHPOOL_API_KEY'][-4:]}).")
                keep = _yes(st, "Keep it?")
                if keep is None:
                    return False
                if keep:
                    _use(which)
                    _agent_note(st)
                    return True
            ok = key_step(st, custom=which == "custom")
        if ok:
            _agent_note(st)
            return True
        if len(opts) == 1:
            return False
        _p()
        _p(st.dim("  Choose again, or press Ctrl+C to leave."))
        _p()


# ---------- step 2: where it works and what it may do -------------------------------------------------------------

def _where_step(st, start: Path) -> Path | None:
    _step(st, 2, "Choose where meshpool works",
          "It reads and changes files only in the folder you start it in, and its subfolders.")
    projects = C.default_projects()          # ~/meshpool projects, or the ~/Meshpool Projects an older install made
    broad = start in (Path.home(), Path(start.anchor))
    opts = [(projects.name, _short(projects) + ", a folder for your work")]
    if not broad:
        opts.insert(0, ("This folder", _short(start)))
    opts.append(("Another folder", "type its path"))
    c = _choose(st, opts, 1)
    if c is None:
        return None
    label = opts[c - 1][0]
    if label == "This folder":
        folder = start
    elif label == projects.name:
        folder = projects
    else:
        while True:
            v = _ask(st, "Folder path")
            if v is None:
                return None
            if not v.strip():
                continue                                  # nothing typed: ask again, do not pick the current folder
            folder = Path(os.path.expandvars(v.strip().strip("'\""))).expanduser()
            if folder.is_dir():
                break
            if v and _yes(st, f"{_short(folder)} does not exist. Create it?"):
                break
    folder.mkdir(parents=True, exist_ok=True)
    folder = folder.resolve()
    _p(f"    {st.green('✓')} Working in {_short(folder)}")

    _p()
    _p(f"  {st.bold('What can it do without asking?')}")
    _p()
    modes = [(k, C.MODE_INFO[k][0], C.MODE_INFO[k][1] + (" (recommended)" if k == "bypass" else "")) for k in
             ("bypass", "auto", "edits", "ask")]
    cur = C.permission_mode()
    d = next((i for i, m in enumerate(modes, 1) if m[0] == cur), 1)
    c = _choose(st, [(m[1], m[2]) for m in modes], d)
    if c is None:
        return None
    C.write({"MH_AGENT_PERMISSIONS": modes[c - 1][0]})
    os.environ["MH_AGENT_PERMISSIONS"] = modes[c - 1][0]
    _p(f"    {st.green('✓')} {modes[c - 1][1]}. Change it any time with /auto.")
    return folder


# ---------- step 3: bring your setup ------------------------------------------------------------------------------

def _import_step(st) -> bool:
    _step(st, None, "Bring your setup", "Your skills, tools and what your current assistant knows about you.")
    try:
        from meshpool_harness import importer
        found = importer.scan()
    except Exception as e:  # noqa: BLE001
        _p(st.dim(f"    Skipped: could not look for them ({e})."))
        return True
    rows = [r for r in found["skills"] + found["mcp"] if not r.get("exists") and r.get("suggested", True)]
    if not rows:
        _p(st.dim("    Nothing new found on this computer. You can add skills and MCP servers later (meshpool ui)."))
        return True
    skills = [r for r in rows if r["kind"] == "skill"]
    mcp = [r for r in rows if r["kind"] != "skill"]
    sources = sorted({r["source"] for r in rows})
    parts = ([f"{len(skills)} skill{'s' * (len(skills) != 1)}"] if skills else []) + \
            ([f"{len(mcp)} MCP server{'s' * (len(mcp) != 1)}"] if mcp else [])
    _p(f"  Found {' and '.join(parts)} in {', '.join(sources)}:")
    names = [r["name"] for r in rows]
    _p(st.dim("    " + ", ".join(names[:12]) + (f" and {len(names) - 12} more" if len(names) > 12 else "")))
    _p()
    yes = _yes(st, "Import them?")
    if yes is None:
        return False
    if yes:
        done = importer.run([r["key"] for r in rows])
        _p(f"    {st.green('✓')} Imported {len(done['skills'])} skills and {len(done['mcp'])} MCP servers.")
        for err in done["errors"][:5]:
            _p(st.amber("    " + err))
    else:
        _p(st.dim("    Skipped. You can import them later in the app (meshpool ui)."))
    return True


def _copy(text: str) -> bool:
    import shutil
    import subprocess
    for cmd in (["pbcopy"], ["clip"], ["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-ib"]):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=text.encode("utf-16le" if cmd[0] == "clip" else "utf-8"), timeout=5,
                               check=True)
                return True
            except Exception:  # noqa: BLE001
                continue
    return False


def _paste(st) -> str | None:
    _p(st.dim("  Paste the answer below. When it is all in, type a single . on its own line and press Enter."))
    _p()
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        except KeyboardInterrupt:
            _p()
            return None
        if line.strip() == ".":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def context_step(st, header: bool = True) -> bool:
    """Bring your chats and context: a ChatGPT or Claude export (every chat becomes a thread; projects become skills;
    lasting facts become memory), the Claude Code and Codex sessions on this computer, or an assistant's answer to
    a prompt (instructions and memory)."""
    from meshpool_harness import chat_import as CI
    from meshpool_harness import importer
    if header:
        _p()
        _p(f"  {st.bold('Bring your chats and context')}")
        _p(f"  {st.dim('Old chats come over as chats you can search and continue. Nothing leaves this computer.')}")
        _p()
    local = {k: v for k, v in CI.scan_local().items() if v["found"] > v["imported"]}
    opts = [("zip", "Import a ChatGPT or Claude export (.zip)", "your chats, projects and what it knows about you")]
    if local:
        opts.append(("local", "Import sessions from this computer",
                     ", ".join(f"{v['name']}: {v['found'] - v['imported']} new" for v in local.values())))
    opts += [("paste", "Paste from ChatGPT, Claude or Gemini", "copy a prompt there, paste its answer here"),
             ("skip", "Skip", "do it later with /import or meshpool import")]
    c = _choose(st, [(o[1], o[2]) for o in opts], 1)
    if c is None:
        return False
    pick = opts[c - 1][0]
    if pick == "skip":
        return True
    if pick == "local":
        _p(st.dim("    Importing..."))
        r = CI.import_local(list(local))
        _p(f"    {st.green('✓')} Imported {r['imported']} sessions as chats"
           + (st.dim(f" ({r['skipped']} were already here)") if r["skipped"] else "") + ". They open in their project "
           "folders.")
        return True
    if pick == "paste":
        prompt = importer.context_prompt()
        copied = _copy(prompt)
        _p()
        _p("  " + (st.green("✓") + " Copied this prompt. " if copied else "Copy this prompt. ")
           + "Paste it into ChatGPT, Claude or Gemini, then copy the whole answer:")
        _p()
        for line in prompt.splitlines():
            _p(st.dim("    " + line))
        _p()
        text = _paste(st)
        if not text:
            _p(st.dim("    Nothing pasted. Run /import any time."))
            return True
        r = importer.import_context_text(text)
        _p(f"    {st.green('✓')} Imported {r['instructions']} instructions and {r['memory']} facts into memory."
           + (st.dim(f" Skipped {len(r['skipped'])} (secrets or system instructions).") if r["skipped"] else ""))
        return True
    _p(st.dim("  ChatGPT: Settings, Data controls, Export data. Claude: Settings, Privacy, Export data."))
    _p(st.dim("  Both email you a .zip. Keep it zipped."))
    while True:
        v = _ask(st, "Path to the .zip " + st.dim("(you can drag the file into this window)"))
        if not v:
            return v is not None
        path = Path(v.strip().strip("'\"").replace("\\ ", " ")).expanduser()
        if path.is_file():
            break
        _p(st.amber(f"    No file at {path}."))
    _p(st.dim("    Importing your export..."))
    try:
        r = CI.import_export(str(path))
    except Exception as e:  # noqa: BLE001
        _p(st.red(f"    Could not import it: {e}"))
        return True
    _p(f"    {st.green('✓')} {'Claude' if r['kind'] == 'claude' else 'ChatGPT'} export: {r['imported']} chats"
       + (f" ({r['skipped']} were already here)" if r["skipped"] else "")
       + f", {len(r['skills'])} project skills, {r['memory']} facts into memory, {r['instructions']} instructions.")
    _p(st.dim("    Find them in the app (meshpool ui), or ask the agent about an old chat."))
    return True


# ---------- the tour ----------------------------------------------------------------------------------------------

def tour(st) -> None:
    _p()
    _p(f"  {st.green('✓')} {st.bold('You are set up.')} Here is how it works:")
    _p()
    rows = [("Just type what you want", 'e.g. "summarize the PDFs here" or "fix the failing test"'),
            ("Enter", "sends it. End a line with \\ to keep typing"),
            ("Ctrl+C", "stops the current step. Twice quits"),
            ("/help", "all commands. /model switches models, /import brings your old chats"),
            ("meshpool", "starts it again later, in any folder"),
            ("meshpool ui", "the full app in your browser")]
    w = max(len(a) for a, _ in rows)
    for a, b in rows:
        _p(f"    {st.blue(a.ljust(w))}  {st.dim(b)}")
    _p()


def run(start: str | None = None, st=None) -> Path | None:
    """The whole walkthrough. Returns the folder to start the session in, or None if the user left."""
    from meshpool_harness.agent.tui import Style, _enable_ansi
    st = st or Style(_enable_ansi())
    if not sys.stdin.isatty():
        print(f"meshpool setup needs a terminal. Run `meshpool setup` in Terminal, "
              f"or add MESHPOOL_API_KEY=... to {C.config_path()}", file=sys.stderr)
        return None
    C.load_into_env()
    _p()
    if os.environ.pop("MESHPOOL_FROM_INSTALLER", ""):     # the installer just showed the logo
        _p(f"  {st.bold('Welcome to meshpool.')} {st.dim('Two quick steps and you can start.')}")
    else:
        for row in B.banner(st.depth, ["", st.bold("Welcome to meshpool."),
                                       st.dim("Two quick steps and you can start.")]):
            _p(row)
    if not provider_step(st, 1):
        _p(st.red("  Setup stopped. Run `meshpool setup` to finish it."))
        return None
    folder = _where_step(st, Path(start or os.getcwd()).resolve())
    if folder is None or not _import_step(st) or not context_step(st):
        return None
    C.write({"MH_CLI_ONBOARDED": "1"})
    tour(st)
    return folder
