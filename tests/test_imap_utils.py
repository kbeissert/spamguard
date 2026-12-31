"""Kein Mailverlust beim Verschieben."""

import pytest
from conftest import make_mail

from imap_utils import find_in_spam, imap_connection, move_message, resolve_folder, restore_from_spam

PLAIN = "IMAP4REV1"
UIDPLUS = "IMAP4REV1 UIDPLUS"
MOVE = "IMAP4REV1 UIDPLUS MOVE"


@pytest.mark.parametrize("capabilities", [PLAIN, UIDPLUS, MOVE])
def test_move_transfers_mail(server, account, capabilities):
    server.capabilities = capabilities
    uid = server.deliver(make_mail(subject="weg"))
    with imap_connection(account, "INBOX") as mail:
        assert move_message(mail, str(uid).encode(), "Spam")
    assert server.subjects("INBOX") == []
    assert server.subjects("Spam") == ["weg"]


@pytest.mark.parametrize("capabilities", [PLAIN, UIDPLUS, MOVE])
def test_rejected_move_keeps_mail(server, account, capabilities):
    server.capabilities = capabilities
    server.reject_transfer = True
    uid = server.deliver(make_mail(subject="wichtig"))
    with imap_connection(account, "INBOX") as mail:
        assert not move_message(mail, str(uid).encode(), "Spam")
    assert server.subjects("INBOX") == ["wichtig"]
    assert server.flags["INBOX", uid] == set()


def test_foreign_deleted_mails_survive(server, account):
    server.capabilities = UIDPLUS
    foreign = server.deliver(make_mail(subject="vorgemerkt"))
    server.flags["INBOX", foreign].add("\\Deleted")
    uid = server.deliver(make_mail(subject="spam"))
    with imap_connection(account, "INBOX") as mail:
        move_message(mail, str(uid).encode(), "Spam")
    assert server.subjects("INBOX") == ["vorgemerkt"]
    assert "GLOBAL EXPUNGE" not in server.commands


def test_resolve_folder_returns_name_with_prefix(server, account):
    server.folders = {"INBOX": {}, "INBOX.Newsletter": {}}
    with imap_connection(account) as mail:
        assert resolve_folder(mail, "Newsletter") == "INBOX.Newsletter"
        assert resolve_folder(mail, "Fehlt") is None


def test_restore_from_spam(server, account):
    server.deliver(make_mail("freund@example.com", "zurück"), "Spam")
    server.deliver(make_mail("boese@example.org", "bleibt"), "Spam")
    found = find_in_spam(account, lambda sender: sender == "freund@example.com")
    server.flags["Spam", 1] = {"$Junk", "Junk"}
    assert restore_from_spam(account, found, "INBOX") == 1
    assert server.flags_in("INBOX") == [{"$NotJunk", "NotJunk"}]
    assert server.subjects("Spam") == ["bleibt"]
