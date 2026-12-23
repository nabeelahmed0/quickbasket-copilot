"""Tickets, handover detection and the staff desk (Feature 6, T1 to T13).

Plain Python and SQLite only: no AI, no model, no network.  Every ticket this
module stores belongs to one TicketDesk instance and one database path, so two
desks with different files never share records (T1, X3).
"""

from __future__ import annotations

import re
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii
from copilot.store import CATEGORIES, PRIORITIES, normalize_order_id

# T4 / section 4: reason -> default priority.
REASONS: dict[str, str] = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}

# T3: ticket statuses and allowed moves.
STATUSES: set[str] = {
    "open",
    "in_progress",
    "waiting_on_customer",
    "resolved",
    "closed",
}
MOVES: dict[str, list[str]] = {
    "open": ["in_progress", "waiting_on_customer", "resolved"],
    "in_progress": ["waiting_on_customer", "resolved"],
    "waiting_on_customer": ["in_progress", "resolved"],
    "resolved": ["closed", "in_progress"],
    "closed": [],
}

_PRIORITY_RANK: dict[str, int] = {
    "low": 0,
    "normal": 1,
    "high": 2,
    "urgent": 3,
}

# R21 safety words (whole words, any capitals).
SAFETY_WORDS: tuple[str, ...] = (
    "fire",
    "smoke",
    "spark",
    "sparks",
    "shock",
    "burn",
    "burnt",
    "poison",
    "poisoning",
    "vomit",
    "vomiting",
    "sick",
    "hospital",
    "aag",
    "dhuan",
    "dhuaan",
    "bimar",
    "bimaar",
    "ulti",
)

# R22 legal or public complaint words.
LEGAL_WORDS: tuple[str, ...] = (
    "lawyer",
    "wakeel",
    "court",
    "police",
    "legal",
    "viral",
    "social media",
    "facebook",
    "tiktok",
)

