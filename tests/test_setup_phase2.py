"""Phase 2 setup tests (TECH-REQUIREMENTS-PHASE-2 P3, P4, P6).

These tests never touch the network and never need a real .env file.
"""

from __future__ import annotations

import sys
from typing import Any

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from qdrant_client import QdrantClient

from copilot import config
from copilot.config import (
    ModelConfigError,
    get_embeddings,
    get_vector_client,
)
from tests.fakes import fake_embeddings, memory_qdrant


def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure a real .env on this laptop cannot leak into a test."""
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)


def test_P3_get_embeddings_uses_settings_without_task_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_dotenv(monkeypatch)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-a-real-one")
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")

    embeddings = get_embeddings()

    assert embeddings.model == "gemini-embedding-001"
    assert embeddings.output_dimensionality == 768
    # Never set task_type on the Gemini embeddings.
    assert embeddings.task_type is None


def test_P3_get_embeddings_missing_key_stops_with_a_clear_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_dotenv(monkeypatch)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")

    with pytest.raises(ModelConfigError) as excinfo:
        get_embeddings()

    assert "GOOGLE_API_KEY" in str(excinfo.value)


def test_P3_get_vector_client_uses_local_path_or_cloud_url(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    _no_dotenv(monkeypatch)
    calls: list[dict[str, Any]] = []

    def _fake_client(**kwargs: Any) -> object:
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(config, "QdrantClient", _fake_client)

    local_path = str(tmp_path / "qdrant_data")
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("QDRANT_API_KEY", "")
    monkeypatch.setenv("QDRANT_PATH", local_path)
    get_vector_client()
    assert calls[-1] == {"path": local_path}

    monkeypatch.setenv("QDRANT_URL", "https://example.cloud.qdrant.io:6333")
    monkeypatch.setenv("QDRANT_API_KEY", "test-qdrant-key")
    get_vector_client()
    assert calls[-1] == {
        "url": "https://example.cloud.qdrant.io:6333",
        "api_key": "test-qdrant-key",
    }


def test_P4_fake_embeddings_and_memory_qdrant_work_together() -> None:
    embeddings = fake_embeddings()
    assert isinstance(embeddings, DeterministicFakeEmbedding)

    first = embeddings.embed_query("QuickBasket refund policy")
    second = embeddings.embed_query("QuickBasket refund policy")
    other = embeddings.embed_query("delivery times")

    assert len(first) == 64
    assert first == second
    assert first != other

    client = memory_qdrant()
    assert isinstance(client, QdrantClient)
    assert client.get_collections().collections == []


def test_P3_rag_command_prints_embedding_length_and_qdrant_ok(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _no_dotenv(monkeypatch)
    monkeypatch.setattr(config, "get_embeddings", fake_embeddings)
    monkeypatch.setattr(config, "get_vector_client", memory_qdrant)
    monkeypatch.setattr(sys, "argv", ["copilot.config", "rag"])

    exit_code = config.main()
    output = capsys.readouterr().out

    assert exit_code == 0
    assert "64" in output
    assert "Qdrant OK" in output
