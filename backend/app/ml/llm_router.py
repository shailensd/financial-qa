"""
LLM router: one interface over every provider LiteLLM supports.

Models are addressed by alias (see LLM_MODELS in config). API providers are the
default for deployments; `ollama/...` models are available when ENABLE_OLLAMA=true.
"""

import asyncio
import logging
import re
import time
from typing import Any, Dict, List, Optional

import litellm
from litellm import completion
from litellm.exceptions import APIConnectionError, RateLimitError, ServiceUnavailableError, Timeout

from app.config import Settings, settings as app_settings


logger = logging.getLogger(__name__)
litellm.suppress_debug_info = True

_RETRYABLE = (Timeout, APIConnectionError, RateLimitError, ServiceUnavailableError)


class ModelUnavailableError(ValueError):
    pass


class LLMRouter:
    MAX_RETRIES = 3
    BASE_DELAY = 2.0

    def __init__(self, config: Optional[Settings] = None):
        self.config = config or app_settings
        if self.config is None:
            raise RuntimeError("Settings are not configured (is DATABASE_URL set?)")

    # ------------------------------------------------------------------
    def resolve(self, alias: str) -> str:
        registry = self.config.model_registry
        if alias not in registry:
            raise ModelUnavailableError(f"Unknown model '{alias}'. Configured: {list(registry)}")
        model = registry[alias]
        if not self.config.provider_available(model):
            raise ModelUnavailableError(
                f"Model '{alias}' ({model}) is not available: its API key is not set"
                + (" or ENABLE_OLLAMA is false" if model.startswith("ollama/") else "")
            )
        return model

    def _call_kwargs(self, model: str) -> Dict[str, Any]:
        provider = model.split("/", 1)[0]
        kwargs: Dict[str, Any] = {"timeout": self.config.llm_timeout_seconds}
        key = {
            "groq": self.config.groq_api_key,
            "gemini": self.config.gemini_api_key,
            "openai": self.config.openai_api_key,
            "anthropic": self.config.anthropic_api_key,
        }.get(provider)
        if key:
            kwargs["api_key"] = key
        if provider == "ollama":
            kwargs["api_base"] = self.config.ollama_base_url
        return kwargs

    # ------------------------------------------------------------------
    def complete(self, model: str, messages: List[Dict[str, str]], **kwargs) -> str:
        """Blocking completion with retries on transient errors. `model` is an alias."""
        litellm_model = self.resolve(model)
        call_kwargs = {"model": litellm_model, "messages": messages, **self._call_kwargs(litellm_model), **kwargs}

        for attempt in range(self.MAX_RETRIES + 1):
            try:
                response = completion(**call_kwargs)
                return response.choices[0].message.content or ""
            except _RETRYABLE as e:
                if attempt == self.MAX_RETRIES:
                    raise
                delay = self.BASE_DELAY * (2 ** attempt)
                if isinstance(e, RateLimitError):
                    match = re.search(r"try again in ([\d.]+)s", str(e))
                    if match:
                        delay = max(delay, float(match.group(1)) + 0.5)
                logger.warning(
                    f"LLM call to {litellm_model} failed (attempt {attempt + 1}/{self.MAX_RETRIES + 1}): "
                    f"{type(e).__name__}. Retrying in {delay:.1f}s"
                )
                time.sleep(delay)
        raise RuntimeError("unreachable")

    async def acomplete(self, model: str, messages: List[Dict[str, str]], **kwargs) -> str:
        """Non-blocking wrapper: runs the call in a worker thread."""
        return await asyncio.to_thread(self.complete, model, messages, **kwargs)

    def describe_models(self) -> List[Dict[str, Any]]:
        available = set(self.config.available_models)
        out = []
        for alias, model in self.config.model_registry.items():
            provider = model.split("/", 1)[0]
            out.append({
                "id": alias,
                "model": model,
                "provider": provider,
                "local": provider == "ollama",
                "available": alias in available,
                "default": alias == self.config.resolved_default_model,
            })
        return out
