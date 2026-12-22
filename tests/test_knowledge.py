"""Feature 4 knowledge base tests (K1 to K8).

These tests use the real help pages in data/help/, fake embeddings and
in-memory/temporary Qdrant. They never call Gemini, Qdrant Cloud or need .env.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from qdrant_client import QdrantClient

from copilot import cli, config, knowledge
from tests.fakes import fake_embeddings, memory_qdrant

ROOT = Path(__file__).resolve().parent.parent
HELP_DIR = ROOT / "data" / "help"


def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure a real .env on this laptop cannot leak into a test."""
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)


class _MappedEmbeddings(Embeddings):
    """Fake embeddings that map a test question to a known chunk's text."""

    def __init__(self, base: Any, mapping: dict[str, str]) -> None:
        self._base = base
        self._mapping = mapping

    def embed_query(self, text: str) -> list[float]:
        return self._base.embed_query(self._mapping.get(text, text))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._base.embed_query(self._mapping.get(text, text)) for text in texts]


class _StubVectorStore:
    """Return controlled (Document, score) hits for cutoff tests."""

    def __init__(self, hits: list[tuple[Document, float]]) -> None:
        self.hits = hits

    def similarity_search_with_score(self, query: str, k: int = 4) -> list[tuple[Document, float]]:
        return self.hits[:k]


class _BrokenClient:
    """A Qdrant-like client whose every operation fails."""

    def collection_exists(self, collection: str) -> bool:
        raise ConnectionError("help center unreachable")


class _OkClient:
    """A Qdrant-like client that says the collection exists."""

    def collection_exists(self, collection: str) -> bool:
        return True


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


def test_K5b_rebuild_twice_no_duplicates(tmp_path: Path) -> None:
    client = memory_qdrant()

    first = knowledge.build_index(client, fake_embeddings(), collection="quickbasket_help")
    second = knowledge.build_index(client, fake_embeddings(), collection="quickbasket_help")

    assert first == {"pages": 20, "chunks": 53}
    assert second == {"pages": 20, "chunks": 53}
    assert client.count(collection_name="quickbasket_help", exact=True).count == 53

    local = QdrantClient(path=str(tmp_path / "qdrant_data"))
    try:
        knowledge.build_index(local, fake_embeddings(), collection="quickbasket_help")
        knowledge.build_index(local, fake_embeddings(), collection="quickbasket_help")
        assert local.count(collection_name="quickbasket_help", exact=True).count == 53
    finally:
        local.close()


def test_K3b_search_uses_same_embeddings_and_finds_fresh_items() -> None:
    fresh_text = (
        "Fruit, vegetables, milk, bread, eggs and yogurt: within 1 day of delivery, "
        "for damaged, wrong item, missing or expired."
    )
    embeddings = _MappedEmbeddings(
        fake_embeddings(), {"Can I return milk after 2 days?": fresh_text}
    )
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="k3_search")

    result = knowledge.HelpSearch(client, embeddings, collection="k3_search").search(
        "Can I return milk after 2 days?"
    )

    assert result["found"] is True
    assert result["error"] is None
    assert result["results"][0]["source"] == "Refund time limits › Fresh items"
    assert result["results"][0]["file"] == "08-refund-time-limits.md"


def test_K6a_search_exact_text_best_first_with_fields() -> None:
    client = memory_qdrant()
    knowledge.build_index(client, fake_embeddings(), collection="k6a")
    delivery_text = (
        "The delivery fee is Rs 150 per order. Delivery is free when the items in your "
        "order cost Rs 5,000 or more."
    )

    result = knowledge.HelpSearch(client, fake_embeddings(), collection="k6a").search(
        delivery_text
    )

    assert result["found"] is True
    assert 1 <= len(result["results"]) <= 3
    scores = [item["score"] for item in result["results"]]
    assert scores == sorted(scores, reverse=True)
    for item in result["results"]:
        assert set(item) == {"text", "source", "file", "score"}
    top = result["results"][0]
    assert top["source"] == "Delivery times and fees › Delivery fee"
    assert top["text"] == delivery_text
    assert top["score"] == pytest.approx(1.0, abs=0.01)


def test_K6b_delivery_fee_question_finds_source() -> None:
    delivery_text = (
        "The delivery fee is Rs 150 per order. Delivery is free when the items in your "
        "order cost Rs 5,000 or more."
    )
    embeddings = _MappedEmbeddings(
        fake_embeddings(), {"How much is the delivery fee?": delivery_text}
    )
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="k6b")

    result = knowledge.HelpSearch(client, embeddings, collection="k6b").search(
        "How much is the delivery fee?"
    )

    assert result["found"] is True
    assert len(result["results"]) <= 3
    scores = [item["score"] for item in result["results"]]
    assert scores == sorted(scores, reverse=True)
    assert "Delivery times and fees › Delivery fee" in [
        item["source"] for item in result["results"]
    ]


def test_K7a_below_cutoff_returns_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = Document(
        page_content="Some unrelated chunk",
        metadata={"source": "Some page › Some heading", "file": "some.md"},
    )
    hits = [(doc, 0.2)]
    monkeypatch.setattr(knowledge, "QdrantVectorStore", lambda **kwargs: _StubVectorStore(hits))
    search = knowledge.HelpSearch(
        _OkClient(),
        fake_embeddings(),
        collection="k7",
        min_score=0.6,
    )

    result = search.search("Write me a poem about the sea")

    assert result == {"found": False, "results": [], "error": None}


def test_K7b_score_equal_cutoff_found_and_below_not(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = Document(
        page_content="Delivery fee text",
        metadata={"source": "Delivery times and fees › Delivery fee", "file": "03.md"},
    )
    hits: list[tuple[Document, float]] = [(doc, 0.6)]
    monkeypatch.setattr(knowledge, "QdrantVectorStore", lambda **kwargs: _StubVectorStore(hits))
    search = knowledge.HelpSearch(
        _OkClient(), fake_embeddings(), collection="k7", min_score=0.6
    )

    found = search.search("delivery fee")
    assert found["found"] is True
    assert len(found["results"]) == 1

    hits[:] = [(doc, 0.59)]
    missing = search.search("delivery fee")
    assert missing["found"] is False
    assert missing["results"] == []


def test_K8a_unreachable_search_returns_error_no_crash() -> None:
    search = knowledge.HelpSearch(
        _BrokenClient(), fake_embeddings(), collection="quickbasket_help"
    )

    result = search.search("Do you deliver to Clifton?")

    assert result["found"] is False
    assert result["results"] == []
    assert isinstance(result["error"], str) and result["error"]


def test_K8b_missing_collection_returns_error_no_crash() -> None:
    search = knowledge.HelpSearch(
        memory_qdrant(), fake_embeddings(), collection="not_built_yet"
    )

    result = search.search("Do you deliver to Clifton?")

    assert result["found"] is False
    assert result["results"] == []
    assert isinstance(result["error"], str) and result["error"]
