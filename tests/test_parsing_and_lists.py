"""Mail-Parsing, DNSBL-Auswertung und Listendateien."""

import dns.resolver
import pytest
from conftest import make_mail

import config
import list_store
import utils
from list_manager import ListManager, load_blacklist_sources


def test_html_only_mail_has_text():
    raw = (
        b"From: X <X@Example.com>\nSubject: =?utf-8?q?Gr=C3=BC=C3=9Fe?=\nContent-Type: text/html; "
        b"charset=iso-8859-1\n\n<head><style>p{}</style></head><body><p>Sch\xf6ne &amp; gute</p></body>"
    )
    mail = utils.parse_mail(raw)
    assert (mail.sender, mail.subject, mail.body) == ("x@example.com", "Grüße", "Schöne & gute")


def test_legacy_placeholder_is_ignored():
    assert utils.parse_mail(b"From: a@b.de\n\n[Leerer Body]").body == ""


def test_key_is_stable_without_message_id():
    raw = b"From: a@b.de\nDate: x\nSubject: y\n\n"
    assert utils.parse_mail(raw + b"1").key == utils.parse_mail(raw + b"2").key
    assert utils.parse_mail(make_mail(message_id="<1@x>")).key == "<1@x>"


def test_auth_and_ip():
    raw = make_mail(
        Authentication_Results="mx.example;spf=softfail; dkim=fail",
        Received="from x ([10.0.0.1]) by y ([8.8.4.4])",
    )
    mail = utils.parse_mail(raw)
    assert mail.auth == {"spf": "softfail", "dkim": "fail"}
    assert mail.sender_ip == "8.8.4.4"


@pytest.mark.parametrize(("code", "listed"), [("127.0.0.2", True), ("127.255.255.254", False)])
def test_dnsbl_error_codes_are_no_hits(monkeypatch, code, listed):
    utils.check_dnsbl.cache_clear()
    monkeypatch.setattr(dns.resolver, "resolve", lambda *a, **k: [code])
    assert bool(utils.check_dnsbl("1.2.3.4")) is listed
    utils.check_dnsbl.cache_clear()


def test_add_entry_repairs_missing_newline():
    path = config.LIST_FILES["whitelist"]
    path.write_text("# Kommentar\nalt@firma.de", encoding="utf-8")
    assert list_store.add_entry("whitelist", "@Neu.de")
    assert list_store.read_entries("whitelist") == {"alt@firma.de", "neu.de"}
    assert not list_store.add_entry("whitelist", "neu.de")


def test_add_entry_ignores_partial_match():
    list_store.add_entry("whitelist", "anna@firma.de")
    assert list_store.add_entry("whitelist", "a@firma.de")


def test_remove_entry_keeps_comments():
    path = config.LIST_FILES["blacklist"]
    path.write_text("# Kommentar\nweg.de # nervt\nbleibt.de\n", encoding="utf-8")
    assert list_store.remove_entry("blacklist", "weg.de")
    assert path.read_text(encoding="utf-8") == "# Kommentar\nbleibt.de\n"


@pytest.mark.parametrize("entry", ["", "a b.de", "a@b@c.de", "x" * 300])
def test_invalid_entries_are_rejected(entry):
    with pytest.raises(ValueError):
        list_store.add_entry("blacklist", entry)


def test_subdomains_match_but_tld_does_not(tmp_path):
    list_store.add_entry("blacklist", "firma.de")
    list_store.add_entry("blacklist", "com")
    lists = ListManager(cache_dir=tmp_path / "ext")
    lists.load_user_lists()
    assert lists.check_email("x@mail.firma.de")[0]
    assert not lists.check_email("x@firma.com")[0]
    assert not lists.check_email("x@andere-firma.de")[0]


def test_ip_networks(tmp_path):
    lists = ListManager(cache_dir=tmp_path)
    (tmp_path / "netze.txt").write_text("1.2.3.0/24 ; SBL1\nkaputt\n", encoding="utf-8")
    lists._read_cache(tmp_path / "netze.txt", "ip_cidr")
    assert lists.check_ip("1.2.3.99")
    assert lists.check_ip("1.2.4.1") is None


def test_invalid_sources_are_skipped(tmp_path):
    path = tmp_path / "blacklists.yaml"
    path.write_text(
        "gut: {url: 'https://x', type: domain, description: d}\n"
        "aus: {url: 'https://x', type: domain, description: d, enabled: false}\n"
        "typ: {url: 'https://x', type: foo, description: d}\nleer: 1\n",
        encoding="utf-8",
    )
    assert list(load_blacklist_sources(path)) == ["gut"]


@pytest.mark.parametrize("charset", ["undefined", "idna", "unknown-8bit", "utf\0-8"])
def test_unusable_charset_does_not_fail(charset):
    raw = f"From: a@b.de\nSubject: x\nContent-Type: text/plain; charset=\"{charset}\"\n\nHallo".encode()
    assert utils.parse_mail(raw).body == "Hallo"
    assert "Hallo" in utils.decode_header_safe(f"=?{charset}?q?Hallo?=")
