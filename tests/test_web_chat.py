"""Feature 7 web chat smoke tests (W8 offline checks).

The full W1 to W8 behaviour is verified manually in a browser using the
checklist in specs/07-web-chat/tasks.md. These tests stay offline with fakes
and check that the page/assets are served without secrets or external calls.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.store import Store
from tests.fakes import FakeDesk, ScriptedChatModel

PROJECT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT / "web"
DATA_DIR = PROJECT / "data"
CUSTOMERS_PATH = DATA_DIR / "customers.json"
TODAY = "2026-12-21"


class _NoSearch:
    def search(self, query: str) -> dict[str, Any]:
        return {"found": False, "results": [], "error": None}


def _client(tmp_path: Path) -> TestClient:
    app = create_app(
        model=ScriptedChatModel().say("Hello, how can I help?"),
        store=Store(data_dir=str(DATA_DIR), today=TODAY),
        desk=FakeDesk(),
        search=_NoSearch(),
        customers=load_customers(str(CUSTOMERS_PATH)),
        log_path=str(tmp_path / "copilot.jsonl"),
        frontend_origin="http://localhost:3000",
        max_messages=20,
    )
    return TestClient(app)


def _web_file(name: str) -> str:
    return (WEB_DIR / name).read_text(encoding="utf-8")


def test_W8a_page_served_without_secrets_or_external_calls(tmp_path: Path) -> None:
    client = _client(tmp_path)
    root = client.get("/")
    assert root.status_code == 200
    assert "text/html" in root.headers.get("content-type", "")
    for marker in (
        "Log in",
        "Send",
        "Talk to a person",
        "My tickets",
        "New chat",
        "Log out",
        "typing…",
        "No tickets yet.",
    ):
        assert marker in root.text

    for name in ("styles.css", "app.js"):
        response = client.get(f"/web/{name}")
        assert response.status_code == 200
        assert response.text

    combined = "\n".join(_web_file(name) for name in ("index.html", "styles.css", "app.js"))
    for forbidden in ("API_KEY", "api_key", "QB-SECRET", "GOOGLE_API_KEY", "QDRANT_API_KEY"):
        assert forbidden not in combined
    assert "http://" not in combined
    assert "https://" not in combined
    for path in ("/api/login", "/api/logout", "/api/chat", "/api/tickets"):
        assert path in combined


def test_W8b_page_has_mobile_viewport_and_responsive_rules() -> None:
    html = _web_file("index.html")
    css = _web_file("styles.css")
    assert 'name="viewport"' in html
    assert "width=device-width" in html
    assert "@media" in css
    assert "flex-wrap" in css
    assert "overflow-wrap" in css
