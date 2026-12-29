"""Settings and the one place where a chat model is created (TECH-REQUIREMENTS S4, S5).

Rules for this file (S4):
- the model comes from the MODEL setting, never from code;
- the API key comes only from .env (GOOGLE_API_KEY), never from code;
- a few retries and an in-memory rate limiter keep us under REQUESTS_PER_MINUTE;
- the temperature is never set (Gemini 3 keeps its default);
- a missing key or model name stops with a clear message, not a long traceback.

`python -m copilot.config` is the only command that needs a real key: it makes
one real call and prints the reply (S5).
"""

from __future__ import annotations

import os
import sys
from typing import Any

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from qdrant_client import QdrantClient

# The project's fixed "today" (client brief: today is 21 December 2026).
DEFAULT_TODAY = "2026-12-21"
DEFAULT_MODEL = "google_genai:gemini-3.1-flash-lite"
DEFAULT_REQUESTS_PER_MINUTE = 6.0
DEFAULT_REQUEST_TIMEOUT_SECONDS = 60
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_EMBEDDING_DIM = 768
DEFAULT_QDRANT_PATH = "qdrant_data"
DEFAULT_QDRANT_COLLECTION = "quickbasket_help"
DEFAULT_MIN_SCORE = 0.6
DEFAULT_DB_PATH = "db/quickbasket.db"
DEFAULT_FRONTEND_ORIGIN = "http://localhost:3000"
DEFAULT_MAX_MESSAGES_PER_10_MIN = 20


class ModelConfigError(RuntimeError):
    """Raised when the settings needed to build the model are missing or invalid."""


def _setting(name: str, default: str = "") -> str:
    """Read one setting from the environment (load_dotenv makes .env visible)."""
    load_dotenv()
    return (os.getenv(name) or default).strip()


def store_today() -> str:
    """Return the STORE_TODAY date as text, like "2026-12-21" (contract, section 4)."""
    return _setting("STORE_TODAY", DEFAULT_TODAY)


def requests_per_minute() -> float:
    """Return the REQUESTS_PER_MINUTE limit, falling back to 6 when it is not a number."""
    raw = _setting("REQUESTS_PER_MINUTE")
    try:
        value = float(raw) if raw else DEFAULT_REQUESTS_PER_MINUTE
    except ValueError:
        value = DEFAULT_REQUESTS_PER_MINUTE
    return value if value > 0 else DEFAULT_REQUESTS_PER_MINUTE


def get_model() -> Any:
    """Build the chat model named in MODEL, with retries and a rate limiter (S4).

    Returns:
        The chat model, ready to use. Never call this inside store.py, safety.py,
        logs.py or agent.py: those files receive the model as an argument.

    Raises:
        ModelConfigError: if GOOGLE_API_KEY or MODEL is missing.
    """
    api_key = _setting("GOOGLE_API_KEY")
    if not api_key:
        raise ModelConfigError(
            "GOOGLE_API_KEY is missing. Copy .env.example to .env and paste your key "
            "from https://aistudio.google.com (Get API key). Keep the key secret."
        )

    model_name = _setting("MODEL")
    if not model_name:
        raise ModelConfigError(
            "MODEL is missing. Copy .env.example to .env and set "
            "MODEL=google_genai:MODEL-NAME with the exact name from AI Studio."
        )

    rpm = requests_per_minute()
    rate_limiter = InMemoryRateLimiter(
        requests_per_second=rpm / 60.0,
        check_every_n_seconds=0.1,
        max_bucket_size=1.0,
    )
    # No temperature: Gemini 3 keeps its default (S4).
    return init_chat_model(
        model_name,
        max_retries=3,
        timeout=DEFAULT_REQUEST_TIMEOUT_SECONDS,
        rate_limiter=rate_limiter,
    )


