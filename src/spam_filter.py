#!/usr/bin/env python3
"""
SpamGuard: sortiert die Posteingänge aller konfigurierten Konten.

Ablauf pro Konto:
  1. Korrekturen des Nutzers erkennen und als Beispiele übernehmen
  2. Neue Mails durch die Pipeline schicken und einsortieren
  3. Alles im Spam-Ordner für das Mailprogramm als Spam markieren
Danach wird das Modell neu trainiert, sofern genug neue Beispiele vorliegen.
"""

import argparse
import imaplib
import logging
import sys
from collections import defaultdict
from dataclasses import dataclass, field, replace

import config
import llm_client
from authenticity import is_forged
from bayesian_filter import BayesianFilter
from constants import (
    CORRECTION_LOOKBACK_DAYS,
    HAM,
    MAX_EMAIL_SUBJECT_LENGTH,
    MAX_SUBJECTS_TO_SHOW,
    NEWSLETTER,
    SPAM,
    UNSURE,
)
from imap_utils import (
    Account,
    arrived_at,
    fetch_headers,
    fetch_raw,
    find_junk,
    find_unmarked_junk,
    imap_connection,
    is_new_delivery,
    mark_as_read,
    mark_junk,
    move_message,
    resolve_folder,
    search_uids,
    select_folder,
)
from learning import SampleStore
from ledger import Ledger, Placement
from list_manager import ListManager, create_list_manager
from log_setup import setup_logging
from notifier import notify
from pipeline import Verdict, classify_mail
from run_lock import single_run
from utils import ParsedMail, extract_sender, message_key, parse_mail

# Sprechende Namen in der Ausgabe
_ICONS = {HAM: "✅ HAM", SPAM: "❌ SPAM", NEWSLETTER: "📰 NEWSLETTER"}


@dataclass
class Stats:
    """Zähler für einen Lauf oder ein Konto."""

    counts: dict[str, int] = field(default_factory=lambda: {HAM: 0, SPAM: 0, NEWSLETTER: 0})
    known: int = 0
    corrections: int = 0
    failed_moves: int = 0
    marked: int = 0
    spam_subjects: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    @property
    def total(self) -> int:
        """Anzahl neu bewerteter Mails."""
        return sum(self.counts.values())

    def add(self, other: "Stats") -> None:
        """Rechnet die Werte eines Kontos hinzu."""
        for category, count in other.counts.items():
            self.counts[category] += count
        self.known += other.known
        self.corrections += other.corrections
        self.failed_moves += other.failed_moves
        self.marked += other.marked
        for sender, subjects in other.spam_subjects.items():
            self.spam_subjects[sender].extend(subjects)


@dataclass(frozen=True)
class FilterContext:
    """Alles, was für jedes Konto gleich ist."""

    lists: ListManager | None
    model: BayesianFilter | None
    ledger: Ledger
    samples: SampleStore
    llm: llm_client.LLMStage | None = None
    dry_run: bool = False


