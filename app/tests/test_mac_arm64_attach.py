"""0.0.24 went out with the Intel app as Meshpool.dmg: GitHub gave the Apple silicon build no runner. The release
workflow now asks again by itself (mac-arm64-retry) and swaps in the native app (mac-arm64-attach) without breaking the
updater's checksum check. GitHub Actions cannot run here, so these read the workflow and drive the updater."""
import os
import re
import shutil
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows" / "release.yml"


def _wf() -> dict:
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def _run(job: str, step_id: str | None = None) -> str:
    steps = _wf()["jobs"][job]["steps"]
    return "\n".join(s.get("run") or "" for s in steps if step_id is None or s.get("id") == step_id)


def test_the_apple_silicon_app_is_built_on_the_intel_pool():
    """GitHub's Apple silicon pool gave no machine for hours at a time (Nov 2026, community discussion #211885), so the
    Apple silicon app is cross-built on the Intel pool, which answers in seconds. It is a required build now."""
    wf = _wf()
    on = wf.get("on") or wf.get(True)                       # PyYAML reads the key "on" as True
    assert "mac-arm64-publish" in on["workflow_dispatch"]["inputs"]["platforms"]["options"]
    plan = _run("mac-plan")
    arm = plan.split("arm='", 1)[1].split("'", 1)[0]
    assert '"runner":"macos-26-intel"' in arm and '"cross":"1"' in arm and '"arch":"arm64"' in arm
    assert "matrix=[$arm]" in plan.split("mac-arm64-publish ]; then", 1)[1].split("else", 1)[0]
    assert "matrix=[$x64,$arm]" in plan
    runners = re.findall(r'"runner":"([^"]+)"', plan)
    assert runners and all(r.endswith("-intel") for r in runners)      # never the Apple silicon pool
    mac = wf["jobs"]["mac"]
    assert "continue-on-error" not in mac                    # a failed Apple silicon build is a failed release build
    assert mac["needs"] == ["mac-plan"] and "fromJSON(needs.mac-plan.outputs.matrix)" in str(mac["strategy"])
    assert mac["steps"][0]["with"]["ref"] == "${{ needs.mac-plan.outputs.ref }}"


def test_the_cross_build_installs_for_arm64_and_checks_every_binary():
    run = _run("mac")
    assert "packaging/mac/cross_install.py" in run and "aarch64-apple-darwin" in run
    assert "old_macos_wheels.py" in run and '--target "$SITE"' in run
    assert "x86_64-apple-darwin-install_only" in run and "MAC_HOST_PYTHON" in run and "MESHPOOL_HOST_PYTHON" in run
    assert "python3 packaging/mac/check_arch.py dist-src/app-mac-$a/Meshpool.app $arch" in run
    smoke = next(s for s in _wf()["jobs"]["mac"]["steps"] if str(s.get("name", "")).startswith("Smoke test"))
    assert smoke["if"] == "matrix.cross != '1'" and "packaging/mac/smoke_dmg.sh" in smoke["run"]


def test_the_apple_silicon_app_is_started_on_apple_silicon_and_nothing_is_retried():
    wf = _wf()
    job = wf["jobs"]["mac-arm64-smoke"]
    assert job["strategy"]["matrix"]["runner"] == ["macos-26", "macos-15"] and job["continue-on-error"] is True
    assert "inputs.platforms == 'both'" in job["if"] and "inputs.platforms == 'mac'" not in job["if"]
    assert "!inputs.skip_arm64_smoke" in job["if"]           # the owner may publish without it; the page then says so
    on = wf.get("on") or wf.get(True)
    assert on["workflow_dispatch"]["inputs"]["skip_arm64_smoke"]["default"] is False
    assert "packaging/mac/smoke_dmg.sh" in _run("mac-arm64-smoke") and '[ "$(uname -m)" = arm64 ]' in _run("mac-arm64-smoke")
    assert "mac-arm64-retry" not in wf["jobs"]
    assert "dispatches" not in WF.read_text(encoding="utf-8")          # the workflow never starts itself again


