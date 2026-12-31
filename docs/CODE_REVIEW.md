---
name: Code-Review 31.12.2026
description: Befunde, Umbau, Messwerte und offene Punkte
audience: Entwickler, Betreiber
---

# Code-Review vom 31.12.2026

Geprüft wurde die gesamte Codebasis (v0.6.0, Commit `5a9ac05` samt uncommitteter Änderungen) gegen die drei Regeln aus [ARCHITECTURE.md](ARCHITECTURE.md): Trennung von Filter und Werkzeugen, SSOT, Konfiguration statt fester Werte.

## Ergebnis

| | vorher | nachher |
|---|---|---|
| Python-Zeilen in `src/` und `scripts/` | 7.373 (Commit) | rund 4.600 |
| Automatische Tests | 0 | 190 |
| `make validate` | existierte nicht, meldete trotzdem Erfolg | ruff, pylint und mypy ohne Befund |

## Behobene Fehler

| Schwere | Fehler | Ursache |
|---|---|---|
| Blocker | Mails konnten verloren gehen | Lehnte der Server die Kopie ab, wurde das Original trotzdem gelöscht. `imaplib` meldet ein `NO` nicht als Exception |
| Blocker | Newsletter-Ordner mit Präfix | `INBOX.Newsletter` wurde erkannt, kopiert wurde nach `Newsletter` |
| hoch | Filter lernte aus eigenen Fehlern | Jedes Spam-Urteil wurde zum Spam-Beispiel, auch falsche. 500 von 785 Beispielen stammten daher |
| hoch | Schwellenwerte wirkungslos | Mit drei Klassen galt schon 34 % als „high confidence SPAM“ |
| hoch | Training und Betrieb sahen verschiedene Texte | Zwei Parser: Betreff nur im Betrieb dekodiert, andere Textlänge, HTML-Mails ohne Text |
| mittel | Nachtraining fast nie | `retrain_every` zählte nur innerhalb eines Laufs |
| mittel | Jeder Lauf bewertete alle Mails neu | Kein Gedächtnis, im Schnitt rund 80 Bewertungen je Mail |
| mittel | HAM-Export aus dem Posteingang brach immer ab | `len()` auf einem Objekt ohne Länge |
| mittel | Einträge konnten in der Whitelist verkleben | Fehlender Zeilenumbruch am Dateiende |
| mittel | DNSBL-Fehlercodes galten als Treffer | `127.255.255.x` bedeutet „Abfrage abgelehnt“ |
| mittel | Nach Verbindungsabbruch lief das Konto weiter | 184 Folgefehler an einem Tag |
| niedrig | Spam-Zähler immer 0, Mails als gelesen markiert, Tippfehler bei `make` meldeten Erfolg | |

## Konsolidiert (SSOT)

| Funktion | vorher | jetzt |
|---|---|---|
| Mail-Parsing | `utils`, `train_bayesian`, `real_benchmark` | `utils.parse_mail` |
| LLM-Anfrage und Prompt | `llm_client` (2×), `spam_filter`, beide Benchmarks | `llm_client.chat`, `build_prompt` |
| IMAP-Verbindung | `imap_utils` (2×), `export_training_data`, `test_connection` | `imap_utils.imap_connection` |
| Zurückholen aus Spam | `unspam`, `unspam_newsletter`, `audit_lists` | `imap_utils.find_in_spam`, `restore_from_spam` |
| Listendateien | `list_manager`, `manage_lists`, `audit_lists`, `unspam` | `list_store` |
| `settings.yaml` laden | `config`, `llm_client` | `config` |
| Logging | 4 Module, teils beim Import | `log_setup.setup_logging` |

`spam_filter.py` enthält nur noch den Ablauf. Die Entscheidung liegt in `pipeline.py`, Lernen und Training in `learning.py` und `training.py`.

## Entfernt

`ollama_client.py`, `spam_trainer.py`, `start_benchmark.py`, `mypy.ini` (jetzt in `pyproject.toml`), ungenutzte Konstanten, `safe_connect_imap`, Singleton und Test-CLI des ListManagers sowie `_tmp_check_venv.py`, `_tmp_fix_venv.py`, `_tmp_syspath.py`.

## Messwerte

Kreuzvalidierung auf 2.237 manuell einsortierten Mails. Das Modell kennt die Absender-Domains der Testmails nicht, das ist der schwierige Fall. Gemessen ist nur das Modell, ohne Listen, DNSBL und SPF/DKIM.

| | altes Verfahren | neu, `hard_spam: 0.6` |
|---|---|---|
| gute Mails als Spam | 21,9 % | 1,2 % |
| gute Mails als Newsletter | 3,1 % | 4,1 % |
| Newsletter als Spam | 40,7 % | 1,8 % |
| Spam erkannt | 76,5 % | 48,1 % |
| echter Spam unter den Spam-Urteilen | 24,7 % | 81,6 % |
| Newsletter erkannt | 52,0 % | 70,7 % |

