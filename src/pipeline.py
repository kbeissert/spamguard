"""
Filter-Pipeline: entscheidet, in welche Kategorie eine Mail gehört.

Reine Entscheidung ohne IMAP-Zugriff. Die erste Stufe mit einem Ergebnis gewinnt:
  1  Whitelist             4   DNSBL
  2  Blacklist             4b  lokale IP-Blacklist
  2.5 verdächtige TLD      5   Bayesian-Modell
  3  SPF und DKIM fail     6   LLM (Unsicheres und Newsletter, abschaltbar)

Eine gefälschte Whitelist-Adresse (mail.forged) überspringt Stufe 1. Das Modell sieht
dann nur den Inhalt, denn der Absender spräche zu Unrecht für die Mail.

Ist Stufe 6 aus oder nicht erreichbar, bleibt eine unsichere Mail im Posteingang.

Newsletter prüft das LLM zusätzlich auf Betrug, denn Phishing sieht für das Modell oft
wie eine Rundmail aus. Es stuft sie nur bei hoher Konfidenz als Spam ein.
"""

import logging
from dataclasses import dataclass, replace

from bayesian_filter import BayesianFilter, decide
from config import BAYESIAN_THRESHOLDS, LLM_FORCE, LLM_USE_BAYESIAN_SCORE
from constants import (
    HAM,
    LLM_COMMERCIAL,
    LLM_HIGH_CONFIDENCE,
    LLM_LOW_CONFIDENCE,
    NEWSLETTER,
    SPAM,
    SUSPICIOUS_TLDS,
    UNSURE,
)
from dnsbl import check_dnsbl
from list_manager import ListManager
from llm_client import LLMStage, LLMVerdict
from utils import ParsedMail, domain_of


@dataclass(frozen=True)
class Verdict:
    """Ergebnis der Pipeline.

    trusted bedeutet: Das Urteil stützt sich auf einen Beleg außerhalb des Modells
    und taugt deshalb als Trainingsbeispiel.
    unsure bedeutet: Niemand konnte entscheiden. Die LLM-Stufe holt das nach, sobald
    sie erreichbar ist.
    """

    category: str
    reason: str
    trusted: bool = False
    unsure: bool = False


def classify_mail(
    mail: ParsedMail,
    lists: ListManager | None = None,
    model: BayesianFilter | None = None,
    llm: LLMStage | None = None,
) -> Verdict:
    """Schickt eine Mail durch alle Stufen."""
    if verdict := _check_rules(mail, lists):
        return verdict

    content = replace(mail, sender="") if mail.forged else mail
    probabilities = model.predict(content) if model and model.ready else None
    scores = _format(probabilities) if probabilities else "kein Modell trainiert"
    hint = scores if LLM_USE_BAYESIAN_SCORE else ""
    if probabilities and not (llm and LLM_FORCE):
        category = decide(probabilities, BAYESIAN_THRESHOLDS)
        if category == SPAM or (category != UNSURE and not mail.forged):
            if category == NEWSLETTER and llm and (fraud := _find_fraud(llm, mail, hint)):
                return fraud
            return Verdict(category, f"Bayesian: {scores}")

    if llm and (verdict := _ask_llm(llm, mail, hint)):
        return verdict
    doubt = "Absender vermutlich gefälscht" if mail.forged else "Unsicher"
    return Verdict(HAM, f"{doubt}, bleibt im Posteingang: {scores}", unsure=True)


def _check_rules(mail: ParsedMail, lists: ListManager | None) -> Verdict | None:
    """Stufen 1 bis 4b: feste Regeln, günstigste zuerst."""
    if lists:
        is_spam, reason = lists.check_email(mail.sender, use_whitelist=not mail.forged)
        if reason:
            # Rundmails als gute Beispiele würden Newsletter unkenntlich machen
            return Verdict(SPAM if is_spam else HAM, reason, trusted=is_spam or not mail.bulk)

    domain = domain_of(mail.sender)
    if domain.endswith(SUSPICIOUS_TLDS):
        return Verdict(SPAM, f"Verdächtige Sender-TLD: {domain}")

    if _spf_failed(mail) and _dkim_failed(mail):
        return Verdict(SPAM, f"SPF={mail.auth['spf']} und DKIM=fail", trusted=True)

    if mail.sender_ip:
        if listed_in := check_dnsbl(mail.sender_ip):
            return Verdict(SPAM, f"Sender-IP {mail.sender_ip} in {listed_in}", trusted=True)
        if lists and (reason := lists.check_ip(mail.sender_ip)):
            return Verdict(SPAM, reason, trusted=True)
    return None


def _query_llm(llm: LLMStage, mail: ParsedMail, bayesian_hint: str) -> LLMVerdict | None:
    auth_info = ""
    if _spf_failed(mail) or _dkim_failed(mail):
        auth_info = f"SPF={mail.auth['spf']}, DKIM={mail.auth['dkim']} (teilweise fehlgeschlagen)"
    if mail.forged:
        auth_info = "Signatur fehlt oder ist ungültig, obwohl dieser Absender sonst immer signiert"
    return llm.classify(mail, auth_info, bayesian_hint)


def _find_fraud(llm: LLMStage, mail: ParsedMail, bayesian_hint: str) -> Verdict | None:
    """Gegenprüfung eines Newsletters. Im Zweifel bleibt er einer."""
    result = _query_llm(llm, mail, bayesian_hint)
    if result and result.is_spam and result.confidence == LLM_HIGH_CONFIDENCE:
        return Verdict(SPAM, f"LLM statt Newsletter: {result.reason}")
    return None


def _ask_llm(llm: LLMStage, mail: ParsedMail, bayesian_hint: str) -> Verdict | None:
    """Stufe 6. Ein Spam-Urteil mit niedriger Konfidenz bleibt im Posteingang."""
    result = _query_llm(llm, mail, bayesian_hint)
    if result is None:
        return None
    if result.category == LLM_COMMERCIAL:
        return Verdict(NEWSLETTER, f"LLM: {result.reason}")
    if not result.is_spam:
        return Verdict(HAM, f"LLM: {result.reason}")
    if result.confidence == LLM_LOW_CONFIDENCE:
        logging.info(f"LLM-Urteil {result.category} mit niedriger Konfidenz verworfen: {mail.sender}")
        return Verdict(HAM, f"LLM unsicher, bleibt im Posteingang: {result.reason}")
    return Verdict(SPAM, f"LLM: {result.reason}")


def _spf_failed(mail: ParsedMail) -> bool:
    return mail.auth.get("spf") in ("fail", "softfail")


def _dkim_failed(mail: ParsedMail) -> bool:
    return mail.auth.get("dkim") == "fail"


def _format(probabilities: dict[str, float]) -> str:
    return ", ".join(f"{name} {value:.0%}" for name, value in probabilities.items())
