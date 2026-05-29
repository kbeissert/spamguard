"""
LLM Client - Konfiguration und Zugriff auf das lokale LLM.

Unterstützte Provider (llm.provider in config/settings.yaml):
  - "ollama"   : Ollama (Standard, http://localhost:11434)
  - "llamacpp" : llama.cpp Server, OpenAI-kompatibel (http://localhost:1234)

Konfiguration in: config/settings.yaml (Abschnitt "llm:")
"""

import logging
from pathlib import Path
from typing import Tuple

import requests
import yaml

from constants import LLM_MIN_RESPONSE_LENGTH, SPAM_VERDICT_LABELS, HTTP_STATUS_OK, LLM_NUM_PREDICT_FAST

# ============================================
# Konfiguration laden
# ============================================

_CONFIG_FILE = Path(__file__).parent.parent / "config" / "settings.yaml"


def _load_config() -> dict:
    try:
        with _CONFIG_FILE.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
            return data.get("llm", {})
    except FileNotFoundError:
        raise FileNotFoundError(
            f"config/settings.yaml nicht gefunden: {_CONFIG_FILE}\n"
            "Erstelle die Datei: cp config/settings.yaml.example config/settings.yaml"
        )
    except yaml.YAMLError as e:
        raise ValueError(f"Fehler beim Parsen von settings.yaml: {e}") from e


_cfg = _load_config()

# ============================================
# Öffentliche Konfigurationswerte
# ============================================

ENABLED: bool = _cfg.get("enabled", False)
PROVIDER: str = _cfg.get("provider", "ollama").lower()
MODEL: str = _cfg.get("model", "")

_timeouts = _cfg.get("timeouts", {})
INFERENCE_TIMEOUT: int = _timeouts.get("inference", 120)
WARMUP_TIMEOUT: int = _timeouts.get("warmup", 60)
CHECK_TIMEOUT: int = _timeouts.get("availability", 3)

_inference = _cfg.get("inference", {})
TEMPERATURE: float = _inference.get("temperature", 0.1)
NUM_PREDICT: int = _inference.get("num_predict", LLM_NUM_PREDICT_FAST)

_default_url = "http://localhost:1234" if PROVIDER == "llamacpp" else "http://localhost:11434"
BASE_URL: str = _cfg.get("url", _default_url).rstrip("/")

# Provider-spezifische Endpunkte
if PROVIDER == "llamacpp":
    TAGS_URL: str = f"{BASE_URL}/v1/models"
    CHAT_URL: str = f"{BASE_URL}/v1/chat/completions"
    GENERATE_URL: str = f"{BASE_URL}/v1/completions"  # OpenAI-kompatibles Completions-Endpoint
else:
    TAGS_URL: str = f"{BASE_URL}/api/tags"
    CHAT_URL: str = f"{BASE_URL}/api/chat"
    GENERATE_URL: str = f"{BASE_URL}/api/generate"  # Ollama native (Warmup + Thinking-Check)

_GENERATE_URL = GENERATE_URL  # interner Alias


# ============================================
# Öffentliche Funktionen
# ============================================


def check_availability() -> bool:
    """Prüft ob der konfigurierte LLM-Provider erreichbar und das Modell verfügbar ist."""
    if PROVIDER == "llamacpp":
        return _check_llamacpp()
    return _check_ollama()


