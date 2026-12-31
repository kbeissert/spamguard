"""Mitteilungen dürfen den Filter nie aufhalten."""

import subprocess

import notifier


def test_hanging_notification_is_given_up(monkeypatch):
    def hang(*args, timeout, **kwargs):
        raise subprocess.TimeoutExpired(args[0], timeout)

    monkeypatch.setattr(notifier.subprocess, "run", hang)
    notifier.notify("Titel", "Text")
