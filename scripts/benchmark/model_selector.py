import sys
from pathlib import Path

import questionary
import requests

_PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "src"))

import llm_client  # noqa: E402

# Embedding-Modelle sind keine Chat-Modelle — für Benchmark ausschließen
_EMBED_KEYWORDS = ("embed", "embedding", "bge-", "nomic-embed", "mxbai-embed")


def get_models() -> list[str]:
    """Fetches the list of available models from the configured LLM provider."""
    try:
        response = requests.get(llm_client.TAGS_URL, timeout=5)
        response.raise_for_status()
        data = response.json()

        if llm_client.PROVIDER == "llamacpp":
            return sorted(m["id"] for m in data.get("data", []))
        else:
            return sorted(m["name"] for m in data.get("models", []))

    except Exception as e:
        provider = "llama.cpp Server" if llm_client.PROVIDER == "llamacpp" else "Ollama"
        print(f"Warning: Could not fetch models from {provider}: {e}", file=sys.stderr)
        return []


def get_chat_models() -> list[str]:
    """Wie get_models(), aber ohne Embedding-Modelle."""
    return [
        m for m in get_models()
        if not any(kw in m.lower() for kw in _EMBED_KEYWORDS)
    ]


def select_model() -> str:
    """Interactively selects a model from the available models."""
    provider = "llama.cpp Server" if llm_client.PROVIDER == "llamacpp" else "Ollama"
    print(f"Fetching available models from {provider}...")
    available_models = get_models()

    if not available_models:
        print(f"⚠️  No models found or connection failed ({llm_client.BASE_URL}).")
        if llm_client.PROVIDER == "llamacpp":
            print("   Please ensure llama-server is running.")
        else:
            print("   Please ensure Ollama is running (ollama serve) and you have pulled models.")
        return None

    return questionary.select(
        "Select the model you want to use:", choices=available_models
    ).ask()


def select_models() -> list[str]:
    """Wählt ein oder mehrere Modelle aus. Gibt Liste zurück.

    Erste Option: "Alle Modelle (Batch)" → liefert alle Chat-Modelle.
    Sonst: einzelnes Modell → liefert einelementige Liste.
    """
    provider = "llama.cpp Server" if llm_client.PROVIDER == "llamacpp" else "Ollama"
    print(f"Lade verfügbare Modelle aus {provider}...")
    available = get_chat_models()

    if not available:
        print(f"⚠️  Keine Modelle gefunden ({llm_client.BASE_URL}).")
        if llm_client.PROVIDER == "llamacpp":
            print("   Stelle sicher dass llama-server läuft.")
        else:
            print("   Stelle sicher dass Ollama läuft: ollama serve")
        return []

    _ALL = f"[ Alle Modelle — Batch-Benchmark ({len(available)} Modelle) ]"
    choices = [_ALL, questionary.Separator("─" * 40)] + available

    selection = questionary.select(
        "Modell für Real-Benchmark auswählen:",
        choices=choices,
    ).ask()

    if selection is None:
        return []
    if selection == _ALL:
        print(f"   → Batch-Modus: {len(available)} Modelle werden nacheinander getestet")
        return available
    return [selection]


if __name__ == "__main__":
    model = select_model()
    if model:
        print(model)
