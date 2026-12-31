# Konfigurationsübersicht

## Dateien

### 1. `config/accounts.yaml` - E-Mail-Accounts
**Zweck**: Konfiguration aller E-Mail-Konten  
**Format**: YAML  
**Versionierung**: ❌ NICHT in Git (enthält Passwörter!)  

**Beispiel**:
```yaml
accounts:
  - name: "Hauptaccount"
    user: "max@gmx.de"
    password: "geheim123"
    server: "imap.gmx.net"
    port: 993
    spam_folder: "Spamverdacht"
    enabled: true  # true = aktiv, false = deaktiviert
```

**Pflichtfelder**:
- `name`: Beschreibender Name (frei wählbar)
- `user`: E-Mail-Adresse oder Username
- `password`: IMAP-Passwort (bei Gmail: App-Passwort!)
- `server`: IMAP-Server (z.B. `imap.gmx.net`)
- `port`: IMAP-Port (meist `993` für SSL)
- `spam_folder`: Name des Spam-Ordners auf dem Server
- `enabled`: `true` oder `false`

**Optional**: `llm_api_key` auf oberster Ebene, falls der LLM-Server einen Schlüssel verlangt

---

### 2. `config/settings.yaml` — Alle Einstellungen
Zweck: Zentrale Konfiguration für Filter, LLM und Bayesian

Format: YAML — nicht in Git (enthält persönliche Einstellungen)

Erstellen:
```bash
cp config/settings.yaml.example config/settings.yaml
```

Vollständiges Beispiel:
```yaml
# Filter: Welche E-Mails werden geprüft?
filter:
  mode: "days"      # "count" = letzte X Mails | "days" = letzte X Tage
  days_back: 7       # Tage zurück (bei mode: "days")
  limit: 50          # Anzahl E-Mails (bei mode: "count")

# LLM (Ollama) - Optional
llm:
  enabled: false     # false = kein LLM nötig
  url: "http://localhost:11434"
  model: "gemma3:12b"
  timeouts:
    inference: 120
    availability: 3
  inference:
    temperature: 0.1
    num_predict: 80

# Nur für Tests
llm_diagnostics:
  force: false              # true = LLM für jede Mail (Bayesian entscheidet nicht)
  use_bayesian_score: true  # Einschätzung des Modells in den LLM-Prompt einfügen

# Bayesian Filter
bayesian:
  enabled: true
  thresholds:
    hard_ham: 0.3
    hard_spam: 0.6
    newsletter: 0.35
  model_path: "data/models/bayesian_model.pkl"
  vectorizer_path: "data/models/vectorizer.pkl"
  training:
    min_samples_warning: 100
    feature_count: 5000
    cv_folds_min: 2
    cv_folds_max: 5
  newsletter:
    routing: "folder"   # "ham", "folder" oder "spam"
    folder: "Newsletter"
```

---

#### Filter-Abschnitt (`filter:`)

| Parameter | Werte | Beschreibung |
|-----------|-------|--------------|
| `mode` | `count`/`days` | Filtermodus |
| `limit` | Zahl | Anzahl E-Mails (bei `mode: count`) |
| `days_back` | Zahl | Tage zurück (bei `mode: days`) |
| `mark_ham_as_read` | `true`/`false` | Gute Mails als gelesen markieren (Standard: `false`) |
| `interval_minutes` | Zahl | Abstand der automatischen Läufe (Standard: 10), wirkt nach `make autostart` |
| `alert_after_hours` | Zahl | Mitteilung auf dem Mac, wenn ein Konto so viele Stunden nicht durchlief (Standard: 3) |

---

#### LLM-Abschnitt (`llm:`)

👉 **Ausführliche Dokumentation:** [LLM.md](LLM.md) — Betriebsmodi, System-Prompt anpassen, Bayesian-Score-Übergabe, technische Details

