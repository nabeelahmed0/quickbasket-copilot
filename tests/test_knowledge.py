"""Feature 4 knowledge base tests (acceptance criteria K1 to K8).

One test per acceptance criterion, named with its rule ID. These tests use
the real help pages in data/help/ with fake embeddings and in-memory Qdrant.
They never call Gemini, Qdrant Cloud or need .env.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings

from copilot import cli, config, knowledge
from tests.fakes import fake_embeddings, memory_qdrant

ROOT = Path(__file__).resolve().parent.parent
HELP_DIR = ROOT / "data" / "help"
DELIVERY_TEXT = (
    "The delivery fee is Rs 150 per order. Delivery is free when the items in your "
    "order cost Rs 5,000 or more."
)
FRESH_TEXT = (
    "Fruit, vegetables, milk, bread, eggs and yogurt: within 1 day of delivery, "
    "for damaged, wrong item, missing or expired."
)


def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure a real .env on this laptop cannot leak into a test."""
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)


def _patch_cli_fakes(monkeypatch: pytest.MonkeyPatch, client: Any) -> None:
    """Point the rebuild-index CLI at fake embeddings and an in-memory client."""
    monkeypatch.setattr(cli, "get_embeddings", fake_embeddings)
    monkeypatch.setattr(cli, "get_vector_client", lambda: client)
    monkeypatch.setattr(cli, "qdrant_collection", lambda: "quickbasket_help")


class _MappedFakeEmbeddings(Embeddings):
    """Fake embeddings that map a known question to a known chunk's text."""

    def __init__(self, base: Embeddings, mapping: dict[str, str]) -> None:
        self._base = base
        self._mapping = mapping
        self.queries: list[str] = []
        self.documents: list[str] = []

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self._base.embed_query(self._mapping.get(text, text))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.documents.extend(texts)
        return [self._base.embed_query(self._mapping.get(text, text)) for text in texts]


class _FakeGoogleEmbeddings(Embeddings):
    """Offline stand-in for GoogleGenerativeAIEmbeddings with the configured size."""

    def __init__(
        self,
        *,
        model: str,
        google_api_key: str,
        output_dimensionality: int,
    ) -> None:
        self.model = model
        self.google_api_key = google_api_key
        self.output_dimensionality = output_dimensionality
        self._base = DeterministicFakeEmbedding(size=output_dimensionality)

    def embed_query(self, text: str) -> list[float]:
        return self._base.embed_query(text)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._base.embed_query(text) for text in texts]


class _StubVectorStore:
    """Return controlled (Document, score) hits for cutoff tests."""

    def __init__(self, hits: list[tuple[Document, float]]) -> None:
        self.hits = hits

    def similarity_search_with_score(
        self, query: str, k: int = 4
    ) -> list[tuple[Document, float]]:
        return self.hits[:k]


class _BrokenClient:
    """A Qdrant-like client whose every operation fails."""

    def collection_exists(self, collection: str) -> bool:
        raise ConnectionError("help center unreachable")


class _OkClient:
    """A Qdrant-like client that says the collection exists."""

    def collection_exists(self, collection: str) -> bool:
        return True


def test_K1_loads_20_help_pages_with_titles() -> None:
    pages = knowledge.load_help_pages()

    assert len(pages) == 20
    assert all(isinstance(page, Document) for page in pages)
    by_file = {page.metadata["file"]: page for page in pages}
    assert sorted(by_file) == sorted(path.name for path in HELP_DIR.glob("*.md"))
    for page in pages:
        assert set(page.metadata) == {"file", "title"}
        assert page.metadata["title"]
    assert by_file["08-refund-time-limits.md"].metadata["title"] == "Refund time limits"
    assert by_file["07-refund-policy.md"].metadata["title"] == "Refund policy"


def test_K1_help_pages_exclude_staff_policies() -> None:
    pages = knowledge.load_help_pages()

    files = {page.metadata["file"] for page in pages}
    assert files == {path.name for path in HELP_DIR.glob("*.md")}
    assert "policies.md" not in files
    joined = "\n".join(page.page_content for page in pages)
    assert FRESH_TEXT in joined
    assert "QuickBasket store policies" not in joined
    assert "Cash on delivery, or card on delivery." not in joined


def test_K2_refund_time_limits_chunks() -> None:
    chunks = knowledge.split_pages(knowledge.load_help_pages())
    limits = [
        chunk
        for chunk in chunks
        if chunk.metadata["file"] == "08-refund-time-limits.md"
    ]

    assert [chunk.metadata["heading"] for chunk in limits] == [
        "Fresh items",
        "Grocery and household items",
        "Electronics",
        "How we count days",
    ]
    fresh = limits[0]
    assert fresh.metadata == {
        "file": "08-refund-time-limits.md",
        "title": "Refund time limits",
        "heading": "Fresh items",
        "source": "Refund time limits › Fresh items",
    }
    assert fresh.page_content == FRESH_TEXT


