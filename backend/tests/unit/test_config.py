import pytest

from app.config import Settings


def make(**overrides):
    base = dict(
        database_url="sqlite+aiosqlite:///:memory:",
        llm_models="a=groq/m1,b=gemini/m2,c=ollama/m3,d=openai/m4",
        groq_api_key=None, gemini_api_key=None, openai_api_key=None, anthropic_api_key=None,
        enable_ollama=False, default_model=None,
    )
    base.update(overrides)
    return Settings(_env_file=None, **base)


def test_registry_parsing_keeps_order_and_ignores_garbage():
    s = make(llm_models=" x = groq/one , junk, y=gemini/two,=bad")
    assert s.model_registry == {"x": "groq/one", "y": "gemini/two"}


def test_models_available_only_with_keys():
    assert make().available_models == []
    s = make(groq_api_key="k")
    assert s.available_models == ["a"]
    assert s.resolved_default_model == "a"


def test_ollama_requires_flag():
    assert "c" not in make().available_models
    assert "c" in make(enable_ollama=True).available_models


def test_default_model_falls_back_when_unavailable():
    s = make(gemini_api_key="k", default_model="a")  # 'a' (groq) has no key
    assert s.resolved_default_model == "b"
    s = make(gemini_api_key="k", groq_api_key="k", default_model="b")
    assert s.resolved_default_model == "b"


def test_database_url_required():
    with pytest.raises(Exception):
        make(database_url="  ")


def test_cors_origin_list():
    assert make(cors_origins="http://a, http://b ,").cors_origin_list == ["http://a", "http://b"]
