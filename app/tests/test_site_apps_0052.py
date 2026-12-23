"""Odoo and Shopify (G11): signed in to at the customer's own address, with a key they make there. Every sign-in runs
against a stand-in on this computer (mock_site_apps.py); the tools are called through the same MCP server a chat uses."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_site_apps import Odoo, Shop  # noqa: E402

from meshpool_harness import mcp_apps as CN, site_apps as SA  # noqa: E402
from meshpool_harness.agent.mcp import Server, read_only_tools  # noqa: E402


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "meshpool.config"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "mcp.json"))
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    (tmp_path / "mh").mkdir()
    SA.Shopify._tokens.clear()
    return tmp_path / "mh"


@pytest.fixture()
def up():
    made = []

    def go(site):
        made.append(site)
        return site
    yield go
    for s in made:
        s.stop()


def _row(cid):
    return next(r for r in CN.listing() if r["id"] == cid)


def _server(cid, tmp_path):
    s = Server(cid, CN.servers()[cid], tmp_path / "logs", ["."])
    s.start(30)
    assert s.status == "connected", s.error
    return s


def _call(s, tool, **args):
    out, err = s.call(tool, args)
    return (out if err else json.loads(out)), err


ODOO = {"login": Odoo.LOGIN, "key": Odoo.KEY}


@pytest.mark.parametrize("version", [19, 17])
def test_odoo_signs_in_reads_and_writes(home, up, tmp_path, version):
    """19 has the new API with a bearer key; 18 and earlier only the older one, which needs the login and the database
    (found here by asking the server)."""
    o = up(Odoo(version))
    CN.site_connect("odoo", o.base + "/web#home", ODOO)
    r = _row("odoo")
    assert r["connected"] and r["enabled"] and not r["needs_site"] and r["url"] == o.base
    assert set(CN.check("odoo")["tools"]) == set(SA.ODOO)
    s = _server("odoo", tmp_path)
    try:
        got, err = _call(s, "odoo_search", model="res.partner", domain=[["display_name", "ilike", "nile"]], fields=["email"])
        assert not err and got == {"records": [{"id": 1, "email": "a@nile.test"}], "returned": 1, "matching": 1}
        assert _call(s, "odoo_create", model="res.partner", values={"display_name": "New Co"})[0] == {"created": [3]}
        assert _call(s, "odoo_update", model="res.partner", ids=[3], values={"email": "n@new.test"})[0]["ok"] is True
        assert o.partners[2]["email"] == "n@new.test"
        assert "email" in _call(s, "odoo_list_fields", model="res.partner")[0]
        CN.disconnect("odoo")                                    # takes effect in a chat that is already open
        out, err = _call(s, "odoo_search", model="res.partner")
        assert err and "not connected" in out
    finally:
        s.close()
    assert "odoo" not in CN.servers()


def test_odoo_that_hides_its_databases_asks_for_the_name(home, up):
    o = up(Odoo(17, lists_databases=False))
    with pytest.raises(ValueError, match="name of your database"):
        CN.site_connect("odoo", o.base, ODOO)
    assert not _row("odoo")["connected"]
    CN.site_connect("odoo", o.base, {**ODOO, "db": "acme"})
    assert _row("odoo")["connected"]


@pytest.mark.parametrize("version", [19, 17])
def test_a_wrong_odoo_key_is_said_and_not_saved(home, up, version):
    o = up(Odoo(version))
    with pytest.raises(ValueError, match="did not accept that API key"):
        CN.site_connect("odoo", o.base, {**ODOO, "key": "wrong"})
    r = _row("odoo")
    assert not r["connected"] and r["url"] == o.base             # the address stays filled in for the next try
    assert "wrong" not in (home / "mcp-auth.json").read_text() if (home / "mcp-auth.json").exists() else True


@pytest.mark.parametrize("how", ["client", "token"])
def test_shopify_signs_in_and_reads(home, up, tmp_path, how):
    shop = up(Shop())
    CN.site_connect("shopify", shop.base, {"client_id": Shop.ID, "client_secret": Shop.SECRET} if how == "client" else
                    {"client_id": "", "client_secret": Shop.OLD_TOKEN})
    assert _row("shopify")["connected"] and set(CN.check("shopify")["tools"]) == set(SA.SHOPIFY)
    s = _server("shopify", tmp_path)
    try:
        got, err = _call(s, "shopify_list_orders", limit=5)
        assert not err and got["orders"][0]["name"] == "#1001" and got["next"] == "c1"
        shop.tokens &= {Shop.OLD_TOKEN}                          # the day's token ran out: a new one is asked for
        assert _call(s, "shopify_list_orders")[1] is False
        out, err = _call(s, "shopify_query", query="mutation { productUpdate { product { id } } }")
        assert err and "only reads" in out
        assert not _call(s, "shopify_change", mutation="mutation { productUpdate { product { id } } }")[1]
        out, err = _call(s, "shopify_query", query="{ nope }")
        assert err and "nope" in out
    finally:
        s.close()


def test_a_wrong_shopify_secret_is_said_even_after_a_good_one(home, up):
    shop = up(Shop())
    good = {"client_id": Shop.ID, "client_secret": Shop.SECRET}
    CN.site_connect("shopify", shop.base, good)
    with pytest.raises(ValueError, match="did not accept that client ID and secret"):
        CN.site_connect("shopify", shop.base, {**good, "client_secret": "wrong"})


def test_no_key_is_in_any_agents_settings_and_changes_ask_first(home, up, tmp_path):
    o = up(Odoo())
    CN.site_connect("odoo", o.base, ODOO)
    assert Odoo.KEY not in json.dumps(CN.servers()) and Odoo.KEY not in json.dumps(CN.listing())
    if sys.platform != "win32":
        assert (home / "mcp-auth.json").stat().st_mode & 0o077 == 0
    s = _server("odoo", tmp_path)
    try:
        by = {t["name"]: t for t in s.tools}
        assert by["odoo_update"]["annotations"]["destructiveHint"] and by["odoo_create"]["annotations"]["destructiveHint"]
        assert {t["name"] for t in read_only_tools(s.tools)} == {"odoo_search", "odoo_list_fields", "odoo_list_models"}
    finally:
        s.close()


def test_a_new_address_never_gets_the_old_key(home, up):
    a, b = up(Odoo()), up(Odoo())
    CN.site_connect("odoo", a.base, ODOO)
    CN.set_site("odoo", b.base)
    assert not _row("odoo")["connected"] and CN.spec_for("odoo") is None and b.calls == []


@pytest.mark.parametrize("typed", ["acme-test", "acme-test.myshopify.com", "https://acme-test.myshopify.com/admin/orders",
                                   "https://admin.shopify.com/store/acme-test/products?selectedView=all"])
def test_a_shopify_store_is_found_from_what_people_copy(typed):
    assert SA.clean_address("shopify", typed) == "https://acme-test.myshopify.com"


def test_a_stores_public_address_is_explained():
    with pytest.raises(ValueError, match="myshopify.com"):
        SA.clean_address("shopify", "www.acme.com")


def test_an_address_that_is_not_the_service_is_said(home, up):
    shop = up(Shop())
    with pytest.raises(ValueError, match="did not answer like Odoo"):
        CN.site_connect("odoo", shop.base, ODOO)


DELETE = 'mutation { productDelete(input: {id: "gid://shopify/Product/1"}) { deletedProductId } }'
BLOCK = 'query($a: String = """\\""" """) { shop { name } } mutation X { a } query Z($b: String = """x""") { shop { name } }'
HIDDEN = {
    "plain": DELETE, "comma": ", " + DELETE, "byte order mark": "\ufeff" + DELETE, "both": "\ufeff,\t,\r\n" + DELETE,
    "comment ended by a carriage return": "# read\r" + DELETE,
    "a query only if a lone carriage return ends a comment": '# \r """ \n' + DELETE + ' # \r """ \n # \r { shop { name } }', "after a comment with a quote": '# "\n' + DELETE + ' # "',
    "after a query": "query A { shop { name } }," + DELETE, "after a comment after a query": "{ a } #}\r" + DELETE,
    "after a fragment": "fragment F on X { id }\nmutation M($a: ID!) { a }", "escaped block quotes": BLOCK,
    "after a description": '"""reads"""' + DELETE, "subscription": "subscription { a }",
    "a word that is no operation": "{ a } extend { b }", "not closed": "{ a", "closed twice": "{ a } } " + DELETE,
    "wrong bracket": "{ a(b: 1} ) } " + DELETE, "quote left open": '{ a(b: "x) } ' + DELETE,
    "an odd space": "\u00a0" + DELETE, "a zero byte": "\x00" + DELETE, "a zero byte in a comment": "{ a } # \x00\n" + DELETE, "four quotes": '{ a(b: """x"""") } ' + DELETE + ' "',
    "nothing": "", "only a comment": "# x", "a list": [DELETE],
}


