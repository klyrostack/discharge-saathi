"""Shared async HTTP JSON client helpers for Gemini and OpenAI-compatible AI providers."""

import json
import re
from typing import Any

import httpx

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def strip_json_fences(raw_text: str) -> str:
    """Strip optional markdown ```json fences around model output."""
    return re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        (raw_text or "").strip(),
        flags=re.IGNORECASE,
    ).strip()


def parse_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object cleanly after removing optional markdown code fences."""
    cleaned = strip_json_fences(raw_text)
    if not cleaned:
        raise ValueError("Empty LLM response")
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from LLM")
    return parsed


def extract_gemini_text(payload: dict[str, Any]) -> str:
    """Extract concatenated text parts from a Gemini generateContent response."""
    candidates = payload.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
    return "".join(str(part.get("text", "")) for part in parts).strip()


async def post_gemini_json(
    client: httpx.AsyncClient,
    *,
    api_key: str,
    model: str,
    parts: list[dict[str, Any]],
    timeout_s: float,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """Call Gemini generateContent with x-goog-api-key header and parse JSON output."""
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    response = await client.post(
        url,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        },
        json={
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
            },
        },
        timeout=httpx.Timeout(timeout_s),
    )
    response.raise_for_status()
    return parse_json_object(extract_gemini_text(response.json()))


async def post_openai_compat_json(
    client: httpx.AsyncClient,
    *,
    url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    timeout_s: float,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """Call Groq/OpenRouter OpenAI-compatible chat completions and parse JSON output."""
    response = await client.post(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": messages,
        },
        timeout=httpx.Timeout(timeout_s),
    )
    response.raise_for_status()
    data = response.json()
    choices = data.get("choices") or []
    content = (choices[0].get("message") or {}).get("content", "") if choices else ""
    return parse_json_object(str(content))