def embedding_dim() -> int:
    """Return EMBEDDING_DIM as a positive integer (P3)."""
    raw = _setting("EMBEDDING_DIM", str(DEFAULT_EMBEDDING_DIM))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ModelConfigError(f"EMBEDDING_DIM must be a whole number, got {raw!r}.") from exc
    if value <= 0:
        raise ModelConfigError(f"EMBEDDING_DIM must be positive, got {value}.")
    return value


def get_embeddings() -> Any:
    """Build the embedding model named in EMBEDDING_MODEL (P3, section 4).

    Never sets task_type: LangChain already marks pages and questions correctly.
    """
    api_key = _setting("GOOGLE_API_KEY")
    if not api_key:
        raise ModelConfigError(
            "GOOGLE_API_KEY is missing. Copy .env.example to .env and paste your key "
            "from https://aistudio.google.com (Get API key). Keep the key secret."
        )

    model_name = _setting("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
    if model_name.startswith("fastembed:"):
        raise ModelConfigError(
            "FastEmbed embeddings are not installed. Ask the lead before installing fastembed."
        )

    return GoogleGenerativeAIEmbeddings(
        model=model_name,
        google_api_key=api_key,
        output_dimensionality=embedding_dim(),
    )


def get_vector_client() -> Any:
    """Build the Qdrant client: cloud when QDRANT_URL is set, else local folder (P3)."""
    url = _setting("QDRANT_URL")
    if url:
        return QdrantClient(url=url, api_key=_setting("QDRANT_API_KEY"))
    path = _setting("QDRANT_PATH", DEFAULT_QDRANT_PATH)
    return QdrantClient(path=path)


def qdrant_collection() -> str:
    """Return the help collection name from the settings (K4)."""
    return _setting("QDRANT_COLLECTION", DEFAULT_QDRANT_COLLECTION)


def min_score() -> float:
    """Return the search cutoff from MIN_SCORE, falling back to 0.6 (K7)."""
    raw = _setting("MIN_SCORE")
    try:
        return float(raw) if raw else DEFAULT_MIN_SCORE
    except ValueError:
        return DEFAULT_MIN_SCORE


def frontend_origin() -> str:
    """Return the configured website origin allowed to call the API (A10)."""
    return _setting("FRONTEND_ORIGIN", DEFAULT_FRONTEND_ORIGIN) or DEFAULT_FRONTEND_ORIGIN


def max_messages_per_10_min() -> int:
    """Return the per-customer message limit, falling back to 20 (G15)."""
    raw = _setting("MAX_MESSAGES_PER_10_MIN")
    try:
        value = int(raw) if raw else DEFAULT_MAX_MESSAGES_PER_10_MIN
    except ValueError:
        value = DEFAULT_MAX_MESSAGES_PER_10_MIN
    return value if value > 0 else DEFAULT_MAX_MESSAGES_PER_10_MIN


def db_path() -> str:
    """Return the SQLite database path for tickets and refunds (T1)."""
    return _setting("DB_PATH", DEFAULT_DB_PATH) or DEFAULT_DB_PATH


def check_rag() -> int:
    """Check embeddings and Qdrant for `python -m copilot.config rag` (P3)."""
    try:
        embeddings = get_embeddings()
        client = get_vector_client()
        vector = embeddings.embed_query("QuickBasket help center")
        print(f"Embedding length: {len(vector)}")
        client.get_collections()
        print("Qdrant OK")
        return 0
    except ModelConfigError as exc:
        print(f"Cannot start: {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 - report Qdrant/network errors clearly
        print(f"Qdrant check failed: {type(exc).__name__}")
        return 1


def main() -> int:
    """Check the key and the model, or embeddings and Qdrant with `rag` (S5, P3)."""
    if len(sys.argv) > 1 and sys.argv[1] == "rag":
        return check_rag()

    try:
        model = get_model()
    except ModelConfigError as exc:
        print(f"Cannot start: {exc}")
        return 1

    reply = model.invoke(
        "Reply with exactly one short sentence: confirm you are the QuickBasket support copilot."
    )
    print(getattr(reply, "content", reply))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
