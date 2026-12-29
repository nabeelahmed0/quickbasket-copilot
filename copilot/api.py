"""FastAPI backend for the QuickBasket customer assistant (Feature 5).

All per-app state (sessions, agent and limits) lives inside create_app so two
apps never share tokens, chats or tickets. Session tokens are random, revoked on
logout, and never logged.
"""

from __future__ import annotations

import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from copilot import config
from copilot.customer_agent import (
    _owns_order,
    _ticket_priority_after_create,
    _triage_ticket_fields,
    build_customer_agent,
    chat_once,
    check_login,
    load_customers,
)
from copilot.logs import log_customer_event
from copilot.store import Store

WRONG_LOGIN = "Wrong customer ID or digits."
RATE_LIMITED = "Too many messages. Please wait a moment and try again shortly."
LOCKED_LOGIN = "Too many wrong attempts. Please try again shortly."
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
_LIMIT_WINDOW_SECONDS = 600.0
_LOCK_SECONDS = 600.0
_MAX_WRONG_LOGINS = 5


def _now() -> float:
    """Monotonic clock for the per-app G15/G16 windows (tests monkeypatch it)."""
    return time.monotonic()
_APOLOGY = (
    "I am sorry, something went wrong on our side. "
    "I can create a ticket so our team can help you."
)
_TICKET_SENTENCE = "Our team replies within 24 hours."
_PRIORITY = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}
_PUBLIC_TICKET_FIELDS = ("ticket_id", "status", "summary", "order_id", "staff_reply")


class LoginRequest(BaseModel):
    customer_id: Any = ""
    last4: Any = ""


class ChatRequest(BaseModel):
    chat_id: str
    message: str


def _detect_handover(message: str) -> str | None:
    """Call Feature 6's handover detector when it is available."""
    try:
        from copilot.tickets import detect_handover
    except Exception:  # noqa: BLE001 - Feature 6 may not be installed yet
        return None
    return detect_handover(message)


def _default_desk() -> Any:
    from copilot.tickets import TicketDesk

    try:
        return TicketDesk(db_path=config.db_path())
    except TypeError:
        return TicketDesk(":memory:")


def _default_search() -> Any:
    from copilot.knowledge import HelpSearch

    return HelpSearch(
        config.get_vector_client(),
        config.get_embeddings(),
        collection=config.qdrant_collection(),
        min_score=config.min_score(),
    )


def _ticket_reply(reply: str, ticket: dict[str, Any]) -> str:
    ticket_id = str(ticket.get("ticket_id", ""))
    status = str(ticket.get("status", "open"))
    suffix = f"Ticket {ticket_id} ({status}). {_TICKET_SENTENCE}"
    if ticket_id and ticket_id in reply and _TICKET_SENTENCE in reply:
        return reply
    base = reply.rstrip()
    return f"{base}\n\n{suffix}".strip() if base else suffix


