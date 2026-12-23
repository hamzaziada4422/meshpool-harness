from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


def test_mermaid_and_katex_are_bundled_with_licences():
    for f in ("mermaid.min.js", "katex.min.js", "katex.min.css", "LICENSE-mermaid.txt", "LICENSE-katex.txt"):
        assert (UI / "vendor" / f).stat().st_size > 1000
    assert len(list((UI / "vendor" / "fonts").glob("*.woff2"))) >= 10
    css = (UI / "vendor" / "katex.min.css").read_text(encoding="utf-8")
    assert ".woff)" not in css and ".ttf)" not in css          # only the bundled font format is referenced


def test_the_server_serves_them_and_the_chat_loads_them_lazily():
    server = (UI / "server.py").read_text(encoding="utf-8")
    assert "/ui/vendor/" in server and "woff2" in server
    chat = (UI / "chat.js").read_text(encoding="utf-8")
    assert "mermaid.min.js" in chat and "katex.min.js" in chat and 'securityLevel: "strict"' in chat
    page = (UI / "index.html").read_text(encoding="utf-8")
    assert "mermaid" not in page and "katex" not in page and "xterm" not in page             # nothing loads until a reply needs it


def test_the_markdown_parser_and_the_sanitizer_are_bundled_and_load_before_the_page_draws():
    """Every reply is Markdown and is drawn at once, so these two load with the page, before markdown.js uses them."""
    page = (UI / "index.html").read_text(encoding="utf-8")
    order = [page.index(f"/ui/{f}") for f in ("vendor/markdown-it.min.js", "vendor/markdown-it-footnote.min.js", "vendor/purify.min.js", "markdown.js", "app.js")]
    assert order == sorted(order)
    for f in ("markdown-it.min.js", "markdown-it-footnote.min.js", "purify.min.js", "LICENSE-markdown-it.txt", "LICENSE-markdown-it-footnote.txt", "LICENSE-dompurify.txt"):
        assert (UI / "vendor" / f).stat().st_size > 1000
    notices = (UI.parents[2] / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "markdown-it.min.js" in notices and "purify.min.js" in notices