class AccountRun:
    """Verarbeitet ein Konto über eine offene IMAP-Verbindung."""

    def __init__(self, mail: imaplib.IMAP4_SSL, account: Account, context: FilterContext) -> None:
        self.mail = mail
        self.account = account
        self.name: str = account["name"]
        self.ctx = context
        self.stats = Stats()
        self.known = context.ledger.placements(self.name)
        self.folders = self._resolve_folders()
        self.found_in: dict[str, set[str]] = {}

    def _resolve_folders(self) -> dict[str, str]:
        """Zielordner je Kategorie. Fehlt einer, bleiben die Mails im Posteingang."""
        folders = {}
        if spam := resolve_folder(self.mail, self.account["spam_folder"]):
            folders[SPAM] = spam
        else:
            print(f"   ⚠️  Spam-Ordner '{self.account['spam_folder']}' fehlt, Spam bleibt liegen")
        if config.NEWSLETTER_ROUTING == "folder":
            create = not self.ctx.dry_run
            if newsletter := resolve_folder(self.mail, config.NEWSLETTER_FOLDER, create=create):
                folders[NEWSLETTER] = newsletter
        return folders

    def run(self) -> Stats:
        """Lernt aus Korrekturen und sortiert danach den Posteingang."""
        select_folder(self.mail, "INBOX", readonly=True)
        if config.FILTER_MODE == "days":
            to_sort = set(search_uids(self.mail, days_back=config.DAYS_BACK))
        else:
            to_sort = set(search_uids(self.mail)[-config.LIMIT :])
        # Ältere Mails werden nicht einsortiert, aber auf Korrekturen geprüft
        watched = set(search_uids(self.mail, CORRECTION_LOOKBACK_DAYS)) | set(find_junk(self.mail))
        headers = fetch_headers(self.mail, sorted(to_sort | watched, key=int))
        in_inbox = {message_key(header) for header in headers.values()}

        for category, folder in self.folders.items():
            self._scan_target_folder(category, folder, in_inbox)

        select_folder(self.mail, "INBOX", readonly=self.ctx.dry_run)
        logging.info(f"Scan {self.name}: {len(to_sort)} E-Mails im Posteingang")

        for uid, header in headers.items():
            try:
                key = message_key(header)
                if self._was_rescued(uid, key):
                    self._learn_correction(uid, key, HAM)
                if uid not in to_sort:
                    continue
                if self._is_settled(key, extract_sender(header)):
                    self.stats.known += 1
                    continue
                self._sort_mail(uid, key)
            except (imaplib.IMAP4.abort, OSError):
                raise  # Verbindung verloren: weitere Mails würden ebenfalls scheitern
            except Exception as e:  # eine defekte Mail darf den Lauf nicht stoppen
                logging.error(f"Fehler bei UID {uid.decode()} ({self.name}): {e}", exc_info=True)
                print(f"   ⚠️  Mail übersprungen: {e}")
        self._mark_spam_folder()
        return self.stats

    def _mark_spam_folder(self) -> None:
        """Markiert alles im Spam-Ordner als Spam, egal wer es dorthin gelegt hat.

        Der Ordner bestimmt die Markierung. Bricht ein Lauf ab, holt der nächste
        sie deshalb von selbst nach.
        """
        if SPAM not in self.folders:
            return
        select_folder(self.mail, self.folders[SPAM], readonly=self.ctx.dry_run)
        uids = find_unmarked_junk(self.mail)
        self.stats.marked = len(uids)
        if uids and not self.ctx.dry_run:
            mark_junk(self.mail, uids, junk=True)
            logging.info(f"Als Spam markiert: {len(uids)} E-Mails ({self.name})")

    # --- Lernen ---

    def _scan_target_folder(self, category: str, folder: str, in_inbox: set[str]) -> None:
        """Erkennt Mails, die der Nutzer in diesen Ordner verschoben hat.

        Unbekannte Mails können vom Anbieter stammen und gelten nicht als Korrektur.
        Ihr Ablageort wird aber vermerkt: Holt der Nutzer sie später in den
        Posteingang, ist das eine Korrektur und kein Neuzugang. Liegt dieselbe Mail
        auch im Posteingang, wurde sie doppelt zugestellt und nicht verschoben.

        Vermerkt wird jedes Alter. Als Korrektur zählen nur Mails, die jung genug
        sind, um auch eine Zweitkopie im Posteingang zu sehen.
        """
        select_folder(self.mail, folder, readonly=self.ctx.dry_run)
        recent = set(search_uids(self.mail, CORRECTION_LOOKBACK_DAYS))
        headers = fetch_headers(self.mail, search_uids(self.mail))
        keys = {uid: message_key(header) for uid, header in headers.items()}
        self.found_in[category] = set(keys.values())
        for uid, key in keys.items():
            if key in in_inbox:
                continue
            placed = self.known.get(key)
            if placed is None:
                if not self.ctx.dry_run:
                    self._remember(key, Placement(category))
            elif placed.category != category and uid in recent:
                self._learn_correction(uid, key, category)

    def _was_rescued(self, uid: bytes, key: str) -> bool:
        """True, wenn der Nutzer die Mail aus einem Zielordner zurückgeholt hat."""
        placed = self.known.get(key)
        if (
            placed is None
            or placed.category not in self.folders
            or key in self.found_in[placed.category]
        ):
            return False
        if placed.category != SPAM:
            return True
        # Ist der Spam-Ordner geleert, kann derselbe Spam erneut zugestellt worden sein
        placed_at = self.ctx.ledger.placed_at(self.name, key)
        return placed_at is None or not is_new_delivery(self.mail, uid, placed_at)

    def _is_settled(self, key: str, sender: str) -> bool:
        """True, wenn die Mail schon bewertet wurde und nichts mehr zu tun ist."""
        placed = self.known.get(key)
        if placed is None:
            return False
        if placed.category == UNSURE and self.ctx.llm and self.ctx.llm.available:
            return False  # das LLM kann jetzt nachholen, was offen blieb
        if placed.category not in (HAM, UNSURE):
            return False  # zweite Kopie einer bereits einsortierten Mail
        if placed.corrected:
            return True  # der Nutzer hat entschieden, auch gegen die Blacklist
        # Neue Blacklist-Einträge sollen auch auf bekannte Mails wirken
        return not (self.ctx.lists and self.ctx.lists.check_email(sender)[0])

    def _learn_correction(self, uid: bytes, key: str, category: str) -> None:
        self.stats.corrections += 1
        if self.ctx.dry_run:
            return
        if config.AUTO_TRAINING_ENABLED and config.LEARN_FROM_CORRECTIONS:
            raw = fetch_raw(self.mail, uid)
            if raw is None:
                return  # ohne Ledger-Eintrag folgt beim nächsten Lauf ein neuer Versuch
            try:
                self.ctx.samples.add_correction(category, raw)
            except Exception as e:  # der Ablageort gilt auch ohne Trainingsbeispiel
                logging.error(f"Korrektur nicht als Beispiel nutzbar ({self.name}): {e}", exc_info=True)
            if category == HAM and self.ctx.lists:
                self._trust_unsigned_sender(uid, raw)
        if category != SPAM:  # den Spam-Ordner markiert _mark_spam_folder
            mark_junk(self.mail, [uid], junk=False)
        self._remember(key, Placement(category, corrected=True))

    def _trust_unsigned_sender(self, uid: bytes, raw: bytes) -> None:
        """Der Nutzer bestätigt eine Mail ohne Signatur: Der Absender signiert nicht mehr."""
        sender = parse_mail(raw).sender
        entry = self.ctx.lists.whitelist.find_sender(sender) if self.ctx.lists else None
        if entry and is_forged(self.ctx.ledger, entry, sender, raw, arrived_at(self.mail, uid)):
            self.ctx.ledger.record_signer(entry, False)
            logging.info(f"Whitelist-Absender signiert nicht mehr: {entry} ({self.name})")

    def _remember(self, key: str, placement: Placement) -> None:
        self.ctx.ledger.record(self.name, key, placement)
        self.known[key] = placement

    # --- Sortieren ---

    def _sort_mail(self, uid: bytes, key: str) -> None:
        raw = fetch_raw(self.mail, uid)
        if raw is None:
            return
        parsed = self._check_whitelist_sender(uid, parse_mail(raw), raw)
        verdict = classify_mail(parsed, self.ctx.lists, self.ctx.model, self.ctx.llm)
        subject = parsed.subject[:MAX_EMAIL_SUBJECT_LENGTH]
        print(f"   {_ICONS[verdict.category]}: {parsed.sender} | {subject}")
        print(f"      {verdict.reason[:100]}")

        placed = self._place(uid, verdict)
        if placed is None:
            self.stats.failed_moves += 1
            return
        self.stats.counts[verdict.category] += 1
        if verdict.category == SPAM:
            self.stats.spam_subjects[parsed.sender].append(parsed.subject)
        logging.info(
            f"{'[DRY-RUN] ' if self.ctx.dry_run else ''}{verdict.category} → {placed}: "
            f"{parsed.subject} von {parsed.sender} ({self.name}) | {verdict.reason}"
        )
        if self.ctx.dry_run:
            return
        self._remember(key, Placement(UNSURE if verdict.unsure else placed))
        self.found_in.setdefault(placed, set()).add(key)
        if config.AUTO_TRAINING_ENABLED and verdict.trusted:
            self.ctx.samples.add_trusted(verdict.category, raw)

    def _check_whitelist_sender(self, uid: bytes, parsed: ParsedMail, raw: bytes) -> ParsedMail:
        entry = self.ctx.lists.whitelist.find_sender(parsed.sender) if self.ctx.lists else None
        if entry is None or not is_forged(
            self.ctx.ledger,
            entry,
            parsed.sender,
            raw,
            arrived_at(self.mail, uid),
            learn=not self.ctx.dry_run,
        ):
            return parsed
        logging.warning(f"Whitelist-Absender vermutlich gefälscht: {parsed.sender} ({self.name})")
        return replace(parsed, forged=True)

    def _place(self, uid: bytes, verdict: Verdict) -> str | None:
        """Legt die Mail ab. Liefert die Kategorie des Ablageorts, None bei Fehler."""
        target = verdict.category
        if target == NEWSLETTER and config.NEWSLETTER_ROUTING != "folder":
            target = SPAM if config.NEWSLETTER_ROUTING == "spam" else HAM

        if target == HAM:
            if config.MARK_HAM_AS_READ and not self.ctx.dry_run:
                mark_as_read(self.mail, uid)
            return HAM
        if target not in self.folders:
            return None
        if self.ctx.dry_run or move_message(self.mail, uid, self.folders[target]):
            return target
        print("      ⚠️  Verschieben abgelehnt, Mail bleibt im Posteingang")
        return None


