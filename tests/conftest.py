"""Testumgebung: eigene Pfade, kein Netzwerk, ein IMAP-Server im Speicher."""

import imaplib
import os
import re
import sys
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

import pytest

# Vor dem ersten Import von config: niemals echte Konten oder Logs verwenden
os.environ["ACCOUNTS_FILE"] = "/nonexistent/accounts.yaml"
os.environ["LOG_PATH"] = "/dev/null"
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts" / "benchmark"))

import config
import imap_utils


def make_mail(
    sender="a@example.com", subject="Betreff", body="Hallo", message_id=None, **headers
) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["Subject"] = subject
    msg["Message-ID"] = message_id or f"<{abs(hash((sender, subject, body)))}@test>"
    for name, value in headers.items():
        msg[name.replace("_", "-")] = value
    msg.set_content(body)
    return bytes(msg)


class FakeServer:
    """Hält Ordner und Mails. Mehrere Verbindungen sehen denselben Zustand."""

    def __init__(self, capabilities="IMAP4REV1 UIDPLUS MOVE", folders=("INBOX", "Spam", "Newsletter")):
        self.capabilities = capabilities
        self.folders = {name: {} for name in folders}
        self.flags: dict[tuple[str, int], set[str]] = {}
        self.received: dict[int, datetime] = {}
        self.reject_transfer = False
        self.reject_keywords = False
        self.commands: list[str] = []
        self._next_uid = 1

    def deliver(self, raw: bytes, folder="INBOX", age_days=0) -> int:
        uid = self._next_uid
        self._next_uid += 1
        self.folders[folder][uid] = raw
        self.flags[folder, uid] = set()
        self.received[uid] = datetime.now() - timedelta(days=age_days)
        return uid

    def user_moves(self, raw: bytes, source: str, target: str, leaves_original=False) -> None:
        """leaves_original: Mailprogramme ohne MOVE merken das Original nur zum Löschen vor."""
        uid = next(uid for uid, content in self.folders[source].items() if content == raw)
        new = self.deliver(raw, target)
        self.flags[target, new] = set(self.flags[source, uid])
        self.received[new] = self.received[uid]
        if leaves_original:
            self.flags[source, uid].add("\\Deleted")
        else:
            del self.folders[source][uid]

    def flags_in(self, folder: str) -> list[set[str]]:
        return [self.flags[folder, uid] for uid in self.folders[folder]]

    def subjects(self, folder: str) -> list[str]:
        return [re.search(rb"Subject: (.*)", raw)[1].decode() for raw in self.folders[folder].values()]


