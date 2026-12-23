"""Injectable LLM interfaces (`LLMClient`, `GeminiAdapter`, `FakeLLM`) and citation checks.

IMPORTANT:
- This module does NOT instantiate a global Gemini client.
- Callers must inject an `LLMClient` instance (e.g. Relay's shared client,
  a configured `GeminiAdapter`, or `FakeLLM` in tests).
- No API keys or model names are hardcoded.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable, Iterable
from typing import Any, Protocol, TypeVar, runtime_checkable

import httpx
from pydantic import BaseModel, ValidationError

from .redaction import redact_string, redact_value
from .schemas import LLMUsageRecord

TModel = TypeVar("TModel", bound=BaseModel)


@runtime_checkable
class LLMClient(Protocol):
    """Protocol matching the shared Relay structured generation interface."""

    def generate_structured(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        ...


def compute_prompt_hash(prompt: str) -> str:
    """Return a stable SHA-256 hash of a prompt (for run manifest / audit)."""
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from model output, stripping optional code fences."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("LLM structured response must be a JSON object.")
    return parsed


def validate_evidence_ids(
    cited_ids: Iterable[str],
    valid_evidence_ids: set[str],
) -> tuple[list[str], list[str]]:
    """Separate valid cited evidence IDs from fabricated/unknown IDs."""
    valid: list[str] = []
    invalid: list[str] = []
    seen_valid: set[str] = set()
    seen_invalid: set[str] = set()
    for eid in cited_ids:
        if eid in valid_evidence_ids:
            if eid not in seen_valid:
                valid.append(eid)
                seen_valid.add(eid)
        else:
            if eid not in seen_invalid:
                invalid.append(eid)
                seen_invalid.add(eid)
    return valid, invalid


class GeminiAdapter:
    """Injected Gemini REST adapter using already-installed `httpx`.

    Reads `GEMINI_API_KEY` and `GEMINI_MODEL` only when explicitly passed or
    via `GeminiAdapter.from_env()` — never creates a module-level singleton.
    Uses `temperature=0` by default and returns structured JSON.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        temperature: float = 0.0,
        timeout_seconds: float = 20.0,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("GeminiAdapter requires a non-empty api_key.")
        if not model:
            raise ValueError("GeminiAdapter requires a non-empty model name.")
        self.provider = "gemini"
        self._api_key = api_key
        self.model = model
        self.temperature = temperature
        self.timeout_seconds = timeout_seconds
        self.base_url = base_url.rstrip("/")
        self._http_client = http_client
        self.usage_records: list[LLMUsageRecord] = []
        self.last_usage: dict[str, Any] = {}

    @classmethod
    def from_env(
        cls,
        *,
        temperature: float = 0.0,
        timeout_seconds: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> GeminiAdapter:
        """Create an adapter using `GEMINI_API_KEY` and `GEMINI_MODEL` from env."""
        api_key = (os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip())
        model = os.getenv("GEMINI_MODEL", "").strip()
        if not api_key or not model:
            raise ValueError(
                "GEMINI_MODEL and either GOOGLE_API_KEY or GEMINI_API_KEY must be set to initialize GeminiAdapter."
            )
        return cls(
            api_key=api_key,
            model=model,
            temperature=temperature,
            timeout_seconds=timeout_seconds,
            http_client=http_client,
        )

    def generate_structured(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Call Gemini's generateContent endpoint expecting JSON matching `schema`."""
        safe_prompt = redact_string(prompt, mask_pii=True)
        url = f"{self.base_url}/models/{self.model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": safe_prompt}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "responseMimeType": "application/json",
                "maxOutputTokens": 1536,
                "responseSchema": schema,
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        start = time.perf_counter()
        if self._http_client is not None:
            response = self._http_client.post(
                url,
                headers=headers,
                json=payload,
                timeout=self.timeout_seconds,
            )
        else:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(url, headers=headers, json=payload)

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        response.raise_for_status()
        body = response.json()

        usage_meta = body.get("usageMetadata", {}) or {}
        input_tokens = usage_meta.get("promptTokenCount")
        output_tokens = usage_meta.get("candidatesTokenCount")
        self.last_usage = {
            "provider": self.provider,
            "model": body.get("modelVersion", self.model),
            "temperature": self.temperature,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": usage_meta.get("totalTokenCount"),
            "duration_ms": round(elapsed_ms, 2),
        }

        candidates = body.get("candidates") or []
        if not candidates:
            raise ValueError("Gemini returned no candidates.")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        if not text.strip():
            raise ValueError("Gemini returned empty response text.")
        return _extract_json_object(text)


class FakeLLM:
    """Deterministic offline LLM double for unit tests (requires no API key)."""

    def __init__(
        self,
        responses: list[Any] | None = None,
        *,
        responder: Callable[[str, dict[str, Any], int], Any] | None = None,
        model: str = "fake-gemini-offline",
        temperature: float = 0.0,
    ) -> None:
        self.provider = "fake"
        self.model = model
        self.temperature = temperature
        self._responses = list(responses or [])
        self._responder = responder
        self.calls: list[dict[str, Any]] = []
        self.last_usage: dict[str, Any] = {}

    def generate_structured(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        call_index = len(self.calls)
        self.calls.append(
            {
                "index": call_index,
                "prompt": prompt,
                "prompt_sha256": compute_prompt_hash(prompt),
                "schema": schema,
            }
        )
        self.last_usage = {
            "provider": self.provider,
            "model": self.model,
            "temperature": self.temperature,
            "input_tokens": max(1, len(prompt) // 4),
            "output_tokens": 64,
            "duration_ms": 0.1,
        }

        if self._responder is not None:
            raw = self._responder(prompt, schema, call_index)
        elif call_index < len(self._responses):
            raw = self._responses[call_index]
        elif self._responses:
            raw = self._responses[-1]
        else:
            raw = {}

        if isinstance(raw, Exception):
            raise raw
        if isinstance(raw, str):
            return _extract_json_object(raw)
        if not isinstance(raw, dict):
            raise ValueError(f"FakeLLM expected dict or JSON string, got {type(raw).__name__}.")
        return raw


def call_structured_with_retry(
    client: LLMClient,
    *,
    prompt: str,
    model_cls: type[TModel],
    purpose: str,
    prompt_template_id: str,
    max_retries: int = 1,
) -> tuple[TModel | None, LLMUsageRecord]:
    """Invoke an injected `LLMClient`, validate against Pydantic, allow 1 retry.

    Always records prompt hash, parameters, provider/model version, retries,
    token counts (when available), and duration. Redacts error messages.
    """
    schema = model_cls.model_json_schema()
    prompt_hash = compute_prompt_hash(prompt)
    provider = getattr(client, "provider", type(client).__name__)
    model_name = getattr(client, "model", "unknown")
    temperature = getattr(client, "temperature", 0.0)

    total_start = time.perf_counter()
    attempts = 0
    last_error: str | None = None
    total_input_tokens = 0
    total_output_tokens = 0
    has_token_counts = False

    current_prompt = prompt
    for attempt in range(max_retries + 1):
        attempts += 1
        try:
            raw = client.generate_structured(current_prompt, schema)
            usage = getattr(client, "last_usage", {}) or {}
            if usage.get("model"):
                model_name = str(usage["model"])
            if usage.get("input_tokens") is not None:
                total_input_tokens += int(usage["input_tokens"])
                has_token_counts = True
            if usage.get("output_tokens") is not None:
                total_output_tokens += int(usage["output_tokens"])
                has_token_counts = True

            validated = model_cls.model_validate(raw)
            duration_ms = round((time.perf_counter() - total_start) * 1000.0, 2)
            return validated, LLMUsageRecord(
                provider=provider,
                model=model_name,
                purpose=purpose,
                prompt_template_id=prompt_template_id,
                prompt_sha256=prompt_hash,
                parameters=redact_value({"temperature": temperature, "max_retries": max_retries}),
                calls=attempts,
                retries=attempt,
                input_tokens=total_input_tokens if has_token_counts else None,
                output_tokens=total_output_tokens if has_token_counts else None,
                duration_ms=duration_ms,
                status="ok",
            )
        except (ValidationError, ValueError, json.JSONDecodeError, httpx.HTTPError) as exc:
            last_error = redact_string(str(exc), mask_pii=True)
            usage = getattr(client, "last_usage", {}) or {}
            if usage.get("input_tokens") is not None:
                total_input_tokens += int(usage["input_tokens"])
                has_token_counts = True
            if usage.get("output_tokens") is not None:
                total_output_tokens += int(usage["output_tokens"])
                has_token_counts = True
            if attempt < max_retries:
                current_prompt = (
                    f"{prompt}\n\n"
                    "PREVIOUS_OUTPUT_ERROR: Your prior response did not match the required JSON schema. "
                    f"Error summary: {last_error[:300]}\n"
                    "Return ONLY a valid JSON object strictly matching the schema."
                )

    duration_ms = round((time.perf_counter() - total_start) * 1000.0, 2)
    return None, LLMUsageRecord(
        provider=provider,
        model=model_name,
        purpose=purpose,
        prompt_template_id=prompt_template_id,
        prompt_sha256=prompt_hash,
        parameters=redact_value({"temperature": temperature, "max_retries": max_retries}),
        calls=attempts,
        retries=max(0, attempts - 1),
        input_tokens=total_input_tokens if has_token_counts else None,
        output_tokens=total_output_tokens if has_token_counts else None,
        duration_ms=duration_ms,
        status="error",
        error=last_error,
    )
