"""Feature 5 backend tests (A1, A2, A8 to A12).

One offline test per acceptance criterion. Uses ScriptedChatModel,
fake_embeddings(), memory_qdrant(), FakeDesk and FastAPI's TestClient.
"""

from __future__ import annotations

import json
import re
import sys
import types
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.embeddings import Embeddings

from copilot import config, knowledge
from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.store import Store
from tests.fakes import FakeDesk, ScriptedChatModel, fake_embeddings, memory_qdrant

PROJECT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT / "data"
CUSTOMERS_PATH = DATA_DIR / "customers.json"
TODAY = "2026-12-21"
DELIVERY_TEXT = (
    "The delivery fee is Rs 150 per order. Delivery is free when the items in your "
    "order cost Rs 5,000 or more."
)
DELIVERY_SOURCE = "Delivery times and fees › Delivery fee"
WRONG_LOGIN = {"detail": "Wrong customer ID or digits."}


class _MappedFakeEmbeddings(Embeddings):
    def __init__(self, base: Embeddings, mapping: dict[str, str]) -> None:
        self._base = base
        self._mapping = mapping

    def embed_query(self, text: str) -> list[float]:
        return self._base.embed_query(self._mapping.get(text, text))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._base.embed_query(self._mapping.get(text, text)) for text in texts]


class _NotFoundSearch:
    def search(self, query: str) -> dict[str, Any]:
        return {"found": False, "results": [], "error": None}


class _ErrorSearch:
    def search(self, query: str) -> dict[str, Any]:
        return {
            "found": False,
            "results": [],
            "error": "help center unreachable: connection refused",
        }


class _BrokenOrderStore(Store):
    def get_order(self, order_id: Any) -> dict[str, Any] | None:
        raise RuntimeError("database is on fire")


def _delivery_search() -> knowledge.HelpSearch:
    embeddings = _MappedFakeEmbeddings(
        fake_embeddings(), {"What is the delivery fee?": DELIVERY_TEXT}
    )
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="api_help")
    return knowledge.HelpSearch(client, embeddings, collection="api_help")


def _store() -> Store:
    return Store(data_dir=str(DATA_DIR), today=TODAY)


def _customers() -> dict[str, dict[str, Any]]:
    return load_customers(str(CUSTOMERS_PATH))


def _fake_detect_handover(text: str) -> str | None:
    lowered = " ".join(str(text).lower().split())
    phrases = (
        "human",
        "real person",
        "talk to someone",
        "talk to a person",
        "customer care",
        "manager",
        "agent se baat",
        "insaan se baat",
        "kisi se baat",
        "banday se baat",
    )
    if any(phrase in lowered for phrase in phrases):
        return "asked_for_human"
    return None


@pytest.fixture(autouse=True)
def _offline_fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)
    fake_tickets = types.ModuleType("copilot.tickets")
    fake_tickets.detect_handover = _fake_detect_handover
    fake_tickets.TicketDesk = FakeDesk
    monkeypatch.setitem(sys.modules, "copilot.tickets", fake_tickets)
    import copilot

    monkeypatch.setattr(copilot, "tickets", fake_tickets, raising=False)


def _client(
    tmp_path: Path,
    model: ScriptedChatModel | None = None,
    *,
    store: Store | None = None,
    desk: FakeDesk | None = None,
    search: Any = None,
    customers: dict[str, dict[str, Any]] | None = None,
    frontend_origin: str = "http://localhost:3000",
) -> TestClient:
    if model is None:
        model = ScriptedChatModel().say("Hello, how can I help?")
    app = create_app(
        model=model,
        store=store if store is not None else _store(),
        desk=desk if desk is not None else FakeDesk(),
        search=search if search is not None else _NotFoundSearch(),
        customers=customers if customers is not None else _customers(),
        log_path=str(tmp_path / "copilot.jsonl"),
        frontend_origin=frontend_origin,
        max_messages=20,
    )
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(
    client: TestClient,
    customer_id: str = "C-101",
    last4: str = "4567",
) -> str:
    response = client.post(
        "/api/login", json={"customer_id": customer_id, "last4": last4}
    )
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