def test_publish_and_attach_hold_back_an_app_that_failed_on_apple_silicon():
    wf = _wf()
    pub, att = _run("publish"), _run("mac-arm64-attach", "attach")
    assert "mac-arm64-smoke" in wf["jobs"]["publish"]["needs"] and "mac-arm64-smoke" in wf["jobs"]["mac-arm64-attach"]["needs"]
    for job in ("publish", "mac-arm64-attach"):
        assert wf["jobs"][job]["permissions"] == {"contents": "write", "actions": "read"}
    # the release gate: publish needs the smoke test to have passed; not run only with the owner's skip_arm64_smoke
    assert 'packaging/mac/arm64_smoke_status.sh' in pub and '[ "$smoke" = passed ]' in pub
    assert '[ "$smoke" = not-run ] && [ "${{ inputs.skip_arm64_smoke }}" = true ]' in pub
    assert '[ "$smoke" = failed ]' in att and att.index('[ "$smoke" = failed ]') < att.index("Meshpool.dmg.uploading")
    # not started on Apple silicon: the release page says so, in the line the notes refresh keeps
    for run in (pub, att):
        assert "**Apple silicon Macs:** Meshpool.dmg is the native app. It was built and checked on an Intel Mac and was not started on an Apple silicon Mac before release." in run


def test_attach_replaces_only_the_intel_stand_in_and_only_meshpool_dmg():
    run = _run("mac-arm64-attach", "attach")
    assert '"$(field Meshpool.dmg digest)" != "$(field Meshpool-Intel.dmg digest)"' in run      # native already: no-op
    assert "grep -c '^>'" in run and "= 1 ]" in run              # one checksum line changes, no other
    # the new file is never visible as Meshpool.dmg until it is complete and checked
    up = run.index("gh release upload \"$TAG\" Meshpool.dmg.uploading")
    check = run.index('= "sha256:$new" ]')
    rename = run.index("-f name=Meshpool.dmg")
    sums = run.index('gh release upload "$TAG" SHA256SUMS.txt')
    assert up < check < rename < sums
    assert "sort -k2 SHA256SUMS.txt | diff - published.txt" in run                       # every file matches after
    assert "update-manifest.json" not in run                                             # the manifest stays as published


