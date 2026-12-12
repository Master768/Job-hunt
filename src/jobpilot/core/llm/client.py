"""Provider-agnostic LLM wrapper with OpenRouter validation, ordered fallback, and SQLite caching."""

import json
import logging
import re
import time
from typing import Protocol, TypeVar

import httpx
import litellm
from pydantic import BaseModel, ValidationError

from jobpilot.core.config import load_llm_config
from jobpilot.core.llm.cache import LLMCache

T = TypeVar("T", bound=BaseModel)

logger = logging.getLogger("jobpilot.core.llm")


class AllModelsFailedError(RuntimeError):
    """Raised when primary and all fallback LLM models fail; never falls back to non-LLM."""


class LLMClient(Protocol):
    """Protocol for structured-output LLM clients."""

    def complete_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
    ) -> T:
        """Return a validated Pydantic model instance for the given prompts."""
        ...


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _is_retryable_provider_error(exc: Exception) -> bool:
    """Return True for NotFoundError, 429 rate-limit, or 5xx provider errors."""
    name = type(exc).__name__
    if name in {
        "NotFoundError",
        "RateLimitError",
        "ServiceUnavailableError",
        "InternalServerError",
        "APIConnectionError",
        "Timeout",
    }:
        return True
    if "timeout" in name.lower():
        return True
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int) and (status_code in {404, 429} or status_code >= 500):
        return True
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in ("notfounderror", "404", "429", "rate limit", "timeout", "502", "503", "504", "500")
    )


def validate_openrouter_models(
    configured_models: list[str],
    models_url: str = "https://openrouter.ai/api/v1/models",
    timeout: float = 10.0,
) -> list[str]:
    """Verify configured openrouter/* slugs exist and support structured outputs."""
    openrouter_slugs = [
        m.removeprefix("openrouter/") for m in configured_models if m.startswith("openrouter/")
    ]
    if not openrouter_slugs:
        return configured_models

    resp = httpx.get(models_url, timeout=timeout)
    resp.raise_for_status()
    catalog = resp.json().get("data", [])

    structured_ids: list[str] = []
    all_ids: set[str] = set()
    for entry in catalog:
        mid = str(entry.get("id", ""))
        if not mid:
            continue
        all_ids.add(mid)
        params = entry.get("supported_parameters") or []
        if not params or "structured_outputs" in params or "response_format" in params:
            structured_ids.append(mid)

    structured_set = set(structured_ids)
    primary = openrouter_slugs[0]
    if primary not in all_ids or primary not in structured_set:
        alternatives = [f"openrouter/{m}" for m in structured_ids[:8]]
        raise RuntimeError(
            f"Configured OpenRouter model 'openrouter/{primary}' is unavailable or does not "
            f"support structured outputs. Available structured-output alternatives: {', '.join(alternatives)}"
        )
    return configured_models