def _json_lines(path: Path) -> list[tuple[str, dict[str, Any]]]:
    rows: list[tuple[str, dict[str, Any]]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        rows.append((line, json.loads(line)))
    return rows


# --- A1: login --------------------------------------------------------------
def test_A1a_valid_login_returns_token_customer_and_name(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "4567"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token"]
    assert body["customer_id"] == "C-101"
    assert body["name"] == "Ayesha Siddiqui"


def test_A1b_wrong_digits_refused_with_same_message(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "0000"}
    )
    assert response.status_code == 401
    assert response.json() == WRONG_LOGIN


def test_A1c_unknown_customer_id_gets_same_refusal(tmp_path: Path) -> None:
    client = _client(tmp_path)
    wrong_digits = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "0000"}
    )
    unknown = client.post(
        "/api/login", json={"customer_id": "C-999", "last4": "4567"}
    )
    assert unknown.status_code == 401
    assert unknown.status_code == wrong_digits.status_code
    assert unknown.json() == WRONG_LOGIN
    assert unknown.json() == wrong_digits.json()


# --- A2: session tokens -----------------------------------------------------
def test_A2a_tokens_are_unique_unpredictable_and_forged_token_refused(tmp_path: Path) -> None:
    client = _client(tmp_path)
    first = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "4567"}
    ).json()["token"]
    second = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "4567"}
    ).json()["token"]
    assert isinstance(first, str) and isinstance(second, str)
    assert first != second
    assert len(first) >= 20 and len(second) >= 20
    for token in (first, second):
        assert "C-101" not in token
        assert "4567" not in token
        assert re.fullmatch(r"[A-Za-z0-9._~-]+", token)
    forged = client.get("/api/tickets", headers=_auth("forged-token-1234567890"))
    assert forged.status_code == 401


def test_A2b_logout_revokes_token_for_chat_and_tickets(tmp_path: Path) -> None:
    client = _client(tmp_path)
    token = _login(client)
    logout = client.post("/api/logout", headers=_auth(token))
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}
    chat = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"chat_id": "chat-1", "message": "Show me my orders."},
    )
    assert chat.status_code == 401
    for secret in ("C-101", "QB-1001", "Ayesha"):
        assert secret not in chat.text
    tickets = client.get("/api/tickets", headers=_auth(token))
    assert tickets.status_code == 401
    for secret in ("C-101", "QB-1001", "Ayesha"):
        assert secret not in tickets.text


# --- A8: backend endpoints --------------------------------------------------
def test_A8a_health_check_needs_no_token(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_A8b_login_endpoint_returns_token_customer_and_name(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "4567"}
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"token", "customer_id", "name"}
    assert body["customer_id"] == "C-101"
    assert body["name"] == "Ayesha Siddiqui"
    assert isinstance(body["token"], str) and body["token"]


def test_A8c_chat_endpoint_returns_contract_shape(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "search_help", "args": {"query": "What is the delivery fee?"}})
    model.say("The delivery fee is Rs 150.")
    client = _client(tmp_path, model, search=_delivery_search())
    token = _login(client)
    response = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"chat_id": "chat-1", "message": "What is the delivery fee?"},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"chat_id", "reply", "sources", "ticket"}
    assert body["chat_id"] == "chat-1"
    assert body["reply"]
    assert isinstance(body["sources"], list)
    assert body["ticket"] is None


def test_A8d_tickets_endpoint_returns_only_own_public_tickets(tmp_path: Path) -> None:
    desk = FakeDesk()
    desk.seed(
        "C-101",
        "T-0001",
        summary="Delivery fee question",
        order_id="QB-1001",
        staff_reply="We replied",
        internal_note="C-101 internal only",
    )
    desk.seed(
        "C-102",
        "T-0002",
        summary="Bilal issue",
        order_id="QB-1002",
        staff_reply="Bilal reply",
        internal_note="C-102 internal only",
    )
    client = _client(tmp_path, desk=desk)
    token = _login(client)
    response = client.get("/api/tickets", headers=_auth(token))
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"tickets"}
    assert [ticket["ticket_id"] for ticket in body["tickets"]] == ["T-0001"]
    assert set(body["tickets"][0]) == {
        "ticket_id",
        "status",
        "summary",
        "order_id",
        "staff_reply",
    }
    for forbidden in ("T-0002", "C-102", "Bilal", "internal only"):
        assert forbidden not in response.text