def test_K2_office_orders_single_chunk() -> None:
    chunks = knowledge.split_pages(knowledge.load_help_pages())
    office = [
        chunk
        for chunk in chunks
        if chunk.metadata["file"] == "18-office-and-bulk-orders.md"
    ]

    assert len(office) == 1
    assert office[0].metadata == {
        "file": "18-office-and-bulk-orders.md",
        "title": "Office and bulk orders",
        "heading": "Office orders",
        "source": "Office and bulk orders › Office orders",
    }
    assert office[0].page_content == (
        "We take office and event orders of Rs 20,000 or more, with at least 2 days' "
        "notice. Ask in the chat and our team will contact you."
    )


def test_K2_long_section_split_with_overlap() -> None:
    tokens = [f"token{index:03d}" for index in range(1, 201)]
    page = Document(
        page_content=f"# Long page\n\n## Long section\n{' '.join(tokens)}",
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
    for token in tokens:
        assert any(token in chunk.page_content for chunk in chunks)


def test_K3_embedding_has_configured_size(monkeypatch: pytest.MonkeyPatch) -> None:
    _no_dotenv(monkeypatch)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-a-real-one")
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")
    monkeypatch.setattr(config, "GoogleGenerativeAIEmbeddings", _FakeGoogleEmbeddings)

    embeddings = config.get_embeddings()
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="k3_vectors")

    assert embeddings.model == "gemini-embedding-001"
    assert len(embeddings.embed_query(DELIVERY_TEXT)) == 768
    assert client.get_collection("k3_vectors").config.params.vectors.size == 768


def test_K3_search_uses_same_embeddings() -> None:
    question = "Can I return milk after 2 days?"
    embeddings = _MappedFakeEmbeddings(fake_embeddings(), {question: FRESH_TEXT})
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="k3_search")

    result = knowledge.HelpSearch(
        client, embeddings, collection="k3_search"
    ).search(question)

    assert question in embeddings.queries
    assert FRESH_TEXT in embeddings.documents
    assert result["found"] is True
    assert result["error"] is None
    top = result["results"][0]
    assert top["source"] == "Refund time limits › Fresh items"
    assert top["file"] == "08-refund-time-limits.md"
    assert top["text"] == FRESH_TEXT


def test_K4_local_collection_stores_53_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    _no_dotenv(monkeypatch)
    client = memory_qdrant()
    calls: list[dict[str, Any]] = []

    def _fake_client(**kwargs: Any) -> Any:
        calls.append(kwargs)
        return client

    monkeypatch.setattr(config, "QdrantClient", _fake_client)
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("QDRANT_API_KEY", "")
    monkeypatch.setenv("QDRANT_PATH", "qdrant_data")
    monkeypatch.setenv("QDRANT_COLLECTION", "quickbasket_help")

    built_client = config.get_vector_client()
    collection = config.qdrant_collection()
    counts = knowledge.build_index(
        built_client, fake_embeddings(), collection=collection
    )

    assert calls[-1] == {"path": "qdrant_data"}
    assert collection == "quickbasket_help"
    assert counts == {"pages": 20, "chunks": 53}
    assert built_client.count(collection_name=collection, exact=True).count == 53
    points, _ = built_client.scroll(collection, limit=100, with_payload=True)
    assert any(
        "Approved refunds reach you in 3 to 5 working days. The delivery fee is not refunded."
        in str(point.payload)
        and "Refund policy › How refunds are paid" in str(point.payload)
        for point in points
    )


