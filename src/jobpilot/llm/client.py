"""Provider-agnostic LLM wrapper with structured logging, retry, and SQLite caching."""

import json
import logging
import os
import re
from typing import Protocol, TypeVar

import litellm
from pydantic import BaseModel, ValidationError

from jobpilot.llm.cache import LLMCache

T = TypeVar("T", bound=BaseModel)

logger = logging.getLogger("jobpilot.llm")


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


class LiteLLMClient:
    """Provider-agnostic LLM client backed by LiteLLM and SQLite caching."""

    def __init__(
        self,
        model: str | None = None,
        cache: LLMCache | None = None,
        temperature: float = 0.0,
        max_tokens: int = 2048,
        max_retries: int = 2,
    ) -> None:
        self.model = model or os.getenv("JOBPILOT_LLM_MODEL", "openai/gpt-4o-mini")
        self.cache = cache if cache is not None else LLMCache()
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.max_retries = max_retries
        self.call_logs: list[dict[str, object]] = []

    def complete_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
    ) -> T:
        schema_name = response_model.__name__
        cache_key = LLMCache.make_key(self.model, schema_name, system_prompt, user_prompt)
        cached = self.cache.get(cache_key)
        if cached is not None:
            logger.info(
                "llm_cache_hit model=%s schema=%s key=%s",
                self.model,
                schema_name,
                cache_key[:12],
            )
            return response_model.model_validate_json(cached)

        schema_json = json.dumps(response_model.model_json_schema())
        augmented_system = (
            f"{system_prompt}\n\n"
            f"Respond ONLY with valid JSON matching this JSON Schema:\n{schema_json}"
        )

        retries = 0
        parse_failures = 0
        last_exc: Exception | None = None

        for attempt in range(self.max_retries + 1):
            response = litellm.completion(
                model=self.model,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                messages=[
                    {"role": "system", "content": augmented_system},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
            )
            choice = response.choices[0]
            finish_reason = getattr(choice, "finish_reason", None)
            content = _strip_json_fences(choice.message.content or "{}")

            log_entry = {
                "model": self.model,
                "schema": schema_name,
                "temperature": self.temperature,
                "max_tokens": self.max_tokens,
                "finish_reason": finish_reason,
                "retries": retries,
                "parse_failures": parse_failures,
            }
            self.call_logs.append(log_entry)
            logger.info("llm_call %s", json.dumps(log_entry))

            if finish_reason == "length":
                raise RuntimeError(
                    f"LLM output truncated (finish_reason='length') for model={self.model}, "
                    f"schema={schema_name}, max_tokens={self.max_tokens}"
                )

            try:
                parsed = response_model.model_validate_json(content)
                self.cache.set(cache_key, parsed.model_dump_json())
                return parsed
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                parse_failures += 1
                retries += 1
                last_exc = exc
                logger.warning(
                    "llm_parse_failure model=%s schema=%s attempt=%d err=%s",
                    self.model,
                    schema_name,
                    attempt + 1,
                    exc,
                )

        raise RuntimeError(
            f"Failed to parse {schema_name} from {self.model} after {retries} retries: {last_exc}"
        )