class FakeImap:
    """Verhält sich wie imaplib.IMAP4_SSL, auch bei NO ohne Exception."""

    def __init__(self, server: FakeServer):
        self.server = server
        self.capabilities = ("IMAP4REV1",)  # vor der Anmeldung unvollständig
        self.folder = None
        self.readonly = False

    def login(self, user, password):
        return "OK", [b""]

    def logout(self):
        return "BYE", [b""]

    def capability(self):
        return "OK", [self.server.capabilities.encode()]

    def status(self, folder, what):
        return ("OK" if folder.strip('"') in self.server.folders else "NO"), [b""]

    def create(self, folder):
        self.server.folders[folder.strip('"')] = {}
        return "OK", [b""]

    def select(self, folder, readonly=False):
        self.folder, self.readonly = folder.strip('"'), readonly
        return ("OK" if self.folder in self.server.folders else "NO"), [b""]

    def expunge(self):
        self.server.commands.append("GLOBAL EXPUNGE")
        for uid in [u for u in self._box if "\\Deleted" in self.server.flags[self.folder, u]]:
            del self._box[uid]
        return "OK", [b""]

    @property
    def _box(self):
        return self.server.folders[self.folder]

    def uid(self, command, *args):
        self.server.commands.append(f"{command} {args}")
        return getattr(self, f"_uid_{command.lower()}")(*args)

    def _uid_search(self, query):
        def matches(uid, words):
            """Wertet den nächsten Suchbegriff aus und entfernt ihn aus words."""
            flags, word = self.server.flags[self.folder, uid], words.pop(0)
            if word == "UNDELETED":
                return "\\Deleted" not in flags
            if word == "SEEN":
                return "\\Seen" in flags
            if word == "KEYWORD":
                return words.pop(0) in flags
            if word == "UNKEYWORD":
                return words.pop(0) not in flags
            if word == "SINCE":
                since = datetime.strptime(words.pop(0), "%d-%b-%Y")
                return self.server.received[uid] >= since
            assert word == "OR", f"Suchbegriff fehlt im Testserver: {word}"
            first, second = matches(uid, words), matches(uid, words)
            return first or second

        def matches_all(uid):
            words, results = query.split(), []
            while words:
                results.append(matches(uid, words))
            return all(results)

        uids = [uid for uid in self._box if matches_all(uid)]
        return "OK", [b" ".join(str(uid).encode() for uid in uids)]

    def _uid_fetch(self, uids, query):
        if query == "(INTERNALDATE FLAGS)":
            uid = int(uids)
            received = imaplib.Time2Internaldate(self.server.received[uid].timestamp())
            flags = " ".join(self.server.flags[self.folder, uid])
            return "OK", [f"1 (UID {uid} INTERNALDATE {received} FLAGS ({flags}))".encode()]
        assert "BODY.PEEK" in query, "Abruf ohne PEEK markiert Mails als gelesen"
        data = []
        for uid in map(int, uids.split(",")):
            if uid in self._box:
                raw = self._box[uid]
                content = raw.split(b"\n\n")[0] + b"\n\n" if "HEADER" in query else raw
                data += [(f"1 (UID {uid} BODY[] {{{len(content)}}}".encode(), content), b")"]
        return "OK", data

    def _transfer(self, uid, target):
        target = target.strip('"')
        if self.server.reject_transfer or target not in self.server.folders:
            return False
        new = self.server.deliver(self._box[int(uid)], target)
        self.server.flags[target, new] = set(self.server.flags[self.folder, int(uid)])
        self.server.received[new] = self.server.received[int(uid)]
        return True

    def _uid_move(self, uid, target):
        assert not self.readonly
        if not self._transfer(uid, target):
            return "NO", [b"[TRYCREATE]"]
        del self._box[int(uid)]
        return "OK", [b""]

    def _uid_copy(self, uid, target):
        return ("OK", [b""]) if self._transfer(uid, target) else ("NO", [b"[TRYCREATE]"])

    def _uid_store(self, uids, action, flags):
        assert not self.readonly
        if self.server.reject_keywords and "Junk" in flags:
            return "NO", [b"keywords not supported"]
        for uid in map(int, uids.split(",")):
            current = self.server.flags[self.folder, uid]
            names = set(flags.strip("()").split())
            self.server.flags[self.folder, uid] = current | names if action[0] == "+" else current - names
        return "OK", [b""]

    def _uid_expunge(self, uid):
        del self._box[int(uid)]
        return "OK", [b""]


@pytest.fixture
def server(monkeypatch):
    instance = FakeServer()
    monkeypatch.setattr(imap_utils.imaplib, "IMAP4_SSL", lambda *a, **k: FakeImap(instance))
    return instance


@pytest.fixture
def account():
    return {"name": "Test", "user": "u", "password": "p", "server": "s", "port": 993, "spam_folder": "Spam"}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Leitet alle Schreibziele um und verbietet Netzwerkzugriffe."""
    import requests

    import pipeline
    import spam_filter

    def no_network(*args, **kwargs):
        raise AssertionError("Netzwerkzugriff im Test")

    monkeypatch.setattr(requests.Session, "request", no_network)
    monkeypatch.setattr(pipeline, "check_dnsbl", lambda ip: None)
    monkeypatch.setattr(spam_filter, "notify", lambda title, text: None)
    monkeypatch.setitem(config.LIST_FILES, "whitelist", tmp_path / "whitelist.txt")
    monkeypatch.setitem(config.LIST_FILES, "blacklist", tmp_path / "blacklist.txt")
    monkeypatch.setattr(config, "TRAINING_DIR", tmp_path / "training")
    monkeypatch.setattr(config, "LEDGER_PATH", tmp_path / "ledger.sqlite3")
    monkeypatch.setattr(config, "LOCK_PATH", tmp_path / "filter.lock")
    monkeypatch.setattr(config, "BAYESIAN_MODEL_PATH", tmp_path / "models" / "model.pkl")
    monkeypatch.setattr(config, "BAYESIAN_VECTORIZER_PATH", tmp_path / "models" / "vectorizer.pkl")
    monkeypatch.setattr(config, "NEWSLETTER_ROUTING", "folder")
    monkeypatch.setattr(config, "NEWSLETTER_FOLDER", "Newsletter")
    monkeypatch.setattr(config, "FILTER_MODE", "days")
    monkeypatch.setattr(config, "MARK_HAM_AS_READ", False)
