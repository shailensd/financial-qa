"""
LLM router: one interface over every provider LiteLLM supports.

Models are addressed by alias (see LLM_MODELS in config). API providers are the
default for deployments; `ollama/...` models are available when ENABLE_OLLAMA=true.

Most callers use `acomplete_routed(task, ...)`: the task picks a fallback chain
(config.task_chain), and the router moves down the chain when a model is rate
limited, retired or down. Rate-limited models sit out a cooldown so later calls
don't wait on them.
"""

import asyncio
import logging
import re
import time
import threading
from typing import Any, Dict, List, Optional, Tuple

import litellm
from litellm import completion
from litellm.exceptions import (
    APIConnectionError,
    AuthenticationError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    ServiceUnavailableError,
    Timeout,
)

from app.config import Settings, settings as app_settings


logger = logging.getLogger(__name__)
litellm.suppress_debug_info = True

_RETRYABLE = (Timeout, APIConnectionError, RateLimitError, ServiceUnavailableError)


class ModelUnavailableError(ValueError):
    pass


class AllModelsFailedError(RuntimeError):
    pass


# alias -> monotonic time until which the model is skipped (shared by all routers in the process)
_COOLDOWN: Dict[str, float] = {}
_COOLDOWN_LOCK = threading.Lock()
RATE_LIMIT_COOLDOWN_S = 60.0
BROKEN_MODEL_COOLDOWN_S = 3600.0   # retired model, bad key: don't retry for an hour


def _retry_after(error: Exception) -> Optional[float]:
    match = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", str(error))
    if not match:
        return None
    return float(match.group(1) or 0) * 60 + float(match.group(2))


def cooling_down(alias: str) -> bool:
    with _COOLDOWN_LOCK:
        return _COOLDOWN.get(alias, 0.0) > time.monotonic()


def _cool(alias: str, seconds: float) -> None:
    with _COOLDOWN_LOCK:
        _COOLDOWN[alias] = time.monotonic() + seconds


def reset_cooldowns() -> None:
    with _COOLDOWN_LOCK:
        _COOLDOWN.clear()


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

    # ------------------------------------------------------------------
    def chain(self, task: str, override: Optional[str] = None) -> List[str]:
        chain = self.config.task_chain(task)
        if override:
            self.resolve(override)  # raises ModelUnavailableError if unusable
            chain = [override] + [a for a in chain if a != override]
        return chain

    def _complete_once(self, alias: str, messages: List[Dict[str, str]], **kwargs) -> str:
        """One attempt (plus one quick retry for network blips); errors propagate for failover."""
        litellm_model = self.resolve(alias)
        call_kwargs = {"model": litellm_model, "messages": messages, **self._call_kwargs(litellm_model), **kwargs}
        try:
            return completion(**call_kwargs).choices[0].message.content or ""
        except (Timeout, APIConnectionError):
            time.sleep(1.0)
            return completion(**call_kwargs).choices[0].message.content or ""

    async def acomplete_routed(
        self, task: str, messages: List[Dict[str, str]], *, override: Optional[str] = None, **kwargs
    ) -> Tuple[str, str]:
        """Complete `task` with the first model in its chain that works. Returns (text, alias used)."""
        chain = self.chain(task, override)
        if not chain:
            raise AllModelsFailedError("No LLM is available: set an API key (GROQ/GEMINI/OPENAI/ANTHROPIC)")

        # Models on cooldown go last instead of being dropped: better slow than failing.
        ordered = [a for a in chain if not cooling_down(a)] + [a for a in chain if cooling_down(a)]
        errors: List[str] = []
        rate_limited: List[str] = []
        for alias in ordered:
            try:
                text = await asyncio.to_thread(self._complete_once, alias, messages, **kwargs)
                if errors:
                    logger.info(f"[{task}] answered by {alias} after failover ({'; '.join(errors)})")
                return text, alias
            except RateLimitError as e:
                _cool(alias, min(max(_retry_after(e) or RATE_LIMIT_COOLDOWN_S, 5.0), 600.0))
                rate_limited.append(alias)
                errors.append(f"{alias}: rate limited")
            except (NotFoundError, AuthenticationError, PermissionDeniedError, ModelUnavailableError) as e:
                _cool(alias, BROKEN_MODEL_COOLDOWN_S)
                errors.append(f"{alias}: {type(e).__name__}")
                logger.error(f"[{task}] model {alias} is unusable, skipping it for an hour: {e}")
            except Exception as e:  # provider outage, context too long, bad request...
                errors.append(f"{alias}: {type(e).__name__}")
            logger.warning(f"[{task}] {errors[-1]}; trying next model")

        # Everything failed. If rate limits were the problem, wait and retry the best one.
        if rate_limited:
            alias = rate_limited[0]
            logger.warning(f"[{task}] all models failed or are rate limited; waiting on {alias}")
            return await self.acomplete(alias, messages, **kwargs), alias
        raise AllModelsFailedError(f"All models failed for {task}: " + "; ".join(errors))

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
