"""Install and first-run fixes from the consolidated audit (M01 to M04, M19 to M30).

Each test names the finding. Shell installers run for real against fake tools; install.ps1 cannot run here (no
PowerShell), so it is checked by text, like test_installer_release_pin.py does.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"
needs_sh = pytest.mark.skipif(sys.platform == "win32" or not shutil.which("sh"), reason="install.sh is for macOS and Linux")


def _env(tmp_path: Path, **extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MESHPOOL", "MH_")) and "proxy" not in k.lower()}
    env.update(HOME=str(tmp_path / "home"), MESHPOOL_HOME=str(tmp_path / "data"), PYTHONPATH=str(APP), NO_COLOR="1",
               MH_ENDPOINT_PRICES="0", MH_USAGE_LEDGER="0", PYTHONDONTWRITEBYTECODE="1")
    (tmp_path / "home").mkdir(exist_ok=True)
    env.update(extra)
    return env


def _mp(tmp_path: Path, *args: str, **env) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "meshpool_harness", *args], cwd=str(tmp_path), env=_env(tmp_path, **env),
                          capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)


# ---- M02 / M01: shadow, keyless ---------------------------------------------------------------------------------

def _rows(path: Path, rows: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", "utf-8")
    return path


def test_shadow_prices_supplied_counts_by_hand_with_no_key_and_no_cache_invention(tmp_path):
    """M02: 1M in = 150k fresh + 800k cached + 50k write, 100k out, on the gateway card (0.27 / 1.08), no published
    cache rate: every input token is billed at 0.27, so 0.27 x 1.0 + 0.108 = 0.378 (audit section 5.2)."""
    f = _rows(tmp_path / "u.jsonl", [{"model": "deepseek-v4.1-flash", "in": 1_000_000, "out": 100_000,
                                      "cached": 800_000, "cache_write": 50_000}])
    r = _mp(tmp_path, "shadow", str(f))
    assert r.returncode == 0, r.stderr
    assert "$0.38" in r.stdout and "No model call" not in r.stdout.split("meshpool shadow report")[0]
    assert "USD" in r.stdout and "made no model call" in r.stdout and "Measured:" in r.stdout and "Estimated:" in r.stdout
    assert "Spending cap" in r.stdout
    assert "not published" in r.stdout            # the unpublished cache rate is said, not hidden
    assert "MESHPOOL_API_KEY" not in r.stdout


def test_shadow_signed_saving_is_negative_when_the_gateway_costs_more_than_list(tmp_path):
    """The 1M in + 1M out gateway bill is 1.35 against DeepSeek's off-peak list 0.75, so the saving is -0.60."""
    f = _rows(tmp_path / "u.jsonl", [{"model": "deepseek-v4.1-flash", "in": 1_000_000, "out": 1_000_000}])
    r = _mp(tmp_path, "shadow", str(f), "--json")
    assert r.returncode == 0, r.stderr
    t = json.loads(r.stdout)["total"]
    assert t["billed"] == pytest.approx(1.35) and t["list"] == pytest.approx(0.75) and t["saved"] == pytest.approx(-0.60)
    text = _mp(tmp_path, "shadow", str(f)).stdout
    assert "costs more by $0.60" in text and "list price" in text


def test_shadow_scrubs_personal_data_in_free_text(tmp_path):
    f = _rows(tmp_path / "u.jsonl", [{"model": "ana.lopez@example.com gpt-6-luna", "in": 10, "out": 5},
                                     {"model": "deepseek-v4.1-flash", "in": 10, "out": 5, "note": "call +1 415 555 0100"}])
    r = _mp(tmp_path, "shadow", str(f))
    assert r.returncode == 0
    assert "ana.lopez" not in r.stdout and "example.com" not in r.stdout and "415 555" not in r.stdout


def test_shadow_with_no_usage_says_so_and_invents_nothing(tmp_path):
    r = _mp(tmp_path, "shadow")
    assert r.returncode == 0
    assert "No usage yet" in r.stdout and "does not invent" in r.stdout and "--sample" in r.stdout
    assert "$" not in r.stdout.replace("`", "")


def test_shadow_sample_is_labelled_as_a_sample(tmp_path):
    r = _mp(tmp_path, "shadow", "--sample")
    assert r.returncode == 0
    assert "SAMPLE DATA" in r.stdout and "not your usage" in r.stdout


