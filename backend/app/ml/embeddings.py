"""
Embedding service.

EMBEDDING_MODEL="local/<sentence-transformers name>" runs on CPU in-process
(default: all-MiniLM-L6-v2, 384 dims). Any other value is sent to
`litellm.embedding`, e.g. "gemini/text-embedding-004" (768) or
"openai/text-embedding-3-small" (1536); EMBEDDING_DIM must match.
"""

import logging
import threading
from functools import lru_cache
from typing import List

from app.config import settings


logger = logging.getLogger(__name__)

_local_lock = threading.Lock()


@lru_cache(maxsize=2)
def _load_local_model(name: str):
    from sentence_transformers import SentenceTransformer

    logger.info(f"Loading local embedding model {name}")
    return SentenceTransformer(name)


class Embedder:
    def __init__(self, model: str | None = None, batch_size: int = 64):
        self.model = model or (settings.embedding_model if settings else "local/all-MiniLM-L6-v2")
        self.batch_size = batch_size

    @property
    def is_local(self) -> bool:
        return self.model.startswith("local/")

    def embed(self, texts: List[str]) -> List[List[float]]:
        """Embed texts synchronously (call via asyncio.to_thread from async code)."""
        if not texts:
            return []
        if self.is_local:
            model = _load_local_model(self.model.split("/", 1)[1])
            with _local_lock:  # sentence-transformers models are not thread-safe
                vectors = model.encode(texts, batch_size=self.batch_size, show_progress_bar=False, convert_to_numpy=True)
            return vectors.tolist()

        import litellm

        out: List[List[float]] = []
        for i in range(0, len(texts), self.batch_size):
            response = litellm.embedding(model=self.model, input=texts[i:i + self.batch_size])
            out.extend(item["embedding"] for item in response.data)
        return out

    def embed_query(self, text: str) -> List[float]:
        return self.embed([text])[0]


_default_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _default_embedder
    if _default_embedder is None:
        _default_embedder = Embedder()
    return _default_embedder