Das alte Verfahren ist hier bereits mit der neuen Textaufbereitung gerechnet, der Umbau dieses Teils ist also nicht eingerechnet. Bei bekannten Absender-Domains: 0,1 % gute Mails als Spam, 57,2 % Spam erkannt, 98,6 % Newsletter erkannt.

**Einordnung:** Der neue Filter verschiebt viel seltener Falsches und lässt dafür mehr Spam im Posteingang. Es gibt nur 285 geprüfte Spam-Beispiele. Korrekturen im Mailprogramm liefern weitere, ob das hilft, zeigt `make train-stats`.

`hard_spam: 0.5` erkennt 64,2 % des Spams, dafür landen 1,6 % der guten Mails und 10,0 % der Newsletter im Spam.

## Erster Lauf an echten Postfächern (31.12.2026)

398 Mails bewertet: 12 Spam, 1 Newsletter, 385 im Posteingang. Der Vergleich vor und nach dem Lauf über alle Ordner ergab keine fehlende Mail. 485 Mails in den Spam-Ordnern wurden als Spam markiert, 269 davon trugen vorher „kein Spam“. Ein Lauf ohne neue Mails dauert rund 7 Sekunden.

Von 13 Newslettern, die der alte Filter laut Log verschoben hat, sind die 4 aus All-Inkl vorhanden, die 9 aus Berlin.de nicht auffindbar. Vermutliche Ursache ist der alte Kopierfehler. Belegt ist das nicht, sie könnten auch von Hand gelöscht worden sein.

## Schwelle und Training mit den Spam-Ordnern

Gemessen am 31.12.2026 mit unbekannten Absender-Domains, nachdem der Nutzer die Spam-Ordner durchgesehen hatte. 341 Mails daraus waren noch keine Beispiele, 106 davon sind Rundmails. Zwei Aufteilungen, daher zwei Werte.

| Training | `hard_spam` | gute Mails → Spam | Newsletter → Spam | alter Spam erkannt | Spam-Ordner: Spam | Spam-Ordner: unsicher |
|---|---|---|---|---|---|---|
| bisherige Beispiele | 0.5 | 1,0 / 0,4 % | 6,4 / 5,9 % | 58 / 64 % | 25 / 24 % | 31 / 33 % |
| **bisherige Beispiele (aktiv)** | **0.6** | **0,0 / 0,0 %** | **1,3 / 1,7 %** | **46 / 46 %** | **12 / 11 %** | **44 / 47 %** |
| dazu Spam-Ordner ohne Rundmails | 0.6 | 2,3 / 3,0 % | 14,2 / 16,8 % | 67 / 72 % | 52 / 56 % | 29 / 26 % |
| dazu Spam-Ordner komplett (eine Aufteilung) | 0.6 | 6,3 % | 39,6 % | 74 % | 66 % | 22 % |

**Entscheidung:** Die Spam-Ordner fließen nicht ins Training ein, der Schaden bei guten Mails und Newslettern überwiegt. Unsichere Mails übernimmt die LLM-Stufe. Eine frühere Messung mit 177 Mails hatte 1,0 % und 5,3 % ergeben und ist überholt.

**`hard_ham: 0` (aktiv seit 31.12.2026, 23:33 Uhr):** Das Modell hielt auch offensichtlichen Vorschussbetrug für sicher gut, teils mit nur 6 % Spam-Wahrscheinlichkeit. Das LLM bekam solche Mails nie zu sehen. Gemessen an Mails im Posteingang ohne Whitelist-Absender:

| Mails | geprüft | vom LLM als Spam oder Phishing erkannt |
|---|---|---|
| letzte 30 Tage | 30 | 2, beide zu Recht, die übrigen 28 blieben gut |
| älter, Modell sicher gut oder Newsletter (nur 2026) | 166 | 16, davon 1 zweifelhaft |
| älter, Modell unsicher oder Spam | 131 | 59, davon 7 vermutlich Fehlalarme |

Der Aufwand ist klein, etwa 30 Mails im Monat. 52 eindeutige Altfälle wurden einmalig in die Spam-Ordner verschoben.

**`hard_ham: 0.2` (überholt, davor 0.3):** Das LLM prüft damit 14,7 % statt 4,7 % der guten Mails unbekannter Absender. Von den Mails in den Spam-Ordnern gelten 71 % statt 56 % als Spam oder unsicher. Test mit 60 Mails aus dem neu hinzugekommenen Bereich: alle 20 aus den Spam-Ordnern als Spam erkannt, von 40 guten Trainingsmails 3 als Spam (ein Branchenbuch-Angebot, SEO-Werbung und Werbung über ein Kontaktformular) und 8 als Newsletter eingestuft.

