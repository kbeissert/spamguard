"""Einsortieren und Lernen aus Korrekturen über den echten Ablauf."""

from datetime import datetime, timedelta

import pytest
from conftest import make_mail

import authenticity
import config
import list_store
import spam_filter
from authenticity import Signature
from constants import HAM, NEWSLETTER, SPAM
from learning import SampleStore
from ledger import Ledger
from list_manager import ListManager
from pipeline import Verdict
from run_lock import single_run


@pytest.fixture
def verdicts(monkeypatch):
    """Legt Urteile je Betreff fest, alles andere ist HAM."""
    rules: dict[str, Verdict] = {}
    monkeypatch.setattr(
        spam_filter, "classify_mail", lambda mail, *a: rules.get(mail.subject, Verdict(HAM, "Test"))
    )
    return rules


@pytest.fixture
def run(server, account, tmp_path):
    def _run(dry_run=False, lists=None, llm=None):
        with Ledger.open(config.LEDGER_PATH) as ledger, spam_filter.imap_connection(account) as mail:
            samples = SampleStore(config.TRAINING_DIR)
            context = spam_filter.FilterContext(lists, None, ledger, samples, llm, dry_run)
            return spam_filter.AccountRun(mail, account, context).run()

    return _run


def samples(category, prefix="korrektur_"):
    return list((config.TRAINING_DIR / category.lower()).glob(f"{prefix}*.eml"))


def test_sorts_into_folders_and_counts(server, run, verdicts):
    verdicts |= {"böse": Verdict(SPAM, "x"), "news": Verdict(NEWSLETTER, "x")}
    verdicts["spam"] = Verdict(SPAM, "x")
    for subject in ("spam", "news", "gut"):
        server.deliver(make_mail(subject=subject))
    stats = run()
    assert stats.counts == {HAM: 1, SPAM: 1, NEWSLETTER: 1}
    assert server.subjects("Spam") == ["spam"]
    assert server.subjects("Newsletter") == ["news"]
    assert server.subjects("INBOX") == ["gut"]


def test_uses_resolved_folder_name(server, run, verdicts):
    server.folders = {"INBOX": {}, "Spam": {}, "INBOX.Newsletter": {}}
    verdicts["news"] = Verdict(NEWSLETTER, "x")
    server.deliver(make_mail(subject="news"))
    run()
    assert server.subjects("INBOX.Newsletter") == ["news"]


def test_rejected_move_is_retried(server, run, verdicts):
    verdicts["spam"] = Verdict(SPAM, "x")
    server.deliver(make_mail(subject="spam"))
    server.reject_transfer = True
    stats = run()
    assert (stats.failed_moves, stats.counts[SPAM]) == (1, 0)
    assert server.subjects("INBOX") == ["spam"]
    server.reject_transfer = False
    assert run().counts[SPAM] == 1


def test_ham_stays_unread(server, run, verdicts):
    uid = server.deliver(make_mail())
    run()
    assert server.flags["INBOX", uid] == set()


def test_dry_run_changes_nothing(server, run, verdicts):
    verdicts["spam"] = Verdict(SPAM, "x", trusted=True)
    server.deliver(make_mail(subject="spam"))
    assert run(dry_run=True).counts[SPAM] == 1
    assert server.subjects("INBOX") == ["spam"]
    assert not samples(SPAM, "sicher_")
    assert run().counts[SPAM] == 1


def test_known_mails_are_not_classified_again(server, run, verdicts):
    server.deliver(make_mail())
    run()
    stats = run()
    assert (stats.total, stats.known) == (0, 1)


def test_new_blacklist_entry_applies_to_known_mail(server, run, verdicts):
    server.deliver(make_mail("nerv@example.com", "alt"))
    run()
    list_store.add_entry("blacklist", "nerv@example.com")
    lists = ListManager(cache_dir=config.LEDGER_PATH.parent / "ext")
    lists.load_user_lists()
    verdicts["alt"] = Verdict(SPAM, "Blacklist", trusted=True)
    assert run(lists=lists).counts[SPAM] == 1


