"""Management-Werkzeuge gegen den IMAP-Server im Speicher."""

import sys

import pytest
from conftest import make_mail

import clean_training
import config
import export_training_data
import list_store
import unspam
import unspam_newsletter
from constants import SPAM
from ledger import Ledger, Placement


@pytest.fixture
def tools(monkeypatch, account):
    """Führt ein Werkzeug mit Argumenten aus, immer nur gegen das Testkonto."""

    def run(module, *args):
        monkeypatch.setattr(sys, "argv", [module.__name__, *args])
        module.main()

    for module in (unspam, unspam_newsletter, export_training_data):
        monkeypatch.setattr(module, "get_accounts", lambda: [account])
        monkeypatch.setattr(module, "setup_logging", lambda: None)
    monkeypatch.setattr(export_training_data, "TRAINING_DIR", config.TRAINING_DIR)
    monkeypatch.setattr(export_training_data, "LEDGER_PATH", config.LEDGER_PATH)
    monkeypatch.setattr(unspam_newsletter, "NEWSLETTER_FOLDER", "Newsletter")
    return run


def test_unspam_adds_to_whitelist_and_restores(server, tools):
    server.deliver(make_mail("chef@firma.de", "wichtig"), "Spam")
    server.deliver(make_mail("x@boese.org", "spam"), "Spam")
    tools(unspam, "firma.de", "--auto")
    assert server.subjects("INBOX") == ["wichtig"]
    assert server.subjects("Spam") == ["spam"]
    assert list_store.read_entries("whitelist") == {"firma.de"}


def test_unspam_dry_run_changes_nothing(server, tools):
    server.deliver(make_mail("chef@firma.de", "wichtig"), "Spam")
    tools(unspam, "firma.de", "--dry-run")
    assert server.subjects("Spam") == ["wichtig"]
    assert list_store.read_entries("whitelist") == set()


def test_unspam_newsletter_uses_prefixed_folder(server, tools):
    server.folders = {"INBOX": {}, "Spam": {}, "INBOX.Newsletter": {}}
    server.deliver(make_mail("news@brief.de", "Ausgabe"), "Spam")
    tools(unspam_newsletter, "brief.de")
    assert server.subjects("INBOX.Newsletter") == ["Ausgabe"]


@pytest.mark.parametrize(
    ("tool", "args"), [(unspam, ("com", "--auto")), (unspam_newsletter, ("com",))]
)
def test_tld_does_not_restore_every_mail(server, tools, tool, args):
    server.deliver(make_mail("x@boese.com", "spam"), "Spam")
    tools(tool, *args)
    assert server.subjects("Spam") == ["spam"]


def test_spam_export_skips_own_verdicts(server, tools):
    own, foreign = make_mail(subject="eigenes Urteil"), make_mail(subject="vom Anbieter")
    server.deliver(own, "Spam")
    server.deliver(foreign, "Spam")
    with Ledger.open(config.LEDGER_PATH) as ledger:
        ledger.record("Test", str(export_training_data.parse_mail(own).key), Placement(SPAM))
    tools(export_training_data, "spam", "--account", "0")
    assert [p.read_bytes() for p in (config.TRAINING_DIR / "spam").iterdir()] == [foreign]


def test_ham_export_uses_sent_mail_and_known_senders(server, tools):
    server.folders["Gesendet"] = {}
    server.deliver(make_mail(subject="selbst geschrieben"), "Gesendet")
    for sender, subject in (("chef@firma.de", "bekannt"), ("x@fremd.org", "unbekannt")):
        uid = server.deliver(make_mail(sender, subject))
        server.flags["INBOX", uid].add("\\Seen")
    list_store.add_entry("whitelist", "firma.de")
    tools(export_training_data, "ham", "--account", "0")
    names = sorted(p.name.rsplit("_", 1)[0] for p in (config.TRAINING_DIR / "ham").iterdir())
    assert names == ["ham_inbox", "ham_sent"]


def test_duplicates_are_removed_by_content(tmp_path):
    for name, content in (("a.eml", b"1"), ("a_kopie.eml", b"1"), ("b.eml", b"2")):
        (tmp_path / name).write_bytes(content)
    assert clean_training.remove_duplicates(tmp_path) == (3, 1)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.eml", "b.eml"]