def _check_ollama() -> bool:
    """Prüft ob Ollama erreichbar ist, das Modell vorhanden ist und führt Warmup durch."""
    print("🔍 Prüfe Ollama-Verfügbarkeit...")
    try:
        response = requests.get(TAGS_URL, timeout=CHECK_TIMEOUT)
        if response.status_code != HTTP_STATUS_OK:
            print("⚠️  Ollama antwortet nicht wie erwartet\n")
            return False

        print("✅ Ollama läuft")

        print(f"🔍 Prüfe LLM-Modell '{MODEL}'...")
        models_data = response.json()
        available_models = [m["name"] for m in models_data.get("models", [])]

        if MODEL not in available_models:
            print(f"⚠️  Modell '{MODEL}' nicht gefunden!")
            print(
                f"   Verfügbare Modelle: {', '.join(available_models) if available_models else 'keine'}"
            )
            print(f"   Installation: ollama pull {MODEL}")
            print("\n⏹️  Script wird abgebrochen.\n")
            logging.error(f"LLM-Modell {MODEL} nicht verfügbar - Script abgebrochen")
            return False

        print(f"✅ Modell '{MODEL}' ist verfügbar")

        print(f"🚀 Starte LLM '{MODEL}'...")
        print(
            "   ⏳ Bitte warten, Modell wird geladen (beim ersten Aufruf kann das etwas dauern)..."
        )
        try:
            warmup_response = requests.post(
                _GENERATE_URL,
                json={
                    "model": MODEL,
                    "prompt": "Test",
                    "stream": False,
                    "options": {"num_predict": 1},
                },
                timeout=WARMUP_TIMEOUT,
            )
            warmup_response.raise_for_status()
            print(f"✅ LLM '{MODEL}' ist einsatzbereit!\n")
            logging.info(f"LLM {MODEL} erfolgreich initialisiert")
            return True

        except requests.Timeout:
            print("⚠️  LLM-Initialisierung dauert zu lange (Timeout)")
            print(
                "   Das Script läuft weiter, aber LLM-Anfragen könnten langsam sein.\n"
            )
            logging.warning("LLM Warmup Timeout")
            return True
        except Exception as e:
            print(f"⚠️  LLM-Test fehlgeschlagen: {e}")
            print("   Das Script läuft weiter, aber es könnte zu Problemen kommen.\n")
            logging.warning(f"LLM Warmup fehlgeschlagen: {e}")
            return True

    except requests.ConnectionError:
        print("❌ Ollama nicht erreichbar!")
        print("   Starte in anderem Terminal: ollama serve")
        print("   (Oder als Dienst: brew services start ollama)")
        print("   Details: docs/SETUP.md → Abschnitt 'Ollama einrichten'")
        print("\n⏹️  Script wird abgebrochen - keine E-Mails verarbeitet.\n")
        logging.error("Ollama nicht erreichbar - Script abgebrochen")
        return False


def _check_llamacpp() -> bool:
    """Prüft ob der llama.cpp Server erreichbar und das konfigurierte Modell geladen ist."""
    print(f"🔍 Prüfe llama.cpp Server-Verfügbarkeit ({BASE_URL})...")
    try:
        response = requests.get(TAGS_URL, timeout=CHECK_TIMEOUT)
        if response.status_code != HTTP_STATUS_OK:
            print("⚠️  llama.cpp Server antwortet nicht wie erwartet\n")
            return False

        print(f"✅ llama.cpp Server läuft")

        models_data = response.json()
        available = [m["id"] for m in models_data.get("data", [])]

        if MODEL and MODEL not in available:
            print(f"⚠️  Modell '{MODEL}' nicht gefunden!")
            print(
                f"   Geladenes Modell: {', '.join(available) if available else 'keines'}"
            )
            print(
                "   Stelle sicher, dass der llama.cpp Server mit dem richtigen Modell gestartet wurde."
            )
            print("\n⏹️  Script wird abgebrochen.\n")
            logging.error(f"LLM-Modell {MODEL} nicht verfügbar - Script abgebrochen")
            return False

        loaded = available[0] if available else MODEL
        print(f"✅ Modell '{loaded}' ist geladen und einsatzbereit!\n")
        logging.info(f"llama.cpp Modell {loaded} verfügbar")
        return True

    except requests.ConnectionError:
        print("❌ llama.cpp Server nicht erreichbar!")
        print(f"   Erwartete URL: {BASE_URL}")
        print(
            "   Starte den Server: llama-server --host 0.0.0.0 --port 1234 --model <modell.gguf>"
        )
        print("   Details: docs/SETUP.md → Abschnitt 'llama.cpp einrichten'")
        print("\n⏹️  Script wird abgebrochen - keine E-Mails verarbeitet.\n")
        logging.error("llama.cpp Server nicht erreichbar - Script abgebrochen")
        return False


