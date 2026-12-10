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


# ── Task routing and failover ──────────────────────────────────────────────

from litellm.exceptions import NotFoundError  # noqa: E402

from app.ml import llm_router as router_mod  # noqa: E402


def routed_cfg(**kw):
    return cfg(llm_models="qwen=groq/qwen,oss=groq/oss,gem=gemini/g25", gemini_api_key="gem-key",
               fast_models="qwen,gem,oss", smart_models="oss,gem,qwen", **kw)


@pytest.fixture(autouse=True)
def _clear_cooldowns():
    router_mod.reset_cooldowns()
    yield
    router_mod.reset_cooldowns()


def _fake_completion(behaviour):
    """behaviour: litellm model -> reply text or exception instance."""
    calls = []

    def fake(**kwargs):
        calls.append(kwargs["model"])
        outcome = behaviour[kwargs["model"]]
        if isinstance(outcome, Exception):
            raise outcome
        return reply(outcome)
    return fake, calls


def test_task_chains_follow_tiers_and_skip_unavailable():
    c = routed_cfg()
    assert c.task_chain("planner") == ["qwen", "gem", "oss"]
    assert c.task_chain("answer") == ["oss", "gem", "qwen"]
    # Without a Gemini key it drops out; unknown tasks use the smart tier.
    assert routed_cfg().model_copy(update={"gemini_api_key": None}).task_chain("whatever") == ["oss", "qwen"]


@pytest.mark.asyncio
async def test_routed_uses_first_model_in_chain():
    fake, calls = _fake_completion({"groq/oss": "smart answer"})
    with patch("app.ml.llm_router.completion", side_effect=fake):
        text, alias = await LLMRouter(routed_cfg()).acomplete_routed("answer", [{"role": "user", "content": "q"}])
    assert (text, alias, calls) == ("smart answer", "oss", ["groq/oss"])


@pytest.mark.asyncio
async def test_rate_limit_fails_over_and_cools_down():
    limited = RateLimitError("Rate limit reached. Please try again in 20s", llm_provider="groq", model="oss")
    fake, calls = _fake_completion({"groq/oss": limited, "gemini/g25": "from gemini"})
    router = LLMRouter(routed_cfg())
    with patch("app.ml.llm_router.completion", side_effect=fake):
        assert await router.acomplete_routed("answer", []) == ("from gemini", "gem")
        assert router_mod.cooling_down("oss")
        # Next call skips the cooling model entirely.
        assert await router.acomplete_routed("answer", []) == ("from gemini", "gem")
    assert calls == ["groq/oss", "gemini/g25", "gemini/g25"]


@pytest.mark.asyncio
async def test_retired_model_is_skipped():
    gone = NotFoundError("model_not_found", llm_provider="groq", model="qwen")
    fake, calls = _fake_completion({"groq/qwen": gone, "gemini/g25": "ok"})
    with patch("app.ml.llm_router.completion", side_effect=fake):
        assert await LLMRouter(routed_cfg()).acomplete_routed("planner", []) == ("ok", "gem")
    assert router_mod.cooling_down("qwen")


@pytest.mark.asyncio
async def test_override_goes_first_and_all_failing_raises():
    fake, calls = _fake_completion({"groq/qwen": "q"})
    with patch("app.ml.llm_router.completion", side_effect=fake):
        assert await LLMRouter(routed_cfg()).acomplete_routed("answer", [], override="qwen") == ("q", "qwen")

    boom = {m: RuntimeError("down") for m in ("groq/oss", "gemini/g25", "groq/qwen")}
    fake, _ = _fake_completion(boom)
    with patch("app.ml.llm_router.completion", side_effect=fake), pytest.raises(router_mod.AllModelsFailedError):
        await LLMRouter(routed_cfg()).acomplete_routed("answer", [])
