"""
Embedding wrapper around sentence-transformers.

Using local embeddings intentionally — avoids sending runbook content to
an embedding API, which matters if any of those docs have sensitive infra details.
all-MiniLM-L6-v2 is small and fast enough. If quality becomes an issue,
swap to all-mpnet-base-v2 or bge-large.
"""

from __future__ import annotations

from functools import lru_cache

from sentence_transformers import SentenceTransformer

from ops_agent.config import settings


@lru_cache(maxsize=1)
def _get_model(model_name: str) -> SentenceTransformer:
    """Lazy-load the embedding model. Cached so we don't reload between calls."""
    return SentenceTransformer(model_name)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Embed a list of strings. Returns list of float vectors.
    Batches automatically — sentence-transformers handles that internally.
    """
    model = _get_model(settings.embed_model)
    embeddings = model.encode(texts, show_progress_bar=False, convert_to_numpy=True)
    return [emb.tolist() for emb in embeddings]


def embed_query(query: str) -> list[float]:
    """Embed a single query string."""
    return embed_texts([query])[0]
