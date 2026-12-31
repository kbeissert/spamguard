---
name: Fehlerbehebung
description: Häufige Probleme und Lösungen
audience: Betreiber
---

# Troubleshooting: Häufige Probleme und Lösungen

Lösungen für typische Fehler beim Betrieb des Spam-Filters.

---

## Verbindungsprobleme

### ⏳ „LLM nicht erreichbar, unsichere Mails werden später geprüft“

Kein Fehler im Filter: Er sortiert weiter, unsichere Mails bleiben im Posteingang, bis ein Server antwortet. `make test-connection` prüft die Verbindung. Lehnt ein Server den Schlüssel ab, steht das in `logs/spam_filter.log`.

Ursachen & Lösungen:

1. Ollama läuft nicht
```bash
# Starte Ollama
ollama serve
```

2. Falsche URL
```bash
# In config/settings.yaml prüfen: llm.url
# Standard: http://localhost:11434
curl http://localhost:11434/api/tags
```

3. Firewall blockiert
- Erlaube Localhost‑Verbindungen auf Port 11434
- macOS: Systemeinstellungen → Sicherheit → Firewall

---

### ⚠️ „<Konto> abgebrochen“ mit Anmeldefehler

Der Server lehnt die Anmeldung ab, meist mit `AUTHENTICATIONFAILED` oder `LOGIN failed`. Die übrigen Konten laufen weiter. Ursache ist fast immer ein falsches Passwort oder nicht aktiviertes IMAP.

**Lösungen nach Provider**:

#### GMX / Web.de
1. **IMAP aktivieren**:
   - Einstellungen → POP3/IMAP → IMAP aktivieren
   
2. **Passwort prüfen**:
   ```yaml
   # In accounts.yaml
   password: "dein-richtiges-passwort"
   ```

#### Gmail
1. **App-Passwort verwenden** (NICHT normales Passwort!):
   - Gehe zu https://myaccount.google.com/apppasswords
   - Erstelle neues App-Passwort
   - Kopiere in `accounts.yaml` (ohne Leerzeichen)
   
2. **2FA aktivieren**:
   - App-Passwörter erfordern aktivierte 2-Faktor-Auth

3. **"Weniger sichere Apps"** (veraltet):
   - Nicht mehr nötig/möglich → Nutze App-Passwörter

#### Outlook/Hotmail
1. **Server prüfen**:
   ```yaml
   server: "outlook.office365.com"  # NICHT imap.hotmail.com
   ```

2. **2FA & App-Passwort**:
   - Bei aktivierter 2FA: App-Passwort erstellen
   - https://account.microsoft.com/security

#### All-Inkl / KAS
1. **IMAP aktivieren**:
   - KAS → E-Mail → Postfächer → IMAP aktivieren
   
2. **Richtiger Server**:
   ```yaml
   server: "w0xxxxx.kasserver.com"  # Deine Server-Nummer!
   ```

---

### ❌ "Verbindungsfehler: [SSL: CERTIFICATE_VERIFY_FAILED]"

**Symptom**:
SSL-Zertifikat wird nicht akzeptiert

**Lösung**:
```bash
# macOS: Install Certificates.command ausführen
/Applications/Python\ 3.x/Install\ Certificates.command

# Oder certifi aktualisieren
pip install --upgrade certifi
```

---

## Konfigurationsprobleme

### ❌ "accounts.yaml nicht gefunden"

**Symptom**:
```
FileNotFoundError: ❌ accounts.yaml nicht gefunden: /pfad/zu/accounts.yaml
```

**Lösung**:
```bash
# Erstelle aus Vorlage
cp config/accounts.yaml.example config/accounts.yaml

# Dann anpassen!
```

---

### ❌ "Keine aktiven Accounts gefunden (enabled: true)"

**Symptom**:
```
ValueError: Keine aktiven Accounts in accounts.yaml gefunden (enabled: true)
```

**Lösung**:
In `accounts.yaml` mindestens einen Account aktivieren:
```yaml
accounts:
  - name: "Account 1"
    # ... weitere Felder
    enabled: true  # ← WICHTIG: auf true setzen!
```

