"""Gemini API execution for approved Jarvis analysis tasks."""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request

from core import model_registry

DEFAULT_MODEL = model_registry.DEFAULT_MODELS["gemini"]
API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiError(RuntimeError):
    """Raised when Gemini execution cannot complete."""


class GeminiTimeoutError(GeminiError):
    """Raised when Gemini does not respond before the configured timeout."""


def _extract_text(response_data: dict) -> str:
    candidates = response_data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise GeminiError("Gemini response did not include any candidates.")

    content = candidates[0].get("content")
    if not isinstance(content, dict):
        raise GeminiError("Gemini response candidate did not include content.")

    parts = content.get("parts")
    if not isinstance(parts, list) or not parts:
        raise GeminiError("Gemini response content did not include text parts.")

    texts = []
    for part in parts:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            texts.append(part["text"])

    output = "\n".join(texts).strip()
    if not output:
        raise GeminiError("Gemini response did not include readable text.")

    return output


def run_gemini(
    task_packet: str, model: str = DEFAULT_MODEL, timeout: int = 180
) -> str:
    """Call Gemini with the task packet and return generated text."""
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise GeminiError("GOOGLE_API_KEY is not set. Gemini was not called.")

    encoded_model = urllib.parse.quote(model, safe="")
    url = f"{API_BASE_URL}/{encoded_model}:generateContent"
    payload = json.dumps(
        {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": task_packet}],
                }
            ]
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise GeminiError(
            f"Gemini HTTP error {exc.code}: {error_body or exc.reason}"
        ) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise GeminiTimeoutError(
                f"Timed out waiting for Gemini API after {timeout} seconds."
            ) from exc
        raise GeminiError(f"Could not reach Gemini API: {exc.reason}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise GeminiTimeoutError(
            f"Timed out waiting for Gemini API after {timeout} seconds."
        ) from exc

    try:
        response_data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise GeminiError(f"Gemini returned malformed JSON: {body}") from exc

    return _extract_text(response_data)
