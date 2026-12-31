"""Modellauswahl für beide Benchmarks."""

import questionary

import llm_client


def get_chat_models() -> list[str]:
    """Alle Chat-Modelle des ersten erreichbaren Servers, sonst leer."""
    server = next(llm_client.find_servers(), None)
    if server is None:
        print(f"⚠️  {llm_client.PROVIDER_LABEL} nicht erreichbar: {', '.join(llm_client.URLS)}")
        return []
    return server.models


def select_models() -> list[str]:
    """Fragt nach einem oder allen Modellen. Leer bei Abbruch."""
    available = get_chat_models()
    if not available:
        return []
    everything = f"[ Alle {len(available)} Modelle nacheinander ]"
    selection = questionary.select(
        "Modell auswählen:", choices=[everything, questionary.Separator(), *available]
    ).ask()
    if selection is None:
        return []
    return available if selection == everything else [selection]
