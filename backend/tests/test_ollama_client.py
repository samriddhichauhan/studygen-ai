"""The Ollama client sends one request at a time and maps failures to clear errors."""
import threading
import time

import pytest
import requests

import ollama_client
from ollama_client import OllamaError, call_ollama


class FakeResponse:
    status_code = 200
    ok = True

    def json(self):
        return {"response": "ok"}


def test_calls_wait_in_studygen_not_in_ollama(monkeypatch):
    active, peak = 0, 0
    lock = threading.Lock()

    def slow_post(url, json, timeout):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return FakeResponse()

    monkeypatch.setattr(ollama_client.requests, "post", slow_post)
    threads = [threading.Thread(target=call_ollama, args=("hi",)) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak == 1, "only one request is ever with Ollama at a time"


def test_json_mode_token_limit_and_timeout_are_sent(monkeypatch):
    sent = {}

    def post(url, json, timeout):
        sent.update(json=json, timeout=timeout)
        return FakeResponse()

    monkeypatch.setattr(ollama_client.requests, "post", post)
    call_ollama("hi", json_mode=True, max_tokens=50, read_timeout=300)
    assert sent["json"]["format"] == "json"
    assert sent["json"]["options"]["num_predict"] == 50
    assert sent["timeout"][1] == 300


@pytest.mark.parametrize("exc, status", [
    (requests.exceptions.ConnectionError(), 503),
    (requests.exceptions.ReadTimeout(), 504),
])
def test_failures_become_clear_errors(monkeypatch, exc, status):
    def post(*args, **kwargs):
        raise exc

    monkeypatch.setattr(ollama_client.requests, "post", post)
    with pytest.raises(OllamaError) as info:
        call_ollama("hi")
    assert info.value.status_code == status
    # The slot is released after a failure, so later calls still run.
    monkeypatch.setattr(ollama_client.requests, "post", lambda *a, **k: FakeResponse())
    assert call_ollama("hi") == "ok"
