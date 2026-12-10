"""
Configuration management for FinDoc Intelligence.

All settings come from environment variables (or a `.env` file). Only
DATABASE_URL is strictly required; everything else has a working default.

LLMs
----
Models are exposed to the app under short aliases (e.g. "gpt-oss", "gemini") and
mapped to LiteLLM model strings, so any provider LiteLLM supports can be used:

    LLM_MODELS="gpt-oss=groq/openai/gpt-oss-120b,gemini=gemini/gemini-2.5-flash"

A model is only offered to users when its provider is usable: its API key is set
(GROQ_API_KEY, GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY, ...) or, for
`ollama/...` models, ENABLE_OLLAMA=true. That way the same image works in a cloud
deployment (API keys only) and on a laptop (local Ollama).

Users don't pick models. Each kind of LLM call (a "task") uses a tier, and each tier is
an ordered fallback chain of aliases:

    FAST_MODELS="qwen,gemini,gpt-oss"     # planning, news scoring, summaries
    SMART_MODELS="gpt-oss,gemini,qwen"    # calculations, answers, research briefs

If the first model is rate limited or down, the router moves to the next one. Any
available model missing from a chain is appended at the end, so the app keeps working
with whatever keys are set.
"""

import base64
from typing import Dict, List, Optional

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Which tier each kind of LLM call uses.
TASK_TIERS: Dict[str, str] = {
    "planner": "fast",        # choose tools; short JSON output, latency matters
    "calc": "smart",          # write arithmetic from figures in the passages
    "answer": "smart",        # grounded answer / research brief; quality matters most
    "news_scoring": "fast",   # batch sentiment JSON for headlines
    "news_summary": "fast",   # themes paragraph for the news panel
    "memory": "fast",         # compress conversation history
}

DEFAULT_LLM_MODELS = (
    "gpt-oss=groq/openai/gpt-oss-120b,"
    "qwen=groq/qwen/qwen3.8-27b,"
    "gemini=gemini/gemini-2.5-flash,"
    "gpt=openai/gpt-4o-mini,"
    "claude=anthropic/claude-haiku-5-5,"
    "local=ollama/llama3.1:8b"
)


def frontend_api_from_publishable_key(key: str) -> str:
    """`pk_test_<base64("example.clerk.accounts.dev$")>` -> `example.clerk.accounts.dev`."""
    try:
        prefix, env, encoded = key.strip().split("_", 2)
        if prefix != "pk" or env not in ("test", "live"):
            raise ValueError
        decoded = base64.b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
        if not decoded.endswith("$") or "." not in decoded:
            raise ValueError
        return decoded[:-1]
    except Exception:
        raise ValueError("CLERK_PUBLISHABLE_KEY is not a valid Clerk publishable key (pk_test_... or pk_live_...)")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore")

    # --- Database ---------------------------------------------------------
    database_url: str  # Required

    # --- Documents ----------------------------------------------------------
    chunk_size: int = 400            # words per chunk
    chunk_overlap: int = 80          # overlapping words between chunks
    max_upload_mb: int = 100
    retrieval_top_k: int = 8

    # --- Embeddings -------------------------------------------------------
    # "local/<sentence-transformers model>" runs on CPU inside the API process.
    # Anything else is passed to litellm.embedding (e.g. "gemini/text-embedding-004",
    # "openai/text-embedding-3-small"); set EMBEDDING_DIM to match.
    embedding_model: str = "local/all-MiniLM-L6-v2"
    embedding_dim: int = 384

    # --- LLMs ---------------------------------------------------------------
    llm_models: str = DEFAULT_LLM_MODELS
    fast_models: str = "qwen,gemini,gpt-oss"    # fallback chain for quick, high-volume tasks
    smart_models: str = "gpt-oss,gemini,qwen"   # fallback chain for answers and reasoning
    default_model: Optional[str] = None   # legacy; routing uses FAST_MODELS / SMART_MODELS
    enable_ollama: bool = False
    ollama_base_url: str = "http://localhost:11434"
    llm_timeout_seconds: int = 60

    groq_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None

    # --- News & sentiment -------------------------------------------------
    finnhub_api_key: Optional[str] = None
    news_lookback_days: int = 30
    news_max_articles: int = 25

    # --- Agent ----------------------------------------------------------------
    max_repair_iterations: int = 2
    memory_summarization_interval: int = 5
    memory_summary_max_words: int = 150

    # --- API ------------------------------------------------------------------
    cors_origins: str = "http://localhost:5173"

    # --- Sign-in (Clerk) ------------------------------------------------------
    # Set to turn on sign-in. Without it the app runs as a single user with no login.
    # VITE_CLERK_PUBLISHABLE_KEY (the name in Clerk's Vite quickstart) is accepted too.
    clerk_publishable_key: Optional[str] = Field(
        None, validation_alias=AliasChoices("CLERK_PUBLISHABLE_KEY", "VITE_CLERK_PUBLISHABLE_KEY", "clerk_publishable_key"),
    )
    # Origins allowed to use a session token (its `azp`); defaults to CORS_ORIGINS.
    clerk_authorized_parties: Optional[str] = None

    @field_validator("clerk_publishable_key")
    @classmethod
    def _check_clerk_key(cls, v: Optional[str]) -> Optional[str]:
        v = (v or "").strip() or None
        if v:
            frontend_api_from_publishable_key(v)  # raises ValueError if malformed
        return v

    @field_validator("database_url")
    @classmethod
    def _require_database_url(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("DATABASE_URL is required. Set it in your .env file or environment.")
        return v

    # ------------------------------------------------------------------
    @property
    def model_registry(self) -> Dict[str, str]:
        """Alias -> LiteLLM model string, in configured order."""
        registry: Dict[str, str] = {}
        for entry in self.llm_models.split(","):
            if "=" not in entry:
                continue
            alias, model = (part.strip() for part in entry.split("=", 1))
            if alias and model:
                registry[alias] = model
        return registry

    def provider_available(self, litellm_model: str) -> bool:
        provider = litellm_model.split("/", 1)[0]
        if provider == "ollama":
            return self.enable_ollama
        key = {
            "groq": self.groq_api_key,
            "gemini": self.gemini_api_key,
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
        }.get(provider)
        # Unknown providers: assume LiteLLM picks up credentials from the environment.
        return bool(key) if provider in {"groq", "gemini", "openai", "anthropic"} else True

    @property
    def available_models(self) -> List[str]:
        return [alias for alias, model in self.model_registry.items() if self.provider_available(model)]

    def _tier_aliases(self, tier: str) -> List[str]:
        raw = self.smart_models if tier == "smart" else self.fast_models
        return [a.strip() for a in raw.split(",") if a.strip()]

    def task_chain(self, task: str) -> List[str]:
        """Available aliases to try for `task`, best first."""
        available = self.available_models
        preferred = [a for a in self._tier_aliases(TASK_TIERS.get(task, "smart")) if a in available]
        return preferred + [a for a in available if a not in preferred]

    @property
    def routing(self) -> Dict[str, List[str]]:
        return {task: self.task_chain(task) for task in TASK_TIERS}

    @property
    def resolved_default_model(self) -> Optional[str]:
        available = self.available_models
        if self.default_model and self.default_model in available:
            return self.default_model
        return available[0] if available else None

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


try:
    settings = Settings()
except Exception:  # Allow importing modules (e.g. in tests) without a configured env
    settings = None  # type: ignore
