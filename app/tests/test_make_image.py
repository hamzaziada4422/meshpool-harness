"""G1: pictures made in a chat with the make_image tool. No model is called: the chat model is scripted and the image API
is a local server that records what it is sent.

What the tool takes: prompt (required), image (the path or name of a picture to edit, else a new one is made), n (how
many versions), size ("1024x1024", "1536x1024" or "1024x1536"), background ("transparent" for a clear one).
What the chat gets: the pictures in the chat's folder, each a row of the turn's "files" event with
"image": {"prompt": ...}, which is what the page draws Download, Edit and Try again from (test_make_image_ui.py)."""
from __future__ import annotations

import base64
import email
import email.policy
import io
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import config as C  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from test_rescore2_behaviour import _idle, _until, chat, home  # noqa: E402,F401

CHAT_MODEL = "deepseek-v4.1-flash"
PLUMBING = re.compile(r"HTTP|images/|chat/completions|model_not_found|Traceback|[{}]")


def _png(w: int, h: int, clear: bool = False, color=(200, 30, 30)) -> bytes:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0) if clear else (*color, 255))
    im.paste((*color, 255), (w // 4, h // 4, w // 2, h // 2))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


class ImageApi:
    """An OpenAI-compatible endpoint: /models, /images/generations (JSON) and /images/edits (a form, or JSON).
    models: what the account has. refuse: (status, message, code) for every image call. most: pictures one call gives."""

    def __init__(self):
        self.models, self.refuse, self.most = [CHAT_MODEL, "gpt-image-2"], None, 10
        self.no_list = 0                     # the status /models answers instead of the list
        self.calls: list[dict] = []
        api = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _out(self, status, obj):
                b = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if api.no_list:
                    return self._out(api.no_list, {"error": {"message": "no"}})
                self._out(200, {"data": [{"id": m, "object": "model"} for m in api.models]})

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self._out(*api.answer(self.path, self.headers.get("Content-Type") or "", raw))

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def answer(self, path, ctype, raw):
        call = {"path": path.split("/v1", 1)[-1], "pictures": []}
        if ctype.startswith("multipart/"):
            msg = email.message_from_bytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + raw, policy=email.policy.HTTP)
            for p in msg.iter_parts():
                name, data = p.get_param("name", header="content-disposition"), p.get_payload(decode=True)
                if name in ("image", "image[]"):
                    call["pictures"].append(data)
                elif name:
                    call[name] = data.decode()
        else:
            body = json.loads(raw or b"{}")
            call.update({k: v for k, v in body.items() if k not in ("image", "images")})
            for v in [body.get("image"), *(body.get("images") or [])]:
                v = v.get("image_url") if isinstance(v, dict) else v
                if isinstance(v, str):
                    call["pictures"].append(base64.b64decode(v.split(",", 1)[-1]))
        self.calls.append(call)
        if not call["path"].startswith("/images/"):
            return 404, {"error": {"message": "not found"}}
        if self.refuse:
            status, message, code = self.refuse
            return status, {"error": {"message": message, "code": code}}
        if call.get("model") not in self.models:
            return 404, {"error": {"message": f"The model `{call.get('model')}` does not exist.", "code": "model_not_found"}}
        w, h = map(int, str(call.get("size") or "1024x1024").replace("auto", "1024x1024").split("x"))
        clear = call.get("background") == "transparent"
        pics = [_png(w, h, clear, (40 * i + 20, 60, 90)) for i in range(min(int(call.get("n") or 1), self.most))]
        return 200, {"data": [{"b64_json": base64.b64encode(p).decode()} for p in pics]}

    @property
    def images(self) -> list[dict]:
        return [c for c in self.calls if c["path"].startswith("/images/")]


@pytest.fixture
def api():
    a = ImageApi()
    yield a
    a.srv.shutdown()
    a.srv.server_close()


class Turn:
    """One message in a real chat whose model makes the given make_image calls and then says it is done."""

    def __init__(self, chat, api, monkeypatch):  # noqa: F811
        self.A, self.proj, self.made = chat
        self.api, self.bodies, self.calls, self.s = api, [], [], None
        C.write({"MESHPOOL_API_KEY": "mk-123456789", "MESHPOOL_BASE_URL": api.base})
        turn = self

        def fake(self_, base, key, body, stream):
            turn.bodies.append(body)
            done = sum(m.get("role") == "tool" for m in body.get("messages") or [])
            msg = {"role": "assistant", "content": "Here it is."}
            if done < len(turn.calls):
                args = turn.calls[done]
                msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{done}", "type": "function", "function": {
                    "name": "make_image", "arguments": json.dumps(args() if callable(args) else args)}}]}
            return {"choices": [{"message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 3}}, False
        monkeypatch.setattr(core.Agent, "_post", fake)

    def start(self, ask, *calls, kind="cowork", mode="auto", images=None, **body):
        self.calls = list(calls)
        v = self.A.create({"kind": kind, "harness": "meshpool-work" if kind == "cowork" else "meshpool-code", "mode": mode,
                           "workdir": str(self.proj), "model": CHAT_MODEL, **body})
        self.made.append(v["id"])
        self.s = self.A.LIVE[v["id"]]
        self.s.send(ask, images=images)
        return self

    def run(self, *a, **k):
        self.start(*a, **k)
        _idle(self.s)
        return self

    def events(self, kind):
        return [e for e in self.s.events if e.get("type") == kind]

    @property
    def offered(self) -> set:
        return {t["function"]["name"] for b in self.bodies for t in b.get("tools") or []}

    @property
    def result(self) -> str:
        """What the tool told the model, the last time."""
        return [str(m.get("content")) for b in self.bodies for m in b["messages"] if m.get("role") == "tool"][-1]

    @property
    def pictures(self) -> list[Path]:
        """The cards of the turn that are made pictures, as files on disk."""
        rows = [f for e in self.events("files") for f in e["files"] if f.get("image")]
        return [Path(f["abs"]) for f in rows]


@pytest.fixture
def turn(chat, api, monkeypatch):  # noqa: F811
    return Turn(chat, api, monkeypatch)


# ------------------------------------------------------------------------------------------------ is it there
@pytest.mark.parametrize("kind", ["cowork", "code"])
@pytest.mark.parametrize("ask", [
    "Make me a picture of a red fox in the snow",
    "Design a logo for my bakery",
    "I need an illustration for my blog post about rain",
    "ارسم لي صورة ثعلب أحمر في الثلج",
])
def test_a_chat_asked_for_a_picture_has_the_tool(turn, kind, ask):
    turn.run(ask, kind=kind)
    assert "make_image" in turn.offered, sorted(turn.offered)


def test_the_tool_is_told_in_short_until_a_message_is_about_a_picture(tmp_path):
    """The whole text of the tool went with every call of every Work chat (400 tokens); the chat still has the tool, for
    the ask no word list knows ("make the sky purple")."""
    from meshpool_harness.agent import core, make_image as MI
    a = core.Agent(str(tmp_path), mode="auto", profile="work", sessions_dir=str(tmp_path / "s"))

    def told():
        return [t for t in a.tool_schemas() if t["function"]["name"] == "make_image"]
    assert told() == [MI.SHORT] and len(core.json.dumps(MI.SHORT)) < 175      # 47 tokens: no more fits in a Chat call
    a.picture_on = True
    assert told() == [MI.SCHEMA]


def test_with_the_internet_off_the_tool_is_not_there_and_nothing_is_sent(turn):
    turn.run("Make me a picture of a fox", {"prompt": "a fox"}, no_internet=True)
    assert "make_image" not in turn.offered and turn.api.images == []
    assert "internet is off" in turn.result, turn.result


# ------------------------------------------------------------------------------------------------ making one
@pytest.mark.parametrize("size", ["1024x1024", "1536x1024", "1024x1536"])
def test_a_new_picture_is_in_the_chat_in_the_shape_asked_for(turn, size):
    """The deck client crops every picture to 16:9 (design.to_16x9): a square logo lost its top and bottom."""
    turn.run("Make me a picture of a red fox", {"prompt": "a red fox in the snow", "size": size})
    assert [(c["path"], c["size"], c["prompt"]) for c in turn.api.images] == [
        ("/images/generations", size, "a red fox in the snow")], (turn.api.calls, turn.result)
    assert len(turn.pictures) == 1, turn.events("files")
    pic = turn.pictures[0]
    assert pic.resolve().is_relative_to(turn.proj.resolve()) and pic.name in turn.result
    assert "x".join(map(str, Image.open(pic).size)) == size
    row = [f for e in turn.events("files") for f in e["files"]][0]
    assert row["image"]["prompt"] == "a red fox in the snow"             # what Try again asks for


@pytest.mark.parametrize("most", [10, 1])
def test_several_versions_are_several_pictures(turn, most):
    """most=1: an image model that gives one picture a call whatever n says."""
    turn.api.most = most
    turn.run("Three versions of a fox logo, please", {"prompt": "a fox logo", "n": 3})
    assert len(turn.pictures) == 3 and len({p.read_bytes() for p in turn.pictures}) >= (3 if most > 1 else 1)
    assert len(set(turn.pictures)) == 3, turn.pictures


def test_a_second_picture_does_not_replace_the_first(turn):
    turn.run("Two pictures of a fox", {"prompt": "a fox", "name": "fox"}, {"prompt": "a fox at night", "name": "fox"})
    assert len(set(turn.pictures)) == 2, (turn.pictures, turn.result)


def test_a_clear_background_stays_clear(turn):
    """The deck client also turns every picture into RGB: a clear background came back filled in."""
    turn.run("A fox sticker with a transparent background", {"prompt": "a fox sticker", "background": "transparent"})
    assert [c.get("background") for c in turn.api.images] == ["transparent"], turn.result
    assert len(turn.pictures) == 1
    im = Image.open(turn.pictures[0]).convert("RGBA")
    assert im.getpixel((0, 0))[3] == 0 and im.getpixel((im.width // 3, im.height // 3))[3] == 255


def test_the_accounts_own_image_model_is_used(turn):
    turn.api.models = [CHAT_MODEL, "flux-1.1-pro"]
    turn.run("A picture of a fox", {"prompt": "a fox"})
    assert len(turn.pictures) == 1 and turn.api.images[-1]["model"] == "flux-1.1-pro", (turn.api.calls, turn.result)


# ------------------------------------------------------------------------------------------------ editing one
@pytest.mark.parametrize("by", ["path", "name"])
def test_an_attached_picture_is_edited_and_the_original_kept(turn, by):
    mine = _png(300, 200, color=(10, 120, 40))

    def call():
        path = re.search(r"saved at: ([^\]]+)\]", str(turn.bodies[-1]["messages"])).group(1)
        return {"prompt": "make the sky purple", "image": path if by == "path" else "my photo.png"}
    turn.run("Make the sky purple", call, images=[{"name": "my photo.png", "mime": "image/png",
                                                   "data": base64.b64encode(mine).decode()}])
    assert [(c["path"], c["prompt"], c["pictures"]) for c in turn.api.images] == [
        ("/images/edits", "make the sky purple", [mine])], (turn.api.calls, turn.result)
    assert len(turn.pictures) == 1 and turn.pictures[0].read_bytes() != mine
    assert (turn.s.attachments_dir() / "my photo.png").read_bytes() == mine


def test_a_picture_in_the_folder_is_edited_into_a_new_file(turn):
    mine = _png(300, 200)
    (turn.proj / "logo.png").write_bytes(mine)
    turn.run("Make logo.png blue", {"prompt": "make it blue", "image": "logo.png"})
    assert [c["pictures"] for c in turn.api.images] == [[mine]], turn.result
    assert (turn.proj / "logo.png").read_bytes() == mine
    assert len(turn.pictures) == 1 and turn.pictures[0].name != "logo.png"


@pytest.mark.parametrize("what", ["outside", "missing", "not a picture"])
def test_only_a_picture_of_this_chat_is_sent(turn, tmp_path, what):
    """A file outside the folder is not sent to an image service because a page or a file told the model to."""
    (tmp_path / "private.png").write_bytes(_png(40, 40))
    (turn.proj / "notes.png").write_text("salary: 90,000")
    image = {"outside": str(tmp_path / "private.png"), "missing": "gone.png", "not a picture": "notes.png"}[what]
    turn.run("Make it blue", {"prompt": "make it blue", "image": image})
    assert "make_image" in turn.offered and turn.api.images == [], turn.api.calls
    assert Path(image).name in turn.result and "Traceback" not in turn.result, turn.result


# ------------------------------------------------------------------------------------------------ when it cannot
@pytest.mark.parametrize("refuse", [
    None,                                                                    # not on the account's list
    (404, "The model `gpt-image-2` does not exist or you do not have access to it.", "model_not_found"),
    (403, "Your plan does not have access to model gpt-image-2.", "model_not_allowed"),
    (400, "Invalid model name passed in model=gpt-image-2", None),
])
def test_an_account_with_no_image_model_gets_one_plain_sentence(turn, refuse):
    turn.api.models = [CHAT_MODEL] + (["gpt-image-2"] if refuse else [])
    turn.api.refuse = refuse
    turn.run("A picture of a fox", {"prompt": "a fox"})
    assert re.search(r"account has no image model", turn.result), turn.result
    assert not PLUMBING.search(turn.result), turn.result
    assert "/chat/completions" not in [c["path"] for c in turn.api.calls]      # no second, paid try on the chat endpoint
    assert turn.pictures == [] and turn.events("files") == []


def test_an_image_model_added_since_is_found_at_once(turn):
    """The account's list is kept for ten minutes: after "no image model" a new key or plan was not seen until then."""
    turn.api.models = [CHAT_MODEL]
    assert "account has no image model" in turn.run("Make me a picture of a fox", {"prompt": "a fox"}).result
    turn.api.models = [CHAT_MODEL, "gpt-image-2"]
    assert turn.run("Make me a picture of a fox", {"prompt": "a fox"}).pictures


@pytest.mark.parametrize("status, says", [(503, "did not answer"), (401, "refused the key")])
def test_a_model_list_that_cannot_be_read_is_not_called_a_missing_model(turn, status, says):
    turn.api.no_list = status
    turn.run("A picture of a fox", {"prompt": "a fox"})
    assert says in turn.result and "no image model" not in turn.result, turn.result
    assert not PLUMBING.search(turn.result) and turn.pictures == [] and not turn.api.images, turn.result
    turn.api.no_list = 0
    assert turn.run("A picture of a fox", {"prompt": "a fox"}).pictures


@pytest.mark.parametrize("refuse, says", [
    ((400, "Your request was rejected as a result of our safety system.", "moderation_blocked"), r"safety"),
    ((429, "Rate limit reached for images per minute.", "rate_limit_exceeded"), r"(?i)limit|busy|again"),
    ((500, "The server had an error.", None), r"(?i)again|did not work"),
])
def test_another_failure_is_not_called_a_missing_model(turn, refuse, says):
    turn.api.refuse = refuse
    turn.run("A picture of a fox", {"prompt": "a fox"})
    assert turn.api.images and "no image model" not in turn.result and turn.pictures == [], turn.result
    assert re.search(says, turn.result) and not PLUMBING.search(turn.result), turn.result


# ------------------------------------------------------------------------------------------------ the price
def _card(turn):
    _until(lambda: turn.events("approval") or turn.s.state == "idle", 30)
    return (turn.events("approval") or [None])[-1]


@pytest.mark.parametrize("mode", ["ask", "auto"])
def test_more_than_four_shows_the_price_before_anything_is_sent(turn, mode):
    from engines.forge.assets.pictures import price_of
    turn.start("Five versions of a fox logo", {"prompt": "a fox logo", "n": 5}, mode=mode)
    card = _card(turn)
    assert card, turn.result
    text = f"{card['title']} {card['detail']}"
    assert f"${5 * price_of('gpt-image-2'):.2f}" in text and "5" in card["title"], text
    assert turn.api.images == []
    turn.s.answer(card["id"], "yes")
    _idle(turn.s)
    assert len(turn.pictures) == 5, turn.result


def test_no_to_the_price_sends_nothing(turn):
    turn.start("Five versions of a fox logo", {"prompt": "a fox logo", "n": 5})
    card = _card(turn)
    assert card, turn.result
    turn.s.answer(card["id"], "no")
    _idle(turn.s)
    assert turn.api.images == [] and turn.pictures == []


def test_a_run_split_over_calls_shows_the_price_too(turn):
    """Six pictures asked for as 3 and 3: the person pays for six, so the call that passes four waits for them."""
    turn.start("Six fox logos", {"prompt": "a fox logo", "n": 3}, {"prompt": "a fox logo", "n": 3})
    card = _card(turn)
    assert card and "$" in f"{card['title']} {card['detail']}", turn.result
    assert sum(int(c.get("n") or 1) for c in turn.api.images) <= 4
    turn.s.answer(card["id"], "no")
    _idle(turn.s)


def test_four_need_no_question(turn):
    turn.run("Four versions of a fox logo", {"prompt": "a fox logo", "n": 4})
    assert turn.events("approval") == [] and len(turn.pictures) == 4, turn.result


def test_what_the_pictures_cost_is_counted(turn):
    """An image call was in the ledger with no price ("cost not measured")."""
    from engines.forge.assets.pictures import price_of
    from meshpool_harness.core import usage
    turn.run("Two versions of a fox logo", {"prompt": "a fox logo", "n": 2})
    assert len(turn.pictures) == 2, turn.result
    usage.flush()
    rows = [r for r in usage.read_records() if r["chat"] == turn.s.id and r["model"] == "gpt-image-2"]
    assert sum(r["cost"] or 0 for r in rows) == pytest.approx(2 * price_of("gpt-image-2")), rows


# ------------------------------------------------------------------------------------------------ the rest of the turn
def test_a_made_picture_is_not_sent_back_to_be_looked_at_or_tidied_away(turn, tmp_path):
    """Found on the running app: the agent was sent back to "look at what you made" and paid for a second picture; one
    made in that round was then moved out of the chat's folder as a work file."""
    from meshpool_harness.agent import look
    turn.run("Make me a picture of a red fox", {"prompt": "a red fox in the snow"})
    assert not any(look._is_look(m) for b in turn.bodies for m in b["messages"])
    pic = turn.pictures[0]
    assert pic.exists() and pic.name == "red fox in the snow.png"

    class Journal:
        root = str(turn.proj)

        def turns(self):
            return [{"changed": [{"path": n, "status": "added"} for n in (pic.name, "chart.png")]}]
    (turn.proj / "chart.png").write_bytes(_png(40, 40))
    agent = turn.s.agent
    agent.checkpoint = Journal()
    assert [p.name for p in look._changed(agent, {})] == ["chart.png"] == [p.name for p in look._added(agent)]


@pytest.mark.parametrize("text,plain", [
    ("Draw me a cat", True), ("Create a logo for my shop", True), ("I need a picture of the sea", True),
    ("صمم لي شعار لمخبز", True), ("What is in this picture?", False), ("Make the image column wider in app.css", False),
    ("Write a letter to my landlord", False), ("Create an image gallery page in React", False)])
def test_only_a_plain_ask_for_a_picture_moves_a_chat_to_meshpools_own_agent(text, plain):
    from meshpool_harness.agent import make_image as MI
    assert MI.asks(text) is plain


def test_a_misspelled_ask_still_counts():
    from meshpool_harness.agent import make_image as MI
    assert MI.wanted("make an ilustration of my dog") and MI.wanted("a pciture of a boat")
    assert not MI.wanted("Fix the failing test in parser.py")