@pytest.mark.parametrize(
    ("placed", "source", "target", "learned"),
    [
        (HAM, "INBOX", "Spam", SPAM),
        (HAM, "INBOX", "Newsletter", NEWSLETTER),
        (SPAM, "Spam", "INBOX", HAM),
        (SPAM, "Spam", "Newsletter", NEWSLETTER),
        (NEWSLETTER, "Newsletter", "INBOX", HAM),
        (NEWSLETTER, "Newsletter", "Spam", SPAM),
    ],
)
def test_learns_when_user_moves_mail(server, run, verdicts, placed, source, target, learned):
    raw = make_mail(subject="mail")
    verdicts["mail"] = Verdict(placed, "x")
    server.deliver(raw)
    run()
    server.user_moves(raw, source, target)
    assert run().corrections == 1
    assert len(samples(learned)) == 1
    assert server.subjects(target) == ["mail"], "Die Entscheidung des Nutzers gilt"
    assert run().corrections == 0, "Dieselbe Korrektur zählt nur einmal"


def test_correction_wins_over_blacklist(server, run, verdicts):
    raw = make_mail("nerv@example.com", "doch gut")
    verdicts["doch gut"] = Verdict(SPAM, "Blacklist", trusted=True)
    list_store.add_entry("blacklist", "nerv@example.com")
    lists = ListManager(cache_dir=config.LEDGER_PATH.parent / "ext")
    lists.load_user_lists()
    server.deliver(raw)
    run(lists=lists)
    server.user_moves(raw, "Spam", "INBOX")
    run(lists=lists)
    run(lists=lists)
    assert server.subjects("INBOX") == ["doch gut"]
    assert not samples(SPAM, "sicher_"), "Das widersprechende Beispiel muss verschwinden"


def test_duplicate_delivery_is_not_a_correction(server, run, verdicts):
    raw = make_mail(subject="doppelt")
    verdicts["doppelt"] = Verdict(SPAM, "x")
    server.deliver(raw)
    server.deliver(raw)
    assert run().corrections == 0
    server.deliver(raw)
    assert run().corrections == 0
    assert server.subjects("INBOX") == []


def test_copy_in_spam_folder_is_not_a_correction(server, run, verdicts):
    raw = make_mail(subject="doppelt")
    server.deliver(raw)
    run()
    server.deliver(raw, "Spam")  # zweite Zustellung, vom Anbieter aussortiert
    assert run().corrections == 0
    assert not samples(SPAM)


def test_provider_spam_is_not_a_correction(server, run, verdicts):
    server.deliver(make_mail(subject="vom Anbieter"), "Spam")
    assert run().corrections == 0


def test_model_verdict_never_becomes_sample(server, run, verdicts):
    verdicts |= {"modell": Verdict(SPAM, "Bayesian"), "liste": Verdict(SPAM, "Blacklist", trusted=True)}
    server.deliver(make_mail(subject="modell"))
    server.deliver(make_mail(subject="liste"))
    run()
    assert len(samples(SPAM, "sicher_")) == 1


def test_lost_connection_aborts_account(server, run, monkeypatch):
    def broken(*args):
        raise BrokenPipeError

    monkeypatch.setattr(spam_filter, "fetch_raw", broken)
    server.deliver(make_mail())
    with pytest.raises(BrokenPipeError):
        run()


@pytest.fixture
def run_main(server, account, monkeypatch):
    def _run(*accounts):
        monkeypatch.setattr("sys.argv", ["spam_filter.py"])
        monkeypatch.setattr(config, "get_accounts", lambda: list(accounts) or [account])
        monkeypatch.setattr(config, "USE_LISTS", False)
        monkeypatch.setattr(spam_filter, "setup_logging", lambda: None)
        monkeypatch.setattr(spam_filter.llm_client, "ENABLED", False)
        return spam_filter.main()

    return _run


def test_main_sorts_mail_and_reports_success(server, run_main, verdicts, capsys):
    verdicts["spam"] = Verdict(SPAM, "x")
    server.deliver(make_mail(subject="spam"))
    assert run_main() == 0
    assert server.subjects("Spam") == ["spam"]
    assert "❌ Spam: 1" in capsys.readouterr().out


