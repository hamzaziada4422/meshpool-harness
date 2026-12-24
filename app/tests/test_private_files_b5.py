"""B5, from the third review: which data files beside a web page are kept from it. What is inside decides, not the name:
creds.json and config.json with a password went out, and locales/en/auth.json (the words of a sign-in form) did not come in."""
from __future__ import annotations

import json
import time

import pytest

from meshpool_harness.ui.private_files import private_data, private_folder

AIZA = "AIza" + "Sy4b7Kd9" * 5
RND = "a8F3k2Qm9Lx7Rt5Wz1Vb6Nc4"           # what a key looks like
KEYPAIR = '{"api_key": "%s", "password": "hunter2"}' % AIZA[:39]

PRIVATE = {
    # the review's ten, by their contents
    **{n: KEYPAIR for n in ("creds.json", "aws-creds.txt", "github-token-work.txt", "openai key work.txt", "pwd.txt", "login details.csv",
                            "config.json", "الباسورد.txt", "الرقم السري.txt", "بيانات الدخول.txt", "data.json", "notes.md", "x.xml")},
    # the name says nothing
    "settings.json": '{"db": {"user": "ann", "password": "letmein"}}',
    "app.json": '{"smtp": {"pass": "p@ssword"}, "port": 25}',
    "a.json": '{"dbPassword": 12345678}',
    "b.json": json.dumps({"كلمة السر": "ahmed123"}),                        # written as \\u0643...
    "c.json": '{"client_secret": "x7Kq2-9fPz1"}',
    "d.json": '[{"name": "OPENAI_API_KEY", "value": "abcd1234efgh"}]',
    "e.json": '{"passwords": {"facebook": "hunter2"}}',
    "f.json": '{"access_token": "%s"}' % RND,
    "g.json": '{"url": "postgres://ann:hunter2@db.example.org/x"}',
    "h.json": '{"token": "%s"}' % RND,
    "i.json": '{"wallet": {"seed_phrase": 1, "passphrase": "apple river stone cloud chair train happy glass money tiger ocean paper"}}',
    "accounts.csv": "site,user,password\nfb.com,ann,letmein\n",
    "accounts2.csv": "site;user;pass word\nfb.com;ann;tiger99\n",
    "notes.txt": "Router\nwifi password: tiger99!\n",
    "notes2.txt": "the password is Hunter2home.",
    "notes3.txt": "Wifi password hunter2",
    "notes4.txt": "Password:\nhunter2\n",
    "notes5.txt": "كلمة المرور: ahmed123",
    "notes6.md": "| Password | hunter2 |\n",
    "vars.txt": "DEBUG=1\nSECRET_KEY=django-9x8c7v6b\n",
    "web.xml": '<add key="DbPassword" value="hunter2"/>',
    "web2.xml": "<db><password>hunter2</password></db>",
    "shop-1a2b3c.json": '{"k": "-----BEGIN PRIVATE KEY-----\\nabc"}',
    # the name says it, and what is inside does not say anything else
    "my-passwords.txt": "facebook hunter2", "passwords-2024.csv": "fb,ann,letmein", "secrets.json": '{"a": "b"}', "token.json": "B5-PRIVATE-MARK", "pwd.json": "{'x': letmein",
    "credentials.json": "{}", "wifi-password.txt": "letmein", "github_token.txt": "abc123def", "id_rsa.txt": RND, "keys.json": '{"google": "%s"}' % RND,
    "pw.txt": "letmein", "contrase\u006e\u0303as.txt": "gato", "Mots de passe.txt": "chat", "github-recovery-codes.txt": "a1b2c-3d4e5\nf6g7h-8i9j0",
    "Chrome\u00a0Passwords.csv": "a,b\nfb,letmein", "cookies.json": '[{"name": "sid", "value": "%s"}]' % RND, "www.site.com_cookies.txt": "sid " + RND,
    "env.txt": "A=1", "prod.env.json": '{"DB": "hunter2"}', "MyPasswords.csv": "x,tiger99", "passwords.txt": "x\ty", "tokens.json": '{"github": "%s"}' % RND,
    "auth.json": '{"tokens": {"access_token": "%s"}}' % RND, "secret.txt": "tiger99", "كلمات السر.txt": "فيسبوك احمد", "secrets (1).json": "{}",
}
ORDINARY = {
    "auth.json": '{"title": "Sign in", "email": "Email", "password": "Password", "passwordHint": "At least 8 characters", "forgot": "Forgot your password?",'
                 '"token": "Token", "api_key": "API key", "confirmPassword": "Confirm password", "errors": {"password": "Must have 8 letters"}}',
    "tokens.json": '{"color": {"primary": "#0a0", "gray100": {"value": "#f0f1f2"}}, "space": "1.25rem", "motion": "cubic-bezier(0.4,0,0.2,1)", "ref": "{color.gray.100}"}',
    "chocolate-chip-cookies.json": '{"title": "Chocolate chip cookies", "flour": "250g", "image": "cookies1.png"}',
    "token-list.json": '{"tokens": [{"symbol": "USDC", "address": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", "logoURI": "https://a.org/a8F3k2Qm9Lx7Rt5W.png"}]}',
    "map-keys.json": '{"pan": "ArrowUp", "zoom": "NumpadAdd", "one": "Digit1"}', "locale-keys.json": '{"home.title": "Home"}',
    "top-secret.json": '{"title": "Top secret", "text": "A film from 1984"}', "password.json": '{"title": "Password", "rule": "Use 8 letters", "reset": "Reset"}',
    "ar.json": '{"password": "كلمة المرور", "secret": "سر", "login": "تسجيل الدخول"}', "nl.json": '{"password": "wachtwoord", "pass": "true"}',
    "icons.json": '{"password": "lock", "token": "key"}', "schema.json": '{"password": {"type": "string", "minLength": 8, "pattern": "^(?=.*[a-z0-9]).{8,}$"}}',
    "env.example.json": '{"a": 1}', "config.json": '{"theme": "dark", "api": "/api/v1", "password": "", "api_key": "YOUR_API_KEY"}',
    "i18n.json": '{"password": "@:common.password1", "secret": "{{secret1}}"}', "routes.json": '{"password": "/account/password1", "token": "/api/token"}',
    "videos.json": '{"nextPageToken": "%s", "items": []}' % RND, "design-tokens.json": '{"token": "color-gray-100-hover"}',
    "secret-santa.json": '{"names": ["ann", "player1"], "budget": "20EUR"}', "answer-key.json": '{"q1": "B", "q2": "C"}', "piano-keys.json": '["C4", "D4"]',
    "special_tokens_map.json": '{"eos_token": "<|endoftext|>"}', "forgot-password.json": '{"title": "Forgot it?"}', "common-passwords.txt": "123456\npassword1\n",
    "foreign-keys.csv": "table,column\norders,user_id\n", "key-figures.csv": "year,sales\n2024,120\n", "public-key.txt": "ssh-rsa " + RND, "data.csv": "name,age\nann,33\n",
    "readme.md": "# Set-up\n\n```\nexport API_KEY=abc12345\npassword: hunter2\n```\nSet the password field. The token is a string.\n",
    "trade-secrets.md": "# Trade secrets\n\nA trade secret is something a company knows and others do not, and which gives it an advantage for as long as nobody else "
                        "finds it out, such as a recipe or a way of working.\n",
    "secret-garden.md": "A short walk.", "robots.txt": "User-agent: *\nDisallow: /password-reset\n", "sitemap.xml": "<urlset><url><loc>https://a.org/key1</loc></url></urlset>",
    "film.vtt": "WEBVTT\n\n00:01.000 --> 00:02.000\nWhat is the password?\n", "strings.xml": '<string name="password">Password</string>',
    "words.txt": "keyboard\ntokenizer\n", "aws.json": '{"example": "AKIAIOSFODNN7EXAMPLE"}', "empty.txt": "", "password-tips.json": '{"tip1": "Use 12 letters"}',
    "design-tokens (1).json": "/* colours */ {'a': '#0a0'}", "notes pass 2.md": "# Round 2\n- done", "org.login1.xml": "<a b='c1d2e3f'/>", "prices.md": "The key is ($8-10B).", "secret-1.json": '{"title": "The cake", "how": "Bake it"}', "app.js.map": '{"version": 3, "mappings": "AAAA,SAAS", "sources": ["token1.js"]}',
}


