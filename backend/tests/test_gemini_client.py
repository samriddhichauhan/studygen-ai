"""The Gemini client, with Google's API replaced by recorded response shapes.

No request reaches Google: requests.post is faked in every test.
"""
import json

import pytest
import requests

import config
import gemini_client
from gemini_client import QUOTA_MESSAGE, AIError, call_model

KEY = "test-key-123"


class Reply:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self.ok = 200 <= status < 300
        self._body = body if body is not None else {}

    def json(self):
        return self._body


def answer(text, finish="STOP"):
    return Reply(200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}]})


def error(status, code_name, message="", details=None):
    return Reply(status, {"error": {"code": status, "status": code_name, "message": message, "details": details or []}})


def quota_error(quota_id, retry="30s"):
    return error(429, "RESOURCE_EXHAUSTED", "Quota exceeded", [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry},
    ])


@pytest.fixture
def api(monkeypatch):
    """Queue replies; records every request sent."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", KEY)
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-test-flash")
    monkeypatch.setattr(gemini_client.time, "sleep", lambda s: sleeps.append(s))
    sleeps = []
    state = {"replies": [], "sent": [], "sleeps": sleeps}

    def post(url, json=None, timeout=None, headers=None):
        state["sent"].append({"url": url, "json": json, "timeout": timeout, "headers": headers})
        reply = state["replies"].pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(gemini_client.requests, "post", post)
    return state


def test_returns_the_model_text_and_sends_the_key_only_in_a_header(api):
    api["replies"] = [answer("  Velocity is speed in a direction (page 2).  ")]
    assert call_model("What is velocity?") == "Velocity is speed in a direction (page 2)."
    sent = api["sent"][0]
    assert sent["url"].endswith("/models/gemini-test-flash:generateContent")
    assert KEY not in sent["url"], "the key never goes in the URL (it would end up in logs)"
    assert sent["headers"]["x-goog-api-key"] == KEY
    assert sent["json"]["contents"][0]["parts"][0]["text"] == "What is velocity?"


def test_json_mode_token_limit_timeout_and_stop_words_are_sent(api):
    api["replies"] = [answer('{"ok": true}')]
    call_model("hi", json_mode=True, max_tokens=50, read_timeout=300, stop=list("abcdefg"))
    generation = api["sent"][0]["json"]["generationConfig"]
    assert generation["responseMimeType"] == "application/json"
    assert generation["maxOutputTokens"] == 50
    assert generation["stopSequences"] == list("abcde"), "Gemini accepts at most 5"
    assert api["sent"][0]["timeout"][1] == 300


def test_missing_key_fails_without_calling_google(api, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    with pytest.raises(AIError) as info:
        call_model("hi")
    assert info.value.status_code == 503 and "GEMINI_API_KEY" in info.value.message
    assert api["sent"] == []


def test_invalid_key_is_reported_clearly_and_not_retried(api):
    api["replies"] = [error(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.",
                            [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}])]
    with pytest.raises(AIError) as info:
        call_model("hi")
    assert "API key is invalid" in info.value.message
    assert KEY not in info.value.message
    assert len(api["sent"]) == 1


def test_daily_quota_exhausted_shows_the_message_and_stops_further_requests(api):
    api["replies"] = [quota_error("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "3600s")]
    with pytest.raises(AIError) as info:
        call_model("hi")
    assert info.value.message == QUOTA_MESSAGE
    assert info.value.status_code == 429
    # The next call is refused locally: nothing more is sent to Google.
    with pytest.raises(AIError) as info:
        call_model("hi again")
    assert info.value.message == QUOTA_MESSAGE
    assert len(api["sent"]) == 1
    assert api["sleeps"] == [], "no waiting and retrying on an exhausted daily quota"


def test_per_minute_limit_waits_as_asked_and_retries_once(api):
    api["replies"] = [quota_error("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "12s"), answer("ok")]
    assert call_model("hi") == "ok"
    assert 12 in api["sleeps"]
    assert len(api["sent"]) == 2


def test_per_minute_limit_twice_in_a_row_gives_up(api):
    minute = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
    api["replies"] = [quota_error(minute, "5s"), quota_error(minute, "5s")]
    with pytest.raises(AIError) as info:
        call_model("hi")
    assert info.value.message == QUOTA_MESSAGE
    assert len(api["sent"]) == 2


def test_server_errors_and_network_failures_are_retried_with_a_limit(api):
    api["replies"] = [error(503, "UNAVAILABLE"), requests.exceptions.ConnectionError(), answer("ok")]
    assert call_model("hi") == "ok"
    assert len(api["sent"]) == 3

    api["replies"] = [requests.exceptions.ConnectionError()] * 3
    with pytest.raises(AIError) as info:
        call_model("hi")
    assert info.value.status_code == 503 and "internet" in info.value.message
    assert len(api["sent"]) == 3 + 1 + config.GEMINI_MAX_RETRIES


def test_timeouts_become_504(api, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MAX_RETRIES", 0)
    api["replies"] = [requests.exceptions.ReadTimeout()]
    with pytest.raises(AIError) as info:
        call_model("hi")
    assert info.value.status_code == 504


def test_unknown_model_is_reported_without_switching_to_another(api):
    api["replies"] = [error(404, "NOT_FOUND", "models/gemini-test-flash is not found")]
    with pytest.raises(AIError) as info:
        call_model("hi")
    assert "gemini-test-flash" in info.value.message
    assert len(api["sent"]) == 1, "no fallback model is tried"


def test_model_without_thinking_settings_is_retried_without_them(api):
    api["replies"] = [error(400, "INVALID_ARGUMENT", "Request contains an invalid argument."), answer("ok")]
    assert call_model("hi") == "ok"
    assert "thinkingConfig" in api["sent"][0]["json"]["generationConfig"]
    assert "thinkingConfig" not in api["sent"][1]["json"]["generationConfig"]
    api["replies"] = [answer("again")]
    call_model("hi")
    assert "thinkingConfig" not in api["sent"][2]["json"]["generationConfig"], "remembered for later requests"


def test_a_bad_request_without_thinking_settings_is_not_repeated(api, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_THINKING_LEVEL", "")
    api["replies"] = [error(400, "INVALID_ARGUMENT", "Request contains an invalid argument.")]
    with pytest.raises(AIError) as info:
        call_model("hi")
    assert info.value.status_code == 502 and len(api["sent"]) == 1


def test_blocked_and_empty_answers_are_errors_not_text(api):
    api["replies"] = [Reply(200, {"promptFeedback": {"blockReason": "SAFETY"}})]
    with pytest.raises(AIError):
        call_model("hi")
    api["replies"] = [Reply(200, {"candidates": [{"content": {"parts": []}, "finishReason": "SAFETY"}]})]
    with pytest.raises(AIError):
        call_model("hi")
    api["replies"] = [answer("   ")]
    with pytest.raises(AIError):
        call_model("hi")


def test_thought_parts_are_not_part_of_the_answer(api):
    api["replies"] = [Reply(200, {"candidates": [{"content": {"parts": [
        {"text": "Let me think...", "thought": True}, {"text": "The answer."}]}}]})]
    assert call_model("hi") == "The answer."


def test_local_daily_cap(api, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_DAILY_REQUEST_LIMIT", 2)
    api["replies"] = [answer("1"), answer("2")]
    call_model("a"), call_model("b")
    with pytest.raises(AIError) as info:
        call_model("c")
    assert info.value.status_code == 429 and "GEMINI_DAILY_REQUEST_LIMIT" in info.value.message
    assert len(api["sent"]) == 2


def test_requests_are_paced_under_the_per_minute_limit(api, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_REQUESTS_PER_MINUTE", 2)
    clock = {"t": 1000.0}
    monkeypatch.setattr(gemini_client.time, "monotonic", lambda: clock["t"])

    def sleep(seconds):
        api["sleeps"].append(seconds)
        clock["t"] += seconds

    monkeypatch.setattr(gemini_client.time, "sleep", sleep)
    gemini_client.reset_limits()
    api["replies"] = [answer("1"), answer("2"), answer("3")]
    for prompt in "abc":
        call_model(prompt)
    assert len(api["sleeps"]) == 1 and api["sleeps"][0] > 59, "the third request waited for the minute to pass"


def test_quota_errors_reach_the_user_through_the_api(monkeypatch):
    """End to end through FastAPI: the exact free-tier message, HTTP 429."""
    from fastapi.testclient import TestClient

    import main
    import rag
    from pdf_factory import make_pdf

    def exhausted(*a, **k):
        raise AIError(QUOTA_MESSAGE, 429)

    monkeypatch.setattr(rag, "call_model", exhausted)
    with TestClient(main.app) as client:
        pdf = make_pdf(["Velocity is the rate of change of displacement with time. It has a direction."])
        doc = client.post("/upload-pdf?summarize=false", files={"file": ("a.pdf", pdf, "application/pdf")}).json()["document_id"]
        r = client.post("/ask", json={"document_id": doc, "question": "What is velocity?"})
        assert r.status_code == 429
        assert r.json()["detail"] == QUOTA_MESSAGE
        r = client.post(f"/documents/{doc}/summary")
        assert r.status_code == 429 and r.json()["detail"] == QUOTA_MESSAGE