---

### ❌ "Fehler beim Parsen von accounts.yaml"

**Symptom**:
```
yaml.scanner.ScannerError: mapping values are not allowed here
```

**Ursachen**:

1. **Falsche Einrückung** (häufigster Fehler!)
   ```yaml
   # ❌ FALSCH (Tabs oder falsche Spaces)
   accounts:
   - name: "Test"
     user: "test"
   
   # ✅ RICHTIG (2 oder 4 Spaces konsistent)
   accounts:
     - name: "Test"
       user: "test"
   ```

2. **Fehlende Anführungszeichen** bei Sonderzeichen:
   ```yaml
   # ❌ FALSCH
   password: mein:pass:wort
   
   # ✅ RICHTIG
   password: "mein:pass:wort"
   ```

3. **Fehlender Doppelpunkt**:
   ```yaml
   # ❌ FALSCH
   name "Test"
   
   # ✅ RICHTIG
   name: "Test"
   ```

**YAML-Syntax testen**:
```bash
python -c "import yaml; yaml.safe_load(open('config/accounts.yaml'))"
# Kein Output = OK
# Fehler = Syntax-Problem
```

---

### ❌ "Account 'xyz' fehlen Felder: ['password', 'server']"

**Symptom**:
Pflichtfelder in Account nicht ausgefüllt

**Lösung**:
Prüfe, dass **alle** Felder vorhanden sind:
```yaml
- name: "Account Name"      # ✅ Pflicht
  user: "email@domain.de"   # ✅ Pflicht
  password: "passwort"      # ✅ Pflicht
  server: "imap.server.de"  # ✅ Pflicht
  port: 993                 # ✅ Pflicht
  spam_folder: "Spam"       # ✅ Pflicht
  enabled: true             # ✅ Pflicht
```

---

## E-Mail-Verarbeitungsprobleme

### ⚠️ „<Konto> abgebrochen: IMAP-Suche fehlgeschlagen“

**Ursachen**:

1. **INBOX existiert nicht**:
   - Manche Provider nutzen andere Namen
   - Lösung: Prüfe Ordnerstruktur (Code-Anpassung nötig)

2. **SINCE-Datum ungültig** (bei `mode: "days"`):
   ```yaml
   # config/settings.yaml: zum Testen auf count wechseln
   filter:
     mode: "count"
     limit: 10
   ```

---

### ❌ "Spam-Verschiebung fehlgeschlagen"

**Symptom**:
```
⚠️  Verschieben abgelehnt, Mail bleibt im Posteingang
```

Die Mail geht nicht verloren, der nächste Lauf versucht es erneut. `make folders` zeigt die vorhandenen Ordner.

**Lösung**:

1. **Spam-Ordner existiert nicht**:
   - Erstelle Ordner manuell im E-Mail-Client
   - Oder nutze anderen Namen:
   
   ```yaml
   spam_folder: "Junk"  # Statt "Spam"
   ```

2. **Falsche Schreibweise**:
   - GMX: `"Spamverdacht"` (nicht `"Spam"`)
   - Gmail: `"[Gmail]/Spam"` (mit Klammern!)
   - Outlook: `"Junk"` (nicht `"Spam"`)

3. **Groß-/Kleinschreibung** beachten:
   ```yaml
   spam_folder: "Spam"  # ✅
   spam_folder: "spam"  # ❌ (bei manchen Servern)
   ```

---

### ❌ LLM klassifiziert nicht korrekt

**Symptom**:
E-Mails werden alle als HAM klassifiziert, obwohl offensichtlich Spam

**Ursachen & Lösungen**:

1. **Falsches Modell**:
   ```bash
   # In config/settings.yaml (llm.model) anpassen - Empfohlene Modelle für deutsche E-Mails
   model: gemma3:12b       # Guter Kompromiss (~8GB RAM)
   model: ministral-3:14b   # Beste Erkennungsrate (~9GB RAM)
   model: gemma4:e4b       # Schnell, weniger RAM (~4GB)
   ```
   
   💡 Siehe [Modellübersicht in SETUP.md](SETUP.md#modellauswahl) für Details

2. **Modell nicht geladen**:
   ```bash
   ollama pull gemma3:12b
   ```

3. **LLM-Ausgabe prüfen** (Debug):
   - Prüfe Log-Datei: `tail -f logs/spam_filter.log | grep -i "llm\|spam\|ham"`
   - Das System erwartet als erste Zeile: `SPAM`, `PHISHING`, `COMMERCIAL` oder `HAM`

---

## Bayesian Filter Probleme

### ❌ "Kein Bayesian-Modell gefunden"

**Fehlermeldung**:
```
⚠️  Kein trainiertes Modell. Erstellen mit: make train
```

**Ursache**:  
Du hast den Bayesian Filter aktiviert (`bayesian.enabled: true` in `config/settings.yaml`), aber noch kein Modell trainiert.

**Lösung**:

1. **Prüfe ob Training-Daten vorhanden**:
   ```bash
   ls data/training/spam/*.eml
   ls data/training/ham/*.eml
   ```

2. **Wenn keine .eml Dateien:**
   ```bash
   # Exportiere aus IMAP
   make export-spam
   make export-ham
   
   # Oder: Lege manuell .eml Dateien ab
   ```

3. **Training starten**:
   ```bash
   make train
   ```

4. **Prüfe ob Modell erstellt wurde**:
   ```bash
   ls -lh data/models/bayesian_model.pkl
   ls -lh data/models/vectorizer.pkl
   ```

---

### ❌ "Training benötigt mindestens je ein HAM- und ein SPAM-Beispiel"

**Fehlermeldung**:
```
❌ Training benötigt mindestens je ein HAM- und ein SPAM-Beispiel.
```

**Ursache**:  
Die Verzeichnisse `data/training/spam/` und `data/training/ham/` sind leer.

**Lösung**:

1. **Option A: Automatischer Export**:
   ```bash
   make export-spam   # Exportiert aus IMAP Spam-Ordner
   make export-ham    # Exportiert aus Sent + INBOX/Whitelist
   ```

2. **Option B: Manueller Export**:
   - Exportiere E-Mails aus deinem E-Mail-Client als `.eml` Dateien
   - Kopiere Spam nach `data/training/spam/`
   - Kopiere legitime Mails nach `data/training/ham/`

**⚠️ WICHTIG - Newsletter vs. Spam:**
- Newsletter gehören nach `newsletter/` oder **HAM**, nicht zu SPAM!
- Nur echter Betrug/Scam in `spam/` Ordner

---

### ❌ "Training fehlgeschlagen: No module named 'sklearn'"

**Fehlermeldung**:
```
ModuleNotFoundError: No module named 'sklearn'
```

**Ursache**:  
`scikit-learn` ist nicht installiert.

**Lösung**:

```bash
# Via Makefile (empfohlen)
make install

# Oder manuell
pip install scikit-learn
```

**Prüfe Installation**:
```bash
python -c "import sklearn; print(sklearn.__version__)"
# Sollte Version ausgeben (z.B. 1.8.0)
```

---

### ❌ "Modell unlesbar"

Das gespeicherte Modell passt nicht zur installierten scikit-learn-Version oder ist beschädigt. `make train` erstellt es neu.

---

### ⚠️ "Kleinste Kategorie hat … Beispiele"

Der Filter funktioniert, irrt aber häufiger. Mehr Beispiele liefern `make export-spam`, `make export-ham` und jede Korrektur im Mailprogramm. Wie gut das Modell tatsächlich ist, zeigt `make train-stats`.

---

### ❌ Deutlicher Spam bleibt im Posteingang

1. **Die Mail ist älter als der geprüfte Zeitraum.** Der Filter sieht nur die letzten `filter.days_back` Tage oder `filter.limit` Mails. Ältere bleiben liegen.
2. **Das Modell hält sie für sicher gut.** Dann fragt der Filter das LLM nicht. Abhilfe bei eingeschalteter LLM-Stufe: `hard_ham: 0`.
3. **Sie wurde vor einer Änderung bewertet.** Bekannte Mails prüft der Filter nicht erneut. Verschiebe sie in den Spam-Ordner, daraus lernt er.
4. **Der Absender steht auf der Whitelist**, siehe `make show-lists`.

Der Grund für jedes Urteil steht in `logs/spam_filter.log`.

---

### ❌ "Filter markiert alles als Spam"

**Symptom**:  
Bayesian Filter klassifiziert fast alle Mails als SPAM, auch legitime.

**Ursache**:  
Newsletter wurden als SPAM trainiert → Filter lernt "zalando.de = SPAM".

**Lösung**:

1. **Prüfe Training-Daten**:
   ```bash
   ls data/training/spam/
   ls data/training/ham/
   ```

2. **Wenn Newsletter in spam/**:
   ```bash
   # Verschiebe Newsletter nach newsletter/
   mv data/training/spam/newsletter_*.eml data/training/newsletter/
   ```

3. **Neu trainieren**:
   ```bash
   make train
   ```

**Regel**:  
✅ Newsletter → `newsletter/` oder HAM  
❌ Newsletter → SPAM (führt zu False Positives)

---

### ⚠️ „Neues Modell ist schlechter und wird verworfen“

Der Filter arbeitet mit dem bisherigen Modell weiter, es ist nichts zu reparieren. Nach den nächsten Korrekturen versucht er es erneut.

Kommt die Meldung wiederholt, liegen wahrscheinlich Beispiele im falschen Ordner, meist Newsletter in `data/training/spam/`. Die jüngsten Korrekturen heißen `korrektur_*.eml`. `make train-stats` zeigt, welcher Wert sich verschlechtert hat. Soll das neue Modell trotzdem gelten: `make train FORCE=1`

### ⚠️ „Training fehlgeschlagen“

Der Filter arbeitet mit dem bisherigen Modell weiter. Die Ursache steht mit allen Einzelheiten in `logs/spam_filter.log`. Der nächste automatische Versuch folgt nach weiteren Korrekturen, sofort geht es mit `make train`.

### ⏳ „Der Filter läuft gerade“ bei `make train`

Filter und Training sperren sich gegenseitig, damit kein Lauf ein halb gespeichertes Modell lädt. Kurz warten und erneut starten.

---

## Performance-Probleme

### 🐌 "Script ist sehr langsam"

**Ursachen & Lösungen**:

1. **Großes Modell**:
   ```bash
   # Schnelleres Modell in config/settings.yaml (llm.model)
   model: gemma4:e4b   # Statt gemma3:12b
   ```

2. **Zu viele E-Mails**:
   Der erste Lauf bewertet alle Mails im Zeitraum, danach nur noch neue. Für den Anfang `days_back` oder `limit` in `config/settings.yaml` senken.

3. **CPU-Last**:
   - Ollama nutzt CPU/GPU intensiv
   - Schließe andere Programme
   - Nutze GPU-beschleunigtes Ollama (CUDA/Metal)

4. **Netzwerk-Timeouts**:
   - Langsame IMAP-Server
   - VPN kann verlangsamen

**Geschwindigkeitsvergleich**:
| Modell | ~Zeit/E-Mail | Empfehlung |
|--------|--------------|------------|
| gemma4:e4b | ~1s | ⚡ Schnell, wenig RAM |
| gemma3:12b | ~2s | ✅ Guter Kompromiss |
| ministral-3:14b | ~3s | 🎯 Beste Erkennungsrate |

---

## Log-Probleme

### ❌ "Permission denied: logs/spam_filter.log"

**Symptom**:
Log-Datei kann nicht erstellt werden

**Lösung**:
```bash
# Berechtigungen prüfen
ls -la logs/spam_filter.log

# Datei löschen und neu erstellen lassen
rm logs/spam_filter.log

# Oder anderen Pfad nutzen: logging.log_path in config/settings.yaml
```

---

### 📄 "Log-Datei zu groß"

Das Log rotiert automatisch. Größe und Anzahl stehen in `config/settings.yaml` unter `logging:` (`max_bytes`, `backup_count`).

---

## Allgemeine Debugging-Tipps

### 0. Verbindungen testen

**Vor dem Debugging**: Nutze das Test-Script!
```bash
make test-connection
```

Prüft automatisch:
- ✅ LLM-Verbindung
- ✅ LLM-Modell verfügbar
- ✅ IMAP-Login für alle Accounts
- ✅ Spam-Ordner vorhanden

### 1. Verbose-Logging aktivieren

In `src/log_setup.py` den Level auf `logging.DEBUG` setzen.

### 2. Einzelnen Account testen

In `accounts.yaml` alle außer einem deaktivieren:
```yaml
accounts:
  - name: "Test"
    enabled: true   # ← Nur dieser aktiv
  - name: "Account 2"
    enabled: false  # ← Deaktiviert
```

### 3. Python-Fehler analysieren

```bash
# Mit Traceback
make start 2>&1 | tee error.log

# Tests und Codeprüfung
make test
make validate
```

### 4. Konfiguration ausgeben

```bash
.venv/bin/python -c "
import llm_client
from config import get_accounts, FILTER_MODE, LIMIT, DAYS_BACK
print('Modell:', llm_client.MODEL)
print('Accounts:', len(get_accounts()))
print('Filter:', FILTER_MODE, LIMIT, DAYS_BACK)
"
```

---

## Bekannte Einschränkungen

### Gmail Quota
- Gmail limitiert IMAP-Zugriffe
- Bei Überschreitung: Warte 24h oder nutze `mode: "count"` mit `limit: 10`

### Multipart/Alternative E-Mails
- Bei reinen HTML-Mails wird der sichtbare Text aus dem HTML gelesen

### Nicht-UTF-8 Kodierung
- Der angegebene Zeichensatz wird verwendet, unbekannte Zeichen werden ersetzt

---

## Häufige Fehlermeldungen

| Fehler | Bedeutung | Lösung |
|--------|-----------|--------|
| `AUTHENTICATIONFAILED` | Login fehlgeschlagen | Passwort/Username prüfen |
| `[TRYCREATE]` | Ordner existiert nicht | Spam-Ordner erstellen |
| `ConnectionRefusedError` | Ollama läuft nicht | `ollama serve` starten |
| `ModuleNotFoundError` | Dependency fehlt | `pip install -e .` oder `make install` |
| `yaml.scanner.ScannerError` | YAML-Syntax falsch | Einrückung prüfen |

---

## Hilfe erhalten

### 1. Log-Datei prüfen
```bash
tail -50 logs/spam_filter.log
```

### 2. Issue erstellen
- Füge relevante Log-Auszüge bei
- Gib Provider an (GMX, Gmail, etc.)
- **NIEMALS** Passwörter posten!

### 3. Debug-Info sammeln
```bash
# System
python --version
pip list | grep -E "dotenv|requests|tqdm|yaml"

# Ollama
ollama list
curl -s http://localhost:11434/api/tags | python -m json.tool

# Config (OHNE Passwörter!)
cat .env | grep -v PASSWORD
```

---

## Weiterführende Dokumentation

- **Setup & Installation**: [SETUP.md](SETUP.md)
- **Konfiguration**: [CONFIGURATION.md](CONFIGURATION.md)

---

## Benchmark-Probleme

### ❌ "No module named 'pandas'" (oder andere Module)

**Symptom**:
Der Benchmark startet nicht und meldet fehlende Python-Module.

**Lösung**:
Du nutzt wahrscheinlich nicht das virtuelle Environment.
1.  Führe `make install` aus, um alle Abhängigkeiten zu installieren.
2.  Starte den Benchmark immer mit `make benchmark` (das nutzt automatisch das richtige Environment).

### ❌ Keine Modelle in der Auswahl

**Symptom**:
Die Liste der Modelle im Benchmark ist leer oder es erscheint eine Warnung.

**Lösung**:
1.  Stelle sicher, dass Ollama läuft (`ollama serve`).
2.  Prüfe, ob du Modelle heruntergeladen hast:
    ```bash
    ollama list
    ```
3.  Falls leer, lade ein Modell:
    ```bash
    ollama pull qwen2.5:14b-instruct
    ```