@pytest.mark.parametrize("how", HIDDEN)
def test_the_read_tool_sends_only_what_is_sure_to_read(home, up, how):
    """shopify_query runs without asking, also when Shopify is set to read only, so a change must not get through it
    however the document is written."""
    shop = up(Shop())
    CN.site_connect("shopify", shop.base, {"client_id": Shop.ID, "client_secret": Shop.SECRET})
    shop.calls.clear()
    with pytest.raises(SA.ToolFailed, match="only reads"):
        SA.SHOPIFY["shopify_query"].fn(query=HIDDEN[how])
    assert not [c for c in shop.calls if c[0].endswith("graphql.json")]


@pytest.mark.parametrize("query", [
    "{ shop { name } }", "\ufeff# mutation { a }\r\n{ shop { name } }", 'query Q($n: Int = -1.5e3, $o: In = {a: [1, {b: 2}]}) '
    '@x(y: "}") { shop { name ... on Shop @include(if: $n) { id } ...mutation } } fragment mutation on Shop { mutation: id }',
    '{ products(query: "mutation { \\"a\\" \\u00e9 }") { id } shop { name } }', '{ a(b: """ } \\""" mutation {"x"} """, c: "") shop { name } }',
    '{ products(query: "قميص # \u2028 ‏") { id } shop { name } }'])