| Parameter | Beschreibung | Standard |
|-----------|--------------|----------|
| `enabled` | Schalter: `true` = LLM prüft unsichere Mails, `false` = sie bleiben im Posteingang | `false` |
| `provider` | `ollama`, `llamacpp` oder `openai` (jeder andere OpenAI-kompatible Server) | `ollama` |
| `url` | Eine Adresse oder eine Liste, die erste mit geladenem Modell wird genommen | je nach Provider |
| `llm_diagnostics.force` | `true` = LLM bewertet jede Mail, Bayesian nur als Hint | `false` |
| `llm_diagnostics.use_bayesian_score` | Bayesian-Score in LLM-Prompt einfügen | `true` |
| `model` | Modellname oder `auto` für das gerade geladene Modell | `auto` |
| `inference.temperature` | 0.0 = deterministisch, 1.0 = kreativ | `0.1` |
| `inference.num_predict` | Max. generierte Token (3-Zeilen-Format braucht ~50) | `80` |

**Verfügbare Modelle** (wenn `enabled: true`):

| Modell | RAM-Bedarf | Empfehlung |
|--------|------------|------------|
| `gemma4:e4b` | ~4GB | Schwache Systeme (≤8GB) |
| `gemma3:12b` | ~8GB | Mittlere Systeme (8–16GB) |
| `ministral3:14b` | ~9GB | Starke Systeme (16GB+) |

---

#### Bayesian-Abschnitt (`bayesian:`)

Der Bayesian-Filter entscheidet, bevor das LLM zum Einsatz kommt. Messwerte zeigt `make train-stats`.

**Parameter-Erklärung**:

| Parameter | Werte | Beschreibung |
|-----------|-------|--------------|
| `enabled` | `true`/`false` | Aktiviert/deaktiviert Bayesian Filter |
| `thresholds.hard_spam` | 0.0-1.0 | Spam-Wahrscheinlichkeit darüber = SPAM (Standard: 0.6) |
| `thresholds.newsletter` | 0.0-1.0 | Newsletter-Wahrscheinlichkeit darüber und höher als HAM = NEWSLETTER (Standard: 0.35) |
| `thresholds.hard_ham` | 0.0-1.0 | Spam-Wahrscheinlichkeit darunter = HAM (Standard: 0.3). Dazwischen gilt die Mail als unsicher |
| `model_path` | Pfad | Pfad zum trainierten Modell (.pkl) |
| `vectorizer_path` | Pfad | Pfad zum TF-IDF Vectorizer (.pkl) |
| `training.min_samples_warning` | Zahl | Warning-Schwelle für Trainingsmenge |
| `training.feature_count` | Zahl | Max TF-IDF Features (Standard: 5000) |

**Best Practices:**

#### Threshold-Tuning

**Konservativ (wenig False Positives):**
```yaml
bayesian:
  thresholds:
    hard_ham: 0.2    # Engerer HAM-Bereich
    hard_spam: 0.8   # Engerer SPAM-Bereich
```

**Aggressiv (mehr Spam erkannt, mehr Fehlalarme):**
```yaml
bayesian:
  thresholds:
    hard_ham: 0.4    # Breiterer HAM-Bereich
    hard_spam: 0.5   # Breiterer SPAM-Bereich
```

**Standard (empfohlen):**
```yaml
bayesian:
  thresholds:
    hard_ham: 0.3
    hard_spam: 0.6
    newsletter: 0.35
```

#### Feature-Count Optimierung

**Wenig Trainingsdaten (< 200 Mails):**
```yaml
bayesian:
  training:
    feature_count: 2000  # Reduziert Overfitting
```

**Viel Trainingsdaten (500+ Mails):**
```yaml
bayesian:
  training:
    feature_count: 10000  # Mehr Nuancen erkennen
```

#### Training-Workflow

1. **Initiales Training:**
   ```bash
   make train
   ```

2. **Nachtrainieren bei False Positives/Negatives:**
   - Verschiebe die Mail im Mailprogramm in den richtigen Ordner, der nächste Lauf lernt daraus
   - Oder: Kopiere sie als `.eml` in `data/training/{spam,ham,newsletter}/` und führe `make train` aus
   - Alte `.eml` Dateien NICHT löschen (Retrain auf allen Daten)

3. **Training-Statistiken prüfen:**
   ```bash
   make train-stats
   ```

**⚠️ Wichtig - Newsletter vs. Spam:**
- Newsletter gehören nach `newsletter/` oder **HAM**, nicht zu SPAM!
- Wenn Newsletter als SPAM trainiert → Filter lernt "zalando.de = SPAM"
- Folge: ALLE Mails von Zalando werden blockiert (auch Bestellbestätigungen)

---

