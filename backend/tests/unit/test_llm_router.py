from types import SimpleNamespace
from unittest.mock import patch

import pytest
from litellm.exceptions import AuthenticationError, RateLimitError

from app.config import Settings
from app.ml.llm_router import LLMRouter, ModelUnavailableError


def cfg(**kw):
    base = dict(database_url="sqlite://", llm_models="fast=groq/m1,local=ollama/llama3,gpt=openai/m2",
                groq_api_key="gk", gemini_api_key=None, openai_api_key=None, anthropic_api_key=None,
                enable_ollama=False, ollama_base_url="http://ollama:11434")
    base.update(kw)
    return Settings(_env_file=None, **base)


def reply(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


def test_resolve_and_unavailable_models():
    router = LLMRouter(cfg())
    assert router.resolve("fast") == "groq/m1"
    with pytest.raises(ModelUnavailableError, match="API key"):
        router.resolve("gpt")
    with pytest.raises(ModelUnavailableError, match="ENABLE_OLLAMA"):
        router.resolve("local")
    with pytest.raises(ModelUnavailableError, match="Unknown"):
        router.resolve("nope")


def test_passes_provider_key_and_ollama_base():
    router = LLMRouter(cfg(enable_ollama=True))
    with patch("app.ml.llm_router.completion", return_value=reply("hi")) as mock:
        assert router.complete("fast", [{"role": "user", "content": "x"}], temperature=0) == "hi"
        assert mock.call_args.kwargs["api_key"] == "gk"
        assert mock.call_args.kwargs["model"] == "groq/m1"
        router.complete("local", [{"role": "user", "content": "x"}])
        assert mock.call_args.kwargs["api_base"] == "http://ollama:11434"
        assert "api_key" not in mock.call_args.kwargs


def test_retries_rate_limits_then_succeeds():
    router = LLMRouter(cfg())
    err = RateLimitError("Please try again in 1.5s", llm_provider="groq", model="m1")
    with patch("app.ml.llm_router.completion", side_effect=[err, reply("ok")]) as mock, \
         patch("app.ml.llm_router.time.sleep") as sleep:
        assert router.complete("fast", []) == "ok"
    assert mock.call_count == 2
    assert sleep.call_args.args[0] >= 2.0


def test_non_retryable_errors_raise_immediately():
    router = LLMRouter(cfg())
    err = AuthenticationError("bad key", llm_provider="groq", model="m1")
    with patch("app.ml.llm_router.completion", side_effect=err) as mock:
        with pytest.raises(AuthenticationError):
            router.complete("fast", [])
    assert mock.call_count == 1


@pytest.mark.asyncio
async def test_acomplete_runs_in_thread():
    router = LLMRouter(cfg())
    with patch("app.ml.llm_router.completion", return_value=reply("async")):
        assert await router.acomplete("fast", []) == "async"


def test_describe_models():
    models = {m["id"]: m for m in LLMRouter(cfg()).describe_models()}
    assert models["fast"]["available"] and models["fast"]["default"]
    assert not models["local"]["available"] and models["local"]["local"]