# T5 phrases that ask for a person.
HUMAN_PHRASES: tuple[str, ...] = (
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

_OPEN_EXCLUDED = ("resolved", "closed")


def _contains_any(text: Any, words: tuple[str, ...]) -> bool:
    """True when text contains one of the words/phrases as whole words.

    Capitals and extra spaces inside a phrase are ignored.
    """
    lowered = str(text or "").lower()
    if not lowered:
        return False
    patterns = [
        r"\s+".join(re.escape(part) for part in word.split())
        for word in words
    ]
    regex = r"(?<!\w)(?:" + "|".join(patterns) + r")(?!\w)"
    return re.search(regex, lowered) is not None


def has_safety_word(text: Any) -> bool:
    """True when the text contains an R21 safety word."""
    return _contains_any(text, SAFETY_WORDS)


def has_legal_word(text: Any) -> bool:
    """True when the text contains an R22 legal/public word."""
    return _contains_any(text, LEGAL_WORDS)


def detect_handover(text: Any) -> str | None:
    """Return the handover reason for a customer message, or None (T4, T5)."""
    if has_safety_word(text):
        return "safety"
    if has_legal_word(text):
        return "legal"
    if _contains_any(text, HUMAN_PHRASES):
        return "asked_for_human"
    return None


def _now_after(previous: Any = None) -> str:
    """An ISO timestamp with microseconds, strictly after previous."""
    now = datetime.now()
    if isinstance(previous, str) and previous:
        try:
            old = datetime.fromisoformat(previous)
        except ValueError:
            old = None
        if old is not None and now <= old:
            now = old + timedelta(microseconds=1)
    return now.isoformat(timespec="microseconds")


def _higher_priority(first: str, second: str | None) -> str:
    """The higher of two known priorities."""
    if second is None:
        return first
    if _PRIORITY_RANK.get(second, -1) > _PRIORITY_RANK.get(first, -1):
        return second
    return first


class TicketDesk:
    """One SQLite-backed staff ticket desk (section 4, T1 to T13)."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tickets (
                    ticket_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    order_id TEXT,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    chat_summary TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    staff_reply TEXT,
                    internal_note TEXT NOT NULL DEFAULT '',
                    refund_sku TEXT,
                    refund_amount INTEGER,
                    refund_reason TEXT
                )
                """
            )
            self._conn.commit()

    # --- reads -------------------------------------------------------------
    def get(self, ticket_id: Any) -> dict[str, Any] | None:
        """Every T2 field of one ticket, or None when it does not exist."""
        key = str(ticket_id).strip() if ticket_id is not None else ""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE ticket_id = ?", (key,)
            ).fetchone()
        return dict(row) if row is not None else None

    def for_customer(self, customer_id: Any) -> list[dict[str, Any]]:
        """The customer's own tickets with only their public fields (T10)."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT ticket_id, status, summary, order_id, staff_reply
                FROM tickets
                WHERE customer_id = ?
                ORDER BY ticket_id
                """,
                (str(customer_id),),
            ).fetchall()
        return [dict(row) for row in rows]

    def open_tickets(self) -> list[dict[str, Any]]:
        """Open tickets: urgent/high/normal/low, oldest first in a priority (T11)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM tickets WHERE status NOT IN (?, ?)",
                _OPEN_EXCLUDED,
            ).fetchall()
        tickets = [dict(row) for row in rows]
        tickets.sort(
            key=lambda ticket: (
                -_PRIORITY_RANK.get(str(ticket.get("priority")), -1),
                str(ticket.get("created_at", "")),
                str(ticket.get("ticket_id", "")),
            )
        )
        return tickets

    # --- creation ----------------------------------------------------------
    def create(
        self,
        customer_id: Any,
        reason: Any,
        summary: Any,
        category: str = "other",
        priority: str | None = None,
        order_id: Any = None,
        chat_summary: Any = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a ticket, or reuse an open duplicate (T2, T4, T6, T7, T8)."""
        if not isinstance(customer_id, str) or not customer_id.strip():
            return {"ok": False, "error": "customer_id is required"}
        if not isinstance(reason, str) or reason not in REASONS:
            return {"ok": False, "error": f"unknown reason: {reason!r}"}
        if not isinstance(summary, str) or not summary.strip() or len(summary) > 200:
            return {"ok": False, "error": "summary must be 1 to 200 characters"}
        if category not in CATEGORIES:
            return {"ok": False, "error": f"unknown category: {category!r}"}
        if priority is not None and priority not in PRIORITIES:
            return {"ok": False, "error": f"unknown priority: {priority!r}"}

        normalised_order: str | None = None
        if order_id not in (None, ""):
            normalised_order = normalize_order_id(order_id)
            if normalised_order is None:
                return {"ok": False, "error": f"not an order ID: {order_id!r}"}

        final_priority = _higher_priority(REASONS[reason], priority)
        masked_chat = mask_pii(
            chat_summary if isinstance(chat_summary, str) else str(chat_summary or "")
        )[:500]

        refund_sku: str | None = None
        refund_amount: int | None = None
        refund_reason: str | None = None
        if refund is not None:
            if not isinstance(refund, dict):
                return {"ok": False, "error": "refund must be a mapping"}
            sku = refund.get("sku")
            refund_sku = str(sku) if sku not in (None, "") else None
            raw_amount = refund.get("amount")
            if raw_amount is not None:
                try:
                    refund_amount = int(raw_amount)
                except (TypeError, ValueError):
                    return {"ok": False, "error": "refund amount must be a number"}
            refund_reason = refund.get("refund_reason")

        with self._lock:
            duplicate = self._find_open_duplicate(
                str(customer_id), str(reason), normalised_order
            )
            if duplicate is not None:
                note = f"Duplicate handover: {summary}"
                old_note = str(duplicate.get("internal_note") or "")
                combined = f"{old_note}\n{note}" if old_note else note
                updated = _now_after(duplicate.get("updated_at"))
                self._conn.execute(
                    "UPDATE tickets SET internal_note = ?, updated_at = ? WHERE ticket_id = ?",
                    (combined, updated, duplicate["ticket_id"]),
                )
                self._conn.commit()
                return {
                    "ok": True,
                    "ticket_id": duplicate["ticket_id"],
                    "status": duplicate["status"],
                    "existing": True,
                }

            ticket_id = self._next_ticket_id()
            now = _now_after()
            self._conn.execute(
                """
                INSERT INTO tickets (
                    ticket_id, customer_id, order_id, category, priority, status,
                    reason, summary, chat_summary, created_at, updated_at,
                    staff_reply, internal_note, refund_sku, refund_amount, refund_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    customer_id,
                    normalised_order,
                    category,
                    final_priority,
                    "open",
                    reason,
                    summary,
                    masked_chat,
                    now,
                    now,
                    None,
                    "",
                    refund_sku,
                    refund_amount,
                    refund_reason,
                ),
            )
            self._conn.commit()
            return {
                "ok": True,
                "ticket_id": ticket_id,
                "status": "open",
                "existing": False,
            }

    def _find_open_duplicate(
        self, customer_id: str, reason: str, order_id: str | None
    ) -> dict[str, Any] | None:
        if order_id is not None:
            row = self._conn.execute(
                """
                SELECT * FROM tickets
                WHERE customer_id = ? AND order_id = ?
                  AND status NOT IN (?, ?)
                ORDER BY created_at, ticket_id
                LIMIT 1
                """,
                (customer_id, order_id, *_OPEN_EXCLUDED),
            ).fetchone()
        else:
            row = self._conn.execute(
                """
                SELECT * FROM tickets
                WHERE customer_id = ? AND order_id IS NULL AND reason = ?
                  AND status NOT IN (?, ?)
                ORDER BY created_at, ticket_id
                LIMIT 1
                """,
                (customer_id, reason, *_OPEN_EXCLUDED),
            ).fetchone()
        return dict(row) if row is not None else None

    def _next_ticket_id(self) -> str:
        rows = self._conn.execute("SELECT ticket_id FROM tickets").fetchall()
        highest = 0
        for row in rows:
            match = re.fullmatch(r"T-(\d+)", str(row["ticket_id"]))
            if match:
                highest = max(highest, int(match.group(1)))
        return f"T-{highest + 1:04d}"

    # --- updates -----------------------------------------------------------
    def set_status(self, ticket_id: Any, status: Any) -> dict[str, Any]:
        """Apply one allowed T3 status move, or refuse and change nothing."""
        ticket = self.get(ticket_id)
        if ticket is None:
            return {"ok": False, "error": f"ticket not found: {ticket_id}"}
        if status not in STATUSES:
            return {"ok": False, "error": f"unknown status: {status!r}"}
        current = str(ticket["status"])
        if status not in MOVES.get(current, []):
            return {
                "ok": False,
                "error": f"cannot change status from {current} to {status}",
            }
        updated = _now_after(ticket.get("updated_at"))
        with self._lock:
            self._conn.execute(
                "UPDATE tickets SET status = ?, updated_at = ? WHERE ticket_id = ?",
                (status, updated, ticket["ticket_id"]),
            )
            self._conn.commit()
        return {"ok": True}

    def reply(self, ticket_id: Any, text: Any) -> dict[str, Any]:
        """Save a staff reply and move the ticket to waiting_on_customer (T11)."""
        ticket = self.get(ticket_id)
        if ticket is None:
            return {"ok": False, "error": f"ticket not found: {ticket_id}"}
        if ticket["status"] == "closed":
            return {"ok": False, "error": f"ticket {ticket_id} is closed"}
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "reply text is required"}
        current = str(ticket["status"])
        new_status = current
        if current != "waiting_on_customer" and "waiting_on_customer" in MOVES.get(
            current, []
        ):
            new_status = "waiting_on_customer"
        updated = _now_after(ticket.get("updated_at"))
        with self._lock:
            self._conn.execute(
                """
                UPDATE tickets
                SET staff_reply = ?, status = ?, updated_at = ?
                WHERE ticket_id = ?
                """,
                (text.strip(), new_status, updated, ticket["ticket_id"]),
            )
            self._conn.commit()
        return {"ok": True}

    def add_note(self, ticket_id: Any, text: Any) -> dict[str, Any]:
        """Append an internal staff note and update the ticket time."""
        ticket = self.get(ticket_id)
        if ticket is None:
            return {"ok": False, "error": f"ticket not found: {ticket_id}"}
        if not isinstance(text, str) or not text.strip():
            return {"ok": False, "error": "note text is required"}
        old_note = str(ticket.get("internal_note") or "")
        combined = f"{old_note}\n{text.strip()}" if old_note else text.strip()
        updated = _now_after(ticket.get("updated_at"))
        with self._lock:
            self._conn.execute(
                "UPDATE tickets SET internal_note = ?, updated_at = ? WHERE ticket_id = ?",
                (combined, updated, ticket["ticket_id"]),
            )
            self._conn.commit()
        return {"ok": True}


def approve_refund_ticket(
    desk: Any, store: Any, ticket_id: Any
) -> dict[str, Any]:
    """Re-check every refund rule and pay a refund ticket, then resolve it (T11)."""
    ticket = desk.get(ticket_id)
    if not isinstance(ticket, dict):
        return {"ok": False, "error": f"ticket not found: {ticket_id}"}
    if not ticket.get("refund_sku") or ticket.get("refund_amount") is None:
        return {"ok": False, "error": f"ticket {ticket_id} is not a refund ticket"}
    if ticket.get("status") in ("resolved", "closed"):
        return {
            "ok": False,
            "error": f"ticket {ticket_id} is already {ticket.get('status')}",
        }
    issued = store.issue_refund(
        ticket.get("order_id"),
        ticket.get("refund_sku"),
        ticket.get("refund_reason"),
    )
    if not isinstance(issued, dict) or not issued.get("ok"):
        error = (
            issued.get("error", "refund refused")
            if isinstance(issued, dict)
            else "refund refused"
        )
        return {"ok": False, "error": error}
    moved = desk.set_status(ticket.get("ticket_id"), "resolved")
    if not isinstance(moved, dict) or not moved.get("ok"):
        error = (
            moved.get("error", "ticket could not be resolved")
            if isinstance(moved, dict)
            else "ticket could not be resolved"
        )
        return {"ok": False, "error": error}
    return {
        "ok": True,
        "refund_id": issued.get("refund_id"),
        "amount": issued.get("amount"),
    }


def reject_refund_ticket(
    desk: Any, ticket_id: Any, reason: Any
) -> dict[str, Any]:
    """Reject a refund ticket with a required reason, paying nothing (T11)."""
    ticket = desk.get(ticket_id)
    if not isinstance(ticket, dict):
        return {"ok": False, "error": f"ticket not found: {ticket_id}"}
    if not ticket.get("refund_sku") or ticket.get("refund_amount") is None:
        return {"ok": False, "error": f"ticket {ticket_id} is not a refund ticket"}
    if ticket.get("status") in ("resolved", "closed"):
        return {
            "ok": False,
            "error": f"ticket {ticket_id} is already {ticket.get('status')}",
        }
    if not isinstance(reason, str) or not reason.strip():
        return {"ok": False, "error": "a rejection reason is required"}
    replied = desk.reply(ticket.get("ticket_id"), reason.strip())
    if not isinstance(replied, dict) or not replied.get("ok"):
        error = (
            replied.get("error", "reply could not be saved")
            if isinstance(replied, dict)
            else "reply could not be saved"
        )
        return {"ok": False, "error": error}
    moved = desk.set_status(ticket.get("ticket_id"), "resolved")
    if not isinstance(moved, dict) or not moved.get("ok"):
        error = (
            moved.get("error", "ticket could not be resolved")
            if isinstance(moved, dict)
            else "ticket could not be resolved"
        )
        return {"ok": False, "error": error}
    return {"ok": True, "status": "resolved"}