#### Newsletter-Handling (3-Klassen-Modus)

**Seit Version 1.5**: Der Bayesian Filter unterstützt einen optionalen 3-Klassen-Modus um Newsletter separat zu behandeln.

**Aktivierung:**

1. **Erstelle Newsletter-Trainingsdaten:**
   ```bash
   mkdir -p data/training/newsletter
   # Kopiere .eml Dateien von Newslettern (Zalando, LinkedIn, etc.) nach data/training/newsletter/
   ```

2. **Training mit 3 Kategorien:**
   ```bash
   make train
   # Erkennt automatisch den newsletter/ Ordner → 3-Klassen-Modus
   ```

3. **Konfiguriere Newsletter-Routing in `config/settings.yaml`:**
   ```yaml
   bayesian:
     newsletter:
       routing: "folder"     # "ham", "spam", oder "folder"
       folder: "Newsletter"  # Nur relevant bei routing: "folder"
   ```

**Routing-Optionen:**

| Routing | Verhalten | Anwendungsfall |
|---------|-----------|----------------|
| `"ham"` | Newsletter bleiben im Posteingang | Standard, keine Änderung am Workflow |
| `"spam"` | Newsletter → Spam-Ordner | Du möchtest Newsletter aktiv loswerden |
| `"folder"` | Newsletter → separater Ordner | Beste Option: Newsletter getrennt, aber zugänglich |

**Best Practices:**

✅ **DO:**
- Trainiere Newsletter als separate Kategorie (nicht als SPAM!)
- Nutze routing="folder" für besten Workflow
- Sammle mindestens 50+ Newsletter für gutes Training

❌ **DON'T:**
- Newsletter nicht als SPAM trainieren (führt zu False Positives!)
- Transaktions-Mails (Bestellbestätigungen) NICHT als Newsletter

---

#### Lern-Abschnitt (`auto_training:`)

| Parameter | Typ | Beschreibung |
|---|---|---|
| `enabled` | bool | Lernen insgesamt an oder aus |
| `from_corrections` | bool | Aus Mails lernen, die du in einen anderen Ordner verschiebst |
| `max_samples` | Zahl | Höchstzahl automatisch gesammelter Beispiele je Kategorie. Der alte Name `max_spam_samples` gilt weiter |
| `retrain_after_corrections` | Zahl | Neu trainieren nach so vielen Korrekturen (`false` = nie) |
| `retrain_every` | Zahl | Neu trainieren nach so vielen neuen Beispielen insgesamt, über mehrere Läufe gezählt (`false` = nie) |

👉 **[Ausführliche Dokumentation: AUTO_TRAINING.md](AUTO_TRAINING.md)**

---

### 3. `.env` - Pfade und Listen-Einstellungen
**Zweck**: Pfade, Listen-Konfiguration und sonstige globale Einstellungen  
**Format**: Key=Value  
**Versionierung**: ❌ NICHT in Git

> **Hinweis**: Filter-Modus (`mode`, `days_back`, `limit`) und LLM-Konfiguration sind jetzt in `config/settings.yaml` konsolidiert. Der System-Prompt ist in `config/system_prompt.txt`.

**Beispiel**:
```bash
# Pfade
ACCOUNTS_FILE=config/accounts.yaml
# LOG_PATH=logs/spam_filter.log   # überschreibt settings.yaml → logging.log_path
```

**Alle Optionen**:

| Variable | Werte | Beschreibung |
|----------|-------|--------------|
| `ACCOUNTS_FILE` | Pfad | Pfad zu accounts.yaml (Standard: `config/accounts.yaml`) |
| `LOG_PATH` | Pfad | Log-Datei |
| **`USE_LISTS`** | **`true`/`false`** | **Aktiviert Blacklist/Whitelist-System** |
| **`LIST_UPDATE_INTERVAL`** | **Zahl** | **Update-Intervall für externe Listen (Stunden)** |
| **`WHITELIST_FILE`** | **Pfad** | **Pfad zur lokalen Whitelist** |
| **`BLACKLIST_FILE`** | **Pfad** | **Pfad zur lokalen Blacklist** |
| **`LISTS_CACHE_DIR`** | **Pfad** | **Cache-Verzeichnis für externe Listen** |
| **`FORCE_LIST_UPDATE`** | **`true`/`false`** | **Erzwingt Listen-Update beim Start** |