def _parse_llm_response(result_text: str) -> Tuple[bool, str, str]:
    """
    Parst LLM-Antwort und extrahiert Verdict, Kategorie und Konfidenz.

    Erwartet Format (3 Zeilen):
      Zeile 1: SPAM | PHISHING | COMMERCIAL | HAM
      Zeile 2: Konfidenz: HOCH | MITTEL | NIEDRIG
      Zeile 3: Begründung

    Returns:
        (is_spam, category, confidence)
        - is_spam:    True nur bei SPAM/PHISHING
        - category:   "SPAM" | "PHISHING" | "COMMERCIAL" | "HAM"
        - confidence: "HOCH" | "MITTEL" | "NIEDRIG" | ""
    """
    _CATEGORIES  = frozenset(["SPAM", "PHISHING", "COMMERCIAL", "HAM"])
    _CONFIDENCES = frozenset(["HOCH", "MITTEL", "NIEDRIG"])

    if not result_text or len(result_text.strip()) < LLM_MIN_RESPONSE_LENGTH:
        logging.warning("LLM-Antwort zu kurz oder leer, behandle als HAM")
        return False, "HAM", ""

    lines = [l.strip() for l in result_text.strip().splitlines() if l.strip()]

    # Kategorie: erste Zeile, deren erstes Wort eine bekannte Kategorie ist
    category = "UNKNOWN"
    for line in lines:
        first_word = line.upper().split()[0] if line else ""
        if first_word in _CATEGORIES:
            category = first_word
            break

    if category == "UNKNOWN":
        logging.warning(f"Unbekannte LLM-Kategorie, behandle als HAM: {result_text[:100]!r}")
        category = "HAM"

    # Konfidenz: erste Zeile die "Konfidenz:" enthält
    confidence = ""
    for line in lines:
        if "KONFIDENZ:" in line.upper():
            after = line.upper().split("KONFIDENZ:", 1)[1].strip()
            first_word = after.split()[0] if after else ""
            if first_word in _CONFIDENCES:
                confidence = first_word
            break

    is_spam = category in SPAM_VERDICT_LABELS
    return is_spam, category, confidence


def query_spam(prompt: str, system_prompt: str = "") -> Tuple[bool, str, str, str]:
    """
    Sendet einen Spam-Erkennungs-Prompt an das LLM und wertet die Antwort aus.

    Args:
        prompt: Formatierter User-Prompt für die Spam-Erkennung
        system_prompt: System-Prompt mit Kontext und Beispielen für das LLM

    Returns:
        Tuple[bool, str, str, str]: (is_spam, reason, category, confidence)
        - is_spam:    True nur bei SPAM/PHISHING
        - reason:     Rohe LLM-Antwort (einzeilig)
        - category:   "SPAM" | "PHISHING" | "COMMERCIAL" | "HAM"
        - confidence: "HOCH" | "MITTEL" | "NIEDRIG" | ""
    """
    if PROVIDER == "llamacpp":
        return _query_llamacpp(prompt, system_prompt)
    return _query_ollama(prompt, system_prompt)


def _query_ollama(prompt: str, system_prompt: str = "") -> Tuple[bool, str, str, str]:
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "options": {"temperature": TEMPERATURE, "num_predict": NUM_PREDICT},
        "think": False,
    }

    try:
        response = requests.post(CHAT_URL, json=payload, timeout=INFERENCE_TIMEOUT)
        response.raise_for_status()

        result_json = response.json()
        result_text = result_json.get("message", {}).get("content", "").strip()

        is_spam, category, confidence = _parse_llm_response(result_text)
        clean_reason = result_text.replace("\n", " ").strip()

        return is_spam, clean_reason, category, confidence

    except requests.Timeout:
        logging.warning("LLM-Request timeout, behandle als HAM")
        return False, "LLM Timeout (als HAM behandelt)", "HAM", ""
    except requests.ConnectionError:
        logging.error("Ollama nicht erreichbar - ist 'ollama serve' aktiv?")
        print("\n⚠️  Ollama nicht erreichbar!")
        print("   Starte in anderem Terminal: ollama serve")
        return False, "Ollama offline (als HAM behandelt)", "HAM", ""
    except Exception as e:
        logging.error(f"LLM-Fehler: {e}", exc_info=True)
        return False, f"Fehler: {e!s}", "HAM", ""


def _query_llamacpp(prompt: str, system_prompt: str = "") -> Tuple[bool, str, str, str]:
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": MODEL,
        "messages": messages,
        "temperature": TEMPERATURE,
        "max_tokens": NUM_PREDICT,
        "stream": False,
    }

    try:
        response = requests.post(CHAT_URL, json=payload, timeout=INFERENCE_TIMEOUT)
        response.raise_for_status()

        result_json = response.json()
        result_text = (
            result_json.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )

        is_spam, category, confidence = _parse_llm_response(result_text)
        clean_reason = result_text.replace("\n", " ").strip()

        return is_spam, clean_reason, category, confidence

    except requests.Timeout:
        logging.warning("LLM-Request timeout, behandle als HAM")
        return False, "LLM Timeout (als HAM behandelt)", "HAM", ""
    except requests.ConnectionError:
        logging.error("llama.cpp Server nicht erreichbar")
        print(f"\n⚠️  llama.cpp Server nicht erreichbar! ({BASE_URL})")
        return False, "llama.cpp offline (als HAM behandelt)", "HAM", ""
    except Exception as e:
        logging.error(f"LLM-Fehler: {e}", exc_info=True)
        return False, f"Fehler: {e!s}", "HAM", ""