def test_shadow_reads_a_ledger_folder_and_a_missing_path_fails_plainly(tmp_path):
    led = tmp_path / "ledger"
    led.mkdir()
    _rows(led / "calls-2026-12.jsonl", [{"model": "deepseek-v4.1-flash", "in": 1000, "out": 100, "est": True, "ts": 1}])
    r = _mp(tmp_path, "shadow", str(led))
    assert r.returncode == 0 and "Estimated: 1 of 1" not in r.stdout and "Estimated: 1" in r.stdout
    bad = _mp(tmp_path, "shadow", str(tmp_path / "nope.jsonl"))
    assert bad.returncode == 2 and "was not found" in bad.stderr


def test_shadow_sub_cent_amounts_keep_their_digits():
    from meshpool_harness.shadow import money
    assert money(0.0000008) != "$0.00" and money(0.0000008).startswith("$0.0000008")
    assert money(-0.6) == "-$0.60" and money(0) == "$0.00" and money(None) == "unknown"


# ---- M01: no key says what to do ---------------------------------------------------------------------------------

def test_keyless_request_points_at_shadow_and_does_not_pretend_an_answer(tmp_path):
    r = _mp(tmp_path, "-p", "say hi")
    assert r.returncode != 0
    assert "No API key" in r.stderr and "meshpool shadow" in r.stderr


# ---- M03 / M04 --------------------------------------------------------------------------------------------------

def test_terminal_setup_lists_another_api_key_with_no_flag(monkeypatch):
    from meshpool_harness.agent import onboard as OB
    seen = {}

    def choose(st, opts, d):
        seen["labels"] = [o[0] for o in opts]
        return None
    monkeypatch.delenv("MESHPOOL_SIGNINS", raising=False)
    monkeypatch.setattr(OB, "_choose", choose)
    monkeypatch.setattr(OB, "_p", lambda *a, **k: None)

    class St:
        def __getattr__(self, n):
            return lambda s="": s
    OB.provider_step(St(), 1)
    assert seen["labels"] == ["meshpool API key", "Another API key"]


def test_terminal_empty_key_never_opens_a_browser(monkeypatch):
    src = (APP / "meshpool_harness" / "agent" / "onboard.py").read_text("utf-8")
    assert "webbrowser" not in src


def test_terminal_and_web_count_the_same_two_steps():
    from meshpool_harness.agent import onboard as OB
    assert OB.STEPS == 2
    js = (APP / "meshpool_harness" / "ui" / "app.js").read_text("utf-8")
    assert 'store("onbFull") ? 2 : 1' in js


# ---- M28: uninstall ---------------------------------------------------------------------------------------------

def test_uninstall_removes_the_install_keeps_the_data_and_unknown_words_are_not_chats(tmp_path):
    cli = tmp_path / "cli"
    (cli / "app").mkdir(parents=True)
    (cli / "venv").mkdir()
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    shim = bin_ / "meshpool"
    shim.write_text(f'#!/bin/sh\nPYTHONPATH="{cli}/app" exec "{cli}/venv/bin/python" "{cli}/app/meshpool_launch.py" "$@"\n')
    data = tmp_path / "data"
    data.mkdir()
    (data / "meshpool.config").write_text("MESHPOOL_API_KEY=sk-test\n")
    rc = tmp_path / "home" / ".zshrc"
    rc.parent.mkdir(exist_ok=True)
    rc.write_text(f'alias a=b\n\n# Added by the meshpool installer\nexport PATH="{bin_}:$PATH"\n')
    r = _mp(tmp_path, "uninstall", MESHPOOL_DIR=str(cli), MESHPOOL_BIN=str(bin_))
    assert r.returncode == 0, r.stdout + r.stderr
    assert not shim.exists() and not cli.exists()
    assert (data / "meshpool.config").exists() and str(data) in r.stdout and "No API key" not in r.stdout + r.stderr
    assert "meshpool installer" not in rc.read_text() and "alias a=b" in rc.read_text()
    again = _mp(tmp_path, "uninstall", MESHPOOL_DIR=str(cli), MESHPOOL_BIN=str(bin_))
    assert again.returncode == 0 and "no terminal install" in again.stdout


def test_a_mistyped_command_is_not_sent_as_a_chat(tmp_path):
    r = _mp(tmp_path, "not-a-command")
    assert r.returncode == 2 and "unknown command" in r.stderr and "No API key" not in r.stdout + r.stderr