def test_the_updater_never_takes_the_file_while_it_uploads(monkeypatch):
    """In the second between the upload and the rename an Apple silicon Mac sees Meshpool.dmg.uploading and the Intel
    app: it takes the Intel app (listed in the checksums), never the half-published file."""
    from meshpool_harness import updater as U
    v = {"assets": [{"name": "Meshpool.dmg.uploading", "url": "u0"}, {"name": "Meshpool-Intel.dmg", "url": "u2"},
                    {"name": "SHA256SUMS.txt", "url": "u9"}]}
    monkeypatch.setattr(U.sys, "platform", "darwin")
    monkeypatch.setattr(U.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(U, "_rosetta", lambda: False)
    assert U._asset(v)["name"] == "Meshpool-Intel.dmg"


@pytest.mark.skipif(not shutil.which("bash") or os.name == "nt",
                    reason="needs bash; the release scripts run only on GitHub's Mac runners (on Windows bash is the WSL stub)")
def test_attach_with_no_build_says_so(tmp_path):
    """Run 46475370863: nothing was downloaded and there was no built folder. `find built` then failed under pipefail
    and the step stopped before it said anything. Now it says why and gives its verdict, as a failure: with the build
    on the Intel pool, no app means the build failed."""
    import stat
    import subprocess
    run = _run("mac-arm64-attach", "attach").replace("${{ github.repository }}", "o/r") \
        .replace("${{ needs.mac.result }}", "failure")
    (tmp_path / "app" / "meshpool_harness").mkdir(parents=True)
    (tmp_path / "app" / "meshpool_harness" / "__init__.py").write_text('__version__ = "9.9.9"\n')
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    gh = bin_ / "gh"
    gh.write_text("#!/bin/sh\necho v9.9.9\n")              # releases/latest; nothing else may be called
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    out = tmp_path / "out.txt"
    r = subprocess.run(["bash", "-e", "-c", "set -euo pipefail\n" + run], cwd=tmp_path, capture_output=True,
                       text=True, env={**os.environ, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
                                       "GITHUB_OUTPUT": str(out)})
    assert r.returncode == 1, r.stdout + r.stderr
    assert out.read_text().strip() == "attached=no"
    assert "No Apple silicon app was built in this run" in r.stdout


@pytest.mark.skipif(not (shutil.which("bash") and shutil.which("jq")) or os.name == "nt",
                    reason="needs bash and jq; the release scripts run only on GitHub's Mac runners")
@pytest.mark.parametrize("legs, want", [
    ([([], "cancelled"), ([], "cancelled")], "not-run"),             # no Apple silicon machine at all
    ([(["s"], "success"), ([], "cancelled")], "passed"),
    ([(["s"], "success"), (["s"], "failure")], "failed"),            # one macOS version failing is a failure
    ([(["s"], "cancelled"), ([], "cancelled")], "failed"),           # it started and was stopped: not a pass
    ([], "not-run"),
])
def test_the_smoke_status_reads_this_runs_legs(tmp_path, legs, want):
    import json
    import stat
    import subprocess
    jobs = {"jobs": [{"name": "windows", "steps": ["s"], "conclusion": "success"}] +
            [{"name": f"mac-arm64-smoke (macos-{26 - i * 11})", "steps": st, "conclusion": c}
             for i, (st, c) in enumerate(legs)]}
    (tmp_path / "jobs.json").write_text(json.dumps(jobs))
    gh = tmp_path / "gh"                                     # gh api URL --jq EXPR: jq over the stored jobs
    gh.write_text('#!/bin/bash\nshift 2; [ "$1" = --jq ] && exec jq -r "$2" "$(dirname "$0")/jobs.json"\n')
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    r = subprocess.run(["bash", str(ROOT / "packaging" / "mac" / "arm64_smoke_status.sh"), "o/r", "1"],
                       capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"})
    assert r.returncode == 0 and r.stdout.strip() == want, r.stderr


def test_the_published_apple_silicon_app_can_be_checked_on_apple_silicon_later():
    """A release that went out with skip_arm64_smoke is checked afterwards: mac-arm64-check downloads the published
    Meshpool.dmg, verifies it against SHA256SUMS.txt and runs the same smoke test on every Apple silicon pool. It
    builds, attaches and publishes nothing."""
    wf = _wf()
    on = wf.get("on") or wf.get(True)
    assert "mac-arm64-check" in on["workflow_dispatch"]["inputs"]["platforms"]["options"]
    job = wf["jobs"]["mac-arm64-check"]
    assert "inputs.platforms == 'mac-arm64-check'" in job["if"]
    assert "github.ref == 'refs/heads/main'" in job["if"]           # a working branch cannot start it over and over
    assert set(job["strategy"]["matrix"]["runner"]) >= {"macos-15", "macos-26"}
    assert not any(r.endswith("-intel") for r in job["strategy"]["matrix"]["runner"])
    body = _run("mac-arm64-check")
    assert "uname -m)\" = arm64" in body and "shasum -a 256 -c" in body
    assert "bash packaging/mac/smoke_dmg.sh pub/Meshpool.dmg" in body
    assert "gh release upload" not in body and "gh release create" not in body and "gh release edit" not in body
    assert job["steps"][1]["with"]["ref"] == "${{ steps.rel.outputs.tag }}"
    assert "mac-arm64-check" in wf["concurrency"]["group"]          # never waits behind a release build
