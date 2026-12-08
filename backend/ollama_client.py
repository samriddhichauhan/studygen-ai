"""Thin client for the local Ollama server."""
import logging
import threading

import requests

import config

logger = logging.getLogger("studygen")

# Model calls wait here, in StudyGen, rather than in Ollama's own queue, so the
# read timeout measures generation only. Otherwise a quiz requested while the
# summary is being written could time out before the model even starts on it.
# It also lets a chat question run between the calls of a long quiz.
_slots = threading.BoundedSemaphore(max(1, config.OLLAMA_MAX_CONCURRENT))


class OllamaError(Exception):
    """The AI model could not produce a response.

    Carries the HTTP status the API should answer with, so callers never
    mistake an error message for model output.
    """

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def call_ollama(
    prompt: str,
    stop: list[str] | None = None,
    temperature: float = 0.2,
    json_mode: bool = False,
    max_tokens: int | None = None,
    read_timeout: float | None = None,
) -> str:
    """Generate a completion. json_mode makes Ollama return valid JSON only;
    max_tokens caps the length of the output; read_timeout overrides
    OLLAMA_READ_TIMEOUT for calls known to produce long outputs."""
    # Low temperature keeps answers close to the supplied text.
    options = {"temperature": temperature}
    if stop:
        options["stop"] = stop
    if max_tokens:
        options["num_predict"] = max_tokens
    body = {
        "model": config.OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": options,
    }
    if json_mode:
        body["format"] = "json"
    try:
        with _slots:
            response = requests.post(
                f"{config.OLLAMA_URL}/api/generate",
                json=body,
                timeout=(config.OLLAMA_CONNECT_TIMEOUT, read_timeout or config.OLLAMA_READ_TIMEOUT),
            )
    except requests.exceptions.ConnectionError:
        raise OllamaError(
            "The AI service (Ollama) is not reachable. "
            "Start it with 'ollama serve' and try again.",
            503,
        )
    except requests.exceptions.Timeout:
        raise OllamaError("The AI model took too long to respond. Please try again.", 504)
    except requests.exceptions.RequestException as exc:
        logger.exception("Unexpected error calling Ollama")
        raise OllamaError(f"Could not contact the AI service: {exc}", 502)

    if response.status_code == 404:
        raise OllamaError(
            f"The AI model '{config.OLLAMA_MODEL}' is not installed. "
            f"Run 'ollama pull {config.OLLAMA_MODEL}'.",
            503,
        )
    if not response.ok:
        raise OllamaError(f"The AI service returned an error (HTTP {response.status_code}).", 502)

    try:
        data = response.json()
    except ValueError:
        raise OllamaError("The AI service sent an invalid response.", 502)

    if data.get("error"):
        raise OllamaError(f"The AI service reported an error: {data['error']}", 502)

    text = (data.get("response") or "").strip()
    if not text:
        raise OllamaError("The AI model returned an empty response. Please try again.", 502)
    return text