def test_K4_cloud_settings_use_cloud_client(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _no_dotenv(monkeypatch)
    client = memory_qdrant()
    calls: list[dict[str, Any]] = []

    def _fake_client(**kwargs: Any) -> Any:
        calls.append(kwargs)
        return client

    monkeypatch.setattr(config, "QdrantClient", _fake_client)
    monkeypatch.setattr(cli, "get_embeddings", fake_embeddings)
    monkeypatch.setenv("QDRANT_URL", "https://cloud.example.qdrant.io:6333")
    monkeypatch.setenv("QDRANT_API_KEY", "test-qdrant-key")
    monkeypatch.setenv("QDRANT_COLLECTION", "quickbasket_help")

    exit_code = cli.main(["rebuild-index"])
    output = capsys.readouterr().out
    result = knowledge.HelpSearch(
        client, fake_embeddings(), collection="quickbasket_help"
    ).search(DELIVERY_TEXT)

    assert exit_code == 0
    assert calls == [
        {
            "url": "https://cloud.example.qdrant.io:6333",
            "api_key": "test-qdrant-key",
        }
    ]
    assert "test-qdrant-key" not in output
    assert client.count(collection_name="quickbasket_help", exact=True).count == 53
    assert result["found"] is True
    assert result["results"][0]["source"] == "Delivery times and fees › Delivery fee"


def test_K5_rebuild_recreates_collection_and_prints_counts(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    client = memory_qdrant()
    _patch_cli_fakes(monkeypatch, client)
    old_help = tmp_path / "old_help"
    old_help.mkdir()
    (old_help / "old.md").write_text(
        "# Old page\n\n## Old section\nOld stale chunk.",
        encoding="utf-8",
    )
    before = knowledge.build_index(
        client, fake_embeddings(), collection="quickbasket_help", folder=old_help
    )

    exit_code = cli.main(["rebuild-index"])
    output = capsys.readouterr().out

    assert before == {"pages": 1, "chunks": 1}
    assert exit_code == 0
    assert "20" in output
    assert "53" in output
    assert client.count(collection_name="quickbasket_help", exact=True).count == 53
    points, _ = client.scroll("quickbasket_help", limit=100, with_payload=True)
    assert not any("Old stale chunk." in str(point.payload) for point in points)


def test_K5_rebuild_twice_no_duplicates(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = memory_qdrant()
    _patch_cli_fakes(monkeypatch, client)

    for _ in range(2):
        assert cli.main(["rebuild-index"]) == 0
        output = capsys.readouterr().out
        assert "20" in output
        assert "53" in output
        assert client.count(collection_name="quickbasket_help", exact=True).count == 53


def test_K6_exact_text_best_first() -> None:
    client = memory_qdrant()
    embeddings = fake_embeddings()
    knowledge.build_index(client, embeddings, collection="k6_exact")

    result = knowledge.HelpSearch(
        client, embeddings, collection="k6_exact"
    ).search(DELIVERY_TEXT)

    assert result["found"] is True
    assert result["error"] is None
    assert 1 <= len(result["results"]) <= 3
    scores = [item["score"] for item in result["results"]]
    assert scores == sorted(scores, reverse=True)
    for item in result["results"]:
        assert set(item) == {"text", "source", "file", "score"}
        assert item["score"] >= 0.6
    top = result["results"][0]
    assert top["source"] == "Delivery times and fees › Delivery fee"
    assert top["text"] == DELIVERY_TEXT
    assert top["score"] == pytest.approx(1.0, abs=0.01)


def test_K6_delivery_fee_question_finds_source() -> None:
    question = "How much is the delivery fee?"
    embeddings = _MappedFakeEmbeddings(fake_embeddings(), {question: DELIVERY_TEXT})
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="k6_question")

    result = knowledge.HelpSearch(
        client, embeddings, collection="k6_question"
    ).search(question)

    assert result["found"] is True
    assert result["error"] is None
    assert 1 <= len(result["results"]) <= 3
    scores = [item["score"] for item in result["results"]]
    assert scores == sorted(scores, reverse=True)
    for item in result["results"]:
        assert set(item) == {"text", "source", "file", "score"}
        assert item["score"] >= 0.6
    assert "Delivery times and fees › Delivery fee" in [
        item["source"] for item in result["results"]
    ]


def test_K7_low_score_is_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = Document(
        page_content="Some unrelated chunk",
        metadata={"source": "Some page › Some heading", "file": "some.md"},
    )
    hits: list[tuple[Document, float]] = [(doc, 0.2)]

    def _stub_store(**kwargs: Any) -> _StubVectorStore:
        return _StubVectorStore(hits)

    monkeypatch.setattr(knowledge, "QdrantVectorStore", _stub_store)
    search = knowledge.HelpSearch(
        _OkClient(),
        fake_embeddings(),
        collection="k7",
        min_score=0.6,
    )

    result = search.search("Write me a poem about the sea")

    assert result == {"found": False, "results": [], "error": None}


def test_K7_equal_score_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = Document(
        page_content=DELIVERY_TEXT,
        metadata={
            "source": "Delivery times and fees › Delivery fee",
            "file": "03-delivery-times-and-fees.md",
        },
    )
    hits: list[tuple[Document, float]] = [(doc, 0.6)]

    def _stub_store(**kwargs: Any) -> _StubVectorStore:
        return _StubVectorStore(hits)

    monkeypatch.setattr(knowledge, "QdrantVectorStore", _stub_store)
    search = knowledge.HelpSearch(
        _OkClient(), fake_embeddings(), collection="k7", min_score=0.6
    )

    found = search.search("delivery fee")
    assert found == {
        "found": True,
        "results": [
            {
                "text": DELIVERY_TEXT,
                "source": "Delivery times and fees › Delivery fee",
                "file": "03-delivery-times-and-fees.md",
                "score": 0.6,
            }
        ],
        "error": None,
    }

    hits[:] = [(doc, 0.59)]
    below = search.search("delivery fee")
    assert below == {"found": False, "results": [], "error": None}


def test_K8_unreachable_help_center_returns_error() -> None:
    search = knowledge.HelpSearch(
        _BrokenClient(), fake_embeddings(), collection="quickbasket_help"
    )

    result = search.search("Do you deliver to Clifton?")

    assert result["found"] is False
    assert result["results"] == []
    assert isinstance(result["error"], str) and "help" in result["error"].lower()


def test_K8_missing_collection_returns_error() -> None:
    client = memory_qdrant()
    knowledge.build_index(client, fake_embeddings(), collection="deleted_help")
    client.delete_collection("deleted_help")
    search = knowledge.HelpSearch(
        client, fake_embeddings(), collection="deleted_help"
    )

    result = search.search("Do you deliver to Clifton?")

    assert result["found"] is False
    assert result["results"] == []
    assert isinstance(result["error"], str) and "help" in result["error"].lower()
