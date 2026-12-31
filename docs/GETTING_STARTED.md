---
name: Erste Schritte
description: Einrichtung für Einsteiger
audience: Nutzer
---

# SpamGuard: Erste Schritte (für Einsteiger)

> **Für wen ist dieser Guide?** Für Leute die "ein bisschen was am Rechner einstellen können" aber keine Entwickler sind. Wenn du Terminal/Kommandozeile öffnen kannst und Ordner erstellen kannst, bist du hier richtig!

---

## 📋 Was du brauchst (5 Minuten Vorbereitung)

Bevor du anfängst, stelle sicher, dass du:

- [ ] Einen E-Mail-Account hast (GMX, Gmail, Outlook, etc.)
- [ ] Dein E-Mail-Passwort kennst
- [ ] Optional: Ollama installiert hast ([Anleitung hier](https://ollama.ai))
- [ ] Terminal/Kommandozeile öffnen kannst
- [ ] Python 3.12 oder neuer installiert hast

**Wie prüfe ich, ob Python installiert ist?**
```bash
python --version
# oder
python3 --version
```

Sollte etwas wie `Python 3.12.0` anzeigen. Wenn nicht → Python installieren: https://www.python.org/downloads/

---

## 🚀 In 3 Schritten zum Spam-Filter

### Schritt 1: Installation (10 Minuten)

#### 1.1 Projekt herunterladen

**Option A: Mit Git (wenn installiert)**
```bash
git clone https://github.com/kbeissert/spamguard.git
cd spamguard
```

**Option B: Ohne Git**
1. Gehe zur GitHub-Seite des Projekts
2. Klicke auf den grünen "Code" Button
3. Wähle "Download ZIP"
4. Entpacke die Datei in einen Ordner deiner Wahl
5. Öffne Terminal im Projekt-Ordner

#### 1.2 Dependencies installieren

```bash
# Im Projekt-Ordner (dort wo die Datei "Makefile" liegt)
make install
```

**Was passiert jetzt?**  
Das Programm lädt alle benötigten Komponenten herunter (Python-Bibliotheken). Das dauert 2-3 Minuten.

**Wenn "make" nicht funktioniert:**
```bash
python3 -m pip install -e .
```

---

### Schritt 2: Konfiguration (5 Minuten)

#### 2.1 Vorlagen kopieren

```bash
cp .env.example .env
cp config/accounts.yaml.example config/accounts.yaml
cp config/settings.yaml.example config/settings.yaml
cp config/blacklists.yaml.example config/blacklists.yaml
cp data/lists/whitelist.txt.example data/lists/whitelist.txt
cp data/lists/blacklist.txt.example data/lists/blacklist.txt
```

#### 2.2 E-Mail-Account einrichten

Öffne `config/accounts.yaml` und ersetze den Inhalt durch deine Zugangsdaten:

**Für GMX:**
```yaml
accounts:
  - name: "Mein GMX Account"
    user: "deine-email@gmx.de"
    password: "dein-passwort"
    server: "imap.gmx.net"
    port: 993
    spam_folder: "Spamverdacht"
    enabled: true
```

**Für Gmail:**
```yaml
accounts:
  - name: "Mein Gmail Account"
    user: "deine-email@gmail.com"
    password: "app-spezifisches-passwort"  # Nicht dein normales Passwort!
    server: "imap.gmail.com"
    port: 993
    spam_folder: "[Gmail]/Spam"
    enabled: true
```

**⚠️ Gmail-Hinweis:** Du brauchst ein App-Passwort, nicht dein normales Gmail-Passwort!  
→ [Google-Anleitung: App-Passwort erstellen](https://support.google.com/accounts/answer/185833)

**Für Outlook/Hotmail:**
```yaml
accounts:
  - name: "Mein Outlook Account"
    user: "deine-email@outlook.com"
    password: "dein-passwort"
    server: "outlook.office365.com"
    port: 993
    spam_folder: "Junk"
    enabled: true
```

💡 Tipp: Die Datei `config/accounts.yaml.example` im Projekt enthält weitere Beispiele.

#### 2.3 Sprachmodell mit Ollama (optional)

**Für den Anfang überspringen.** Der Filter arbeitet ohne Sprachmodell. Später hilft es bei Mails, bei denen er unsicher ist. Schalte es dann mit `llm.enabled: true` in `config/settings.yaml` ein, siehe [LLM.md](LLM.md).

**Schritt 1: Ollama-Service starten**
```bash
# In einem separaten Terminal-Fenster:
ollama serve
```

Lass dieses Fenster offen. Läuft Ollama nicht, bleiben unsichere Mails im Posteingang und werden später geprüft.

**Schritt 2: LLM-Modell herunterladen**
```bash
# In einem neuen Terminal-Fenster:
ollama pull gemma3:12b
```

**Was passiert?**  
Das lädt ein KI-Modell herunter (~7 GB). Das dauert 10-20 Minuten je nach Internet-Geschwindigkeit.

**💡 Alternativen:**
- **Kleiner/Schneller:** `ollama pull gemma4:e4b` (~2 GB, weniger genau)
- **Größer/Genauer:** `ollama pull ministral-3:14b` (~14 GB, sehr genau)

---

### Schritt 3: Training (15 Minuten)

#### Was ist Training?

**Einfach erklärt:**  
Du zeigst dem Filter Beispiele von Spam und echten E-Mails. Der Filter lernt daraus was Spam ist und was nicht.

**Wie viele E-Mails brauchst du?**

Mindestens 100 je Kategorie, mehr ist besser. Wie gut der Filter damit arbeitet, misst `make train` und zeigt es an.

#### 🚨 WICHTIG: Was ist Spam und was NICHT?

Das ist der häufigste Fehler! Bitte lies das aufmerksam:

**✅ DAS IST SPAM** (gehört in `data/training/spam/`):
- Lotto-Gewinn-Mails ("Sie haben 1 Million gewonnen!")
- Gefälschte Bank-Mails ("Ihr Konto wurde gesperrt")
- Viagra/Pillen-Werbung
- Nigeria-Prinz-Betrug
- Investment-Scams ("10.000€ pro Tag verdienen!")
- Phishing-Mails (gefälschte PayPal, Amazon, etc.)

**❌ DAS IST KEIN SPAM** (gehört in `data/training/ham/`):
- Newsletter von echten Firmen (Zalando, IKEA, etc.) - **auch wenn nervig!**
- Benachrichtigungen (LinkedIn, Facebook, Twitter)
- Firmenmails (Arbeit, Rechnungen, Bestellbestätigungen)
- Mails von Freunden/Familie
- GitHub/StackOverflow Notifications

**Warum ist das SO wichtig?**

Wenn du Newsletter als SPAM markierst:
1. Filter lernt: "zalando.de = SPAM"
2. Filter blockt später ALLE Mails von Zalando
3. Du verpasst deine Bestellbestätigungen!

**Das gleiche gilt für:** LinkedIn, GitHub, Facebook, IKEA, Amazon, etc.

**Was wenn ich Newsletter trotzdem loswerden will?**
→ Lege Beispiele nach `data/training/newsletter/` und setze `routing: "folder"`, dann sortiert der Filter sie in einen eigenen Ordner  
→ ODER: Nutze den Abmelde-Link

#### 3.1 E-Mails exportieren

**Option A: Automatisch (empfohlen)**

```bash
# Exportiert Spam aus deinem Spam-Ordner
make export-spam

# Exportiert echte Mails aus deinem Postausgang
make export-ham
```

**Was passiert?**
- Das Programm verbindet sich mit deinem E-Mail-Account
- Es lädt 500 Spam-Mails herunter und speichert sie in `data/training/spam/`
- Es lädt 200 echte Mails (60% aus deinem Sent-Ordner, 40% aus Posteingang)
- Dauer: 5-10 Minuten

**Option B: Manuell** (wenn automatisch nicht klappt)

1. Gehe zu deinem E-Mail-Provider (GMX.de, Gmail.com, etc.)
2. Öffne den Spam-Ordner
3. Wähle 100 Spam-Mails aus
4. Speichere sie als `.eml` Dateien (bei GMX: "Weitere" → "Als Datei speichern")
5. Kopiere sie nach `data/training/spam/`

Gleich für echte Mails → `data/training/ham/`

💡 **Detaillierte Anleitungen:** Siehe [docs/EMAIL_EXPORT_GUIDE.md](EMAIL_EXPORT_GUIDE.md)

#### 3.2 Training starten

```bash
make train
```

**Was passiert jetzt?**
- Das Programm liest alle `.eml` Dateien
- Es analysiert die Unterschiede zwischen Spam und echten Mails
- Es erstellt ein "Modell" (trainierter Filter) in `data/models/bayesian_model.pkl`
- Dauer: 5-10 Sekunden für 200 Mails

**Ausgabe sieht so aus:**
```
📅 <Zeitpunkt>
   Beispiele: HAM 105, SPAM 120, NEWSLETTER 0
   Qualität bei unbekannten Absendern:
      …  gute Mails fälschlich als Spam
      …  Spam erkannt
```

Am wichtigsten ist „gute Mails fälschlich als Spam“, der Wert sollte nahe 0 % liegen. Gemessen wird mit Absendern, die das Modell nicht kennt. Bei bekannten Absendern ist es besser.

---

## ✅ Filter starten

Jetzt bist du fertig mit der Einrichtung! Starte den Filter:

```bash
make start
```

**Was passiert jetzt?**
1. Der Filter verbindet sich mit deinem E-Mail-Account
2. Er liest die neuesten E-Mails aus deinem Posteingang
3. Er prüft jede Mail: Ist das Spam?
4. Wenn ja → verschiebt er die Mail in deinen Spam-Ordner
5. Wenn nein → Mail bleibt im Posteingang

**Du siehst so etwas:**
```
📬 Mein GMX Account
   ✅ HAM: notifications@github.com | New release
      Whitelist: @github.com
   ❌ SPAM: winner@lottery-scam.com | Sie haben gewonnen
      Bayesian: HAM 3%, SPAM 95%, NEWSLETTER 2%
```

Danach beendet sich der Filter. Möchtest du erst nur zusehen, nimm `make start DRYRUN=1`, dann verschiebt er nichts.

**Automatisch laufen lassen (macOS):**
```bash
make autostart
```

Ab jetzt sortiert er alle 10 Minuten und meldet sich, wenn etwas ausfällt. Abschalten: `make autostart-off`. Für Linux siehe [SETUP.md](SETUP.md#3-automatischer-start).

---

## 🔧 Was wenn etwas nicht funktioniert?

### Problem 1: "No such file or directory: config/accounts.yaml"

**Lösung:** Du hast die Konfigurationsdatei nicht erstellt  
→ Gehe zurück zu **Schritt 2.1**. Dasselbe gilt für `config/settings.yaml`

---

### Problem 2: "Kein trainiertes Modell"

**Lösung:** Du hast das Training nicht ausgeführt  
→ Gehe zurück zu **Schritt 3.2** und führe `make train` aus

---

### Problem 3: "Training benötigt mindestens je ein HAM- und ein SPAM-Beispiel"

**Lösung:** Du hast keine `.eml` Dateien in `data/training/`  
→ Gehe zurück zu **Schritt 3.1** und exportiere E-Mails

---

### Problem 4: Filter markiert alles als Spam

**Lösung:** Du hast wahrscheinlich Newsletter als Spam trainiert  
→ Lösche `data/models/` komplett:
```bash
rm -rf data/models/
```
→ Überprüfe `data/training/spam/` und `data/training/ham/`  
→ Verschiebe Newsletter nach `newsletter/`  
→ Führe `make train` neu aus

---

### Problem 5: "Ollama nicht erreichbar"

**Lösung:** Ollama läuft nicht  
→ Öffne ein neues Terminal und starte:
```bash
ollama serve
```

---

**Mehr Hilfe?**  
→ Lies **[docs/TROUBLESHOOTING.md](TROUBLESHOOTING.md)** für detaillierte Lösungen

---

## 📈 Wie gut ist mein Filter?

Nach ein paar Tagen kannst du prüfen wie gut dein Filter trainiert ist:

```bash
make train-stats
```

Der Befehl zeigt die letzten fünf Trainings untereinander. So siehst du, ob der Filter besser wird.

---

## 🔄 Filter verbessern

Der Filter macht Fehler? Verschiebe die Mail im Mailprogramm in den richtigen Ordner (Posteingang, Spam oder Newsletter). Der nächste Lauf erkennt das und trainiert nach fünf Korrekturen neu. Details: [AUTO_TRAINING.md](AUTO_TRAINING.md).

---

## ❓ Häufige Fragen

**F: Kann ich den Filter auf mehreren E-Mail-Accounts verwenden?**  
A: Ja! Füge einfach mehrere Accounts in `config/accounts.yaml` hinzu (siehe Beispiel-Datei).

**F: Brauche ich Internet für den Filter?**  
A: Ja, zum Abrufen der E-Mails. Aber der Filter läuft lokal auf deinem PC.

**F: Sieht jemand anderes meine E-Mails?**  
A: Nein. Mailinhalte bleiben auf deinem Computer. Nur wenn du einen eigenen LLM-Server im Netz einträgst, gehen unsichere Mails dorthin. Für Blocklisten fragt der Filter die Absender-IP per DNS ab.

**F: Kann ich den Filter stoppen?**  
A: Einen laufenden Durchgang mit `Ctrl+C`, den Autostart mit `make autostart-off`.

**F: Wie oft sollte ich den Filter laufen lassen?**  
A: Am besten automatisch mit `make autostart`. Bekannte Mails überspringt er, ein Lauf ohne neue Mails dauert wenige Sekunden.

**F: Was ist wenn ich Newsletter doch loswerden will?**  
A: Melde dich ab oder lass den Filter sie in einen eigenen Ordner sortieren (`routing: "folder"`, siehe [CONFIGURATION.md](CONFIGURATION.md)).

**F: Wie lange dauert der Filter pro Mail?**  
A: Ohne LLM bestimmen Abruf und DNS-Abfragen die Dauer. Bekannte Mails werden übersprungen.

**F: Kann ich den Filter auch ohne Training nutzen?**  
A: Ja, dann entscheiden nur Listen, SPF/DKIM, DNSBL und, falls eingeschaltet, das LLM.

---

## 📚 Weiterführende Dokumentation

Wenn du mehr wissen willst:

- **[docs/SETUP.md](SETUP.md)** - Ausführliche Setup-Anleitung mit allen Details
- **[docs/CONFIGURATION.md](CONFIGURATION.md)** - Alle Konfigurations-Optionen erklärt
- **[docs/TROUBLESHOOTING.md](TROUBLESHOOTING.md)** - Problemlösungen für alle Fehler
- **[docs/BENCHMARK.md](BENCHMARK.md)** - Verschiedene LLM-Modelle vergleichen
- **[docs/EMAIL_EXPORT_GUIDE.md](EMAIL_EXPORT_GUIDE.md)** - E-Mail-Export für alle Provider

---

## 🎉 Geschafft!

Glückwunsch! Dein Spam-Filter läuft jetzt und lernt aus deinen Korrekturen.

**Tipp für die ersten Tage:**
- Prüfe täglich deinen Spam-Ordner auf False Positives
- Falsch einsortierte Mail gefunden? In den richtigen Ordner verschieben, der Filter lernt daraus

**Viel Erfolg! 🚀**