def test_main_continues_after_broken_account(server, account, run_main, verdicts, monkeypatch):
    connect = spam_filter.imap_connection

    def flaky(acc):
        if acc["name"] == "Kaputt":
            raise OSError("Server weg")
        return connect(acc)

    monkeypatch.setattr(spam_filter, "imap_connection", flaky)
    verdicts["spam"] = Verdict(SPAM, "x")
    server.deliver(make_mail(subject="spam"))
    assert run_main(account | {"name": "Kaputt"}, account) == 1
    assert server.subjects("Spam") == ["spam"]
    with Ledger.open(config.LEDGER_PATH) as ledger:
        assert ledger.last_success("Kaputt") is None
        assert ledger.last_success(account["name"]) is not None


JUNK = {"$Junk", "Junk"}
NOT_JUNK = {"$NotJunk", "NotJunk"}


@pytest.mark.parametrize("capabilities", ["IMAP4REV1", "IMAP4REV1 UIDPLUS MOVE"])
def test_sorted_spam_is_marked_as_junk(server, run, verdicts, capabilities):
    server.capabilities = capabilities
    verdicts["spam"] = Verdict(SPAM, "x")
    uid = server.deliver(make_mail(subject="spam"))
    server.flags["INBOX", uid] = {"\\Seen", *NOT_JUNK}  # so liefert Apple Mail sie aus
    assert run().marked == 1
    (flags,) = server.flags_in("Spam")
    assert flags - {"\\Deleted"} == {"\\Seen", *JUNK}


def test_mail_put_into_spam_by_provider_is_marked_once(server, run, verdicts):
    server.deliver(make_mail(subject="vom Anbieter"), "Spam")
    assert run().marked == 1
    assert server.flags_in("Spam") == [JUNK]
    assert run().marked == 0


@pytest.mark.parametrize("target", ["INBOX", "Newsletter"])
def test_mail_rescued_by_user_loses_junk_mark(server, run, verdicts, target):
    verdicts["spam"] = Verdict(SPAM, "x")
    raw = make_mail(subject="spam")
    server.deliver(raw)
    run()
    server.user_moves(raw, "Spam", target)
    run()
    assert server.flags_in(target) == [NOT_JUNK]


def test_dry_run_does_not_mark(server, run, verdicts):
    server.deliver(make_mail(subject="vom Anbieter"), "Spam")
    assert run(dry_run=True).marked == 1
    assert server.flags_in("Spam") == [set()]


def test_server_without_keywords_still_sorts(server, run, verdicts):
    server.reject_keywords = True
    verdicts["spam"] = Verdict(SPAM, "x")
    server.deliver(make_mail(subject="spam"))
    assert run().counts[SPAM] == 1
    assert server.subjects("Spam") == ["spam"]


def test_second_run_waits_for_the_first(server, run_main, verdicts, capsys):
    verdicts["spam"] = Verdict(SPAM, "x")
    server.deliver(make_mail(subject="spam"))
    with single_run(config.LOCK_PATH) as free:
        assert free
        assert run_main() == 0
        assert "läuft bereits" in capsys.readouterr().out
        assert server.subjects("INBOX") == ["spam"]
    run_main()
    assert server.subjects("Spam") == ["spam"]


def test_provider_spam_rescued_by_user_is_learned_and_stays(server, run, verdicts):
    raw = make_mail(subject="vom Anbieter")
    verdicts["vom Anbieter"] = Verdict(SPAM, "x")  # der Filter würde sie zurücklegen
    server.deliver(raw, "Spam")
    assert run().corrections == 0
    server.user_moves(raw, "Spam", "INBOX")
    assert run().corrections == 1
    assert run().total == 0
    assert server.subjects("INBOX") == ["vom Anbieter"]
    assert server.flags_in("INBOX") == [NOT_JUNK]
    assert len(samples(HAM)) == 1


class FakeStage:
    def __init__(self, available):
        self.available = available


def test_unsure_mail_waits_in_inbox_until_llm_is_available(server, run, verdicts):
    verdicts["fraglich"] = Verdict(HAM, "x", unsure=True)
    server.deliver(make_mail(subject="fraglich"))
    run()
    assert run().total == 0  # LLM aus: bleibt liegen, keine erneute Prüfung
    assert run(llm=FakeStage(False)).total == 0
    verdicts["fraglich"] = Verdict(SPAM, "LLM")
    assert run(llm=FakeStage(True)).counts[SPAM] == 1
    assert server.subjects("Spam") == ["fraglich"]


