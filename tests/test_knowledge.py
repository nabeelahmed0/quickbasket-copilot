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


def test_K2a_refund_time_limits_chunks_metadata() -> None:
    chunks = knowledge.split_pages(knowledge.load_help_pages())
    limits = [chunk for chunk in chunks if chunk.metadata["file"] == "08-refund-time-limits.md"]

    assert [chunk.metadata["heading"] for chunk in limits] == [
        "Fresh items",
        "Grocery and household items",
        "Electronics",
        "How we count days",
    ]
    fresh = limits[0]
    assert fresh.metadata["title"] == "Refund time limits"
    assert fresh.metadata["source"] == "Refund time limits › Fresh items"
    expected = (
        "Fruit, vegetables, milk, bread, eggs and yogurt: within 1 day of delivery, "
        "for damaged, wrong item, missing or expired."
    )
    assert fresh.page_content == expected


def test_K2b_office_orders_single_chunk() -> None:
    chunks = knowledge.split_pages(knowledge.load_help_pages())
    office = [chunk for chunk in chunks if chunk.metadata["file"] == "18-office-and-bulk-orders.md"]

    assert len(office) == 1
    assert office[0].metadata["heading"] == "Office orders"
    assert office[0].metadata["source"] == "Office and bulk orders › Office orders"
    assert office[0].page_content == (
        "We take office and event orders of Rs 20,000 or more, with at least 2 days' "
        "notice. Ask in the chat and our team will contact you."
    )


def test_K2c_long_section_split_max_800_with_overlap() -> None:
    tokens = [f"token{index:03d}" for index in range(1, 201)]
    body = " ".join(tokens)
    page = Document(
        page_content=f"# Long page\n\n## Long section\n{body}",
        metadata={"file": "long.md", "title": "Long page"},
    )

    chunks = knowledge.split_pages([page], max_chars=800)

    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk.page_content) <= 800
        assert chunk.metadata == {
            "file": "long.md",
            "title": "Long page",
            "heading": "Long section",
            "source": "Long page › Long section",
        }
    for left, right in zip(chunks, chunks[1:]):
        assert left.page_content[-20:] in right.page_content
    combined = " ".join(chunk.page_content for chunk in chunks)
    for token in tokens:
        assert token in combined
