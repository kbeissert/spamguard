"""
Zentrale Konstanten (SSOT für Schwellenwerte, Timeouts und Limits).

Werte, die Nutzer anpassen sollen, stehen in config/settings.yaml. Hier liegen
deren Standardwerte und alles, was nicht konfigurierbar sein muss.
"""

# --- Kategorien -------------------------------------------------------------
HAM = "HAM"
SPAM = "SPAM"
NEWSLETTER = "NEWSLETTER"
UNSURE = "UNSURE"

# Reihenfolge = Klassen-Index im trainierten Modell. Nicht umsortieren.
CATEGORIES = (HAM, SPAM, NEWSLETTER)

# --- Filter (Standardwerte für settings.yaml → filter) ----------------------
FILTER_LIMIT = 50
FILTER_DAYS_BACK = 7

# --- Schwellen (Standardwerte für settings.yaml → bayesian.thresholds) ------
THRESHOLDS = {"hard_ham": 0.3, "hard_spam": 0.6, "newsletter": 0.35}

# --- Logging (Standardwerte für settings.yaml → logging) --------------------
LOG_MAX_BYTES = 10 * 1024 * 1024
LOG_BACKUP_COUNT = 3

# --- IMAP -------------------------------------------------------------------
IMAP_CONNECTION_TIMEOUT = 30  # Sekunden
IMAP_FETCH_CHUNK_SIZE = 200  # Header-Abruf: Mails pro Anfrage
# Spam-Markierung für Mailprogramme. "$" ist der IANA-Standard, die Varianten ohne
# "$" setzt Apple Mail zusätzlich.
JUNK_KEYWORDS = ("$Junk", "Junk")
NOT_JUNK_KEYWORDS = ("$NotJunk", "NotJunk")
SENT_FOLDER_CANDIDATES = ("Sent", "Gesendet", "Sent Items", "Sent Messages")

# --- Autostart --------------------------------------------------------------
AUTOSTART_INTERVAL_MINUTES = 10
HEALTH_CHECK_INTERVAL_MINUTES = 30
ALERT_AFTER_HOURS = 3
ALERT_REPEAT_HOURS = 24

# --- LLM (Standardwerte für settings.yaml → llm) ----------------------------
LLM_INFERENCE_TIMEOUT = 120  # Sekunden
LLM_CHECK_TIMEOUT = 3
LLM_TEMPERATURE = 0.1
LLM_NUM_PREDICT_FAST = 80  # 3-Zeilen-Antwort braucht ~50 Tokens
LLM_NUM_PREDICT_THINKING = 2000
LLM_THINKING_TIMEOUT = 300
LLM_MIN_RESPONSE_LENGTH = 3  # kürzer = leer oder Fehler
LLM_MAX_UNUSABLE_REPLIES = 3  # danach gilt der Server für diesen Lauf als ungeeignet
LLM_SPAM_VERDICTS = frozenset(["SPAM", "PHISHING"])
LLM_COMMERCIAL = "COMMERCIAL"
LLM_CATEGORIES = LLM_SPAM_VERDICTS | {LLM_COMMERCIAL, HAM}
LLM_AUTO_MODEL = "auto"  # das Modell nehmen, das der Server gerade geladen hat
LLM_NO_CHAT_KEYWORDS = ("embed", "bge-")  # Embedding-Modelle können nicht antworten
LLM_LOW_CONFIDENCE = "NIEDRIG"
LLM_HIGH_CONFIDENCE = "HOCH"
LLM_CONFIDENCES = frozenset([LLM_HIGH_CONFIDENCE, "MITTEL", LLM_LOW_CONFIDENCE])

# --- Netzwerk ---------------------------------------------------------------
EXTERNAL_LIST_DOWNLOAD_TIMEOUT = 30  # Sekunden
EXTERNAL_LIST_UPDATE_INTERVAL_HOURS = 24
DNSBL_TIMEOUT = 2  # Sekunden pro Liste
DNSBL_SERVERS = (
    ("zen.spamhaus.org", "Spamhaus ZEN (SBL+XBL+PBL)"),
    ("bl.spamcop.net", "SpamCop"),
)

DKIM_TIMEOUT = 5  # Sekunden pro DNS-Abfrage
DKIM_MAX_SIGNATURES = 5  # eine Mail mit hunderten Signaturen soll den Lauf nicht aufhalten

# --- Listen -----------------------------------------------------------------
MAX_LIST_ENTRY_LENGTH = 255

# Von Spammern überdurchschnittlich oft genutzte TLDs
SUSPICIOUS_TLDS = (
    ".xyz", ".top", ".click", ".shop", ".loan", ".work",
    ".gq", ".ml", ".tk", ".cf", ".ga", ".buzz", ".rest",
)

# --- Mitteilungen -----------------------------------------------------------
NOTIFY_TIMEOUT = 10  # Sekunden

# --- E-Mail-Verarbeitung ----------------------------------------------------
# Gilt für Training, Betrieb und Benchmark gleichermaßen. Unterschiedliche
# Längen würden dazu führen, dass das Modell andere Texte sieht als im Training.
EMAIL_PREVIEW_MAX_LENGTH = 1000
MAX_EMAIL_SUBJECT_LENGTH = 60  # Anzeige
MAX_SUBJECTS_TO_SHOW = 3  # Zusammenfassung, pro Absender

# --- Lernen (Standardwerte für settings.yaml → auto_training) ---------------
MAX_AUTO_SAMPLES = 500  # je Kategorie
RETRAIN_EVERY = 50
RETRAIN_AFTER_CORRECTIONS = 5
CORRECTION_WEIGHT = 3.0  # eine Nutzer-Korrektur zählt wie drei Beispiele
CORRECTION_LOOKBACK_DAYS = 60

# --- Training ---------------------------------------------------------------
MAX_FEATURES = 5000
CV_FOLDS_MIN = 2
CV_FOLDS_MAX = 5
MIN_SAMPLES_WARNING = 100
# So viel schlechter darf ein neues Modell messen, bevor es verworfen wird. Die Werte
# schwanken schon durch die Aufteilung der Absender um einige Prozentpunkte.
MAX_QUALITY_LOSS = {
    "ham_as_spam": 0.01,
    "ham_as_newsletter": 0.03,
    "newsletter_as_spam": 0.03,
    "spam_found": 0.10,
    "newsletter_found": 0.10,
}
