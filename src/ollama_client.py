"""
Compatibility shim — dieses Modul wurde in llm_client.py umbenannt.

Eigene Skripte bitte auf 'import llm_client' umstellen.
"""
# ruff: noqa: F401
from llm_client import (
    ENABLED,
    PROVIDER,
    MODEL,
    BASE_URL,
    TAGS_URL,
    CHAT_URL,
    GENERATE_URL,
    INFERENCE_TIMEOUT,
    WARMUP_TIMEOUT,
    CHECK_TIMEOUT,
    TEMPERATURE,
    NUM_PREDICT,
    check_availability,
    query_spam,
    _parse_llm_response,
)
