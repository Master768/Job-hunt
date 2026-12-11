"""Provider-agnostic LLM wrapper using LiteLLM with structured Pydantic outputs and caching."""

import json
import os
from typing import Protocol, TypeVar

import litellm
from pydantic import BaseModel

from jobpilot.llm.cache import LLMCache

T = TypeVar("T", bound=BaseModel)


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


class LiteLLMClient:
    """Provider-agnostic LLM client backed by LiteLLM and SQLite caching."""

    def __init__(
        self,
        model: str | None = None,
        cache: LLMCache | None = None,
        temperature: float = 0.0,
    ) -> None:
        self.model = model or os.getenv("JOBPILOT_LLM_MODEL", "openai/gpt-4o-mini")
        self.cache = cache if cache is not None else LLMCache()
        self.temperature = temperature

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
            return response_model.model_validate_json(cached)

        schema_json = json.dumps(response_model.model_json_schema())
        augmented_system = (
            f"{system_prompt}\n\n"
            f"Respond ONLY with valid JSON matching this JSON Schema:\n{schema_json}"
        )

        response = litellm.completion(
            model=self.model,
            temperature=self.temperature,
            messages=[
                {"role": "system", "content": augmented_system},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or "{}"
        parsed = response_model.model_validate_json(content)
        self.cache.set(cache_key, parsed.model_dump_json())
        return parsed
