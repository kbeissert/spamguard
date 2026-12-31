"""Ausfallmeldung: rechtzeitig, aber ohne Fehlalarm nach dem Ruhezustand."""

from datetime import datetime, timedelta

import pytest

import config
import health_check
from learning import Ledger

NOW = datetime(2027, 1, 1, 12, 0)
HALF_HOUR = timedelta(minutes=30)


def test_recent_success_is_fine():
    assert health_check.find_outages({"A": NOW - HALF_HOUR}, {}, NOW) == ([], {})


@pytest.mark.parametrize("last", [None, NOW - timedelta(days=4)])
def test_outage_is_reported_once_per_day(last):
    alerts, state = health_check.find_outages({"A": last}, {}, NOW)
    assert alerts == []
    alerts, state = health_check.find_outages({"A": last}, state, NOW + HALF_HOUR)
    assert alerts == ["A"]
    alerts, state = health_check.find_outages({"A": last}, state, NOW + 2 * HALF_HOUR)
    assert alerts == []
    alerts, state = health_check.find_outages({"A": last}, state, NOW + timedelta(days=2))
    assert alerts == ["A"]


def test_no_alarm_when_filter_catches_up_after_sleep():
    _, state = health_check.find_outages({"A": NOW - timedelta(hours=9)}, {}, NOW)
    caught_up = {"A": NOW + timedelta(minutes=1)}
    assert health_check.find_outages(caught_up, state, NOW + HALF_HOUR) == ([], {})
    # Rechner schläft sofort wieder ein und wacht am nächsten Tag auf
    alerts, _ = health_check.find_outages(caught_up, state, NOW + timedelta(days=1))
    assert alerts == []


def test_only_the_broken_account_is_named(monkeypatch, account, tmp_path):
    shown = []
    monkeypatch.setattr(health_check, "notify", lambda *args: shown.append(args))
    monkeypatch.setattr(health_check, "LEDGER_PATH", config.LEDGER_PATH)
    monkeypatch.setattr(health_check, "HEALTH_STATE_PATH", tmp_path / "health.json")
    monkeypatch.setattr(health_check, "get_accounts", lambda: [account, account | {"name": "Kaputt"}])
    with Ledger.open(config.LEDGER_PATH) as ledger:
        ledger.record_success(account["name"])
    assert health_check.check() == 0
    assert health_check.check() == 1
    assert shown == [("SpamGuard erreicht ein Konto nicht", "Kaputt (noch nie)")]