@pytest.mark.parametrize("name", PRIVATE)
def test_a_file_with_a_key_or_a_password_is_private(name):
    assert private_data(name, PRIVATE[name].encode())


@pytest.mark.parametrize("name", ORDINARY)
def test_an_ordinary_data_file_is_not(name):
    assert not private_data(name, ORDINARY[name].encode())


def test_the_same_words_are_judged_the_same_under_any_ordinary_name():
    for n in ("creds.json", "x.json", "ملف.json", "a.txt", "a.csv", "a.md"):
        assert private_data(n, KEYPAIR.encode()), n
        assert private_data(n, KEYPAIR.encode("utf-16")), n              # Notepad and Excel on Windows


def test_shapes_only_a_key_has():
    for k in ("-----BEGIN RSA PRIVATE KEY-----", "sk-proj-" + "a1" * 12, "ghp_" + "a" * 36, "AKIA" + "ABCD1234" * 2, "sk_live_" + "a" * 20, AIZA[:39]):
        assert private_data("x.json", b'{"v": "' + k.encode() + b'"}'), k
    for t in ("AKIAIOSFODNN7EXAMPLE", "sk-bratislava-region-online-shop", "-----BEGIN PUBLIC KEY-----", "data:image/png;base64,AAAA"):
        assert not private_data("x.json", b'{"v": "' + t.encode() + b'"}'), t


def test_folders():
    for d in ("secrets", "my-secrets", "api_keys", "passwords", "keys"):
        assert private_folder(d, True), d
    for d in ("tokens", "auth", "data", "forgot-password", "design-tokens", "locales"):
        assert not private_folder(d, True), d
    assert not private_folder("passwords", False)                     # pages about passwords


def test_a_large_file_is_judged_quickly():
    big = json.dumps([{"name": f"item {i}", "token": "Token", "key": f"k{i}", "x": [i, i + 1]} for i in range(20_000)])
    for name, data in (("big.json", big), ("tokens.txt", "key token password " * 20_000), ("big.csv", "name,password\n" + "ann,Password\n" * 20_000),
                       ("map.geojson", json.dumps([[i, i + 1] for i in range(100_000)])), ("big.txt", "word one two " * 1_500_000), ("line.md", ("password is " * 20_000))):
        t = time.time()
        private_data(name, data.encode())
        assert time.time() - t < 8, name
