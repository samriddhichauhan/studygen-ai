"""The one place StudyGen talks to an AI model: Google's Gemini API (free tier).

- The API key is read from GEMINI_API_KEY (backend/.env) and sent only in a
  request header to Google, never in a URL, a log line or a response.
- One model (GEMINI_MODEL). There is no fallback to another model or provider.
- Requests are paced under the free tier's per-minute limit, and a local
  daily cap adds a safety net. When Google reports that the free quota is
  used up, no more requests are sent until the cooldown ends.
- Timeouts on every request; network and server errors are retried a few
  times with backoff. Quota and key errors are never retried blindly.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from collections import deque

import requests

import config

logger = logging.getLogger("studygen")

QUOTA_MESSAGE = "Gemini free-tier quota exceeded. Please try again later."
# Gemini accepts at most this many stop sequences.
_MAX_STOP_SEQUENCES = 5


class AIError(Exception):
    """The AI model could not produce a response.

    Carries the HTTP status the API should answer with, so callers never
    mistake an error message for model output.
    """

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class _Limits:
    """Per-minute pacing, a local daily cap, and the quota cooldown."""

    def __init__(self):
        self.lock = threading.Lock()
        self.recent: deque[float] = deque()   # monotonic times of the last minute's requests
        self.day = dt.date.today()
        self.today = 0
        self.blocked_until = 0.0              # monotonic time; 0 = not blocked

    def reset(self):
        with self.lock:
            self.recent.clear()
            self.day, self.today, self.blocked_until = dt.date.today(), 0, 0.0

    def acquire(self):
        """Wait for a free slot in the per-minute budget, or raise if blocked."""
        while True:
            with self.lock:
                now = time.monotonic()
                if now < self.blocked_until:
                    raise AIError(QUOTA_MESSAGE, 429)
                if dt.date.today() != self.day:
                    self.day, self.today = dt.date.today(), 0
                cap = config.GEMINI_DAILY_REQUEST_LIMIT
                if cap and self.today >= cap:
                    raise AIError(
                        f"StudyGen's daily limit of {cap} Gemini requests has been reached "
                        "(GEMINI_DAILY_REQUEST_LIMIT). Please try again tomorrow.",
                        429,
                    )
                while self.recent and now - self.recent[0] >= 60:
                    self.recent.popleft()
                per_minute = max(1, config.GEMINI_REQUESTS_PER_MINUTE)
                if len(self.recent) < per_minute:
                    self.recent.append(now)
                    self.today += 1
                    return
                wait = 60 - (now - self.recent[0]) + 0.05
            time.sleep(wait)

    def block(self, seconds: float):
        with self.lock:
            self.blocked_until = max(self.blocked_until, time.monotonic() + seconds)


_limits = _Limits()
# Set when the configured model rejects thinkingConfig, so it isn't sent again.
_thinking_unsupported = False


def reset_limits():
    """Forget pacing, the daily count and any quota block (used by tests)."""
    global _thinking_unsupported
    _limits.reset()
    _thinking_unsupported = False


def _seconds(delay: str | None) -> float | None:
    """'37s' / '1.5s' -> seconds."""
    if not delay:
        return None
    match = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(delay).strip())
    return float(match.group(1)) if match else None


def _error_info(response: requests.Response) -> tuple[str, str, list[dict]]:
    """(status, message, details) from Google's error body."""
    try:
        error = response.json().get("error") or {}
    except ValueError:
        return "", "", []
    return str(error.get("status") or ""), str(error.get("message") or ""), error.get("details") or []


def _quota_details(details: list[dict]) -> tuple[list[str], float | None]:
    """Quota ids that were exceeded, and Google's suggested retry delay."""
    quota_ids, delay = [], None
    for d in details:
        kind = str(d.get("@type", ""))
        if kind.endswith("QuotaFailure"):
            quota_ids += [str(v.get("quotaId", "")) for v in d.get("violations") or []]
        elif kind.endswith("RetryInfo"):
            delay = _seconds(d.get("retryDelay"))
    return quota_ids, delay


def _request_body(prompt, stop, temperature, json_mode, max_tokens) -> dict:
    generation = {"temperature": temperature}
    if max_tokens:
        generation["maxOutputTokens"] = int(max_tokens)
    if stop:
        generation["stopSequences"] = list(stop)[:_MAX_STOP_SEQUENCES]
    if json_mode:
        generation["responseMimeType"] = "application/json"
    if config.GEMINI_THINKING_LEVEL and not _thinking_unsupported:
        # Thinking tokens count against maxOutputTokens and add latency; these
        # tasks are reading tasks that don't need much.
        generation["thinkingConfig"] = {"thinkingLevel": config.GEMINI_THINKING_LEVEL}
    return {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": generation,
    }


