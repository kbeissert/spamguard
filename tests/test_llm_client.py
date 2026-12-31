"""LLM-Stufe: Serverwahl, Ausweichen, Schlüssel und Denkmodus."""

import pytest
import requests

import llm_client
from utils import ParsedMail

A, B, C = "http://a", "http://b", "http://c"
MAIL = ParsedMail("a@b.de", "Betreff", "Text")


class Response:
    def __init__(self, data, status=200):
        self.data, self.status = data, status
        self.status_code = status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status), response=self)

    def json(self):
        return self.data


@pytest.fixture
def servers(monkeypatch):
    """Adresse → geladene Modelle. down: antwortet nicht auf Anfragen."""
    state = {"models": {}, "down": set(), "asked": [], "payloads": [], "headers": []}
    state |= {"replies": {}, "status": 200}

    def get(url, headers, timeout):
        state["headers"].append(headers)
        models = state["models"].get(url.removesuffix("/v1/models"))
        return Response({"data": [{"id": m} for m in models]}) if models is not None else Response({}, 502)

    def post(url, json, headers, timeout):
        base = url.removesuffix("/v1/chat/completions")
        state["asked"].append((base, json["model"]))
        state["payloads"].append(json)
        state["headers"].append(headers)
        if base in state["down"]:
            raise requests.ConnectionError("weg")
        reply = state["replies"].get(base, "SPAM\nKonfidenz: HOCH\nBetrug")
        choices = [{"message": {"content": reply}, "finish_reason": "stop"}]
        return Response({"choices": choices}, state["status"])

    monkeypatch.setattr(llm_client, "IS_OLLAMA", False)
    monkeypatch.setattr(llm_client, "_MODELS_PATH", "/v1/models")
    monkeypatch.setattr(llm_client, "_CHAT_PATH", "/v1/chat/completions")
    monkeypatch.setattr(llm_client, "URLS", [A, B, C])
    monkeypatch.setattr(llm_client, "MODEL", "auto")
    monkeypatch.setattr(llm_client, "get_llm_api_key", lambda: "geheim")
    monkeypatch.setattr(llm_client.requests, "get", get)
    monkeypatch.setattr(llm_client.requests, "post", post)
    llm_client._default_url.cache_clear()
    return state


def test_first_server_with_loaded_model_is_used(servers):
    servers["models"] = {B: ["bge-m3", "gross"], C: ["klein"]}  # A antwortet mit 502
    assert llm_client.LLMStage().classify(MAIL).category == "SPAM"
    assert servers["asked"] == [(B, "gross")]


def test_next_server_takes_over_when_one_fails(servers):
    servers["models"] = {A: ["x"], B: ["y"]}
    servers["down"] = {A}
    stage = llm_client.LLMStage()
    assert stage.classify(MAIL).is_spam
    stage.classify(MAIL)
    assert servers["asked"] == [(A, "x"), (B, "y"), (B, "y")]


def test_no_server_means_no_verdict(servers):
    stage = llm_client.LLMStage()
    assert not stage.available
    assert stage.classify(MAIL) is None
    assert servers["asked"] == []


def test_named_model_must_be_loaded(servers, monkeypatch):
    monkeypatch.setattr(llm_client, "MODEL", "wunsch")
    servers["models"] = {A: ["anderes"], C: ["anderes", "wunsch"]}
    llm_client.LLMStage().classify(MAIL)
    assert servers["asked"] == [(C, "wunsch")]


def test_server_is_only_contacted_when_needed(servers):
    llm_client.LLMStage()
    assert servers["headers"] == []


def test_api_key_is_sent(servers):
    servers["models"] = {A: ["x"]}
    llm_client.LLMStage().classify(MAIL)
    assert servers["headers"] == [{"Authorization": "Bearer geheim"}] * 2


@pytest.mark.parametrize("think", [False, True])
def test_thinking_mode_is_controlled(servers, think):
    servers["models"] = {A: ["x"]}
    llm_client.chat("x", "Hallo", think=think)
    assert servers["payloads"][0]["chat_template_kwargs"] == {"enable_thinking": think}


@pytest.mark.parametrize("reply", ["", "Ich überlege", "SPAM", "SPAM\nKonfi", "HAM"])
def test_unusable_reply_is_no_verdict(servers, reply):
    servers["models"], servers["replies"] = {A: ["x"]}, {A: reply}
    assert llm_client.LLMStage().classify(MAIL) is None


def test_server_with_only_unusable_replies_is_replaced(servers):
    servers["models"], servers["replies"] = {A: ["x"], B: ["y"]}, {A: ""}
    stage = llm_client.LLMStage()
    assert [bool(stage.classify(MAIL)) for _ in range(4)] == [False, False, True, True]


def test_rejected_mail_does_not_disable_server(servers):
    servers["models"], servers["status"] = {A: ["x"]}, 400
    stage = llm_client.LLMStage()
    assert stage.classify(MAIL) is None
    servers["status"] = 200
    assert stage.classify(MAIL).is_spam


def test_malformed_model_list_is_skipped(servers, monkeypatch):
    replies = {A: ["liste"], B: {"data": ["text"]}, C: {"data": [{"id": "gut"}]}}
    monkeypatch.setattr(
        llm_client.requests, "get", lambda url, **k: Response(replies[url.removesuffix("/v1/models")])
    )
    assert [server.url for server in llm_client.find_servers()] == [C]
