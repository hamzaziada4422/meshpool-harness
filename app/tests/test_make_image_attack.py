"""G1, from the review: odd arguments, file kinds, several calls in one step, Stop half way, two chats in one
folder, two pictures with one name, and requests about code that only mention a picture."""
from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path

import pytest
from PIL import Image
from test_make_image import Turn, _card, _png, api, turn  # noqa: F401
from test_rescore2_behaviour import HRT, _idle, _until, chat, engine, home  # noqa: F401

from meshpool_harness.agent import core
from meshpool_harness.agent import make_image as MI


@pytest.mark.parametrize("name", ["../../evil", "C:\\Users\\x\\fox", "con", "ثعلب أحمر جدا", "a" * 300, " . "])
def test_any_name_is_saved_in_the_chats_folder(turn, name):  # noqa: F811
    turn.run("A fox picture", {"prompt": "a fox", "name": name})
    assert len(turn.pictures) == 1 and turn.pictures[0].parent.resolve() == turn.proj.resolve()


@pytest.mark.parametrize("fmt", ["GIF", "BMP", "TIFF", "JPEG", "WEBP"])
def test_every_common_picture_kind_can_be_changed(turn, fmt):  # noqa: F811
    Image.new("RGB", (90, 60), "red").save(turn.proj / f"x.{fmt.lower()}", fmt)
    turn.run("Make it blue", {"prompt": "blue", "image": f"x.{fmt.lower()}"})
    assert len(turn.pictures) == 1, turn.result
    assert Image.open(io.BytesIO(turn.api.images[0]["pictures"][0])).format in ("PNG", "JPEG", "WEBP")


def test_stop_half_way_keeps_and_shows_what_was_made(turn):  # noqa: F811
    real = turn.api.answer

    def slow(path, ctype, raw):
        if "images" in path and turn.api.images:
            time.sleep(4)
        return real(path, ctype, raw)
    turn.api.answer, turn.api.most = slow, 1
    turn.start("Three fox pictures", {"prompt": "a fox", "n": 3})
    assert _until(lambda: list(turn.proj.glob("*.png")), 20)
    turn.s.stop()
    _idle(turn.s)
    assert turn.pictures and turn.pictures[0].exists()


def test_six_calls_in_one_step_are_one_question(turn, monkeypatch):  # noqa: F811
    def fake(self_, base, key, body, stream):
        turn.bodies.append(body)
        msg = {"role": "assistant", "content": "Here."}
        if not any(m.get("role") == "tool" for m in body["messages"]):
            msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"k{i}", "type": "function", "function": {
                "name": "make_image", "arguments": json.dumps({"prompt": f"fox {i}"})}} for i in range(6)]}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    monkeypatch.setattr(core.Agent, "_post", fake)
    turn.start("Six different fox pictures")
    card = _card(turn)
    assert card and "6 pictures" in card["title"] and turn.api.images == []
    turn.s.answer(card["id"], "yes")
    _idle(turn.s)
    assert len(turn.events("approval")) == 1 and len(turn.pictures) == 6


def test_two_chats_in_one_folder_keep_their_own_pictures(turn, chat, api, monkeypatch):  # noqa: F811
    real = api.answer
    api.answer = lambda *a: (time.sleep(0.5), real(*a))[1]
    turn.calls = [{"prompt": "a fox"}]
    sessions = []
    for _ in range(2):
        turn.start("A fox picture", {"prompt": "a fox"})
        sessions.append(turn.s)
    got = []
    for s in sessions:
        _idle(s)
        got += [f["abs"] for e in s.events if e.get("type") == "files" for f in e["files"] if f.get("image")]
    assert len(got) == 2 == len(set(got)), got


