# SpamGuard

> Ein lokaler, KI-gestützter Spam-Filter für E-Mail-Konten — auf deinen eigenen Rechnern, kein Cloud-Abonnement, kein Serverraum.

---

## Warum ich SpamGuard gebaut habe

Die Idee zu diesem Projekt entstand, als ich keine Lust mehr hatte, mein E‑Mail‑Programm zu öffnen: Über 90 % der ungelesenen Mails waren Spam. Der Versuch, das Problem durch Abmeldungen und konsequentes Markieren zu lösen, glich dem Kampf gegen die Hydra — der Aufwand verteilte sich nur anders. Mir fiel auf, dass ich mehr Zeit mit Sortieren als mit Lesen verbringe.

Der Spamschutz des Providers brachte kaum Entlastung. Externe Dienste und Filter versprachen viel, verschoben den Aufwand aber nur und erzeugten zusätzliche Arbeit. Bei meiner Recherche nach Open‑Source‑Lösungen für den Heimeinsatz fand ich zwar einige beeindruckende Projekte, doch fast jedes erforderte erheblichen Setup‑ und Wartungsaufwand — von der oft nötigen Infrastruktur ganz zu schweigen.

Ich suchte etwas Simples: ein Werkzeug, das auf meinem Rechner läuft und meine Mails auf Knopfdruck sortiert. Im KI‑Zeitalter hatte ich große Hoffnungen, fand aber nichts Passendes. Gleichzeitig zeigte sich, dass Spambekämpfung auch ohne KI sehr effektiv sein kann. Also entwickelte ich ein kleines Tool, das mein Postfach aufräumt, bevor ich es öffne. Daraus ist SpamGuard entstanden, das auf drei Ebenen arbeitet:

1. Whitelisting/Blacklisting mit etablierten Listen aus dem Internet
2. Bayesian‑Filter, der selbst lernt und den Großteil der Spam‑Mails in Bruchteilen einer Sekunde erkennt
3. Optional: LLM‑Unterstützung (lokale Ollama‑Modelle) für schwierige Grenzfälle, die der Bayesian‑Filter nicht eindeutig klassifizieren kann

Die dritte Ebene ist optional — nur sinnvoll, wenn ausreichend Rechenleistung für eine lokale Ollama‑Instanz vorhanden ist. Weil ich KI‑Benchmarks mag, gibt es außerdem ein Benchmark‑Skript, das die beste lokale KI für diesen Job ermitteln kann.

SpamGuard ist das Ergebnis: ein mehrstufiger Filter, der lokal läuft, auf Wunsch ein Sprachmodell nutzt, sich auf dem Mac selbst startet und aus deinen Korrekturen lernt — keine Infrastruktur, kein Abo, nur ein digitaler Wachmann fürs E‑Mail‑Chaos.

---

## Features

- **Sieben Filterstufen** — Whitelist → Blacklist → TLD → SPF/DKIM → DNSBL → Bayesian → LLM
- **Läuft von selbst** — `make autostart` sortiert auf dem Mac alle 10 Minuten und meldet sich, wenn etwas ausfällt
- **LLM optional** — ein Schalter, dazu Ollama, llama.cpp oder ein eigener OpenAI-kompatibler Server im Netz
- **Lernendes Modell** — auf deinen eigenen Mails trainiert, entscheidet ohne LLM
- **Newsletter-Erkennung** — optionaler 3-Klassen-Modus (HAM / SPAM / NEWSLETTER) mit flexiblem Routing
- **Lernt aus Korrekturen** — verschiebst du eine Mail in den richtigen Ordner, übernimmt der nächste Lauf das als Beispiel. Ein neues Modell, das deutlich schlechter misst, wird verworfen
- **Spam-Markierung** — dein Mailprogramm sieht, was als Spam gilt, zurückgeholte Mails verlieren die Markierung
- **Schutz vor gefälschten Absendern** — auch bei Adressen auf deiner Whitelist, sofern der echte Absender signiert (DKIM)
- **Externe Blacklists** — Spamhaus DROP, Blocklist.de, Feodo Tracker, Phishing Army und weitere
- **Multi-Account** — beliebig viele IMAP-Accounts gleichzeitig
- **Benchmark-Tool** — vergleiche LLM-Modelle auf deinen eigenen Mails (mit Batch-Modus)
- **YAML-Konfiguration** — übersichtlich, keine Python-Kenntnisse nötig
- **Lokal** — Mailinhalte bleiben auf deinen Rechnern, keine Cloud, keine Telemetrie. Nach außen gehen nur DNS-Abfragen (Blocklisten, DKIM-Schlüssel) und der Abruf der Blacklists

---

## Wie es funktioniert

Jede eingehende Mail durchläuft die Pipeline von oben nach unten. Sobald eine Stufe eine eindeutige Entscheidung trifft, ist die Mail fertig — die nachfolgenden Stufen werden nicht mehr ausgeführt.

```
┌─────────────────────────────────────────────────┐
│  1. WHITELIST     → sofort HAM (vertrauenswürdig)│
│  2. BLACKLIST     → sofort SPAM (bekannte Sender)│
│  3. TLD-CHECK     → verdächtige Endungen (.xyz…) │
│  4. SPF/DKIM      → Auth-Fehler als Hinweis/SPAM │
│  5. DNSBL-LOOKUP  → IP in öffentl. Blacklist?    │
│  5b.IP-BLACKLIST  → IP in lokaler CIDR-Liste?    │
│  6. BAYESIAN      → TF-IDF + Bayes/Regression    │
│     → HAM, SPAM oder NEWSLETTER                  │
│     unsicher → Posteingang oder Stufe 7          │
│  7. LLM (optional)→ semantische Analyse der      │
│                     Grenzfälle (SPAM/PHISHING/   │
│                     COMMERCIAL/HAM)              │
└─────────────────────────────────────────────────┘
```

