"""
Configuration management for FinDoc Intelligence.

All settings come from environment variables (or a `.env` file). Only
DATABASE_URL is strictly required; everything else has a working default.

LLMs
----
Models are exposed to the app under short aliases (e.g. "llama", "gemini") and
mapped to LiteLLM model strings, so any provider LiteLLM supports can be used:

    LLM_MODELS="llama=groq/llama-3.3-70b-versatile,gemini=gemini/gemini-2.5-flash"

A model is only offered to users when its provider is usable: its API key is set
(GROQ_API_KEY, GEMINI_API_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY, ...) or, for
`ollama/...` models, ENABLE_OLLAMA=true. That way the same image works in a cloud
deployment (API keys only) and on a laptop (local Ollama).
"""

from typing import Dict, List, Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_LLM_MODELS = (
    "llama=groq/llama-3.3-70b-versatile,"
    "scout=groq/meta-llama/llama-4-scout-17b-16e-instruct,"
    "gemini=gemini/gemini-2.5-flash,"
    "gpt=openai/gpt-4o-mini,"
    "claude=anthropic/claude-haiku-5-5,"
    "local=ollama/llama3.1:8b"
)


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
    default_model: Optional[str] = None   # alias; falls back to first available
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