# ---------------------------------------------------------------------- a request about code that mentions a picture
PICTURE = [
    "Draw me a cat",
    "Create a logo for my shop",
    "I need a picture of the sea",
    "صمم لي شعار لمخبز",
    "draw a cat",
    "Please make me three small red stickers of a fox",
    "Can you create an image of a lighthouse at night?",
    "Hi, could you please generate a photo of a mountain?",
    "make a poster for my class",
    "Create a logo for my app",
    "Create an icon for the app",
    "Design the logo for my bakery",
    "I'd like a watercolor painting of Alexandria",
    "Write a short poem about foxes and draw a picture of one",
    "Look at my brand colours, then create a logo for it.",
    "ارسم قطة",
    "ارسم لي قطة على شاطئ",
    "ممكن ترسم لي ثعلب",
    "اعمل لي صورة لبرج القاهرة",
    "أنشئ 3 صور لقهوة",
    "make 6 pictures of a fox",
    "Generate 4 images of a teapot, clear background",
    "draw us something nice for the kitchen",
    "Make a picture of",
    "Make another version of this picture: a fox",
    "paint a sunset over the Nile",
    "We need a banner for the shop's opening day",
    "create a sticker with a smiling lemon",
    "I want you to draw a dragon",
    "Make a picture of a fox. Then fix nothing else.",
    "create an avatar for me",
    "Draw a picture of a python",
    "draw a cat in a box",
    "Paint a pillow on a sofa",
    "Draw a picture of a table by the window",
]
CODE = [
    "Create an icon for the delete button in Toolbar.tsx",
    "Create an icon for the delete button",
    "Make sure every user can upload an avatar with a crop tool",
    "Fix the bug where users need a photo for the profile in profile.py",
    "Users need a photo for the profile",
    "I want the user to see the image in the sidebar",
    "Make the logo in the header bigger in header.css",
    "Make the logo in the header bigger",
    "Make the logo bigger",
    "need to paint the canvas on resize in game.py",
    "Write a script to generate an image of the graph with matplotlib",
    "What is in this picture?",
    "Make the image column wider in app.css",
    "Write a letter to my landlord",
    "Create an image gallery page in React",
    "Create an image gallery",
    "Create an image carousel for the homepage",
    "Create a Docker image for the app",
    "create a docker image",
    "Generate a disk image of the server",
    "When the user clicks save, create an image of the chart",
    "Validate the form when they submit and create an avatar for them",
    "Let users create a logo and draw a picture",
    "Draw a bounding box around each detection",
    "Draw a line chart of sales",
    "draw an architecture diagram",
    "Add a function that creates an image",
    "The export should create an image of the page",
    "Give the logo a border",
    "Give me the image path in the log",
    "Do the images load lazily?",
    "make images load lazily",
    "create an avatar uploader",
    "Create a photo upload endpoint",
    "How do I draw a picture in pygame?",
    "How do I create an image of a disk with dd?",
    "make a picture component",
    "create image thumbnails on upload",
    "اعمل زر لرفع الصور",
    "صمم صفحة فيها صور",
    "سوي الصورة أكبر",
    "ارسم مخطط للنظام",
    "Fix the failing test in parser.py",
    "now fix the parser again",
    "I need an image in the header component",
    "We need an avatar for each user in the users table",
    "Generate a thumbnail for each video",
    "draw the board every frame",
    "Draw a sprite at the player position in the game loop",
    "Create an image with PIL that has the label text",
    "Create an avatar field on the User model",
    "Create an image for each product in the database",
    "Create an image in Python",
    "Draw a small red box around the text",
]


@pytest.mark.parametrize("text", PICTURE)
def test_a_plain_ask_for_a_picture_is_one(text):
    assert MI.asks(text)


@pytest.mark.parametrize("text", CODE)
def test_a_request_about_code_that_mentions_a_picture_is_not_one(text):
    assert not MI.asks(text)


# A Code chat: these words mean the program far more often than a picture, so only a very plain ask moves the chat.
CODE_CHAT = [
    "Draw a circle at the mouse position", "Create an icon for the tray and show the unread count",
    "Create an image and push it to ECR", "Create a banner for the cookie notice",
    "Generate an avatar from the user's initials", "Create a favicon icon and link it",
    "make an image and deploy it to kubernetes", "Draw a snake that moves with the arrow keys",
    "Fix the header. We need an icon for the close action", "We need a banner that warns when the trial ends",
    "ارسم المستخدمين في القائمة"]