def test_a_query_is_still_read_whatever_words_it_holds(home, up, query):
    shop = up(Shop())
    CN.site_connect("shopify", shop.base, {"client_id": Shop.ID, "client_secret": Shop.SECRET})
    SA.SHOPIFY["shopify_query"].fn(query=query)
    assert shop.calls[-1][1]["query"] == query
    with pytest.raises(SA.ToolFailed, match="Use shopify_query"):
        SA.SHOPIFY["shopify_change"].fn(mutation=query)


def test_a_store_set_to_read_only_is_not_changed_in_a_chat(home, up, tmp_path):
    shop = up(Shop())
    CN.site_connect("shopify", shop.base, {"client_id": Shop.ID, "client_secret": Shop.SECRET})
    CN.set_read_only("shopify", True)
    s = _server("shopify", tmp_path)
    try:
        assert "shopify_change" not in {t["name"] for t in read_only_tools(s.tools)}
        shop.calls.clear()
        out, err = _call(s, "shopify_query", query=", " + DELETE)
        assert err and "only reads" in out and shop.calls == []
        assert _call(s, "shopify_query", query=", { shop { name } }")[0]["data"]["shop"]["name"] == "Acme"
    finally:
        s.close()


def test_the_terminal_asks_for_the_same_things(home, up, monkeypatch, capsys):
    from meshpool_harness.agent import connect_cli
    o = up(Odoo())
    answers = iter([o.base, Odoo.LOGIN, ""])
    monkeypatch.setattr("builtins.input", lambda *a: next(answers))
    monkeypatch.setattr(connect_cli.getpass, "getpass", lambda *a: Odoo.KEY)
    ok, cid = connect_cli.connect("odoo")
    out = capsys.readouterr().out
    assert ok and cid == "odoo" and "1. In Odoo" in out and f"{len(SA.ODOO)} tools" in out