Unsichere Mails bleiben im Posteingang oder gehen, falls eingeschaltet, ans LLM. Es prüft auch Newsletter auf Betrug. Wie gut das Modell auf deinen Mails arbeitet, zeigt `make train-stats`.

---

## Quick Start

### 1. Repository klonen

```bash
git clone https://github.com/kbeissert/spamguard.git
cd spamguard
```

### 2. Dependencies installieren

```bash
make install
```

### 3. Konfiguration anlegen

```bash
cp .env.example .env
cp config/accounts.yaml.example config/accounts.yaml
cp config/settings.yaml.example config/settings.yaml
cp config/blacklists.yaml.example config/blacklists.yaml
cp data/lists/whitelist.txt.example data/lists/whitelist.txt
cp data/lists/blacklist.txt.example data/lists/blacklist.txt
```

Dann `config/accounts.yaml` mit deinen IMAP-Zugangsdaten befüllen:

```yaml
accounts:
  - name: "Mein GMX"
    user: "ich@gmx.de"
    password: "mein-passwort"
    server: "imap.gmx.net"
    port: 993
    spam_folder: "Spamverdacht"
    enabled: true
```

### 4. Bayesian-Filter trainieren

Für einen guten Start: mindestens 100 Spam- und 100 HAM-Mails exportieren.

```bash
make export-spam    # Spam-Mails aus IMAP exportieren
make export-ham     # HAM-Mails aus IMAP exportieren
make train          # Bayesian-Modell trainieren
```

### 5. Filter starten

```bash
make start
```

**Ohne LLM** (Standard, empfohlen für den Anfang): funktioniert sofort, keine LLM-Installation nötig.

**Mit LLM** (optional, für maximale Genauigkeit): LLM-Provider installieren, Modell laden, `llm.enabled: true` in `config/settings.yaml`.

**Option A – Ollama** (einfachster Einstieg):
```bash
ollama pull gemma4:e4b      # Empfehlung: schnell + effizient
# oder
ollama pull ministral-3:14b  # Empfehlung: höchste Präzision
```

**Option B – llama.cpp Server** (OpenAI-kompatibel, z. B. LM Studio oder nativer llama-server):
```bash
# llama-server starten:
llama-server --host 0.0.0.0 --port 1234 --model gemma-4-E4B.gguf
# In config/settings.yaml:
# provider: "llamacpp"
# url: "http://localhost:1234"
```

**Option C – eigener Server im Netz** (vLLM und andere, auch mit Schlüssel): siehe [LLM.md](docs/LLM.md#ein--und-ausschalten)

### 6. Automatisch laufen lassen

```bash
make start DRYRUN=1    # erst ansehen, was er tun würde
make autostart         # dann alle 10 Minuten von selbst (macOS)
```

Liegt eine Mail falsch, verschiebe sie im Mailprogramm in den richtigen Ordner. Mehr ist nicht nötig.

### Die wichtigsten Befehle

```bash
make start                        # Filter starten
make start DRYRUN=1               # Trockentest (nichts verschieben)
make autostart                    # Automatisch alle 10 Minuten (macOS)
make autostart-status             # Läuft der Autostart?
make load-blacklists              # Externe IP/Domain-Blacklists laden
make spam adresse@domain.de       # Zur Blacklist hinzufügen
make unspam adresse@domain.de     # Zur Whitelist + Mails wiederherstellen
make test-connection              # Konten, Ordner und LLM prüfen
make train-stats                  # Qualität der letzten Trainings
make benchmark                    # Synthetischer Modell-Vergleich
make benchmark-real               # Benchmark auf deinen eigenen Mails
make help                         # Alle Befehle
```

---

## Systemanforderungen

Python 3.12+. Für die LLM-Stufe: [Ollama](https://ollama.com), [llama.cpp](https://github.com/ggerganov/llama.cpp) oder ein anderer OpenAI-kompatibler Server. Der Autostart und die Mitteilungen brauchen macOS, unter Linux übernimmt cron den Start.

| Hardware | Empfohlenes Modell | RAM |
|---|---|---|
| Bis 8 GB | gemma4:e4b | ~4 GB |
| 8–16 GB | gemma3:12b | ~8 GB |
| 16 GB+ | ministral-3:14b | ~9 GB |

Getestete IMAP-Provider: GMX, Gmail, Outlook, All-Inkl, Web.de, IONOS, Strato, HostEurope und weitere.

---

## Dokumentation

Einstieg nach Rolle: **[docs/README.md](docs/README.md)**

- Neu hier: [Erste Schritte](docs/GETTING_STARTED.md)
- Alle Einstellungen: [CONFIGURATION.md](docs/CONFIGURATION.md)
- Etwas klemmt: [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- Was ist neu: [CHANGELOG.md](CHANGELOG.md)

---

## Lizenz

Apache License 2.0 — siehe [LICENSE](LICENSE).

Copyright 2025–2026 Kay Beißert. Projektnamens-Policy: [TRADEMARK.md](TRADEMARK.md).