---

## Blacklist/Whitelist-System

### Übersicht

Das Blacklist/Whitelist-System bietet einen **Hard Filter** in der mehrstufigen Pipeline:

**Priorität (von höchster zu niedrigster)**:
1. **Whitelist** → E-Mail wird IMMER als HAM (kein Spam) behandelt
2. **Blacklist** → E-Mail wird IMMER als SPAM behandelt
3. **TLD-Check** → Verdächtige Sender-Domain (.xyz, .top, .click…) → SPAM
4. **SPF/DKIM-Auth** → Doppelter Auth-Fail → SPAM; einzelner Fail → Hint für LLM
5. **DNSBL-Lookup** → IP in externer Blacklist → SPAM
6. **LLM-Analyse** → 4-Kategorien: SPAM / PHISHING / COMMERCIAL / HAM

### Hierarchische Domain-Prüfung (Subdomains)

Das System prüft Domains automatisch hierarchisch. Das bedeutet, wenn Sie eine Hauptdomain sperren (oder freigeben), gilt dies automatisch auch für alle Subdomains.

**Beispiel:**
Eintrag in der Liste: `example.com`

Dies betrifft:
- `user@example.com` (Exakter Treffer)
- `newsletter@shop.example.com` (Subdomain)
- `info@mail.server.example.com` (Tiefere Subdomain)

Sie müssen also **keine Wildcards** (`*`) verwenden. Geben Sie einfach die Domain an, die Sie abdecken möchten.

### Aktivierung

**.env**:
```bash
# Blacklist/Whitelist aktivieren
USE_LISTS=true

# Update-Intervall für externe Listen (Standard: 24 Stunden)
LIST_UPDATE_INTERVAL=24

# Lokale Listen (relativ zum Projekt-Root)
WHITELIST_FILE=data/lists/whitelist.txt
BLACKLIST_FILE=data/lists/blacklist.txt

# Cache-Verzeichnis für externe Listen
LISTS_CACHE_DIR=data/lists

# Erzwinge Update beim Start (ignoriert Cache)
FORCE_LIST_UPDATE=false
```

### Lokale Listen bearbeiten

#### Whitelist (`data/lists/whitelist.txt`)
```bash
# Vertrauenswürdige Absender (werden NIE als Spam markiert)

# Komplette E-Mail-Adressen
admin@example.com
newsletter@company.de

# Ganze Domains (alle E-Mails von dieser Domain)
# WICHTIG: Subdomains (z.B. marketing.trusted-company.com) werden NICHT automatisch erkannt!
# Dies ist ein Sicherheitsfeature, um Spam von gekaperten Subdomains zu verhindern.
# Subdomains müssen separat hinzugefügt werden.
trusted-company.com
@trusted-company.com  # Alternative Schreibweise (wird automatisch erkannt)
partner-domain.de
```

#### Blacklist (`data/lists/blacklist.txt`)
```bash
# Bekannte Spam-Absender (werden IMMER als Spam markiert)

# Komplette E-Mail-Adressen
spam@badsite.com
phishing@scam.net

# Ganze Domains
known-spam-domain.xyz
scammer.ru
```

### Externe Blacklists

Automatisch geladen werden (wenn `USE_LISTS=true`):

| Quelle | Typ | Beschreibung | Update-Intervall |
|--------|-----|--------------|------------------|
| **Spamhaus DROP** | IP | Don't Route Or Peer List | Konfigurierbar |
| **Blocklist.de** | IP | Umfassende IP-Blacklist | Konfigurierbar |

**Cache-Speicherort**: `data/lists/` (z.B. `spamhaus_drop.txt`, `blocklist_de.txt`)

### Funktionsweise

