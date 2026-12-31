# Changelog

## v0.7.0 (31.12.2026)

Details und Messwerte: [docs/CODE_REVIEW.md](docs/CODE_REVIEW.md)

### Neu
- Der Filter lernt aus Verschiebungen im Mailprogramm ([docs/AUTO_TRAINING.md](docs/AUTO_TRAINING.md))
- Alles im Spam-Ordner wird für das Mailprogramm als Spam markiert, zurückgeholte Mails verlieren die Markierung
- `make autostart` startet den Filter alle 10 Minuten (macOS), eine Sperre verhindert parallele Läufe
- LLM-Stufe mit einem Schalter (`llm.enabled`), jedem OpenAI-kompatiblen Server, mehreren Adressen und Schlüssel ([docs/LLM.md](docs/LLM.md))
- Unsichere Mails werden nachgeprüft, sobald ein LLM erreichbar ist
- Gefälschte Whitelist-Absender werden an der fehlenden DKIM-Signatur erkannt
- Vom Anbieter aussortierte Mails, die du zurückholst, zählen als Korrektur
- Mitteilung auf dem Mac, wenn der Filter oder ein Konto ausfällt
- `make train-stats` zeigt den Verlauf der gemessenen Qualität
- `make test` (pytest), `make validate` (ruff, pylint, mypy), `make folders`

### Geändert
- **Gute Mails bleiben ungelesen.** Altes Verhalten: `filter.mark_ham_as_read: true`
- Eigene Urteile des Modells werden nicht mehr zu Trainingsbeispielen, `auto_*.eml` werden ignoriert
- Schwellenwerte gelten auch mit Newsletter-Kategorie, neu: `thresholds.newsletter`
- Bekannte Mails werden nicht erneut bewertet
- `bayesian.llm_fallback` entfällt, es gilt nur noch `llm.enabled`
- Rundmails von Whitelist-Absendern sind keine Beispiele für gute Mails mehr
- Der Verbindungstest heißt `make test-connection` (vorher `make test`)
- Python 3.12 oder neuer erforderlich

### Behoben
- Mailverlust, wenn der Server das Kopieren ablehnt
- Newsletter-Ordner mit Präfix `INBOX.`
- llama.cpp: Denkmodelle lieferten leere Antworten, weil der Denkmodus nicht abgeschaltet wurde
- Mails mit unbrauchbarer Zeichensatz-Angabe brechen den Lauf nicht mehr ab, ein gestörtes Konto stoppt die übrigen nicht
- Spam-Zähler, HAM-Export, verklebte Listeneinträge, DNSBL-Fehlercodes

## Frühere Versionen

- **v0.6.0** (29.05.2026): llama.cpp als zweiter LLM-Provider
- **v0.5.0** (27.05.2026): Benchmark mit echten Mails
- **v0.4.0** (27.05.2026): Auto-Training, Newsletter-Ordner, neue Blacklist-Konfiguration
- **v0.3.0** (27.05.2026): Bayesian-Filter, zusammengeführte Konfiguration