## Schutz vor schlechteren Modellen (v0.8.0)

Ein neues Modell wird nur übernommen, wenn es nicht deutlich schlechter misst als das aktive, siehe [AUTO_TRAINING.md](AUTO_TRAINING.md#schutz-vor-schlechteren-modellen). Probe mit den echten Beispielen in einer Kopie:

| Training | Newsletter → Spam | Newsletter erkannt | Ergebnis |
|---|---|---|---|
| unverändert | 2,1 % | 78,6 % | übernommen |
| jeder vierte Newsletter absichtlich als Spam | 64,1 % | 15,5 % | verworfen |

## LLM-Stufe (aktiv)

Geprüft mit NemoChonk 422B auf dem GX10, 111 Mails aus 30 Tagen (unsicher bei `hard_spam` 0.6, dazu 25 sichere als Gegenprobe):

| Herkunft | Mails | als Spam eingestuft |
|---|---|---|
| Spam-Ordner | 69 | 65 |
| Posteingang, Absender nicht auf der Whitelist | 5 | 3, alle Werbung von Serienabsendern |
| Whitelist-Absender, unsicher | 12 | 2, beides Werbung |
| Whitelist-Absender, Gegenprobe | 25 | 0 |

Whitelist-Mails erreichen das LLM im Betrieb nur bei Fälschungsverdacht. Dauer: 2,8 Sekunden je Mail im Test, 14 bis 32 Sekunden im ersten echten Lauf. Dieser Lauf hat 5 unsichere Mails geprüft und 3 in den Spam gelegt, alle 13.552 Mails waren danach noch vorhanden.

## Newsletter-Gegenprüfung und Signaturen (01.01.2027)

**Newsletter auf Betrug:** Gemessen an Mails, die das Modell für Newsletter hält und die nicht von der Whitelist kommen:

| Herkunft | Mails | Spam oder Phishing, Konfidenz HOCH |
|---|---|---|
| Trainingsbeispiele (höchstens 3 je Absender) | 36 | 0 |
| Newsletter-Ordner | 8 | 1, zu Recht (japanischer Bankbetrug) |
| Spam-Ordner | 16 | 6, alle zu Recht |

Die Stichprobe ist klein. Deshalb ändert nur Konfidenz HOCH die Einstufung.

**Abgelaufene DKIM-Signaturen:** Von 643 Mails signierender Whitelist-Absender aus 60 Tagen galten 60 nur wegen des Ablaufdatums als verdächtig. Gemessen am Tag der Zustellung sind 58 davon gültig. Die übrigen 2 stammen von `ads.google.com` und passen auch rechnerisch nicht zur Signatur. Zurückgeholte Mails mit abgelaufener Signatur schalten den Schutz für ihren Absender nicht mehr ab.

## Offen

- Eine Mail, die als HAM eingestuft wurde, wird später nicht neu bewertet. Ausnahmen: neuer Blacklist-Eintrag oder unsichere Mail bei erreichbarem LLM.
- Gleiche Message-ID gilt als gleiche Mail. Spam, der die ID einer bekannten guten Mail übernimmt, bliebe im Posteingang.
- Der Schutz vor gefälschten Whitelist-Absendern greift nur bei Absendern, die signieren: 81 von 87 geprüften Einträgen. Der Rest ist ungeschützt.
- Dafür genügt eine einzige Mail als Erfahrung. Ist schon die erste gefälscht, bleibt der Eintrag ungeschützt.
- Der Schutz vor schlechteren Modellen vergleicht nur mit dem aktiven Modell. Viele kleine Verschlechterungen nacheinander fallen erst in `make train-stats` auf.
- Mails außerhalb von `filter.days_back` prüft der Filter nie.
- Ist das LLM nicht erreichbar, werden Newsletter ohne Betrugsprüfung einsortiert und später nicht nachgeprüft.
- Mehrere gleichzeitige LLM-Anfragen bremsen den GX10 stark: 40 bis 75 statt 1 bis 5 Sekunden je Mail bei vier parallelen. Der Filter fragt deshalb nacheinander.
- Lehnt der LLM-Server den Schlüssel ab, steht das nur im Log.
- `make benchmark-real`: Die Gruppe G1 enthält derzeit 13 Spam- und nur 2 gute Mails statt je 15, das Ergebnis ist wenig aussagekräftig. Der Modellhinweis im Prompt sieht zudem anders aus als im Betrieb.
- `make benchmark` ersetzt frühere Ergebnisse desselben Modells, statt sie aufzuheben.
- Eine Mail, auf die das LLM nie brauchbar antwortet, wird bei jedem Lauf neu gefragt.
- Ohne `config/settings.yaml` starten die Tests nicht, im frischen Klon zuerst die Vorlage kopieren.
