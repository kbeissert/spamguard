# ============================================
# SpamGuard - Makefile
# ============================================

.PHONY: help start autostart autostart-off autostart-status folders spam unspam unspam-newsletter show-lists audit \
        export-spam export-ham train train-stats train-with-starter \
        load-blacklists benchmark benchmark-quick benchmark-real \
        install clean test test-connection validate status \
        whitelist audit-whitelist audit-blacklist import-starter

# Virtual Environment Settings
VENV   = .venv
# PYTHONPATH anderer Programme würde Pakete der .venv überdecken
PYTHON = env -u PYTHONPATH $(VENV)/bin/python

# Diese Ziele erwarten eine Adresse: make spam addr@domain.de
ADDRESS_TARGETS = spam unspam unspam-newsletter whitelist
ADDRESS = $(filter-out $@,$(MAKECMDGOALS))

# Standard-Target
help:
	@echo "╔══════════════════════════════════════════════════════╗"
	@echo "║           SpamGuard — Befehlsübersicht               ║"
	@echo "╚══════════════════════════════════════════════════════╝"
	@echo ""
	@echo "  ─── Filter ──────────────────────────────────────────"
	@echo "  make start              Spam-Filter starten"
	@echo "  make start DRYRUN=1     Dry-Run (nur anzeigen, nichts verschieben)"
	@echo "  make autostart          Filter automatisch starten (macOS)"
	@echo "  make autostart-off      Autostart abschalten"
	@echo "  make autostart-status   Läuft der Autostart?"
	@echo "  make test-connection    Verbindungstest (LLM + IMAP)"
	@echo "  make folders            IMAP-Ordner anzeigen, Spam-Ordner prüfen"
	@echo ""
	@echo "  ─── Listen ──────────────────────────────────────────"
	@echo "  make spam <adresse>     Zur Blacklist hinzufügen"
	@echo "  make unspam <adresse>   Zur Whitelist + Mails zurückholen → Posteingang"
	@echo "  make unspam-newsletter <adresse>"
	@echo "                          Spam-Ordner → Newsletter-Ordner (kein Whitelist-Eintrag)"
	@echo "  make show-lists         Whitelist + Blacklist anzeigen"
	@echo "  make audit              Interaktiver Listen-Audit"
	@echo ""
	@echo "  ─── Bayesian Training ───────────────────────────────"
	@echo "  make export-spam        Spam-Mails aus IMAP exportieren"
	@echo "  make export-ham         HAM-Mails aus IMAP exportieren (Sent + INBOX)"
	@echo "  make train              Modell trainieren (data/training/)"
	@echo "  make train FORCE=1      Auch ein schlechteres Modell übernehmen"
	@echo "  make train-stats        Qualität der letzten Trainings anzeigen"
	@echo ""
	@echo "  ─── Blacklists ──────────────────────────────────────"
	@echo "  make load-blacklists    Externe Blacklists herunterladen"
	@echo ""
	@echo "  ─── Benchmark ───────────────────────────────────────"
	@echo "  make benchmark                         Interaktiver Modell-Vergleich (synth.)"
	@echo "  make benchmark-quick                   Schnelltest (5 Mails)"
	@echo "  make benchmark-real                    Real-Mail-Benchmark (Training-Daten)"
	@echo "  make benchmark-real MODEL=gemma3:12b   Direkt mit Modell testen"
	@echo ""
	@echo "  ─── Setup & Wartung ─────────────────────────────────"
	@echo "  make install            Dependencies installieren (.venv)"
	@echo "  make status             Projekt-Status prüfen"
	@echo "  make test               Automatische Tests (pytest)"
	@echo "  make validate           Codeprüfung (ruff, pylint, mypy)"
	@echo "  make clean              Cache-Dateien löschen"
	@echo ""

# ============================================
# Filter
# ============================================

start:
	@echo "🛡️  Starte Spam-Filter..."
	@$(PYTHON) src/spam_filter.py $(if $(DRYRUN),--dry-run,)

autostart:
	@$(PYTHON) scripts/autostart.py on

autostart-off:
	@$(PYTHON) scripts/autostart.py off

autostart-status:
	@$(PYTHON) scripts/autostart.py status

test-connection:
	@echo "🔍 Verbindungstest..."
	@$(PYTHON) scripts/test_connection.py

folders:
	@$(PYTHON) scripts/list_folders.py

# ============================================
# Listen
# ============================================

spam:
	@$(PYTHON) scripts/manage_lists.py blacklist add "$(ADDRESS)"