ALSO_CODE = [
    "Create an image with the Dockerfile", "Build and create an image for arm64", "Create an AMI image for the workers",
    "I need a logo in the footer", "Paint a gradient behind the header",
    "Generate an image of the receipt and email it to the customer", "اعمل صورة دوكر للتطبيق",
    "Create a logo", "Create an avatar for me", "draw a player", "Draw me a progress bar", "Draw me a login form",
    "Draw me a circle", "Draw me a marker on the map", "Draw a picture of a snake that moves",
    "Draw a picture of a cat at 10, 10", "Create a picture of a cat and upload it to S3", "Create a picture of the login page",
    "Generate a photo of the user", "Make me an image of an ubuntu server", "Make a picture of a fox. Then deploy it.",
    "Draw me an ER model of our tables", "Draw me a house with turtle graphics", "Sketch me a data model",
    "Draw me an overview of our architecture", "Draw me a ball bouncing off walls", "Draw a picture of a sunset with shaders",
    "Create a photo of a product with a zoom effect", "Generate a photo of a cat as a test fixture",
    "Make me an image of a minimal alpine install", "Generate an image of a Raspberry Pi card", "ارسم لي هيكل قاعدة بيانات",
    "ارسم لي دائرة عند المؤشر", "أنشئ صورة مصغرة لكل فيديو", "اعمل لي صورة لصفحة الدخول",
    # what it is drawn with or when, and pictures of things only a program has
    "Draw me a fish in OpenGL", "Draw me a house in Unity", "Generate a picture of a random cat on click",
    "Draw a picture of a binary tree", "ارسم لي وردة في بايثون", "ارسم لي بيت باستخدام بايثون", "Draw me a cat with canvas",
    "Draw me a flower in Processing", "Draw a picture of a linked list", "Draw me a robot with three.js", "Make a picture of a hash table"]
PLAIN = [
    "Draw me a cat", "Can you draw me a cat, please?", "draw us a dragon in the snow", "Make a picture of a fox in the snow",
    "Hi, could you please generate a photo of a mountain at night?", "Make 3 pictures of a red fox, watercolor style",
    "Make me an image of a fox", "draw a picture of a cat and a dog", "Draw me a cat in watercolor", "Paint us a house on a beach",
    "Make a picture of a city at night", "ارسم لي قطة في حديقة", "ارسم لي قطة", "ممكن ترسم لي ثعلب",
    "أنشئ لي صورة قطة نائمة", "أنشئ لي صورة مدينة قديمة", "Generate an image of a fox", "Make a picture of a robot in a forest", "اعمل لي صورة لقطة نايمة",
    "Make another version of this picture: the sea at night, 3 boats. Calm water", "أنشئ نسخة أخرى من هذه الصورة: البحر ليلاً"]


@pytest.mark.parametrize("text", CODE + CODE_CHAT + ALSO_CODE)
def test_in_a_code_chat_a_request_that_may_be_about_the_program_is_not_an_ask_for_a_picture(text):
    assert not MI.asks(text, code=True)


@pytest.mark.parametrize("text", PLAIN)
def test_in_a_code_chat_a_very_plain_ask_still_is_one(text):
    assert MI.asks(text, code=True)


@pytest.mark.parametrize("lang,thing", [("en", "a robot in a red coat"), ("ar", "روبوت بمعطف أحمر")])
def test_what_make_a_picture_in_the_plus_menu_starts_is_a_plain_ask_in_a_code_chat(lang, thing):
    said = json.loads((Path(MI.__file__).parents[1] / "ui" / "strings" / f"{lang}.json").read_text(encoding="utf-8"))
    assert MI.asks(f"{said['pic.start']} {thing}", code=True)


def test_only_what_the_user_wrote_is_read():
    assert not MI.asks("Fix the parser\n\n\u200bDraw me a cat")


@pytest.fixture
def code_chat(chat, engine, monkeypatch):  # noqa: F811
    """A Code chat that Auto gave to an outside agent, one message in."""
    monkeypatch.setenv("FAKE_REPLY", "Done, I edited it.")
    A, proj, made = chat
    monkeypatch.setattr(HRT, "route", lambda text, kind, **k: {"harness": "fakecodex", "name": "Codex", "category": "code",
                                                               "reason": "x"})
    monkeypatch.setattr(core.Agent, "_post", lambda *a, **k: ({"choices": [{"message": {
        "role": "assistant", "content": "Sorry, I cannot do that."}, "finish_reason": "stop"}], "usage": {}}, False))
    v = A.create({"kind": "code", "harness": "meshpool-auto", "task": "fix the parser", "workdir": str(proj)})
    made.append(v["id"])
    s = A.LIVE[v["id"]]
    s.send("fix the parser")
    _idle(s)
    assert s.harness["id"] == "fakecodex"
    return s


@pytest.mark.parametrize("ask", [
    "Create an icon for the delete button in Toolbar.tsx", "Make sure every user can upload an avatar with a crop tool",
    "Fix the bug where users need a photo for the profile in profile.py", "Make the logo in the header bigger in header.css",
    *CODE_CHAT])