```
┌─────────────────────────────────────────────────────┐
│              Eingehende E-Mail                      │
│         (Absender: unknown@example.com)             │
└─────────────────────────────────────────────────────┘
                        ↓
         ┌──────────────────────────────┐
         │   1. WHITELIST CHECK          │
         │   Ist Absender/Domain in      │
         │   whitelist.txt?              │
         └──────────────────────────────┘
                  ↓ JA                ↓ NEIN
         ✅ HAM (kein Spam)            ↓
         └─ FERTIG              ┌──────────────────────────────┐
                                │   2. BLACKLIST CHECK          │
                                │   Ist Absender/Domain in      │
                                │   blacklist.txt oder externe  │
                                │   Listen?                     │
                                └──────────────────────────────┘
                                     ↓ JA                ↓ NEIN
                            🚫 SPAM                      ↓
                            └─ FERTIG           ┌──────────────────────────────┐
                                                │   3. TLD-CHECK                │
                                                │   Verdächtige Sender-TLD?     │
                                                │   (.xyz .top .click .shop …)  │
                                                └──────────────────────────────┘
                                                         ↓ JA            ↓ NEIN
                                                🚫 SPAM                   ↓
                                                └─ FERTIG    ┌─────────────────────┐
                                                             │  4–5. AUTH + DNSBL  │
                                                             │  SPF/DKIM + IP-Check│
                                                             └─────────────────────┘
                                                                      ↓ NEIN
                                                             ┌──────────────────────────────┐
                                                             │   6. LLM-ANALYSE              │
                                                             │   gemma3:12b / ministral3:14b │
                                                             │   SPAM / PHISHING /           │
                                                             │   COMMERCIAL / HAM            │
                                                             └──────────────────────────────┘
```

### Listen verwalten

#### Listen manuell aktualisieren
```bash
make load-blacklists
```

#### Listen erzwingen beim Start
```bash
# .env setzen
FORCE_LIST_UPDATE=true
```

#### Cache löschen (komplettes Neu-Download)
```bash
rm -rf data/lists/external/*.txt data/lists/external/metadata.json
```

### Statistiken anzeigen

```bash
make show-lists
```

### Best Practices

#### ✅ DO
- Füge vertrauenswürdige Newsletter zur Whitelist hinzu
- Pflege die Blacklist mit wiederholten Spam-Absendern
- Nutze Domains statt einzelner E-Mails (flexibler)
- Prüfe regelmäßig die Listen auf Duplikate
- Aktiviere `FORCE_LIST_UPDATE=true` nach längerer Inaktivität

#### ❌ DON'T
- Niemals fremde Domains blind zur Whitelist hinzufügen
- Nicht zu viele Einträge in lokalen Listen (Performance)
- Cache nicht manuell editieren (wird überschrieben)
- Externe Listen nicht direkt bearbeiten

### Troubleshooting

#### Listen werden nicht geladen
```bash
# Prüfe Logs
tail -f logs/spam_filter.log | grep -i "list"

# Prüfe Konfiguration
.venv/bin/python -c "from config import USE_LISTS, EXTERNAL_LISTS_DIR; print(USE_LISTS, EXTERNAL_LISTS_DIR)"
```

#### Externe Listen Download fehlgeschlagen
- Cache wird verwendet (falls vorhanden)
- Fehler wird geloggt, Script läuft weiter
- Manueller Download möglich: `make load-blacklists`

#### E-Mail trotz Whitelist als Spam markiert
- Prüfe exakte Schreibweise (Groß-/Kleinschreibung wird ignoriert)
- Prüfe Domain-Extraktion: `@domain.com` muss als `domain.com` in Liste sein
- Prüfe Logs für `"Hard Filter"` Einträge

---

### 4. Template-Dateien (mit `.example`)

#### `accounts.yaml.example`
**Zweck**: Vorlage für `accounts.yaml`  
**Versionierung**: ✅ IN Git (ohne echte Passwörter)  

**Verwendung**:
```bash
cp accounts.yaml.example accounts.yaml
# Dann accounts.yaml anpassen
```

#### `.env.example`
**Zweck**: Vorlage für `.env`  
**Versionierung**: ✅ IN Git  

**Verwendung**:
```bash
cp .env.example .env
# Dann .env anpassen
```

---

## Konfigurationshierarchie

```
┌─────────────────────────────────────┐
│         accounts.yaml               │
│  ┌─────────────────────────────┐   │
│  │ Account 1 (enabled: true)   │   │ ← Wird verarbeitet
│  └─────────────────────────────┘   │
│  ┌─────────────────────────────┐   │
│  │ Account 2 (enabled: false)  │   │ ← Wird übersprungen
│  └─────────────────────────────┘   │
│  ┌─────────────────────────────┐   │
│  │ Account 3 (enabled: true)   │   │ ← Wird verarbeitet
│  └─────────────────────────────┘   │
└─────────────────────────────────────┘
                 ↓
        Script lädt Config
                 ↓
┌─────────────────────────────────────┐
│          config/settings.yaml       │
│  • mode = days                      │ ← Gilt für ALLE Accounts
│  • days_back = 30                   │
└─────────────────────────────────────┘
```