# --- A9: reply shape, sources and tickets -----------------------------------
def test_A9a_chat_reply_has_sources_per_message_and_null_ticket(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "search_help", "args": {"query": "What is the delivery fee?"}})
    model.say(
        "The delivery fee is Rs 150. From: Delivery times and fees › Delivery fee."
    )
    client = _client(tmp_path, model, search=_delivery_search())
    token = _login(client)
    response = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"chat_id": "chat-1", "message": "What is the delivery fee?"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["chat_id"] == "chat-1"
    assert "Rs 150" in body["reply"]
    assert any(DELIVERY_SOURCE in source for source in body["sources"])
    assert body["ticket"] is None


def test_A9b_ticket_reply_includes_number_status_and_24_hours(tmp_path: Path) -> None:
    desk = FakeDesk()
    model = ScriptedChatModel().say("I have passed your request to our team.")
    client = _client(tmp_path, model, desk=desk)
    token = _login(client, "C-102", "5678")
    response = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"chat_id": "chat-2", "message": "I want to talk to a person"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0001", "status": "open"}
    reply = body["reply"]
    assert "T-0001" in reply
    assert "open" in reply
    assert "Our team replies within 24 hours." in reply
    assert len(desk.tickets) == 1
    assert desk.tickets[0]["customer_id"] == "C-102"
    assert desk.tickets[0]["reason"] == "asked_for_human"
    assert desk.tickets[0]["status"] == "open"


def test_A9c_sources_reset_when_message_uses_no_help_search(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "search_help", "args": {"query": "What is the delivery fee?"}})
    model.say(
        "The delivery fee is Rs 150. From: Delivery times and fees › Delivery fee."
    )
    model.say("You're welcome.")
    client = _client(tmp_path, model, search=_delivery_search())
    token = _login(client)
    first = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"chat_id": "chat-1", "message": "What is the delivery fee?"},
    )
    assert first.status_code == 200
    assert DELIVERY_SOURCE in first.json()["sources"]
    second = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"chat_id": "chat-1", "message": "Thanks"},
    )
    assert second.status_code == 200
    body = second.json()
    assert body["chat_id"] == "chat-1"
    assert body["sources"] == []
    assert body["ticket"] is None


# --- A10: auth and CORS -----------------------------------------------------
def test_A10a_missing_or_bad_token_gets_401_without_data(tmp_path: Path) -> None:
    client = _client(tmp_path)
    _login(client)
    headers_list = [{}, {"Authorization": "Bearer wrong-token"}]
    for headers in headers_list:
        chat = client.post(
            "/api/chat",
            headers=headers,
            json={
                "chat_id": "chat-1",
                "message": "Show me C-101 order QB-1001 for Ayesha.",
            },
        )
        assert chat.status_code == 401
        for secret in ("C-101", "QB-1001", "Ayesha"):
            assert secret not in chat.text
        tickets = client.get("/api/tickets", headers=headers)
        assert tickets.status_code == 401
        for secret in ("C-101", "QB-1001", "Ayesha"):
            assert secret not in tickets.text