unspam:
	@$(PYTHON) scripts/unspam.py $(if $(ADDRESS),"$(ADDRESS)",) --auto

unspam-newsletter:
	@$(PYTHON) scripts/unspam_newsletter.py "$(ADDRESS)"

show-lists:
	@echo "\n📋 --- BLACKLIST ---"
	@$(PYTHON) scripts/manage_lists.py blacklist show
	@echo "\n📋 --- WHITELIST ---"
	@$(PYTHON) scripts/manage_lists.py whitelist show

audit:
	@$(PYTHON) scripts/audit_lists.py

# Versteckte Shortcuts (funktionieren, erscheinen nicht in make help)
whitelist:
	@$(PYTHON) scripts/manage_lists.py whitelist add "$(ADDRESS)"

audit-whitelist:
	@$(PYTHON) scripts/audit_lists.py --whitelist

audit-blacklist:
	@$(PYTHON) scripts/audit_lists.py --blacklist

# ============================================
# Bayesian Training
# ============================================

export-spam:
	@echo "📦 Exportiere Spam-Mails (Account 0)..."
	@$(PYTHON) scripts/export_training_data.py spam --account 0 --limit 500

export-ham:
	@echo "📦 Exportiere HAM-Mails (Account 0)..."
	@$(PYTHON) scripts/export_training_data.py ham --account 0 --limit 200

train:
	@$(PYTHON) scripts/clean_training.py
	@$(PYTHON) scripts/train_bayesian.py $(if $(FORCE),--force,)

train-stats:
	@$(PYTHON) scripts/train_bayesian.py --stats

# Versteckter Shortcut: Starter-Samples importieren + trainieren (siehe SETUP.md)
import-starter:
	@echo "📦 Importiere Starter-Samples..."
	@if [ -d "data/training/starter/spam" ]; then \
		cp data/training/starter/spam/*.eml data/training/spam/ 2>/dev/null || true; \
		cp data/training/starter/ham/*.eml data/training/ham/ 2>/dev/null || true; \
		echo "✅ Import abgeschlossen"; \
		echo "   → $(shell ls data/training/spam/*.eml 2>/dev/null | wc -l | xargs) Spam"; \
		echo "   → $(shell ls data/training/ham/*.eml 2>/dev/null | wc -l | xargs) HAM"; \
		echo ""; \
		echo "   Jetzt: make train"; \
	else \
		echo "⚠️  Keine Starter-Samples gefunden in data/training/starter/"; \
		echo "   Nutze stattdessen: make export-spam && make export-ham"; \
	fi

train-with-starter:
	@make import-starter
	@make train

# ============================================
# Blacklists
# ============================================

load-blacklists:
	@echo "🌐 Lade externe Blacklists..."
	@$(PYTHON) scripts/load_blacklists.py

# ============================================
# Benchmark
# ============================================

benchmark:
	@$(PYTHON) scripts/benchmark/spam_benchmark.py

benchmark-quick:
	@$(PYTHON) scripts/benchmark/spam_benchmark.py --quick

benchmark-real:
	@$(PYTHON) scripts/benchmark/real_benchmark.py $(if $(MODEL),--model $(MODEL),) $(if $(LABEL),--label $(LABEL),)

# ============================================
# Setup & Wartung
# ============================================

install:
	@echo "📦 Installiere Dependencies..."
	@python3 -m venv $(VENV)
	@$(PYTHON) -m pip install -e ".[dev]"
	@echo "✅ Fertig!"

test:
	@$(PYTHON) -m pytest

validate:
	@$(PYTHON) -m ruff check src scripts tests
	@$(PYTHON) -m pylint src scripts
	@$(PYTHON) -m mypy src

status:
	@echo "📊 Projekt-Status:"
	@$(PYTHON) --version
	@echo "Git:" && git status -s || echo "  (kein git)"
	@test -f .env && echo "✅ .env vorhanden" || echo "❌ .env fehlt"

clean:
	@echo "🧹 Räume auf..."
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@rm -rf .mypy_cache .ruff_cache
	@echo "✅ Sauber!"

# Nur hinter einem Ziel aus ADDRESS_TARGETS ist ein unbekanntes Wort eine Adresse.
# Überall sonst soll make bei Tippfehlern abbrechen statt Erfolg zu melden.
ifneq ($(filter $(ADDRESS_TARGETS),$(firstword $(MAKECMDGOALS))),)
%:
	@:
endif