def _text_from(data: dict) -> str:
    feedback = data.get("promptFeedback") or {}
    if feedback.get("blockReason"):
        raise AIError("Gemini declined to process this text. Try a different question or document.", 502)
    candidates = data.get("candidates") or []
    if not candidates:
        raise AIError("Gemini returned no answer. Please try again.", 502)
    candidate = candidates[0]
    parts = (candidate.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    reason = candidate.get("finishReason", "")
    if not text and reason in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
        raise AIError("Gemini declined to answer this request. Try rephrasing it.", 502)
    if not text:
        raise AIError("Gemini returned an empty response. Please try again.", 502)
    return text


def call_model(
    prompt: str,
    stop: list[str] | None = None,
    temperature: float = 0.2,
    json_mode: bool = False,
    max_tokens: int | None = None,
    read_timeout: float | None = None,
) -> str:
    """Generate text with Gemini. json_mode asks for a JSON-only reply;
    max_tokens caps the output; read_timeout overrides GEMINI_READ_TIMEOUT.

    Raises AIError with the HTTP status the StudyGen API should return.
    """
    global _thinking_unsupported
    if not config.GEMINI_API_KEY:
        raise AIError(
            "The Gemini API key is not set. Add GEMINI_API_KEY to backend/.env and restart the server.",
            503,
        )

    url = f"{config.GEMINI_API_URL}/models/{config.GEMINI_MODEL}:generateContent"
    timeout = (config.GEMINI_CONNECT_TIMEOUT, read_timeout or config.GEMINI_READ_TIMEOUT)
    retries_left = max(0, config.GEMINI_MAX_RETRIES)
    rate_retry_used = False
    attempt = 0

    while True:
        attempt += 1
        _limits.acquire()
        body = _request_body(prompt, stop, temperature, json_mode, max_tokens)
        try:
            response = requests.post(
                url, json=body, timeout=timeout,
                headers={"x-goog-api-key": config.GEMINI_API_KEY, "Content-Type": "application/json"},
            )
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            if retries_left > 0:
                retries_left -= 1
                logger.warning("Gemini request failed (%s); retrying", type(exc).__name__)
                time.sleep(min(2 ** attempt, 10))
                continue
            if isinstance(exc, requests.exceptions.Timeout):
                raise AIError("Gemini took too long to respond. Please try again.", 504)
            raise AIError("Could not reach the Gemini API. Check your internet connection and try again.", 503)
        except requests.exceptions.RequestException as exc:
            logger.error("Unexpected error calling Gemini: %s", type(exc).__name__)
            raise AIError("Could not contact the Gemini API. Please try again.", 502)

        if response.ok:
            try:
                data = response.json()
            except ValueError:
                raise AIError("The Gemini API sent an invalid response.", 502)
            return _text_from(data)

        status, message, details = _error_info(response)
        code = response.status_code
        reasons = {str(d.get("reason", "")) for d in details}

        if code == 429 or status == "RESOURCE_EXHAUSTED":
            quota_ids, delay = _quota_details(details)
            per_minute_only = bool(quota_ids) and all("PerMinute" in q for q in quota_ids)
            logger.warning("Gemini quota limit reached: %s (retry in %s s)", ", ".join(quota_ids) or "unspecified", delay)
            if per_minute_only and not rate_retry_used and (delay is None or delay <= 60):
                # A short per-minute limit: wait once, as Google asks, then try again.
                rate_retry_used = True
                time.sleep(delay if delay is not None else 30)
                continue
            # Stop sending requests: a minute for per-minute limits, otherwise
            # as long as Google says (or GEMINI_QUOTA_COOLDOWN).
            cooldown = 60 if per_minute_only else (delay or config.GEMINI_QUOTA_COOLDOWN)
            _limits.block(cooldown)
            raise AIError(QUOTA_MESSAGE, 429)

        if code == 400 and "thinkingConfig" in body["generationConfig"] and "API_KEY_INVALID" not in reasons:
            # Older models reject thinking settings (often with a generic
            # "invalid argument"): send the request once more without them.
            logger.warning("Gemini rejected the thinking settings (%s); sending without them", message[:120])
            _thinking_unsupported = True
            continue
        if "API_KEY_INVALID" in reasons or (code == 400 and "api key" in message.lower()):
            raise AIError("The Gemini API key is invalid. Check GEMINI_API_KEY in backend/.env.", 503)
        if code in (401, 403):
            raise AIError(
                "The Gemini API key is not allowed to use this model. Check GEMINI_API_KEY and GEMINI_MODEL in backend/.env.",
                503,
            )
        if code == 404:
            logger.error("Gemini model unavailable: %s", message[:300])
            raise AIError(
                f"The Gemini model '{config.GEMINI_MODEL}' is not available. Set GEMINI_MODEL in backend/.env "
                f"to a current free-tier Flash model. (Google: {message[:200]})",
                503,
            )
        if code >= 500 and retries_left > 0:
            retries_left -= 1
            logger.warning("Gemini server error %s; retrying", code)
            time.sleep(min(2 ** attempt, 10))
            continue
        if code >= 500:
            raise AIError("Gemini is temporarily unavailable. Please try again in a moment.", 503)
        logger.error("Gemini error %s %s: %s", code, status, message[:200])
        raise AIError(f"The Gemini API rejected the request ({status or code}).", 502)


def check_connection() -> dict:
    """Confirm the key and model work without spending generation quota:
    looks the model up in Google's model list. Raises AIError."""
    if not config.GEMINI_API_KEY:
        raise AIError("The Gemini API key is not set. Add GEMINI_API_KEY to backend/.env.", 503)
    try:
        response = requests.get(
            f"{config.GEMINI_API_URL}/models/{config.GEMINI_MODEL}",
            headers={"x-goog-api-key": config.GEMINI_API_KEY},
            timeout=(config.GEMINI_CONNECT_TIMEOUT, 30),
        )
    except requests.exceptions.RequestException:
        raise AIError("Could not reach the Gemini API. Check your internet connection.", 503)
    if response.status_code == 404:
        raise AIError(f"The Gemini model '{config.GEMINI_MODEL}' is not available.", 503)
    if not response.ok:
        status, message, details = _error_info(response)
        raise AIError(f"Gemini rejected the key or model ({status or response.status_code}).", 503)
    info = response.json()
    return {"model": info.get("name", ""), "display_name": info.get("displayName", ""),
            "input_token_limit": info.get("inputTokenLimit"), "output_token_limit": info.get("outputTokenLimit")}
