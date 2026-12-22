"""Feature 4 knowledge base tests (K1 to K8).

These tests use the real help pages in data/help/, fake embeddings and
in-memory/temporary Qdrant. They never call Gemini, Qdrant Cloud or need .env.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from langchain_core.documents import Document

from copilot import knowledge

ROOT = Path(__file__).resolve().parent.parent
HELP_DIR = ROOT / "data" / "help"


def test_K1a_loads_20_pages_with_titles() -> None:
    pages = knowledge.load_help_pages()

    assert len(pages) == 20
    assert all(isinstance(page, Document) for page in pages)
    by_file = {page.metadata["file"]: page for page in pages}
    assert sorted(by_file) == sorted(path.name for path in HELP_DIR.glob("*.md"))
    assert by_file["08-refund-time-limits.md"].metadata["title"] == "Refund time limits"
    assert by_file["07-refund-policy.md"].metadata["title"] == "Refund policy"
    assert "## Fresh items" in by_file["08-refund-time-limits.md"].page_content


def test_K1b_only_help_pages_not_staff_policy() -> None:
    pages = knowledge.load_help_pages()

    files = {page.metadata["file"] for page in pages}
    assert files == {path.name for path in HELP_DIR.glob("*.md")}
    assert "policies.md" not in files
    joined = "\n".join(page.page_content for page in pages)
    assert "Fruit, vegetables, milk, bread, eggs and yogurt" in joined
    assert "data/policies.md" not in joined
