"""
ChromaDB-backed vector store.

File-backed so the index survives restarts. First time you run `ops-agent index`
it'll be slow (embedding is CPU-bound). After that it's fast on startup.

Collection is called "runbooks" — if you want multiple collections for different
doc types, that's a reasonable v2 addition.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings

from ops_agent.config import settings
from ops_agent.rag.chunker import Chunk
from ops_agent.rag.embedder import embed_query, embed_texts

COLLECTION_NAME = "runbooks"


def _chunk_id(chunk: Chunk) -> str:
    """Stable ID based on source path + chunk index."""
    raw = f"{chunk.source}::{chunk.chunk_index}"
    return hashlib.md5(raw.encode()).hexdigest()


def _get_client(persist_dir: Path) -> chromadb.PersistentClient:
    persist_dir.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(
        path=str(persist_dir),
        settings=ChromaSettings(anonymized_telemetry=False),
    )


class VectorStore:
    def __init__(self, persist_dir: Path | None = None) -> None:
        self._dir = persist_dir or settings.chroma_dir
        self._client = _get_client(self._dir)
        self._collection = self._client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def add_chunks(self, chunks: list[Chunk]) -> int:
        """
        Upsert chunks into the collection.
        Returns the number of chunks actually written.
        """
        if not chunks:
            return 0

        ids = [_chunk_id(c) for c in chunks]
        texts = [c.text for c in chunks]
        metadatas = [{"source": c.source, "heading": c.heading, "chunk_index": c.chunk_index} for c in chunks]
        embeddings = embed_texts(texts)

        # upsert in batches of 500 — chroma can be slow with huge single calls
        batch_size = 500
        written = 0
        for i in range(0, len(ids), batch_size):
            sl = slice(i, i + batch_size)
            self._collection.upsert(
                ids=ids[sl],
                documents=texts[sl],
                embeddings=embeddings[sl],
                metadatas=metadatas[sl],
            )
            written += len(ids[sl])

        return written

    def reset(self) -> None:
        """Drop and recreate the collection."""
        self._client.delete_collection(COLLECTION_NAME)
        self._collection = self._client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def query(self, text: str, n_results: int | None = None) -> list[dict]:
        """
        Return top-n chunks most similar to `text`.
        Each result dict has: text, source, heading, distance.
        """
        k = n_results or settings.max_context_chunks
        embedding = embed_query(text)

        results = self._collection.query(
            query_embeddings=[embedding],
            n_results=min(k, self._collection.count() or 1),
            include=["documents", "metadatas", "distances"],
        )

        hits = []
        for doc, meta, dist in zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0],
        ):
            hits.append({
                "text": doc,
                "source": meta.get("source", ""),
                "heading": meta.get("heading", ""),
                "distance": dist,
            })

        return hits

    def count(self) -> int:
        return self._collection.count()

    def list_sources(self) -> list[str]:
        """Return unique source file paths in the index."""
        if self._collection.count() == 0:
            return []
        results = self._collection.get(include=["metadatas"])
        sources = {m.get("source", "") for m in results["metadatas"]}
        return sorted(s for s in sources if s)