# ============================================
# Ablauf
# ============================================


def _load_model() -> BayesianFilter | None:
    if not config.BAYESIAN_ENABLED:
        return None
    model = BayesianFilter(config.BAYESIAN_MODEL_PATH, config.BAYESIAN_VECTORIZER_PATH)
    if not model.load():
        print("⚠️  Kein trainiertes Modell. Erstellen mit: make train")
    return model


def _retrain_if_due(samples: SampleStore) -> None:
    corrections, trusted = samples.new_since(
        config.BAYESIAN_MODEL_PATH, config.training_history_path()
    )
    after_corrections = config.AUTO_TRAINING_RETRAIN_AFTER_CORRECTIONS
    after_samples = config.AUTO_TRAINING_RETRAIN_EVERY
    due = (after_corrections and corrections >= after_corrections) or (
        after_samples and corrections + trusted >= after_samples
    )
    if not due:
        if corrections or trusted:
            print(f"📚 Seit dem letzten Training: {corrections} Korrekturen, {trusted} sichere Fälle")
        return

    # Erst hier laden, der normale Lauf braucht das Training nicht
    from training import train  # pylint: disable=import-outside-toplevel

    print(f"📚 Training mit {corrections} Korrekturen und {trusted} sicheren Fällen...")
    try:
        report = train()
    except Exception as e:  # das bisherige Modell bleibt nutzbar
        logging.error(f"Training fehlgeschlagen: {e}", exc_info=True)
        print(f"⚠️  Training fehlgeschlagen, das bisherige Modell bleibt aktiv: {e}")
        notify("SpamGuard: Training fehlgeschlagen", str(e))
        # Zählt als Versuch. Sonst käme die Meldung bei jedem Lauf wieder
        history = config.training_history_path()
        history.parent.mkdir(parents=True, exist_ok=True)
        history.touch()
        return
    if losses := report["losses"]:
        print("⚠️  Neues Modell ist schlechter und wird verworfen, das bisherige bleibt aktiv:")
        for loss in losses:
            print(f"      {loss}")
        logging.warning(f"Neues Modell verworfen: {'; '.join(losses)}")
        notify("SpamGuard: neues Modell verworfen", losses[0])
        return
    if metrics := report["metrics"]:
        print(
            f"✅ Modell aktualisiert: {metrics['spam_found']:.0%} Spam erkannt, "
            f"{metrics['ham_as_spam']:.1%} gute Mails fälschlich als Spam"
        )


