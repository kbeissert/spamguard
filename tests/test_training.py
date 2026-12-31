"""Training, Beispielverwaltung und Auslöser."""

import json
import os

import pytest
from conftest import make_mail

import config
import spam_filter
import training
from bayesian_filter import BayesianFilter
from constants import HAM, NEWSLETTER, SPAM
from learning import SampleStore
from run_lock import single_run
from utils import parse_mail

WORDS = {
    HAM: "Besprechung Projekt Termin Protokoll",
    SPAM: "Gewinn Casino Bitcoin gratis",
    NEWSLETTER: "Ausgabe Abmelden Woche Artikel",
}


def fill(count=12, prefix="muster_"):
    for category, words in WORDS.items():
        folder = config.TRAINING_DIR / category.lower()
        folder.mkdir(parents=True, exist_ok=True)
        for index in range(count):
            raw = make_mail(f"x@{category.lower()}{index}.de", words, f"{words} {index}")
            (folder / f"{prefix}{index}.eml").write_bytes(raw)


def load_model():
    model = BayesianFilter(config.BAYESIAN_MODEL_PATH, config.BAYESIAN_VECTORIZER_PATH)
    assert model.load()
    return model


def test_train_save_load_predict():
    fill()
    report = training.train()
    assert report["counts"] == {HAM: 12, SPAM: 12, NEWSLETTER: 12}
    assert report["metrics"]["ham_as_spam"] == 0
    assert training.read_history() == [report]
    model = load_model()
    for category, words in WORDS.items():
        probabilities = model.predict(parse_mail(make_mail("neu@fremd.de", words, words)))
        assert max(probabilities, key=probabilities.get) == category


def test_two_classes_without_newsletters():
    fill()
    for path in (config.TRAINING_DIR / "newsletter").iterdir():
        path.unlink()
    training.train()
    assert set(load_model().predict(parse_mail(make_mail()))) == {HAM, SPAM}


def test_legacy_auto_samples_are_ignored():
    fill()
    (config.TRAINING_DIR / "spam" / "auto_1.eml").write_bytes(make_mail())
    samples = training.load_training_set()
    assert (samples.counts()[SPAM], samples.ignored) == (12, 1)


def test_corrections_weigh_more():
    fill(2, "korrektur_")
    fill(1)
    assert sorted(set(training.load_training_set().weights)) == [1.0, 3.0]


def test_previous_model_is_kept():
    fill()
    training.train()
    training.train()
    assert config.BAYESIAN_MODEL_PATH.with_suffix(".bak").exists()


def test_corrupt_model_is_reported_not_raised():
    config.BAYESIAN_MODEL_PATH.parent.mkdir(parents=True)
    for path in (config.BAYESIAN_MODEL_PATH, config.BAYESIAN_VECTORIZER_PATH):
        path.write_bytes(b"kaputt")
    model = BayesianFilter(config.BAYESIAN_MODEL_PATH, config.BAYESIAN_VECTORIZER_PATH)
    assert not model.load()
    assert not model.ready


def test_trusted_samples_rotate_but_corrections_stay():
    store = SampleStore(config.TRAINING_DIR, max_trusted=2)
    store.add_correction(SPAM, make_mail(subject="k"))
    for index in range(4):
        store.add_trusted(SPAM, make_mail(subject=f"t{index}"))
    names = [path.name for path in (config.TRAINING_DIR / "spam").iterdir()]
    assert sum(name.startswith("sicher_") for name in names) == 2
    assert sum(name.startswith("korrektur_") for name in names) == 1


def test_trusted_sample_never_overrides_correction():
    store = SampleStore(config.TRAINING_DIR)
    store.add_correction(HAM, make_mail())
    assert not store.add_trusted(SPAM, make_mail())


@pytest.mark.parametrize(
    ("corrections", "trusted", "after_corrections", "every", "trains"),
    [
        (5, 0, 5, 50, True),
        (4, 0, 5, 50, False),
        (1, 9, 5, 10, True),
        (9, 99, 0, 0, False),  # false in settings.yaml schaltet ab
    ],
)
def test_retrain_trigger(monkeypatch, corrections, trusted, after_corrections, every, trains):
    monkeypatch.setattr(config, "AUTO_TRAINING_RETRAIN_AFTER_CORRECTIONS", after_corrections)
    monkeypatch.setattr(config, "AUTO_TRAINING_RETRAIN_EVERY", every)
    calls = []
    monkeypatch.setattr(training, "train", lambda: calls.append(1) or {"metrics": None, "losses": []})
    store = SampleStore(config.TRAINING_DIR)
    for index in range(corrections):
        store.add_correction(SPAM, make_mail(subject=f"k{index}"))
    for index in range(trusted):
        store.add_trusted(SPAM, make_mail(subject=f"t{index}"))
    spam_filter._retrain_if_due(store)
    assert bool(calls) is trains


def test_sample_counter_survives_restart_and_resets_after_training():
    fill()
    store = SampleStore(config.TRAINING_DIR)
    store.add_correction(SPAM, make_mail(subject="neu"))
    assert SampleStore(config.TRAINING_DIR).new_since(config.BAYESIAN_MODEL_PATH) == (1, 0)
    training.train()
    later = config.BAYESIAN_MODEL_PATH.stat().st_mtime + 1
    os.utime(config.BAYESIAN_MODEL_PATH, (later, later))
    assert store.new_since(config.BAYESIAN_MODEL_PATH) == (0, 0)


