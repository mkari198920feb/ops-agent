"""Tests for the RAG chunking logic."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from ops_agent.rag.chunker import Chunk, chunk_directory, chunk_file, _split_by_markdown_headers


class TestMarkdownHeaderSplit:
    def test_single_section(self):
        text = "# My Heading\nSome content here."
        sections = _split_by_markdown_headers(text)
        assert len(sections) == 1
        assert sections[0][0] == "My Heading"
        assert "Some content" in sections[0][1]

    def test_multiple_sections(self):
        text = "# Section A\nContent A\n\n## Section B\nContent B\n\n# Section C\nContent C"
        sections = _split_by_markdown_headers(text)
        assert len(sections) == 3
        headings = [s[0] for s in sections]
        assert "Section A" in headings
        assert "Section B" in headings

    def test_no_headers_returns_whole_text(self):
        text = "Just some plain text without headers."
        sections = _split_by_markdown_headers(text)
        assert len(sections) == 1
        assert sections[0][0] == ""


class TestChunkFile:
    def test_markdown_file_produces_chunks(self):
        content = "# Alert Runbook\n\nThis is step one.\n\n## Steps\n\nDo this first.\nThen do this."
        with tempfile.NamedTemporaryFile(suffix=".md", mode="w", delete=False) as f:
            f.write(content)
            fpath = Path(f.name)

        try:
            chunks = chunk_file(fpath)
            assert len(chunks) >= 1
            assert all(isinstance(c, Chunk) for c in chunks)
            assert all(c.text for c in chunks)
        finally:
            fpath.unlink()

    def test_text_file_produces_chunks(self):
        content = " ".join(["word"] * 1000)  # 1000 words — should produce multiple chunks
        with tempfile.NamedTemporaryFile(suffix=".txt", mode="w", delete=False) as f:
            f.write(content)
            fpath = Path(f.name)

        try:
            chunks = chunk_file(fpath, chunk_size=200, overlap=50)
            assert len(chunks) > 1
            for c in chunks:
                assert len(c.text.split()) <= 250  # overlap + some slack
        finally:
            fpath.unlink()

    def test_empty_file_returns_no_chunks(self):
        with tempfile.NamedTemporaryFile(suffix=".md", mode="w", delete=False) as f:
            f.write("")
            fpath = Path(f.name)
        try:
            chunks = chunk_file(fpath)
            assert chunks == []
        finally:
            fpath.unlink()

    def test_chunk_has_correct_source(self):
        with tempfile.NamedTemporaryFile(suffix=".md", mode="w", delete=False) as f:
            f.write("# Title\nSome content.")
            fpath = Path(f.name)
        try:
            chunks = chunk_file(fpath)
            assert all(c.source == str(fpath) for c in chunks)
        finally:
            fpath.unlink()


class TestChunkDirectory:
    def test_indexes_supported_extensions(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            d = Path(tmpdir)
            (d / "runbook.md").write_text("# Runbook\nDo the thing.")
            (d / "notes.txt").write_text("Some plain text notes.")
            (d / "ignore.py").write_text("print('should be ignored')")

            chunks = chunk_directory(d)
            sources = {c.source for c in chunks}

            assert any("runbook.md" in s for s in sources)
            assert any("notes.txt" in s for s in sources)
            assert not any("ignore.py" in s for s in sources)

    def test_empty_directory_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            chunks = chunk_directory(Path(tmpdir))
            assert chunks == []
