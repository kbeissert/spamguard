---
name: Mails zurückholen
description: Mails aus dem Spam-Ordner retten, Absender erlauben
audience: Nutzer
---

# Mails aus dem Spam-Ordner zurückholen

**Zielgruppe:** Nutzer.

## Der einfachste Weg

Verschiebe die Mail im Mailprogramm in den Posteingang. Der nächste Lauf erkennt die Korrektur und lernt daraus, siehe [AUTO_TRAINING.md](AUTO_TRAINING.md).

Soll ein Absender **nie wieder** im Spam landen, setze ihn auf die Whitelist:

```bash
make unspam info@firma.de    # eine Adresse
make unspam firma.de         # ganze Domain samt Subdomains
```

Das trägt den Absender ein und holt seine Mails in allen Konten aus dem Spam-Ordner in den Posteingang.

## Befehle

| Befehl | Wirkung |
|---|---|
| `make unspam <adresse>` | Whitelist-Eintrag, danach Mails in den Posteingang |
| `make unspam` | Mails aller Whitelist-Absender ohne Nachfrage zurückholen |
| `make unspam-newsletter <adresse>` | Mails in den Newsletter-Ordner, kein Whitelist-Eintrag |
| `.venv/bin/python scripts/unspam.py` | wie `make unspam`, fragt aber je Konto nach |
| `.venv/bin/python scripts/unspam.py --dry-run` | nur anzeigen |

Für Newsletter gibt es bewusst keinen Whitelist-Eintrag, sonst kämen sie künftig in den Posteingang.

## Sicherheit

- Eine Mail wird erst aus dem Spam-Ordner entfernt, wenn der Server die Kopie bestätigt hat.
- Ein gestörtes Konto hält die übrigen nicht auf.
- Alle Verschiebungen stehen in `logs/spam_filter.log`.

## Probleme

**Spam-Ordner nicht gefunden:** `make folders` zeigt die Ordner aller Konten und markiert mögliche Spam-Ordner. Den richtigen Namen als `spam_folder` in `config/accounts.yaml` eintragen.

**Keine passenden Mails:** Der Absender steht nicht auf der Whitelist (`make show-lists`), oder seine Mails liegen nicht im Spam-Ordner.
