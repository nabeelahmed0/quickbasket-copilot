"""Help center knowledge base: load pages, split chunks, index and search (K1-K8).

Settings and vector clients come from ``copilot.config``; this module never
creates a chat model and never holds shared global state.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.documents import Document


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