def _print_summary(stats: Stats, processed: int, failed: list[str], dry_run: bool) -> None:
    title = "Zusammenfassung [DRY-RUN, nichts verändert]" if dry_run else "Zusammenfassung"
    print("\n" + "=" * 60 + f"\n📊 {title}\n" + "=" * 60)
    print(f"   Konten: {processed} verarbeitet" + (f", fehlgeschlagen: {', '.join(failed)}" if failed else ""))
    print(f"   Neu bewertet: {stats.total} (bereits bekannt: {stats.known})")
    print(f"   ❌ Spam: {stats.counts[SPAM]}")
    print(f"   📰 Newsletter: {stats.counts[NEWSLETTER]}")
    print(f"   ✅ Posteingang: {stats.counts[HAM]}")
    if stats.corrections:
        print(f"   🎓 Korrekturen von dir erkannt: {stats.corrections}")
    if stats.marked:
        print(f"   🏷️  Als Spam markiert: {stats.marked}")
    if stats.failed_moves:
        print(f"   ⚠️  Nicht verschoben: {stats.failed_moves} (Details im Log)")

    if stats.spam_subjects:
        print("\n🚫 Spam-Absender:")
        for sender, subjects in sorted(stats.spam_subjects.items()):
            print(f"   {sender} ({len(subjects)})")
            for subject in subjects[:MAX_SUBJECTS_TO_SHOW]:
                print(f"      • {subject[:MAX_EMAIL_SUBJECT_LENGTH]}")
        print("\n💡 Falsch einsortiert? Verschiebe die Mail im Mailprogramm zurück,")
        print("   der Filter lernt daraus. Absender dauerhaft erlauben: make unspam <adresse>")
    print(f"\n📄 Log: {config.LOG_PATH}")


