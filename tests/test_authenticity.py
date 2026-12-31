"""Gefälschte Whitelist-Absender, geprüft mit echten DKIM-Signaturen."""

import base64
import subprocess
from datetime import datetime, timedelta

import dkim
import dns.exception
import dns.resolver
import pytest
from conftest import make_mail

import authenticity
import config
from authenticity import Signature, check_signature, is_forged
from ledger import Ledger


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    path = tmp_path_factory.mktemp("dkim") / "key.pem"
    subprocess.run(["openssl", "genrsa", "-out", path, "1024"], check=True, capture_output=True)
    public = subprocess.run(
        ["openssl", "rsa", "-in", path, "-pubout", "-outform", "DER"], check=True, capture_output=True
    ).stdout
    return path.read_bytes(), b"v=DKIM1; k=rsa; p=" + base64.b64encode(public)


@pytest.fixture
def dns_records(monkeypatch, keys):
    """Domains, für die der Schlüssel veröffentlicht ist. down: DNS antwortet nicht."""
    state = {"domains": {"firma.de", "fremd.de"}, "down": False}

    class Record:
        strings = (keys[1],)

    def resolve(name, kind, lifetime):
        if state["down"]:
            raise dns.exception.Timeout
        if name.removeprefix("s._domainkey.").rstrip(".") not in state["domains"]:
            raise dns.resolver.NXDOMAIN
        return [Record()]

    monkeypatch.setattr(authenticity.dns.resolver, "resolve", resolve)
    return state


@pytest.fixture
def signed(keys):
    def _signed(sender="info@firma.de", domain=b"firma.de", expires=None):
        raw = make_mail(sender, "Rechnung")
        signer = dkim.DKIM(raw)
        if expires:  # dkimpy kann beim Signieren kein Ablaufdatum setzen
            expiry = (b"x", str(int(expires.timestamp())).encode())
            build = signer.gen_header
            signer.gen_header = lambda fields, *args: build([*fields[:-2], expiry, *fields[-2:]], *args)
        return signer.sign(b"s", domain, keys[0], include_headers=[b"from", b"subject"]) + raw

    return _signed


def test_signature_results(dns_records, signed):
    assert check_signature(signed(), "firma.de") is Signature.VALID
    assert check_signature(signed(), "mail.firma.de") is Signature.VALID
    assert check_signature(make_mail(), "firma.de") is Signature.INVALID
    assert check_signature(signed().replace(b"Rechnung", b"Mahnung!"), "firma.de") is Signature.INVALID
    assert check_signature(signed(domain=b"fremd.de"), "firma.de") is Signature.INVALID
    assert check_signature(signed(domain=b"unbekannt.de"), "unbekannt.de") is Signature.INVALID


def test_dns_outage_is_no_forgery(dns_records, signed):
    dns_records["down"] = True
    assert check_signature(signed(), "firma.de") is Signature.UNKNOWN
    # Eine fremde Domain ohne erreichbares DNS darf den Verdacht nicht aufheben
    assert check_signature(signed(domain=b"fremd.de"), "firma.de") is Signature.INVALID


def test_sender_is_only_suspicious_after_signing_before(dns_records, signed):
    unsigned = make_mail("info@firma.de", "Konto gesperrt")
    with Ledger.open(config.LEDGER_PATH) as ledger:
        assert not is_forged(ledger, "@firma.de", "info@firma.de", signed())
        assert is_forged(ledger, "@firma.de", "info@firma.de", unsigned)
        assert is_forged(ledger, "@firma.de", "chef@neu.firma.de", unsigned)
        assert not is_forged(ledger, "@firma.de", "info@firma.de", signed())
        dns_records["down"] = True
        assert not is_forged(ledger, "@firma.de", "info@firma.de", signed())


def test_sender_that_never_signs_stays_trusted(dns_records, signed):
    unsigned = make_mail("form@agentur.de", "Anfrage")
    with Ledger.open(config.LEDGER_PATH) as ledger:
        for _ in range(3):
            assert not is_forged(ledger, "@agentur.de", "form@agentur.de", unsigned)


def test_dry_run_learns_nothing(dns_records, signed):
    with Ledger.open(config.LEDGER_PATH) as ledger:
        assert not is_forged(ledger, "@firma.de", "info@firma.de", signed(), learn=False)
        assert ledger.always_signs("@firma.de") is None


EXPIRED_AT = datetime.now() - timedelta(days=7)
IN_TIME = EXPIRED_AT - timedelta(hours=1)
TOO_LATE = EXPIRED_AT + timedelta(hours=1)


def test_expiry_counts_at_arrival(dns_records, signed):
    raw = signed(expires=EXPIRED_AT)
    assert check_signature(raw, "firma.de", IN_TIME) is Signature.VALID
    assert check_signature(raw, "mail.firma.de", IN_TIME) is Signature.VALID
    # Später zugestellt: Jemand kann eine alte echte Mail erneut verschickt haben
    assert check_signature(raw, "firma.de", TOO_LATE) is Signature.EXPIRED
    assert check_signature(raw, "firma.de") is Signature.EXPIRED


def test_expired_signature_must_still_match(dns_records, signed):
    raw = signed(expires=EXPIRED_AT)
    forged = raw.replace(b"Rechnung", b"Mahnung!")
    assert check_signature(forged, "firma.de", IN_TIME) is Signature.INVALID
    foreign = signed(domain=b"fremd.de", expires=EXPIRED_AT)
    assert check_signature(foreign, "firma.de", IN_TIME) is Signature.INVALID
    dns_records["down"] = True
    assert check_signature(raw, "firma.de", IN_TIME) is Signature.UNKNOWN


def test_late_filter_run_is_no_forgery(dns_records, signed):
    raw = signed(expires=EXPIRED_AT)
    with Ledger.open(config.LEDGER_PATH) as ledger:
        ledger.record_signer("@firma.de", True)
        assert not is_forged(ledger, "@firma.de", "info@firma.de", raw, IN_TIME)
        assert is_forged(ledger, "@firma.de", "info@firma.de", raw, TOO_LATE)
