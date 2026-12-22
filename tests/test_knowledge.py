"""Feature 4 knowledge base tests (K1 to K8).

These tests use the real help pages in data/help/, fake embeddings and
in-memory/temporary Qdrant. They never call Gemini, Qdrant Cloud or need .env.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from langchain_core.documents import Document
from qdrant_client import QdrantClient

from copilot import cli, config, knowledge
from tests.fakes import fake_embeddings, memory_qdrant

ROOT = Path(__file__).resolve().parent.parent
HELP_DIR = ROOT / "data" / "help"


def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure a real .env on this laptop cannot leak into a test."""
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)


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


def test_K3a_chunk_embedding_has_configured_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = memory_qdrant()
    knowledge.build_index(client, fake_embeddings(), collection="k3_vectors")

    info = client.get_collection("k3_vectors")
    assert info.config.params.vectors.size == 64

    _no_dotenv(monkeypatch)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-a-real-one")
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")
    assert config.get_embeddings().output_dimensionality == 768


def test_K4a_local_folder_stores_chunks_in_collection(tmp_path: Path) -> None:
    client = QdrantClient(path=str(tmp_path / "qdrant_data"))
    try:
        counts = knowledge.build_index(client, fake_embeddings(), collection="quickbasket_help")

        assert counts == {"pages": 20, "chunks": 53}
        assert client.collection_exists("quickbasket_help")
        assert client.count(collection_name="quickbasket_help", exact=True).count == 53
        points, _ = client.scroll("quickbasket_help", limit=100, with_payload=True)
        payloads = [point.payload for point in points]
        assert any(
            "Approved refunds reach you in 3 to 5 working days. The delivery fee is not refunded."
            in str(payload)
            for payload in payloads
        )
    finally:
        client.close()


def test_K4b_cloud_settings_use_cloud_collection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_dotenv(monkeypatch)
    calls: list[dict[str, Any]] = []

    def _fake_client(**kwargs: Any) -> object:
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(config, "QdrantClient", _fake_client)
    monkeypatch.setenv("QDRANT_URL", "https://cloud.example.qdrant.io:6333")
    monkeypatch.setenv("QDRANT_API_KEY", "test-qdrant-key")

    config.get_vector_client()

    assert calls[-1] == {
        "url": "https://cloud.example.qdrant.io:6333",
        "api_key": "test-qdrant-key",
    }


def test_K5a_rebuild_prints_20_pages_53_chunks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = memory_qdrant()
    monkeypatch.setattr(cli, "get_embeddings", fake_embeddings)
    monkeypatch.setattr(cli, "get_vector_client", lambda: client)
    monkeypatch.setattr(cli, "qdrant_collection", lambda: "quickbasket_help", raising=False)

    exit_code = cli.main(["rebuild-index"])
    output = capsys.readouterr().out

    assert exit_code == 0
    assert "20" in output
    assert "53" in output
    assert client.count(collection_name="quickbasket_help", exact=True).count == 53


def test_K5b_rebuild_twice_no_duplicates() -> None:
    client = memory_qdrant()

    first = knowledge.build_index(client, fake_embeddings(), collection="quickbasket_help")
    second = knowledge.build_index(client, fake_embeddings(), collection="quickbasket_help")

    assert first == {"pages": 20, "chunks": 53}
    assert second == {"pages": 20, "chunks": 53}
    assert client.count(collection_name="quickbasket_help", exact=True).count == 53