@needs_sh
def test_install_sh_uninstall_with_nothing_installed_is_a_clean_no_op(tmp_path):
    env = _env(tmp_path, MESHPOOL_DIR=str(tmp_path / "cli"), MESHPOOL_BIN=str(tmp_path / "bin"))
    r = subprocess.run(["sh", str(ROOT / "install.sh"), "--uninstall"], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    assert r.returncode == 0 and "Nothing was removed" in r.stdout
    assert not (tmp_path / "cli").exists()


# ---- M19: ensurepip missing is not "no Python" ------------------------------------------------------------------

@needs_sh
def test_missing_venv_part_is_not_reported_as_missing_python(tmp_path):
    fake = tmp_path / "fakebin"
    fake.mkdir()
    py = fake / "python3"
    py.write_text('#!/bin/sh\ncase "$*" in\n  *ensurepip*) exit 1 ;;\n  *platform.python_version*) echo 3.12.3 ;;\nesac\nexit 0\n')
    py.chmod(0o755)
    for v in ("3.13", "3.12", "3.11", "3.10"):
        (fake / f"python{v}").symlink_to(py)
    curl = fake / "curl"
    curl.write_text("#!/bin/sh\nexit 22\n")
    curl.chmod(0o755)
    src = tmp_path / "src"
    (src / "app").mkdir(parents=True)
    (src / "packaging").mkdir()
    env = _env(tmp_path, MESHPOOL_DIR=str(tmp_path / "cli"), MESHPOOL_BIN=str(tmp_path / "bin"), MESHPOOL_NO_SETUP="1",
               MESHPOOL_SRC=str(src), PATH=f"{fake}{os.pathsep}/usr/bin:/bin")
    r = subprocess.run(["sh", str(ROOT / "install.sh")], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    out = r.stdout + r.stderr
    assert "does not have 3.10 or later" not in out
    assert "Your Python 3.12.3 is missing its venv part" in out and "python3-venv" in out


@needs_sh
def test_install_sh_installs_the_new_app_only_after_packages_succeed():
    sh = (ROOT / "install.sh").read_text("utf-8")
    assert sh.index('pip install -q --disable-pip-version-check -r') < sh.index('mv "$DIR/app.new" "$DIR/app"')


# ---- M01 end of installer, M26, M30 -----------------------------------------------------------------------------

@needs_sh
def test_install_ends_with_a_keyless_report_and_says_what_a_terminal_install_cannot_check(tmp_path):
    env = _env(tmp_path, MESHPOOL_DIR=str(tmp_path / "cli"), MESHPOOL_BIN=str(tmp_path / "bin"), MESHPOOL_NO_SETUP="1",
               MESHPOOL_SRC=str(ROOT), SHELL="/bin/sh")
    vbin = tmp_path / "cli" / "venv" / "bin"
    vbin.mkdir(parents=True)
    fake = vbin / "python"
    fake.write_text(f'#!/bin/sh\ncase "$*" in *"-m pip"*) exit 0 ;; esac\nexec "{sys.executable}" "$@"\n')
    fake.chmod(0o755)
    r = subprocess.run(["sh", str(ROOT / "install.sh")], env=env, capture_output=True, text=True, timeout=300,
                       stdin=subprocess.DEVNULL)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert "SAMPLE DATA" in out and "meshpool shadow report" in out
    if sys.platform.startswith("linux"):
        assert "cannot recalculate Excel formulas" in out and "Meshpool-Linux-x64.tar.gz" in out
    assert "Meshpool is" not in out


def test_user_visible_installer_strings_say_meshpool_in_lowercase():
    """M30: the product name is lowercase in what a person reads. File and folder names (Meshpool.dmg, Meshpool-Setup.exe,
    the unpacked Meshpool folder) keep their case; that is an owner decision (D10)."""
    bare = re.compile(r"(?<![/\\$.\w-])Meshpool(?![\w.\-/\\])")
    for f in ("install.sh", "install.ps1", "packaging/linux/install.sh", "packaging/linux/meshpool"):
        for n, line in enumerate((ROOT / f).read_text("utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            line = line.replace("cd Meshpool", "").replace("grep -qx Meshpool", "").replace("$AS/Meshpool/", "").replace("older Meshpool folder", "").replace('"Meshpool"', "")
            assert not bare.search(line), (f, n, line.strip())


# ---- M24: one data folder on Linux ------------------------------------------------------------------------------

@needs_sh
def test_linux_launcher_uses_the_cli_data_folder_and_moves_an_old_one(tmp_path):
    root = tmp_path / "Meshpool"
    (root / "python" / "bin").mkdir(parents=True)
    shutil.copy(ROOT / "packaging" / "linux" / "meshpool", root / "meshpool")
    py = root / "python" / "bin" / "python3"
    py.write_text('#!/bin/sh\necho "$MESHPOOL_HOME"\n')
    py.chmod(0o755)
    home = tmp_path / "home"
    (home / ".config" / "meshpool").mkdir(parents=True)
    (home / ".config" / "meshpool" / "meshpool.config").write_text("MESHPOOL_API_KEY=sk-old\n")
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    out = subprocess.run(["bash", str(root / "meshpool")], env=env, capture_output=True, text=True, timeout=30).stdout.strip()
    assert out == str(home / ".local" / "share" / "meshpool")
    assert (home / ".local" / "share" / "meshpool" / "meshpool.config").read_text() == "MESHPOOL_API_KEY=sk-old\n"
    assert not (home / ".config" / "meshpool").exists()


# ---- M21 / M22 / M23: install.ps1, by text ----------------------------------------------------------------------

def test_install_ps1_ready_reads_the_file_setup_writes():
    ps = (ROOT / "install.ps1").read_text("utf-8")
    body = ps[ps.index("function Get-SettingsFile"):ps.index("# Straight into setup")]
    assert "$env:APPDATA" in body and "MESHPOOL_HOME" in body and "MESHPOOL_CONFIG" in body and "meshpool.config" in body
    assert 'catch {}' not in ps[ps.index("# Straight into setup"):ps.index("Say \"  ${Dim}meshpool ui")]


def test_install_ps1_can_install_the_app_from_irm_iex_and_a_failure_is_not_a_success():
    ps = (ROOT / "install.ps1").read_text("utf-8")
    assert 'MESHPOOL_APP -eq "1"' in ps
    assert "Write-Error \"meshpool was not installed.\" -ErrorAction SilentlyContinue" in ps
    assert "is not in $ExeDir" in ps and 'shell:AppsFolder' not in ps
    readme = (ROOT / "README.md").read_text("utf-8")
    assert 'MESHPOOL_APP = "1"' in readme


def test_install_ps1_keeps_the_old_app_until_pip_succeeds_and_supports_a_local_checkout():
    ps = (ROOT / "install.ps1").read_text("utf-8")
    assert "MESHPOOL_SRC" in ps and 'app.new' in ps
    assert ps.index('"-r", "$($Src.FullName)\\packaging\\requirements-cli.txt"') < ps.index('Move-Item "$Dir\\app.new" "$Dir\\app"')
    assert "Windows on ARM" in ps and "-Uninstall" in ps


# ---- M25 / M29: README ------------------------------------------------------------------------------------------

def test_readme_has_the_linux_unpack_steps_and_a_keyless_command():
    readme = (ROOT / "README.md").read_text("utf-8")
    assert "tar -xzf ~/Downloads/Meshpool-Linux-x64.tar.gz -C ~/.local/share" in readme
    assert "~/.local/share/Meshpool/install.sh" in readme
    assert "meshpool shadow" in readme and "meshpool uninstall" in readme
    assert "cannot recalculate Excel formulas" in readme


def test_the_two_docs_do_not_both_present_an_office_7_headline_as_current():
    cost = (ROOT / "docs" / "COST.md").read_text("utf-8")
    assert "are not mixed" in cost
    assert "Office-7 is the 0.0.16 route" in (ROOT / "README.md").read_text("utf-8")


def test_setup_doc_agrees_with_the_product():
    setup = (ROOT / "docs" / "SETUP.md").read_text("utf-8")
    assert "~/.config/meshpool" not in setup and "Another API key" in setup


# ---- M27 --------------------------------------------------------------------------------------------------------

def test_speech_check_does_not_tell_an_installed_package_to_be_installed(monkeypatch):
    from meshpool_harness import bundled
    monkeypatch.setattr(bundled, "whisper_model_dir", lambda: None)
    monkeypatch.setattr(bundled, "packaged", lambda: False)
    import importlib.util as iu
    real = iu.find_spec
    monkeypatch.setattr(iu, "find_spec", lambda n, *a, **k: object() if n == "faster_whisper" else real(n, *a, **k))
    s = bundled.speech_status()
    assert not s["ok"] and "pip install" not in s["fix"] and "MESHPOOL_WHISPER_MODEL" in s["fix"]


def test_linux_without_gtk_or_qt_uses_the_browser_window_and_says_so(monkeypatch, capsys):
    """M20: the Linux download carries no GTK or Qt, so the native window is skipped with one plain line."""
    import importlib.util

    from meshpool_harness.ui import desktop as D
    monkeypatch.setattr(D.sys, "platform", "linux")
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None)
    assert D._native_window("http://127.0.0.1:1/") is False
    out = capsys.readouterr().out
    assert "no GTK or Qt window library" in out and "browser window" in out and "Traceback" not in out


def test_readme_quick_start_is_three_lines_ending_in_a_keyless_report():
    import re
    from pathlib import Path
    text = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
    block = re.search(r"## Start here\n.*?```sh\n(.*?)```", text, re.S).group(1).strip().splitlines()
    assert len(block) == 3 and "install.sh" in block[0] and block[1] == "meshpool shadow --sample"