def test_unsure_mail_settled_by_llm_is_not_asked_again(server, run, verdicts):
    verdicts["fraglich"] = Verdict(HAM, "x", unsure=True)
    server.deliver(make_mail(subject="fraglich"))
    run()
    verdicts["fraglich"] = Verdict(HAM, "LLM: in Ordnung")
    assert run(llm=FakeStage(True)).total == 1
    assert run(llm=FakeStage(True)).total == 0


def test_unsure_mail_moved_to_spam_by_user_is_learned(server, run, verdicts):
    raw = make_mail(subject="fraglich")
    verdicts["fraglich"] = Verdict(HAM, "x", unsure=True)
    server.deliver(raw)
    run()
    server.user_moves(raw, "INBOX", "Spam")
    assert run().corrections == 1
    assert len(samples(SPAM)) == 1


def test_forged_whitelist_sender_reaches_pipeline_as_forged(server, run, monkeypatch):
    list_store.add_entry("whitelist", "firma.de")
    lists = ListManager(cache_dir=config.LEDGER_PATH.parent / "ext")
    lists.load_user_lists()
    seen = {}
    def forged(ledger, entry, sender, raw, arrived, learn):
        assert abs(datetime.now() - arrived) < timedelta(minutes=1)
        return "Fake" in str(raw)

    monkeypatch.setattr(spam_filter, "is_forged", forged)

    def classify(mail, *args):
        seen[mail.subject] = mail.forged
        return Verdict(HAM, "x")

    monkeypatch.setattr(spam_filter, "classify_mail", classify)
    for sender, subject in (("a@firma.de", "Echt"), ("a@firma.de", "Fake"), ("a@andere.de", "Fake 2")):
        server.deliver(make_mail(sender, subject))
    run(lists=lists)
    assert seen == {"Echt": False, "Fake": True, "Fake 2": False}


@pytest.mark.parametrize("age_days", [0, 40, 400])
@pytest.mark.parametrize("leaves_original", [False, True])
def test_rescued_mail_of_any_age_is_learned(server, run, verdicts, age_days, leaves_original):
    raw = make_mail(subject="alt")
    verdicts["alt"] = Verdict(SPAM, "x")  # der Filter würde sie zurücklegen
    server.deliver(raw, "Spam", age_days)
    run()
    server.user_moves(raw, "Spam", "INBOX", leaves_original)
    assert run().corrections == 1
    assert run().total == 0
    assert server.subjects("INBOX") == ["alt"]
    assert server.flags_in("INBOX") == [NOT_JUNK]


def test_old_inbox_mail_is_not_sorted(server, run, verdicts):
    verdicts["alt"] = Verdict(SPAM, "x")
    server.deliver(make_mail(subject="alt"), age_days=config.DAYS_BACK + 5)
    assert run().total == 0
    assert server.subjects("INBOX") == ["alt"]


@pytest.mark.parametrize("age_days", [40, 70])
def test_mail_delivered_twice_is_no_correction_when_it_ages(server, run, verdicts, age_days):
    raw = make_mail(subject="doppelt")
    server.deliver(raw)
    run()
    server.deliver(raw, "Spam")
    for uid in server.received:
        server.received[uid] -= timedelta(days=age_days)
    assert run().corrections == 0


def test_broken_mail_does_not_block_learning(server, run, verdicts, monkeypatch):
    raw = make_mail(subject="kaputt")
    server.deliver(raw, "Spam")
    run()
    server.user_moves(raw, "Spam", "INBOX")

    def fail(*args):
        raise ValueError("defekt")

    monkeypatch.setattr(SampleStore, "add_correction", fail)
    assert run().corrections == 1
    assert run().corrections == 0  # die Entscheidung gilt trotzdem
    assert server.flags_in("INBOX") == [NOT_JUNK]