def create_app(
    model: Any = None,
    store: Any = None,
    desk: Any = None,
    search: Any = None,
    customers: dict[str, dict[str, Any]] | None = None,
    log_path: str = "logs/copilot.jsonl",
    frontend_origin: str | None = None,
    max_messages: int | None = None,
) -> FastAPI:
    """Build one FastAPI app with its own sessions, agent and counters."""
    if model is None:
        model = config.get_model()
    if store is None:
        store = Store(db_path=config.db_path())
    if desk is None:
        desk = _default_desk()
    if search is None:
        search = _default_search()
    if customers is None:
        customers = load_customers()
    origin = frontend_origin if frontend_origin is not None else config.frontend_origin()
    limit = max_messages if max_messages is not None else config.max_messages_per_10_min()

    agent = build_customer_agent(
        model,
        store,
        desk,
        search,
        customers,
        log_path=log_path,
    )
    sessions: dict[str, str] = {}
    chat_times: dict[str, list[float]] = {}
    login_failures: dict[str, list[float]] = {}
    locks: dict[str, float] = {}

    def _recent(times: list[float], now: float) -> list[float]:
        cutoff = now - _LIMIT_WINDOW_SECONDS
        return [stamp for stamp in times if stamp > cutoff]

    def _chat_allowed(customer_id: str) -> bool:
        now = _now()
        times = _recent(chat_times.get(customer_id, []), now)
        if len(times) >= limit:
            chat_times[customer_id] = times
            return False
        times.append(now)
        chat_times[customer_id] = times
        return True

    def _login_locked(customer_id: str) -> bool:
        now = _now()
        lock_until = locks.get(customer_id)
        if lock_until is None:
            return False
        if now < lock_until:
            return True
        locks.pop(customer_id, None)
        login_failures.pop(customer_id, None)
        return False

    def _record_wrong_login(customer_id: str) -> None:
        now = _now()
        failures = _recent(login_failures.get(customer_id, []), now)
        failures.append(now)
        login_failures[customer_id] = failures
        if len(failures) >= _MAX_WRONG_LOGINS:
            locks[customer_id] = now + _LOCK_SECONDS

    app = FastAPI(title="QuickBasket Customer Assistant")
    app.state.max_messages = limit
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _require_token(authorization: str | None = Header(default=None)) -> str:
        if not authorization:
            raise HTTPException(status_code=401, detail="Not authenticated")
        parts = authorization.split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise HTTPException(status_code=401, detail="Not authenticated")
        token = parts[1].strip()
        if not token or token not in sessions:
            raise HTTPException(status_code=401, detail="Not authenticated")
        return token

    @app.get("/", include_in_schema=False)
    def web_chat() -> FileResponse:
        """Serve the plain HTML customer web chat (Feature 7, W8)."""
        return FileResponse(WEB_DIR / "index.html")

    if WEB_DIR.is_dir():
        app.mount("/web", StaticFiles(directory=str(WEB_DIR)), name="web")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/login")
    def login(body: LoginRequest) -> dict[str, str]:
        customer_id = body.customer_id if isinstance(body.customer_id, str) else ""
        key = customer_id.strip()
        if _login_locked(key):
            raise HTTPException(status_code=429, detail=LOCKED_LOGIN)
        if not check_login(customers, customer_id, body.last4):
            log_id = key if key else "unknown"
            log_customer_event(
                log_path, log_id, "login", level="WARNING", ok=False
            )
            _record_wrong_login(key)
            raise HTTPException(status_code=401, detail=WRONG_LOGIN)
        token = secrets.token_urlsafe(32)
        sessions[token] = customer_id
        login_failures.pop(key, None)
        locks.pop(key, None)
        log_customer_event(log_path, customer_id, "login", level="INFO", ok=True)
        customer = customers[customer_id]
        return {
            "token": token,
            "customer_id": customer_id,
            "name": str(customer.get("name", "")),
        }

    @app.post("/api/logout")
    def logout(token: str = Depends(_require_token)) -> dict[str, bool]:
        sessions.pop(token, None)
        return {"ok": True}

    @app.post("/api/chat")
    def chat(body: ChatRequest, token: str = Depends(_require_token)) -> dict[str, Any]:
        customer_id = sessions[token]
        chat_id = body.chat_id
        message = body.message
        thread_id = f"{customer_id}:{chat_id}"

        if not _chat_allowed(customer_id):
            log_customer_event(
                log_path,
                customer_id,
                "rate_limited",
                level="WARNING",
                thread_id=thread_id,
            )
            raise HTTPException(status_code=429, detail=RATE_LIMITED)

        handover_ticket: dict[str, str] | None = None
        reason = _detect_handover(message)
        if reason:
            try:
                summary = message.strip()[:200] or "Customer asked for human support"
                fields = _triage_ticket_fields(
                    model, desk, message, summary, reason
                )
                order_id = (
                    _owns_order(customer_id, fields["order_id"], customers)
                    if fields.get("order_id")
                    else None
                )
                created = desk.create(
                    customer_id,
                    reason,
                    fields["summary"],
                    category=fields["category"],
                    priority=fields["priority"],
                    order_id=order_id,
                    chat_summary=message,
                )
                if isinstance(created, dict) and created.get("ok"):
                    ticket_id = str(created.get("ticket_id"))
                    status = str(created.get("status", "open"))
                    handover_ticket = {"ticket_id": ticket_id, "status": status}
                    log_customer_event(
                        log_path,
                        customer_id,
                        "escalated",
                        thread_id=thread_id,
                        reason=reason,
                        ticket_id=ticket_id,
                    )
                    priority = _ticket_priority_after_create(
                        desk, ticket_id, fields["priority"]
                    )
                    if not created.get("existing"):
                        log_customer_event(
                            log_path,
                            customer_id,
                            "ticket_created",
                            thread_id=thread_id,
                            ticket_id=ticket_id,
                            reason=reason,
                            priority=priority,
                        )
            except Exception as exc:  # noqa: BLE001 - never crash the chat
                log_customer_event(
                    log_path,
                    customer_id,
                    "error",
                    level="ERROR",
                    thread_id=thread_id,
                    where="handover",
                    error=str(exc),
                )

        try:
            outcome = chat_once(agent, customer_id, chat_id, message)
            reply = str(outcome.get("reply", ""))
            sources = list(outcome.get("sources", []))
            ticket = outcome.get("ticket")
        except Exception as exc:  # noqa: BLE001 - A11 safe fallback
            log_customer_event(
                log_path,
                customer_id,
                "error",
                level="ERROR",
                thread_id=thread_id,
                where="chat",
                error=str(exc),
            )
            reply = _APOLOGY
            sources = []
            ticket = None

        if handover_ticket is not None:
            ticket = handover_ticket
        if ticket is not None and isinstance(ticket, dict):
            reply = _ticket_reply(reply, ticket)

        return {
            "chat_id": chat_id,
            "reply": reply,
            "sources": sources,
            "ticket": ticket,
        }

    @app.get("/api/tickets")
    def list_tickets(token: str = Depends(_require_token)) -> dict[str, Any]:
        customer_id = sessions[token]
        try:
            raw_tickets = desk.for_customer(customer_id)
        except Exception as exc:  # noqa: BLE001 - never crash the backend
            log_customer_event(
                log_path,
                customer_id,
                "error",
                level="ERROR",
                where="tickets",
                error=str(exc),
            )
            return {"tickets": []}
        public = [
            {field: ticket.get(field) for field in _PUBLIC_TICKET_FIELDS}
            for ticket in raw_tickets
            if isinstance(ticket, dict)
        ]
        return {"tickets": public}

    return app