def test_a_code_chat_stays_with_the_outside_agent_that_does_the_work(code_chat, ask):
    for text in (ask, "now fix the parser again"):
        code_chat.send(text)
        _idle(code_chat)
        assert code_chat.harness["id"] == "fakecodex", text


@pytest.mark.parametrize("ask", ["Draw me a picture of a fox", "Draw me a cat", "أنشئ لي صورة قطة نائمة"])
def test_a_picture_asked_for_in_that_chat_still_goes_to_the_agent_that_can_make_it(code_chat, ask):
    code_chat.send(ask)
    _idle(code_chat)
    assert code_chat.harness["id"] == "meshpool-code"


# ---------------------------------------------------------------------- two pictures with one name
OLD, NEW = _png(100, 100, color=(1, 2, 3)), _png(300, 200, color=(200, 200, 40))


def _att(name, data):
    return [{"name": name, "mime": "image/png", "data": base64.b64encode(data).decode()}]


def _again(turn, ask, call, images=None):
    """The next message in the same chat; the scripted model makes this one call."""
    turn.calls = [{}] * sum(m.get("role") == "tool" for m in turn.s.agent.messages) + [call]
    turn.s.send(ask, images=images)
    time.sleep(0.3)
    _idle(turn.s)


@pytest.mark.parametrize("folder,said", [("logo.png", "logo.png"), ("Logo.PNG", "logo.png"), ("logo.png", "LOGO.png")])
def test_the_attached_picture_is_changed_not_one_of_the_same_name_in_the_folder(turn, folder, said):  # noqa: F811
    (turn.proj / folder).write_bytes(OLD)
    turn.run("Make this blue", {"prompt": "blue", "image": said}, images=_att("logo.png", NEW))
    assert turn.api.images[0]["pictures"] == [NEW], turn.result


def test_the_picture_attached_now_is_changed_not_an_earlier_one_of_the_same_name(turn):  # noqa: F811
    turn.run("Make this blue", {"prompt": "blue", "image": "image.png"}, images=_att("image.png", OLD))   # every paste is image.png
    _again(turn, "Make this red", {"prompt": "red", "image": "image.png"}, _att("image.png", NEW))
    assert [c["pictures"] for c in turn.api.images] == [[OLD], [NEW]]


def test_a_name_that_means_two_pictures_sends_nothing_and_gives_both_paths(turn):  # noqa: F811
    (turn.proj / "logo.png").write_bytes(OLD)
    turn.run("What is this?", images=_att("logo.png", NEW))
    _again(turn, "Make logo.png blue", {"prompt": "blue", "image": "logo.png"})
    assert turn.api.images == [] and str(turn.proj / "logo.png") in turn.result and "_uploads" in turn.result
    _again(turn, "The one in the folder", {"prompt": "blue", "image": str(turn.proj / "logo.png")})
    assert turn.api.images[0]["pictures"] == [OLD]


def test_the_same_picture_kept_twice_is_no_question(turn):  # noqa: F811
    (turn.proj / "logo.png").write_bytes(NEW)
    turn.run("What is this?", images=_att("logo.png", NEW))
    _again(turn, "Make logo.png blue", {"prompt": "blue", "image": "logo.png"})
    assert turn.api.images[0]["pictures"] == [NEW]


def test_a_path_written_the_windows_way_is_found(turn):  # noqa: F811
    (turn.proj / "art").mkdir()
    (turn.proj / "art" / "logo.png").write_bytes(OLD)
    turn.run("Make it blue", {"prompt": "blue", "image": "art\\logo.png"})
    assert turn.api.images[0]["pictures"] == [OLD]


def test_a_size_the_service_refuses_in_its_own_words_becomes_the_nearest_one(turn):  # noqa: F811
    real = turn.api.answer

    def strict(path, ctype, raw):
        out = real(path, ctype, raw)
        size = turn.api.calls[-1].get("size")
        if size in (None, "1024x1024", "1536x1024", "1024x1536"):
            return out
        return 400, {"error": {"message": f"Invalid value: '{size}'. Supported values are: '1024x1024', '1024x1536', "
                                          "'1536x1024', and 'auto'.", "param": "size", "code": "invalid_value"}}
    turn.api.answer = strict
    turn.run("A fox, 800x600", {"prompt": "a fox", "size": "800x600"})
    assert turn.pictures and turn.api.images[-1]["size"] == "1536x1024", turn.result
