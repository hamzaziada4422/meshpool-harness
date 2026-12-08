from tests.golden.harness import run_flow
from tests.golden.replay import Say, write_file


def test_a_chat_writes_a_file_through_the_real_loop(proj, model):
    r = model(write_file("a.txt", "hi\n"), Say("Wrote a.txt."))
    out = run_flow(proj, r, "write a.txt")
    assert out.state == "idle"
    assert (proj / "a.txt").read_text().strip() == "hi"
