"""0.0.36: a default skill changed after a release reaches every install that never edited it. 0.0.35 installs kept the
old dcf-model skill (build by hand, one script per tab) while the DCF note says to build with the kit, so Hermes read
two opposite instructions on the run that took hours."""
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import skills as SK  # noqa: E402

APP = Path(__file__).resolve().parents[1]
DCF_0035 = "064a3f97a28c331027faff37180c6c0975cfe946485b039dde3eb5b9162d4f3f"   # dcf-model/SKILL.md as shipped in 0.0.35


def test_the_0035_dcf_skill_is_registered_and_no_current_text_is():
    assert DCF_0035 in SK.REFRESHED_DEFAULTS["dcf-model"]
    for name, old in SK.REFRESHED_DEFAULTS.items():
        f = APP / "defaults" / "skills" / name / "SKILL.md"
        if f.is_file():
            assert hashlib.sha256(f.read_bytes()).hexdigest() not in old, name   # the shipped text never refreshes itself
        for h in old:
            assert len(h) == 64 and int(h, 16) >= 0, (name, h)


def test_an_unedited_old_dcf_skill_gets_the_kit_and_an_edited_one_is_kept(tmp_path, monkeypatch):
    src = APP / "defaults" / "skills"
    dst = tmp_path / "skills"
    old = b"---\nname: dcf-model\n---\nWrite the build script in parts, one function per tab.\n"
    reg = {k: set(v) for k, v in SK.REFRESHED_DEFAULTS.items()}
    reg["dcf-model"].add(hashlib.sha256(old).hexdigest())
    monkeypatch.setattr(SK, "REFRESHED_DEFAULTS", reg)
    (dst / "dcf-model").mkdir(parents=True)
    (dst / "dcf-model" / "SKILL.md").write_bytes(old)
    SK._refresh_unedited_defaults(src, dst)
    assert (dst / "dcf-model" / "SKILL.md").read_bytes() == (src / "dcf-model" / "SKILL.md").read_bytes()
    assert (dst / "dcf-model" / "kit" / "dcf_kit.py").is_file()
    (dst / "dcf-model" / "SKILL.md").write_text("my own DCF rules", encoding="utf-8")
    SK._refresh_unedited_defaults(src, dst)
    assert (dst / "dcf-model" / "SKILL.md").read_text(encoding="utf-8") == "my own DCF rules"