GOOD = {
    "ham_as_spam": 0.0,
    "ham_as_newsletter": 0.02,
    "newsletter_as_spam": 0.02,
    "spam_found": 0.46,
    "newsletter_found": 0.78,
    "spam_precision": 0.8,
}


@pytest.mark.parametrize(
    ("changes", "rejected"),
    [
        ({}, False),
        ({"ham_as_spam": 0.008, "spam_found": 0.40}, False),  # übliche Schwankung
        ({"spam_found": 0.9, "newsletter_found": 0.95}, False),  # besser
        ({"ham_as_spam": 0.063}, True),
        ({"newsletter_found": 0.46}, True),
        ({"newsletter_as_spam": 0.396, "spam_found": 0.74}, True),
    ],
)
def test_worse_model_is_rejected(monkeypatch, changes, rejected):
    fill()
    results = iter([GOOD, GOOD | changes])
    monkeypatch.setattr(training, "evaluate", lambda samples: next(results))
    assert training.train()["active"]
    before = config.BAYESIAN_MODEL_PATH.stat().st_mtime_ns
    report = training.train()
    assert report["active"] is not rejected
    assert len(report["losses"]) == int(rejected)
    assert (config.BAYESIAN_MODEL_PATH.stat().st_mtime_ns == before) is rejected


def test_next_model_is_compared_with_active_one(monkeypatch):
    fill()
    bad = GOOD | {"newsletter_found": 0.4}
    results = iter([GOOD, bad, bad, bad])
    monkeypatch.setattr(training, "evaluate", lambda samples: next(results))
    assert [training.train()["active"] for _ in range(3)] == [True, False, False]
    assert training.train(force=True)["active"]


@pytest.mark.parametrize(
    ("changed", "active"), [("hard_spam", True), ("newsletter", True), ("hard_ham", False)]
)
def test_changed_thresholds(monkeypatch, changed, active):
    fill()
    results = iter([GOOD, GOOD | {"spam_found": 0.1}])
    monkeypatch.setattr(training, "evaluate", lambda samples: next(results))
    training.train()
    monkeypatch.setattr(config, "BAYESIAN_THRESHOLDS", config.BAYESIAN_THRESHOLDS | {changed: 0.1})
    assert training.train()["active"] is active


def test_history_without_thresholds_is_compared(monkeypatch):
    """So sehen die Einträge bis v0.7.0 aus."""
    fill()
    results = iter([GOOD, GOOD | {"spam_found": 0.1}])
    monkeypatch.setattr(training, "evaluate", lambda samples: next(results))
    report = training.train()
    old = {k: v for k, v in report.items() if k not in ("thresholds", "active", "losses")}
    config.training_history_path().write_text(json.dumps(old) + "\n", encoding="utf-8")
    assert not training.train()["active"]


def test_rejected_model_is_reported_once(monkeypatch, capsys):
    fill()
    results = iter([GOOD, GOOD | {"newsletter_found": 0.4}])
    monkeypatch.setattr(training, "evaluate", lambda samples: next(results))
    training.train()
    shown = []
    monkeypatch.setattr(spam_filter, "notify", lambda *args: shown.append(args))
    store = SampleStore(config.TRAINING_DIR)
    for path in (config.BAYESIAN_MODEL_PATH, config.training_history_path()):
        os.utime(path, (0, 0))
    for index in range(config.AUTO_TRAINING_RETRAIN_AFTER_CORRECTIONS):
        store.add_correction(SPAM, make_mail(subject=f"k{index}"))
    spam_filter._retrain_if_due(store)
    spam_filter._retrain_if_due(store)  # ohne neue Korrekturen kein zweiter Versuch
    assert shown == [("SpamGuard: neues Modell verworfen", "Newsletter erkannt: 40.0% statt 78.0%")]
    assert "bisherige bleibt aktiv" in capsys.readouterr().out


def test_unmeasurable_model_is_rejected():
    fill()
    assert training.train()["active"]
    for path in sorted((config.TRAINING_DIR / "newsletter").iterdir())[3:]:
        path.unlink()
    report = training.train()
    assert (report["metrics"], report["active"]) == (None, False)
    assert training.train(force=True)["active"]


def test_first_model_needs_no_measurement():
    fill(2)
    assert training.train()["active"]


def test_broken_history_line_does_not_stop_training():
    fill()
    training.train()
    with config.training_history_path().open("a", encoding="utf-8") as f:
        f.write('{"last_trai\n')
    training.train()
    assert len(training.read_history()) == 2


def test_failed_training_is_reported_once(monkeypatch):
    def fail():
        raise ValueError("defekt")

    shown = []
    monkeypatch.setattr(training, "train", fail)
    monkeypatch.setattr(spam_filter, "notify", lambda *args: shown.append(args))
    store = SampleStore(config.TRAINING_DIR)
    for index in range(config.AUTO_TRAINING_RETRAIN_AFTER_CORRECTIONS):
        store.add_correction(SPAM, make_mail(subject=f"k{index}"))
    spam_filter._retrain_if_due(store)
    spam_filter._retrain_if_due(store)
    assert shown == [("SpamGuard: Training fehlgeschlagen", "defekt")]


def test_manual_training_waits_for_running_filter(monkeypatch):
    import train_bayesian

    monkeypatch.setattr("sys.argv", ["train_bayesian.py"])
    monkeypatch.setattr(train_bayesian, "train", lambda force: pytest.fail("Training trotz Filterlauf"))
    with single_run(config.LOCK_PATH), pytest.raises(SystemExit, match="läuft gerade"):
        train_bayesian.main()
