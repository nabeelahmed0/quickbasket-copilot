"""Help center knowledge base: load pages, split chunks, index and search (K1-K8).

Settings and vector clients come from ``copilot.config``; this module never
creates a chat model and never holds shared global state.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_qdrant import QdrantVectorStore
from qdrant_client.models import Distance, VectorParams


def _title_of(text: str, fallback: str) -> str:
    """Return the first ``# `` heading text, or fallback when missing."""
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            if title:
                return title
    return fallback


def load_help_pages(folder: str | Path = "data/help") -> list[Document]:
    """Load every Markdown help page as one Document with file and title metadata (K1)."""
    root = Path(folder)
    pages: list[Document] = []
    for path in sorted(root.glob("*.md"), key=lambda item: item.name):
        if path.suffix.lower() != ".md" or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        pages.append(
            Document(
                page_content=text,
                metadata={"file": path.name, "title": _title_of(text, path.stem)},
            )
        )
    return pages


def _sections_of(text: str) -> list[tuple[str, str]]:
    """Return ``(heading, body)`` pairs split at ``## `` headings in page order."""
    sections: list[tuple[str, str]] = []
    heading: str | None = None
    body_lines: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if heading is not None:
                sections.append((heading, "\n".join(body_lines).strip()))
            heading = line[3:].strip()
            body_lines = []
        elif heading is not None:
            body_lines.append(line)
    if heading is not None:
        sections.append((heading, "\n".join(body_lines).strip()))
    return sections


def _split_long_text(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split one long section into chunks of at most max_chars with a small overlap."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    length = len(cleaned)
    while start < length:
        end = min(start + max_chars, length)
        if end < length:
            search_from = start + max(1, max_chars - overlap)
            split_at = cleaned.rfind(" ", search_from, end)
            if split_at > start:
                end = split_at
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= length:
            break
        next_start = end - overlap
        if next_start <= start:
            next_start = end
        while next_start < length and cleaned[next_start].isspace():
            next_start += 1
        start = next_start
    return chunks


def split_pages(pages: list[Document], max_chars: int = 800) -> list[Document]:
    """Split pages at ``## `` headings and long sections into chunks (K2)."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive.")
    overlap = min(100, max(1, max_chars // 8))
    chunks: list[Document] = []
    for page in pages:
        file_name = str(page.metadata.get("file", ""))
        title = str(page.metadata.get("title", ""))
        for heading, body in _sections_of(page.page_content):
            source = f"{title} › {heading}"
            for piece in _split_long_text(body, max_chars, overlap):
                chunks.append(
                    Document(
                        page_content=piece,
                        metadata={
                            "file": file_name,
                            "title": title,
                            "heading": heading,
                            "source": source,
                        },
                    )
                )
    return chunks


def _embedding_size(embeddings: Any) -> int:
    """Return one embedding's length from the embeddings object (K3, K4)."""
    return len(embeddings.embed_query("QuickBasket help center"))


def _delete_collection_if_exists(client: Any, collection: str) -> None:
    """Delete a collection, closing Qdrant's local SQLite handle first on Windows (K5)."""
    if not client.collection_exists(collection):
        return
    inner = getattr(client, "_client", None)
    collections = getattr(inner, "collections", None)
    if isinstance(collections, dict):
        existing = collections.get(collection)
        close = getattr(existing, "close", None)
        if callable(close):
            close()
    client.delete_collection(collection)


def build_index(
    client: Any,
    embeddings: Any,
    collection: str = "quickbasket_help",
    folder: str | Path = "data/help",
) -> dict[str, int]:
    """Delete and recreate the help collection, then store every chunk (K3-K5)."""
    pages = load_help_pages(folder)
    chunks = split_pages(pages)
    size = _embedding_size(embeddings)
    _delete_collection_if_exists(client, collection)
    client.create_collection(
        collection_name=collection,
        vectors_config=VectorParams(size=size, distance=Distance.COSINE),
    )
    if chunks:
        store = QdrantVectorStore(
            client=client,
            collection_name=collection,
            embedding=embeddings,
        )
        store.add_documents(chunks)
    return {"pages": len(pages), "chunks": len(chunks)}


class HelpSearch:
    """Search the help center chunks with the shared embeddings and cutoff (K6-K8)."""

    def __init__(
        self,
        client: Any,
        embeddings: Any,
        collection: str = "quickbasket_help",
        min_score: float = 0.6,
    ) -> None:
        self.client = client
        self.embeddings = embeddings
        self.collection = collection
        self.min_score = min_score

    def search(self, query: str) -> dict[str, Any]:
        """Return the best 3 chunks above the cutoff, or a clear error (K6-K8)."""
        try:
            collection_exists = getattr(self.client, "collection_exists", None)
            if callable(collection_exists) and not collection_exists(self.collection):
                return {
                    "found": False,
                    "results": [],
                    "error": f"Help center collection '{self.collection}' is not available.",
                }
            store = QdrantVectorStore(
                client=self.client,
                collection_name=self.collection,
                embedding=self.embeddings,
            )
            hits = store.similarity_search_with_score(query, k=3)
        except Exception as exc:  # noqa: BLE001 - K8: never crash on Qdrant failure
            return {
                "found": False,
                "results": [],
                "error": f"Help center cannot be reached: {type(exc).__name__}",
            }

        results: list[dict[str, Any]] = []
        for document, score in hits:
            metadata = document.metadata or {}
            results.append(
                {
                    "text": document.page_content,
                    "source": str(metadata.get("source", "")),
                    "file": str(metadata.get("file", "")),
                    "score": float(score),
                }
            )
        results.sort(key=lambda item: item["score"], reverse=True)
        results = [
            item for item in results if item["score"] >= self.min_score
        ][:3]
        if not results:
            return {"found": False, "results": [], "error": None}
        return {"found": True, "results": results, "error": None}