def main() -> int:
    """Filtert alle Konten. Exit-Code 1, wenn mindestens ein Konto fehlschlug."""
    parser = argparse.ArgumentParser(description="SpamGuard")
    parser.add_argument("--dry-run", action="store_true", help="Nur anzeigen, nichts verändern")
    dry_run: bool = parser.parse_args().dry_run

    setup_logging()
    print("🛡️  SpamGuard" + (" [DRY-RUN]" if dry_run else ""))
    with single_run(config.LOCK_PATH) as free:
        if free:
            return _filter_accounts(dry_run)
    print("⏳ Es läuft bereits ein Filter, dieser Lauf entfällt")
    return 0


def _filter_accounts(dry_run: bool) -> int:
    accounts = config.get_accounts()
    lists = create_list_manager(config.FORCE_LIST_UPDATE) if config.USE_LISTS else None
    model = _load_model()
    llm = llm_client.LLMStage() if llm_client.ENABLED else None
    samples = SampleStore(config.TRAINING_DIR, config.AUTO_TRAINING_MAX_SAMPLES)
    total, failed = Stats(), []

    with Ledger.open(config.LEDGER_PATH) as ledger:
        context = FilterContext(lists, model, ledger, samples, llm, dry_run)
        for account in accounts:
            print(f"\n📬 {account['name']}")
            run = None
            try:
                with imap_connection(account) as mail:
                    run = AccountRun(mail, account, context)
                    run.run()
                    if not dry_run:
                        ledger.record_success(account["name"])
            except Exception as e:  # ein gestörtes Konto darf die übrigen nicht stoppen
                logging.error(f"Konto {account['name']} fehlgeschlagen: {e}", exc_info=True)
                print(f"⚠️  {account['name']} abgebrochen: {e}")
                failed.append(account["name"])
            if run:  # auch ein abgebrochenes Konto hat schon Mails verschoben
                total.add(run.stats)

    _print_summary(total, len(accounts) - len(failed), failed, dry_run)
    if config.AUTO_TRAINING_ENABLED and not dry_run:
        _retrain_if_due(samples)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n⏸️  Abgebrochen")
        sys.exit(130)