**Pro Account**: Server, User, Password, Spam-Ordner  
**Global**: Filter-Modus, LLM-Modell, Log-Pfad

---

## Typische Konfigurationen

### Setup 1: Ein Account, letzte 20 E-Mails
**accounts.yaml**:
```yaml
accounts:
  - name: "Hauptaccount"
    user: "max@gmx.de"
    # ... weitere Felder
    enabled: true
```

**config/settings.yaml** (filter-Sektion):
```yaml
filter:
  mode: "count"
  limit: 20
```

---

### Setup 2: Drei Accounts, letzte 7 Tage
**accounts.yaml**:
```yaml
accounts:
  - name: "GMX"
    # ...
    enabled: true
  - name: "Gmail"
    # ...
    enabled: true
  - name: "Outlook"
    # ...
    enabled: true
```

**config/settings.yaml** (filter-Sektion):
```yaml
filter:
  mode: "days"
  days_back: 7
```

---

### Setup 3: Fünf Accounts, nur zwei aktiv
**accounts.yaml**:
```yaml
accounts:
  - name: "Wichtig 1"
    enabled: true     # ← wird verarbeitet
  - name: "Wichtig 2"
    enabled: true     # ← wird verarbeitet
  - name: "Urlaub"
    enabled: false    # ← deaktiviert
  - name: "Alt"
    enabled: false    # ← deaktiviert
  - name: "Test"
    enabled: false    # ← deaktiviert
```

---

## Best Practices

### ✅ DO
- Nutze `enabled: false` statt Accounts zu löschen
- Gib Accounts sprechende Namen (z.B. "Arbeit", "Privat")
- Sichere `accounts.yaml` verschlüsselt
- Teste neue Accounts zuerst mit `make start DRYRUN=1`

### ❌ DON'T
- Niemals `accounts.yaml` oder `.env` in Git committen
- Keine Klartext-Passwörter in Kommentare schreiben
- Nicht mehrere `accounts.yaml` Dateien anlegen

---

## Validierung

### Config testen ohne E-Mails abzurufen:
```bash
.venv/bin/python -c "from config import get_accounts; print([a['name'] for a in get_accounts()])"
```

### YAML-Syntax prüfen:
```bash
python -c "import yaml; yaml.safe_load(open('accounts.yaml'))"
```

Kein Output = ✅ Syntax OK  
Fehler = ❌ Syntax-Problem (meist Einrückung)

---

## Sicherheit

### accounts.yaml Berechtigungen
```bash
# Nur Owner kann lesen/schreiben
chmod 600 accounts.yaml
```

### Verschlüsseltes Backup
```bash
# Mit GPG verschlüsseln
gpg -c accounts.yaml
# Erstellt: accounts.yaml.gpg (verschlüsselt)
```

### Umgebungsvariablen (Alternative)
Falls du Passwörter nicht in Dateien speichern willst, kannst du sie auch als Umgebungsvariablen übergeben (erfordert Code-Anpassung).

---

## Hintergrund: Warum .txt Format für Listen?

Wir verwenden bewusst einfache `.txt` Dateien für Whitelist und Blacklist.

### ✅ Vorteile

1. **Universelle Kompatibilität**: Funktioniert auf allen Betriebssystemen und mit jedem Editor.
2. **Einfachheit**: Ein Eintrag pro Zeile. Keine komplexe Syntax wie JSON oder YAML.
3. **Performance**: Sehr schnelles Parsing und minimaler Speicherbedarf.
4. **Git-Freundlichkeit**: Exzellente Diffs (Zeile für Zeile) und einfache Merge-Konflikte.
5. **Industriestandard**: Auch `hosts` Dateien, `robots.txt` und Ad-Blocker nutzen dieses Format.

### 📋 Beispiel

```txt
# Kommentar: Wichtige Kunden
admin@example.com
company.com
```

Im Vergleich zu JSON oder YAML ist dies deutlich robuster gegen Syntaxfehler und einfacher zu warten.
