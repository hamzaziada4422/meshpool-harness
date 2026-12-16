"""A company's logo found on its own website when the icon libraries do not carry it (CI Capital, 10 Dec 2026: "have
it be able to fetch the CI Capital logo on its own when people ask"). No network: the site is served from memory."""
import io

import pytest

from engines.forge import site_logo as SL

# the shape of cicapital.com's home page (Dec 2026): a white header logo, English and Arabic logos, an og:image, a favicon
PAGE = """<html><head>
<meta property="og:image" content="https://cicapital.com/wp-content/uploads/2022/12/CI-Capital-logo-finalEngAra.png">
<link rel="icon" href="https://www.cicapital.com/wp-content/uploads/2018/03/fav.png" sizes="192x192">
<link rel="apple-touch-icon" href="https://www.cicapital.com/wp-content/uploads/2018/03/fav.png">
</head><body><header>
<img src="https://www.cicapital.com/wp-content/uploads/2024/07/CICapitalSiteLogo-White.png" alt="CI Capital">
</header>
<img src="/wp-content/uploads/2024/07/CICapitalLogo-Ar.png" alt="">
<img src="/wp-content/uploads/2024/07/CICapitalLogo-En.png" alt="">
<img src="/wp-content/uploads/partners/visa-partner-logo.png" alt="Visa">
</body></html>"""


def _png(color=(0, 51, 102, 255), size=(240, 80)):
    from PIL import Image
    im = Image.new("RGBA", (size[0] + 40, size[1] + 40), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", size, color), (20, 20))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


@pytest.fixture()
def net(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_FETCH_LOGOS", "1")
    monkeypatch.delenv("MH_SITE_LOGOS", raising=False)
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    files = {"https://www.cicapital.com": (PAGE.encode(), "text/html"),
             "https://www.cicapital.com/wp-content/uploads/2024/07/CICapitalLogo-En.png": (_png(), "image/png"),
             "https://www.cicapital.com/wp-content/uploads/2024/07/CICapitalLogo-Ar.png": (_png(), "image/png"),
             "https://www.cicapital.com/wp-content/uploads/2024/07/CICapitalSiteLogo-White.png":
                 (_png((255, 255, 255, 255)), "image/png")}
    asked = []

    def get(url, limit):
        asked.append(url)
        return files.get(url, (None, ""))
    monkeypatch.setattr(SL, "_get", get)

    def search(q, n=8):
        return [{"url": "https://www.linkedin.com/company/cicapital"}, {"url": "https://medarion.ai/profiles/ci"},
                {"url": "https://www.cicapital.com/about"}]
    return files, asked, search


def test_the_english_logo_is_taken_never_the_white_one_or_a_partner(net):
    files, asked, search = net
    p = SL.find("CI Capital", search=search)
    assert p and p.suffix == ".png"
    assert SL.source(p)["from"].endswith("CICapitalLogo-En.png") and SL.source(p)["site"] == "cicapital.com"
    assert not any("White" in u or "visa" in u for u in asked)
    from PIL import Image
    im = Image.open(p)
    assert im.size == (240, 80)                                  # the transparent margin is trimmed


def test_the_domain_is_the_company_s_own_never_a_directory(net):
    _, _, search = net
    assert SL.domain("CI Capital", search=search) == "cicapital.com"
    assert SL.domain("CI Capital", search=lambda q, n=8: []) == "cicapital.com"      # a guess when nothing answers
    assert not SL._host_matches("linkedin.com", "CI Capital")
    assert not SL._host_matches("capital.com", "CI Capital")
    assert SL._host_matches("efghermes.com", "EFG Hermes Holding")


def test_a_white_only_logo_is_no_logo_and_the_miss_is_remembered(net):
    files, asked, search = net
    for k in list(files):
        if k.endswith((".png",)):
            files[k] = (_png((255, 255, 255, 255)), "image/png")
    assert SL.find("CI Capital", search=search) is None
    n = len(asked)
    assert SL.find("CI Capital", search=search) is None
    assert len(asked) == n                                       # a week before it is tried again


def test_an_inline_svg_logo_is_used(net):
    files, _, search = net
    files["https://www.cicapital.com"] = (
        b'<html><a class="site-logo" href="/"><svg viewBox="0 0 100 30"><path d="M0 0h100v30H0z" fill="#036"/>'
        + b"<!--" + b"x" * 300 + b"--></svg></a></html>", "text/html")
    p = SL.find("CI Capital", search=search)
    assert p and p.suffix == ".svg" and b"xmlns" in p.read_bytes()


def test_off_switches(net, monkeypatch):
    _, asked, search = net
    monkeypatch.setenv("MH_SITE_LOGOS", "0")
    assert SL.find("CI Capital", search=search) is None and not asked
    monkeypatch.delenv("MH_SITE_LOGOS")
    monkeypatch.setenv("MH_NO_INTERNET", "1")
    assert SL.find("CI Capital", search=search) is None and not asked


def test_the_deck_chrome_uses_it_when_the_request_asks_for_the_logo(net, monkeypatch):
    _, _, search = net
    from engines.forge import chrome as CH
    from engines.forge import logos as LG
    from engines.forge import render as R
    assert CH.chrome_look("Make a 6-slide pitch for CI Capital with the CI Capital logo")["client"] == "CI Capital"
    assert "client" not in CH.chrome_look("Make the logo bigger")
    monkeypatch.setattr(LG, "fetch", lambda name: None)                 # not in the icon libraries
    monkeypatch.setattr(SL, "domain", lambda name, search_=None: "cicapital.com")
    monkeypatch.setitem(R.BRAND, "client", "CI Capital")
    monkeypatch.setitem(R.BRAND, "client_logo", None)
    paths = CH._logo_paths()
    assert paths and paths[0].endswith("cicapital.png")


def test_the_tool_saves_the_logo_in_the_folder(net, monkeypatch, tmp_path):
    from engines.forge import logos as LG
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(LG, "fetch", lambda name: None)
    monkeypatch.setattr(SL, "domain", lambda name, search_=None: "cicapital.com" if name == "CI Capital" else "zzq.example")
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setattr(O, "_project", lambda: proj)
    out, err = O.company_logo("CI Capital")
    assert not err and (proj / "CI Capital logo.png").is_file() and "cicapital.com" in out
    out, err = O.company_logo("Nowhere Holdings Zzq")
    assert err and "Ask the user for the logo file" in out


def test_downloads_go_through_the_web_fetcher_that_fetches_a_missing_intermediate(monkeypatch):
    """cicapital.com sends its certificate without the intermediate (Dec 2026); a plain download failed verification
    and the company had no logo. The logo finder now downloads through web._get, which fetches the intermediate."""
    from meshpool_harness import web as W
    seen = []

    def get(url, headers=None, timeout=20, limit=8_000_000, **kw):
        seen.append(url)
        return 200, {"content-type": "image/png"}, b"x" * 10, url
    monkeypatch.setattr(W, "_get", get)
    assert SL._get("https://www.cicapital.com/logo.png", 100) == (b"x" * 10, "image/png")
    assert seen == ["https://www.cicapital.com/logo.png"]
    assert SL._get("https://www.cicapital.com/logo.png", 5) == (None, "")          # over the limit: none


def test_a_miss_remembered_before_the_fix_is_asked_again(tmp_path):
    import os
    stem = tmp_path / "cicapital"
    m = stem.with_suffix(".none")
    m.write_text("")
    assert SL._missed(stem)
    os.utime(m, (SL.MISS_AFTER - 3600, SL.MISS_AFTER - 3600))
    assert not SL._missed(stem)