class LiteLLMClient:
    """Provider-agnostic LLM client with ordered model fallback and SQLite caching."""

    def __init__(
        self,
        model: str | None = None,
        fallback_models: list[str] | None = None,
        cache: LLMCache | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        max_retries: int | None = None,
        validate_on_init: bool = False,
    ) -> None:
        cfg = load_llm_config()
        self.model = model or cfg.default_model
        self.fallback_models = (
            list(fallback_models) if fallback_models is not None else list(cfg.fallback_models)
        )
        self.cache = cache if cache is not None else LLMCache()
        self.temperature = cfg.temperature if temperature is None else temperature
        self.max_tokens = cfg.max_tokens if max_tokens is None else max_tokens
        self.max_retries = cfg.max_retries if max_retries is None else max_retries
        self.last_used_model: str = self.model
        self.call_logs: list[dict[str, object]] = []

        if validate_on_init:
            validate_openrouter_models(
                [self.model, *self.fallback_models],
                models_url=cfg.openrouter_models_url,
            )

    @property
    def last_call_trace(self) -> dict[str, object] | None:
        """Return the 5-field trace metadata from the most recent call_logs entry."""
        if not self.call_logs:
            return None
        entry = self.call_logs[-1]
        return {
            "model_used": entry.get("model_used", self.last_used_model),
            "finish_reason": entry.get("finish_reason"),
            "retries": entry.get("retries", 0),
            "cache_hit": entry.get("cache_hit", False),
            "latency_ms": entry.get("latency_ms", 0.0),
        }

    def _candidate_models(self) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for m in [self.model, *self.fallback_models]:
            if m and m not in seen:
                seen.add(m)
                ordered.append(m)
        return ordered

    def complete_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
    ) -> T:
        schema_name = response_model.__name__
        schema_json = json.dumps(response_model.model_json_schema())
        augmented_system = (
            f"{system_prompt}\n\n"
            f"Respond ONLY with valid JSON matching this JSON Schema:\n{schema_json}"
        )

        errors: list[str] = []
        total_retries = 0
        for candidate_model in self._candidate_models():
            cache_start = time.perf_counter()
            cache_key = LLMCache.make_key(candidate_model, schema_name, system_prompt, user_prompt)
            cached = self.cache.get(cache_key)
            if cached is not None:
                latency_ms = round((time.perf_counter() - cache_start) * 1000.0, 2)
                self.last_used_model = candidate_model
                cache_entry: dict[str, object] = {
                    "model": candidate_model,
                    "model_used": candidate_model,
                    "schema": schema_name,
                    "temperature": self.temperature,
                    "max_tokens": self.max_tokens,
                    "finish_reason": "cache_hit",
                    "retries": total_retries,
                    "parse_failures": 0,
                    "cache_hit": True,
                    "latency_ms": latency_ms,
                }
                self.call_logs.append(cache_entry)
                logger.info(
                    "llm_cache_hit model=%s schema=%s key=%s",
                    candidate_model,
                    schema_name,
                    cache_key[:12],
                )
                return response_model.model_validate_json(cached)

            model_retries = 0
            parse_failures = 0
            for attempt in range(self.max_retries + 1):
                attempt_start = time.perf_counter()
                try:
                    response = litellm.completion(
                        model=candidate_model,
                        temperature=self.temperature,
                        max_tokens=self.max_tokens,
                        messages=[
                            {"role": "system", "content": augmented_system},
                            {"role": "user", "content": user_prompt},
                        ],
                        response_format={"type": "json_object"},
                    )
                except Exception as exc:
                    if _is_retryable_provider_error(exc):
                        latency_ms = round((time.perf_counter() - attempt_start) * 1000.0, 2)
                        err_entry: dict[str, object] = {
                            "model": candidate_model,
                            "model_used": candidate_model,
                            "schema": schema_name,
                            "temperature": self.temperature,
                            "max_tokens": self.max_tokens,
                            "finish_reason": "error",
                            "retries": total_retries,
                            "parse_failures": parse_failures,
                            "cache_hit": False,
                            "latency_ms": latency_ms,
                            "error": str(exc),
                        }
                        self.call_logs.append(err_entry)
                        total_retries += 1
                        logger.warning(
                            "llm_provider_error model=%s schema=%s err=%s; trying next fallback",
                            candidate_model,
                            schema_name,
                            exc,
                        )
                        errors.append(f"{candidate_model}: {exc}")
                        break
                    raise

                latency_ms = round((time.perf_counter() - attempt_start) * 1000.0, 2)
                choice = response.choices[0]
                finish_reason = getattr(choice, "finish_reason", None)
                content = _strip_json_fences(choice.message.content or "{}")

                log_entry: dict[str, object] = {
                    "model": candidate_model,
                    "model_used": candidate_model,
                    "schema": schema_name,
                    "temperature": self.temperature,
                    "max_tokens": self.max_tokens,
                    "finish_reason": finish_reason,
                    "retries": total_retries,
                    "parse_failures": parse_failures,
                    "cache_hit": False,
                    "latency_ms": latency_ms,
                }
                self.call_logs.append(log_entry)
                logger.info("llm_call %s", json.dumps(log_entry))

                if finish_reason == "length":
                    total_retries += 1
                    logger.warning(
                        "llm_truncated model=%s schema=%s max_tokens=%s; trying next fallback",
                        candidate_model,
                        schema_name,
                        self.max_tokens,
                    )
                    errors.append(
                        f"{candidate_model}: output truncated (finish_reason='length', max_tokens={self.max_tokens})"
                    )
                    break

                try:
                    parsed = response_model.model_validate_json(content)
                    self.cache.set(cache_key, parsed.model_dump_json())
                    self.last_used_model = candidate_model
                    return parsed
                except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                    parse_failures += 1
                    model_retries += 1
                    total_retries += 1
                    logger.warning(
                        "llm_parse_failure model=%s schema=%s attempt=%d err=%s",
                        candidate_model,
                        schema_name,
                        attempt + 1,
                        exc,
                    )
                    if attempt == self.max_retries:
                        errors.append(f"{candidate_model}: parse failed after {model_retries} retries ({exc})")

        raise AllModelsFailedError(
            f"All configured models failed for {schema_name}: {'; '.join(errors)}"
        )