def test_user_confirms_whitelisted_sender_without_signature(server, run, verdicts):
    list_store.add_entry("whitelist", "firma.de")
    lists = ListManager(cache_dir=config.LEDGER_PATH.parent / "ext")
    lists.load_user_lists()
    with Ledger.open(config.LEDGER_PATH) as ledger:
        entry = lists.whitelist.find_sender("a@firma.de")
        ledger.record_signer(entry, True)
    raw = make_mail("a@firma.de", "ohne Signatur")
    server.deliver(raw, "Spam")
    run(lists=lists)
    server.user_moves(raw, "Spam", "INBOX")
    assert run(lists=lists).corrections == 1
    with Ledger.open(config.LEDGER_PATH) as ledger:
        assert ledger.always_signs(entry) is False


def test_rescued_mail_with_expired_signature_keeps_protection(server, run, monkeypatch):
    """Sonst gälte der Absender als einer, der nie signiert, und jede Fälschung käme durch."""
    list_store.add_entry("whitelist", "firma.de")
    lists = ListManager(cache_dir=config.LEDGER_PATH.parent / "ext")
    lists.load_user_lists()
    entry = lists.whitelist.find_sender("a@firma.de")
    with Ledger.open(config.LEDGER_PATH) as ledger:
        ledger.record_signer(entry, True)
    monkeypatch.setattr(
        authenticity,
        "check_signature",
        lambda raw, domain, arrived=None: Signature.VALID if arrived else Signature.EXPIRED,
    )
    raw = make_mail("a@firma.de", "alte Rechnung")
    server.deliver(raw, "Spam", age_days=20)
    run(lists=lists)
    server.user_moves(raw, "Spam", "INBOX")
    assert run(lists=lists).corrections == 1
    with Ledger.open(config.LEDGER_PATH) as ledger:
        assert ledger.always_signs(entry) is True


def test_main_continues_after_unexpected_error(server, account, run_main, verdicts, monkeypatch):
    process = spam_filter.AccountRun.run

    def flaky(self):
        if self.name == "Kaputt":
            raise ValueError("unerwartet")
        return process(self)

    monkeypatch.setattr(spam_filter.AccountRun, "run", flaky)
    verdicts["spam"] = Verdict(SPAM, "x")
    server.deliver(make_mail(subject="spam"))
    assert run_main(account | {"name": "Kaputt"}, account) == 1
    assert server.subjects("Spam") == ["spam"]


def test_known_good_mail_is_no_correction_after_new_good_mail(server, run, verdicts):
    verdicts["fraglich"] = Verdict(HAM, "x", unsure=True)
    server.deliver(make_mail(subject="fraglich"))
    server.deliver(make_mail(subject="bekannt"))
    run()
    verdicts["fraglich"] = Verdict(HAM, "LLM: in Ordnung")
    stats = run(llm=FakeStage(True))
    assert (stats.total, stats.corrections) == (1, 0)


def redeliver_later(server, raw):
    """Stellt dieselbe Mail nach dem letzten Lauf noch einmal zu."""
    uid = server.deliver(raw)
    server.received[uid] += timedelta(hours=1)
    return uid


def test_repeated_spam_after_emptied_folder_is_not_learned_as_ham(server, run, verdicts):
    raw = make_mail(subject="spam")
    verdicts["spam"] = Verdict(SPAM, "x")
    server.deliver(raw)
    run()
    server.folders["Spam"].clear()
    redeliver_later(server, raw)
    stats = run()
    assert stats.corrections == 0
    assert stats.counts[SPAM] == 1
    assert server.subjects("Spam") == ["spam"]
    assert not samples(HAM)


def test_rescue_is_recognised_if_server_resets_arrival_date(server, run, verdicts):
    """Dann zeigt noch die Markierung, dass die Mail im Spam-Ordner lag."""
    raw = make_mail(subject="spam")
    verdicts["spam"] = Verdict(SPAM, "x")
    server.deliver(raw)
    run()
    server.user_moves(raw, "Spam", "INBOX")
    for uid in server.folders["INBOX"]:
        server.received[uid] += timedelta(hours=1)
    assert run().corrections == 1
    assert server.subjects("INBOX") == ["spam"]


def test_rescue_is_recognised_without_marks(server, run, verdicts):
    """Lehnt der Server Markierungen ab, genügt das Ankunftsdatum."""
    server.reject_keywords = True
    raw = make_mail(subject="spam")
    verdicts["spam"] = Verdict(SPAM, "x")
    server.deliver(raw)
    run()
    server.user_moves(raw, "Spam", "INBOX")
    assert run().corrections == 1