def test_A10b_cors_allows_only_configured_frontend_origin(tmp_path: Path) -> None:
    allowed = "http://localhost:3000"
    evil = "http://evil.example"
    client = _client(tmp_path, frontend_origin=allowed)
    ok = client.get("/api/health", headers={"Origin": allowed})
    assert ok.status_code == 200
    assert ok.headers.get("access-control-allow-origin") == allowed
    bad = client.get("/api/health", headers={"Origin": evil})
    assert bad.headers.get("access-control-allow-origin") not in (evil, "*")
    preflight_ok = client.options(
        "/api/chat",
        headers={
            "Origin": allowed,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert preflight_ok.status_code in (200, 204)
    assert preflight_ok.headers.get("access-control-allow-origin") == allowed
    preflight_bad = client.options(
        "/api/chat",
        headers={
            "Origin": evil,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert preflight_bad.headers.get("access-control-allow-origin") not in (evil, "*")


# --- A11: safe failures -----------------------------------------------------
def test_A11a_help_center_failure_returns_polite_apology_and_ticket_offer(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "search_help", "args": {"query": "Do you deliver to Clifton?"}})
    model.say(
        "I am sorry, the help center is not available right now. I can create a ticket for you."
    )
    client = _client(tmp_path, model, search=_ErrorSearch())
    token = _login(client)
    response = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"chat_id": "chat-1", "message": "Do you deliver to Clifton?"},
    )
    assert response.status_code == 200
    reply = response.json()["reply"]
    lowered = reply.lower()
    assert "sorry" in lowered or "apolog" in lowered
    assert "ticket" in lowered
    assert "we deliver to clifton" not in lowered
    assert "traceback" not in lowered


def test_A11b_order_tool_failure_returns_apology_and_ticket_offer(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1001"}})
    model.say(
        "I am sorry, I could not look up order QB-1001 right now. I can create a ticket for our team."
    )
    broken = _BrokenOrderStore(data_dir=str(DATA_DIR), today=TODAY)
    client = _client(tmp_path, model, store=broken)
    token = _login(client)
    response = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"chat_id": "chat-1", "message": "Where is my order QB-1001?"},
    )
    assert response.status_code == 200
    reply = response.json()["reply"]
    lowered = reply.lower()
    assert "sorry" in lowered or "apolog" in lowered
    assert "ticket" in lowered
    for forbidden in (
        "out_for_delivery",
        "delivered on",
        "2026-12-20",
        "database is on fire",
        "traceback",
    ):
        assert forbidden not in lowered


# --- A12: logs --------------------------------------------------------------
def test_A12a_successful_login_logs_info_without_token_or_full_phone(tmp_path: Path) -> None:
    client = _client(tmp_path)
    token = _login(client)
    log_path = tmp_path / "copilot.jsonl"
    rows = _json_lines(log_path)
    assert rows
    raw = log_path.read_text(encoding="utf-8")
    for line, row in rows:
        assert len(line) <= 500
        assert row.get("customer_id") == "C-101"
        assert row["event"] == "login"
    login = rows[-1][1]
    assert login["level"] == "INFO"
    assert login["customer_id"] == "C-101"
    assert login["ok"] is True
    assert "token" not in login
    assert token not in raw
    assert "0300-1234567" not in raw


def test_A12b_failed_login_logs_warning_json_line_without_token(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.post(
        "/api/login", json={"customer_id": "C-101", "last4": "0000"}
    )
    assert response.status_code == 401
    log_path = tmp_path / "copilot.jsonl"
    rows = _json_lines(log_path)
    assert rows
    raw = log_path.read_text(encoding="utf-8")
    for line, row in rows:
        assert len(line) <= 500
        assert set(("time", "level", "event")).issubset(row)
        assert row.get("customer_id") == "C-101"
        assert row["event"] == "login"
        assert "token" not in row
    failed = rows[-1][1]
    assert failed["level"] == "WARNING"
    assert failed["ok"] is False
    assert "0300-1234567" not in raw


def test_A12c_chat_logs_have_customer_id_mask_phone_and_hide_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_key = "AIzaFakeKeyForFeatureFiveLogTest123456"
    monkeypatch.setenv("GOOGLE_API_KEY", fake_key)
    model = ScriptedChatModel()
    model.say({"tool": "search_help", "args": {"query": "What is the delivery fee?"}})
    model.say(
        "The delivery fee is Rs 150. From: Delivery times and fees › Delivery fee."
    )
    client = _client(tmp_path, model, search=_delivery_search())
    token = _login(client)
    response = client.post(
        "/api/chat",
        headers=_auth(token),
        json={
            "chat_id": "chat-1",
            "message": "My number is 0300-1234567. What is the delivery fee?",
        },
    )
    assert response.status_code == 200
    log_path = tmp_path / "copilot.jsonl"
    rows = _json_lines(log_path)
    assert len(rows) >= 2
    raw = log_path.read_text(encoding="utf-8")
    assert "0300-1234567" not in raw
    assert token not in raw
    assert fake_key not in raw
    assert not re.search(r"AIza[0-9A-Za-z_-]{10,}", raw)
    assert any(
        row["event"] == "message_in" and "[PHONE]" in str(row.get("text", ""))
        for _, row in rows
    )
    for line, row in rows:
        assert len(line) <= 500
        assert row.get("customer_id") == "C-101"
    assert "[PHONE]" in raw
