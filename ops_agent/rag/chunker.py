"""
Chunking strategy for runbook / doc ingestion.

Tried a few approaches here:
- Fixed token windows → lost section context at boundaries
- Recursive character splitter → better but still dumb about headers
- Current: header-aware markdown splitter with overlap fallback for non-markdown

Good enough for runbooks. If we ever ingest PDFs with weird layouts this will need work.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Chunk:
    text: str
    source: str       # file path or identifier
    chunk_index: int
    heading: str = "" # nearest H1/H2 heading, if available


def _split_by_markdown_headers(text: str) -> list[tuple[str, str]]:
    """
    Returns list of (heading, section_text) pairs.
    Heading is the nearest H1 or H2 above the block.
    """
    pattern = re.compile(r"^(#{1,2})\s+(.+)$", re.MULTILINE)
    matches = list(pattern.finditer(text))

    if not matches:
        return [("", text)]

    sections = []
    for i, match in enumerate(matches):
        heading = match.group(2).strip()
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        sections.append((heading, body))

    return sections


def _sliding_window(text: str, chunk_size: int = 800, overlap: int = 100) -> list[str]:
    """Plain token-count sliding window for non-markdown content."""
    words = text.split()
    chunks = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start += chunk_size - overlap
    return chunks


def chunk_file(path: Path, chunk_size: int = 800, overlap: int = 100) -> list[Chunk]:
    """
    Chunk a single file into Chunk objects.
    Markdown files get header-aware splitting; everything else gets sliding window.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    source = str(path)
    chunks: list[Chunk] = []

    if path.suffix in {".md", ".mdx", ".markdown"}:
        sections = _split_by_markdown_headers(text)
        idx = 0
        for heading, section_text in sections:
            # sections can still be long — split those too
            if len(section_text.split()) > chunk_size:
                sub_chunks = _sliding_window(section_text, chunk_size, overlap)
            else:
                sub_chunks = [section_text]

            for sub in sub_chunks:
                if sub.strip():
                    chunks.append(Chunk(text=sub.strip(), source=source, chunk_index=idx, heading=heading))
                    idx += 1
    else:
        for idx, window in enumerate(_sliding_window(text, chunk_size, overlap)):
            if window.strip():
                chunks.append(Chunk(text=window.strip(), source=source, chunk_index=idx))

    return chunks


def chunk_directory(directory: Path, extensions: set[str] | None = None) -> list[Chunk]:
    """Walk a directory and chunk all matching files."""
    if extensions is None:
        extensions = {".md", ".mdx", ".txt", ".rst"}

    all_chunks: list[Chunk] = []
    for fpath in sorted(directory.rglob("*")):
        if fpath.is_file() and fpath.suffix.lower() in extensions:
            try:
                file_chunks = chunk_file(fpath)
                all_chunks.extend(file_chunks)
            except Exception as e:
                # don't blow up on one bad file
                print(f"[warn] skipping {fpath}: {e}")

    return all_chunks
