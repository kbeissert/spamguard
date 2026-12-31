---
name: Lernen
description: Korrekturen, Trainingsbeispiele, Neutraining
audience: Nutzer, Entwickler
---

# Lernen: Wie der Filter besser wird

**Zielgruppe:** Nutzer und Entwickler.

## Kurzfassung

Liegt eine Mail im falschen Ordner, verschiebe sie im Mailprogramm in den richtigen. Mehr ist nicht nötig. Der nächste Lauf erkennt das, übernimmt die Mail als Trainingsbeispiel und trainiert nach fünf Korrekturen neu.

| Du verschiebst | Der Filter lernt |
|---|---|
| Posteingang → Spam-Ordner | SPAM |
| Spam-Ordner → Posteingang | HAM |
| Newsletter → Posteingang | HAM |
| beliebig → Newsletter | NEWSLETTER |

Deine Entscheidung gilt auch gegen die Blacklist: Eine zurückgeholte Mail wird nicht erneut verschoben. Für künftige Mails desselben Absenders ist die Whitelist der sichere Weg (`make unspam <adresse>`).

## Markierung im Mailprogramm

Am Ende jedes Laufs markiert der Filter alles im Spam-Ordner als Spam, auch Mails, die der Anbieter dorthin gelegt hat. Es gilt immer der Ordner. Holst du eine Mail zurück oder nutzt `make unspam`, wird die Markierung entfernt und „kein Spam“ gesetzt.

Technisch sind das die IMAP-Schlüsselwörter `$Junk` und `$NotJunk`, dazu die Varianten ohne `$`, die Apple Mail ebenfalls setzt. Lehnt ein Server sie ab, sortiert der Filter trotzdem.

## Woher die Beispiele kommen

| Dateiname in `data/training/<kategorie>/` | Herkunft | Behandlung |
|---|---|---|
| `korrektur_*.eml` | von dir verschoben | zählt dreifach, wird nie gelöscht |
| `sicher_*.eml` | durch Liste, DNSBL oder SPF/DKIM belegt, ohne Rundmails von Whitelist-Absendern | höchstens `max_samples` je Kategorie, älteste werden ersetzt |
| alle anderen | selbst abgelegt oder exportiert | wird nie gelöscht |
| `auto_*.eml` | Altbestand bis v0.6.0 | wird ignoriert |

**Urteile des Modells werden nie zu Beispielen.** Bis v0.6.0 speicherte der Filter jede als Spam erkannte Mail als Spam-Beispiel, auch die falsch erkannten. Damit bestätigte er seine eigenen Fehler. Diese `auto_*.eml` bleiben liegen, fließen aber nicht mehr ein. Willst du eine davon nutzen, benenne sie nach Prüfung um.

## Wie Korrekturen erkannt werden

Der Filter führt ein Verzeichnis (`data/state/ledger.sqlite3`), in welchen Ordner er jede Mail gelegt hat. Gespeichert werden Kontoname, Message-ID, Kategorie und Zeitpunkt, keine Inhalte.

- Bekannte Mails werden nicht erneut bewertet. Ausnahme: Der Absender steht inzwischen auf der Blacklist.
- Aus dem Spam-Ordner zurückgeholte Mails erkennt der Filter 60 Tage lang, ältere, solange sie noch als Spam markiert sind.
- In den Spam- oder Newsletter-Ordner verschobene Mails zählen bis zu einem Alter von 60 Tagen.
- Mails, die dein Anbieter in den Spam-Ordner legt, vermerkt der Filter beim nächsten Lauf. Holst du sie danach zurück, zählt auch das als Korrektur.
- Kommt derselbe Spam nach dem Leeren des Spam-Ordners noch einmal an, zählt das nicht als Zurückholen. Der Filter erkennt es am Ankunftsdatum und an der fehlenden Markierung.
- Verschiebst du eine Mail, bevor der Filter sie zum ersten Mal gesehen hat, gilt das nicht als Korrektur.
- Gelöschte oder in andere Ordner abgelegte Mails haben keine Wirkung.

## Wann neu trainiert wird

Am Ende eines Laufs, sobald einer der beiden Werte erreicht ist. Gezählt wird über alle Läufe seit dem letzten Training.

```yaml
auto_training:
  enabled: true
  from_corrections: true
  max_samples: 500
  retrain_after_corrections: 5   # false = nie
  retrain_every: 50              # Korrekturen und sichere Fälle zusammen, false = nie
```

Scheitert ein Training, bleibt das bisherige Modell aktiv und auf dem Mac erscheint eine Mitteilung. Der jeweilige Vorgänger liegt als `.bak` neben dem Modell. Von Hand: `make train`.

## Schutz vor schlechteren Modellen

Jedes neue Modell wird gemessen, bevor es gilt. Ist es deutlich schlechter als das aktive, wird es verworfen: Der Filter arbeitet mit dem bisherigen weiter und zeigt auf dem Mac eine Mitteilung. Deine Korrekturen bleiben erhalten und zählen beim nächsten Training mit, also nach weiteren `retrain_after_corrections` Korrekturen oder `retrain_every` Beispielen.

| Messwert | erlaubte Verschlechterung |
|---|---|
| gute Mails fälschlich als Spam | 1 Prozentpunkt |
| gute Mails fälschlich als Newsletter | 3 Prozentpunkte |
| Newsletter fälschlich als Spam | 3 Prozentpunkte |
| Spam erkannt, Newsletter erkannt | je 10 Prozentpunkte |

Etwas Spielraum ist nötig, weil die Werte schon durch die Aufteilung der Absender schwanken. Trotzdem übernehmen: `make train FORCE=1`

Nicht verglichen wird direkt nach einer Änderung von `hard_spam` oder `newsletter`, denn andere Schwellen verschieben die Messwerte von selbst. Verworfen wird auch ein Modell, das sich nicht mehr messen lässt, weil in einer Kategorie weniger als fünf verschiedene Absender übrig sind.

## Wird er wirklich besser?

```bash
make train-stats
```

zeigt die letzten fünf Trainings, auch verworfene. Gemessen wird mit Absendern, die das Modell in der Messung nicht kennt, also dem schwierigen Fall. Entscheidend ist „gute Mails fälschlich als Spam“. Der vollständige Verlauf steht in `data/models/metrics_history.jsonl`.
