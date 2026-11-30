"""0.0.24 went out with the Intel app as Meshpool.dmg: GitHub gave the Apple silicon build no runner. The release
workflow now asks again by itself (mac-arm64-retry) and swaps in the native app (mac-arm64-attach) without breaking the
updater's checksum check. GitHub Actions cannot run here, so these read the workflow and drive the updater."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows" / "release.yml"


def _wf() -> dict:
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def _run(job: str, step_id: str | None = None) -> str:
    steps = _wf()["jobs"][job]["steps"]
    return "\n".join(s.get("run") or "" for s in steps if step_id is None or s.get("id") == step_id)


def test_mac_arm64_publish_is_a_choice_and_builds_only_apple_silicon_from_the_release_commit():
    wf = _wf()
    on = wf.get("on") or wf.get(True)                       # PyYAML reads the key "on" as True
    assert "mac-arm64-publish" in on["workflow_dispatch"]["inputs"]["platforms"]["options"]
    assert on["workflow_dispatch"]["inputs"]["attempt"]["default"] == "1"
    plan = _run("mac-plan")
    assert "releases/latest" in plan and "refs/heads/main" in plan
    arm_only = plan.split("mac-arm64-publish ]; then", 1)[1].split("else", 1)[0]
    assert 'matrix=[$a26,$a15]' in arm_only and "x64" not in arm_only
    mac = wf["jobs"]["mac"]
    assert mac["needs"] == ["mac-plan"] and "fromJSON(needs.mac-plan.outputs.matrix)" in str(mac["strategy"])
    assert mac["steps"][0]["with"]["ref"] == "${{ needs.mac-plan.outputs.ref }}"
    # the publish job and a plain mac trial run keep both apps
    assert "matrix=[$x64,$a26,$a15]" in plan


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


def test_retry_waits_and_dispatches_only_when_no_runner_was_given():
    job = _wf()["jobs"]["mac-arm64-retry"]
    assert job["permissions"]["actions"] == "write"
    run = _run("mac-arm64-retry")
    no_runner = run.index("(.steps | length) > 0")
    assert run.index("exit 1", no_runner) < run.index("sleep 1800")         # a build that ran and failed: no retry
    assert '"$n" -ge 8' in run and "inputs[attempt]=$((n + 1))" in run and "-f ref=main" in run
    assert "needs.mac-arm64-attach.outputs.attached == 'no'" in job["if"]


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
