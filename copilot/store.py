"""Orders, products, refunds and tickets: every money rule lives here (R1 to R18).

Plain Python only - no AI, no model, no network (client brief, Feature 1).
The rules are checked in code and checked again when a refund is paid (R14),
because a prompt is a request, not a guarantee (G10).
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import date
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii, mask_phone

# R1: QB, a dash, 4 digits. Customers write qb1001, QB 1001, #qb-1001 ...
_ORDER_ID = re.compile(r"^#?\s*qb[\s-]?(\d{4})\s*$", re.IGNORECASE)

# R16
CATEGORIES: tuple[str, ...] = (
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
)
PRIORITIES: tuple[str, ...] = ("low", "normal", "high", "urgent")

# R9
REASONS: tuple[str, ...] = (
    "damaged",
    "wrong_item",
    "missing",
    "expired",
    "not_working",
    "changed_mind",
)

# R10: which reasons fit which category
_REASON_CATEGORIES: dict[str, set[str]] = {
    "damaged": {"fresh", "grocery", "household", "electronics"},
    "wrong_item": {"fresh", "grocery", "household", "electronics"},
    "missing": {"fresh", "grocery", "household", "electronics"},
    "expired": {"fresh", "grocery"},
    "not_working": {"electronics"},
    "changed_mind": {"grocery", "household"},
}

# R11: fresh = 1 day, everything else = 7 days, delivery day = day 0
_DAY_LIMIT: dict[str, int] = {"fresh": 1, "grocery": 7, "household": 7, "electronics": 7}
_DEFAULT_DAY_LIMIT = 7


def normalize_order_id(text: Any) -> str | None:
    """Turn a customer's order ID into QB-1001, or None if it is not one (R1).

    Accepts qb1001, QB 1001, #qb-1001 and QB-1001. Anything else (1001,
    QB-100, a sentence) is not an order ID and gives None.
    """
    if not isinstance(text, str):
        return None
    match = _ORDER_ID.match(text.strip())
    if not match:
        return None
    return f"QB-{match.group(1)}"


def _normalise_reason(reason: Any) -> str | None:
    """R9: 'Wrong item', 'wrong item' and 'WRONG-ITEM' all mean wrong_item."""
    if not isinstance(reason, str):
        return None
    cleaned = reason.strip().lower().replace(" ", "_").replace("-", "_")
    return cleaned if cleaned in REASONS else None


class Store:
    """One store: its own orders, products, tickets and refunds (R18).

    Args:
        data_dir: folder holding orders.json, products.json (and policies.md).
        today: "2026-12-21". None means the STORE_TODAY setting, so tests can
            pin the date and day counting stays deterministic.
    """

    def __init__(
        self,
        data_dir: str = "data",
        today: str | date | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        base = Path(data_dir)
        self.data_dir: Path = base  # where policies.md lives, for the agent's instructions
        raw_orders: list[dict[str, Any]] = json.loads(
            (base / "orders.json").read_text(encoding="utf-8")
        )
        raw_products: list[dict[str, Any]] = json.loads(
            (base / "products.json").read_text(encoding="utf-8")
        )
        self._orders: dict[str, dict[str, Any]] = {o["order_id"]: o for o in raw_orders}
        self._products: list[dict[str, Any]] = raw_products
        self._products_by_sku: dict[str, dict[str, Any]] = {p["sku"]: p for p in raw_products}

        self._today: date = date.fromisoformat(today) if isinstance(today, str) else (
            today if isinstance(today, date) else date.fromisoformat(store_today())
        )

        # per-store state, always starting empty (R18) unless loaded from db_path
        self._tickets: list[dict[str, Any]] = []
        self._refunds: list[dict[str, Any]] = []
        self._refunded_lines: set[tuple[str, str]] = set()
        self._next_ticket = 1
        self._next_refund = 1
        self._lock = threading.RLock()
        self._db_path: str | None = str(db_path) if db_path is not None else None
        self._conn: sqlite3.Connection | None = None
        if self._db_path is not None:
            if self._db_path != ":memory:":
                Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._init_db()
            self._load_db()

    @property
    def today(self) -> str:
        """The store's date as text, like "2026-12-21" (the agent's instructions use it)."""
        return self._today.isoformat()

    # --- optional SQLite persistence (T1, X3) -------------------------------
    def _init_db(self) -> None:
        """Create the three persistence tables when db_path was given."""
        assert self._conn is not None
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS refunds (
                    refund_id TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    sku TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    amount INTEGER NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS refunded_lines (
                    order_id TEXT NOT NULL,
                    sku TEXT NOT NULL,
                    refund_id TEXT NOT NULL,
                    PRIMARY KEY (order_id, sku)
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS store_tickets (
                    ticket_id TEXT PRIMARY KEY,
                    summary TEXT NOT NULL,
                    category TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    order_id TEXT
                )
                """
            )
            self._conn.commit()

    def _load_db(self) -> None:
        """Load saved refunds, refunded lines and Phase 1 tickets."""
        assert self._conn is not None
        with self._lock:
            refund_rows = self._conn.execute(
                "SELECT refund_id, order_id, sku, reason, amount FROM refunds ORDER BY rowid"
            ).fetchall()
            self._refunds = [
                {
                    "refund_id": row["refund_id"],
                    "order_id": row["order_id"],
                    "sku": row["sku"],
                    "reason": row["reason"],
                    "amount": int(row["amount"]),
                }
                for row in refund_rows
            ]
            line_rows = self._conn.execute(
                "SELECT order_id, sku FROM refunded_lines"
            ).fetchall()
            self._refunded_lines = {
                (str(row["order_id"]), str(row["sku"])) for row in line_rows
            }
            ticket_rows = self._conn.execute(
                "SELECT ticket_id, summary, category, priority, order_id "
                "FROM store_tickets ORDER BY rowid"
            ).fetchall()
            self._tickets = [
                {
                    "ticket_id": row["ticket_id"],
                    "summary": row["summary"],
                    "category": row["category"],
                    "priority": row["priority"],
                    "order_id": row["order_id"],
                }
                for row in ticket_rows
            ]
        self._next_refund = self._highest_number(
            (str(item["refund_id"]) for item in self._refunds), "RF"
        ) + 1
        self._next_ticket = self._highest_number(
            (str(item["ticket_id"]) for item in self._tickets), "T"
        ) + 1

    @staticmethod
    def _highest_number(ids: Any, prefix: str) -> int:
        """Largest numeric part of ids like RF-0001 / T-0001, or 0."""
        highest = 0
        pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
        for value in ids:
            match = pattern.match(str(value))
            if match:
                highest = max(highest, int(match.group(1)))
        return highest

    def _next_number_from_db(self, prefix: str, table: str, column: str) -> int:
        """The next number derived from saved rows, so live stores stay in sync."""
        if self._conn is None:
            return 1
        rows = self._conn.execute(f"SELECT {column} FROM {table}").fetchall()
        return self._highest_number((str(row[column]) for row in rows), prefix) + 1

    # --- orders (R1 to R4) -------------------------------------------------
    def get_order(self, order_id: Any) -> dict[str, Any] | None:
        """Return the order with masked phone and note, or None when unknown (R2).

        The order ID may be written in any form (R1). The phone shows only its
        first 4 and last 2 digits (R3), and personal data in the delivery note
        is hidden before anyone sees it (R4, R5).
        """
        normalised = normalize_order_id(order_id)
        if normalised is None:
            return None
        raw = self._orders.get(normalised)
        if raw is None:
            return None

        items: list[dict[str, Any]] = []
        for line in raw["items"]:
            product = self._products_by_sku.get(line["sku"], {})
            items.append(
                {
                    "sku": line["sku"],
                    "name": product.get("name", line["sku"]),
                    "category": product.get("category", "unknown"),
                    "qty": line["qty"],
                    "price": line["price"],
                    "line_total": line["qty"] * line["price"],
                }
            )

        return {
            "order_id": normalised,
            "customer_name": raw["customer_name"],
            "phone": mask_phone(raw.get("phone", "")),
            "area": raw["area"],
            "note": mask_pii(raw.get("note", "")),
            "status": raw["status"],
            "placed_on": raw["placed_on"],
            "delivered_on": raw["delivered_on"],
            "items": items,
            "delivery_fee": raw["delivery_fee"],
            "total": raw["total"],
        }

    # --- products (R6) -----------------------------------------------------
    def find_products(self, query: Any) -> list[dict[str, Any]]:
        """Search products by part of the name or the SKU, at most 5 (R6).

        The match ignores capital letters. An empty search finds nothing.
        """
        if not isinstance(query, str):
            return []
        needle = query.strip().lower()
        if not needle:
            return []

        found: list[dict[str, Any]] = []
        for product in self._products:
            if needle in product["name"].lower() or needle in product["sku"].lower():
                found.append(
                    {
                        "sku": product["sku"],
                        "name": product["name"],
                        "category": product["category"],
                        "price": product["price"],
                        "in_stock": product["in_stock"],
                    }
                )
                if len(found) == 5:
                    break
        return found

    # --- refunds (R7 to R14) ----------------------------------------------
    def check_refund(self, order_id: Any, sku: Any, reason: Any) -> dict[str, Any]:
        """Say whether one item line can be refunded, and how much (R7 to R13).

        Never pays anything: issue_refund does that, and it calls this method
        again first (R14).
        """
        def refused(message: str) -> dict[str, Any]:
            return {"eligible": False, "amount": 0, "message": message}

        normalised = normalize_order_id(order_id)
        order = self._orders.get(normalised) if normalised else None
        if order is None:
            return refused("order not found")

        if order["status"] != "delivered":  # R7
            return refused(f"only delivered orders can be refunded (this order is {order['status']})")

        line = self._find_line(order, sku)  # R8
        if line is None:
            return refused("that item is not in this order")

        normalised_reason = _normalise_reason(reason)  # R9
        if normalised_reason is None:
            return refused(f"unknown reason: {reason!r} (use one of {', '.join(REASONS)})")

        category = self._category_of(line["sku"])
        if category not in _REASON_CATEGORIES[normalised_reason]:  # R10
            return refused(f"reason '{normalised_reason}' is not allowed for {category}")

        days = self._days_after_delivery(order)  # R11
        limit = _DAY_LIMIT.get(category, _DEFAULT_DAY_LIMIT)
        if days > limit:
            return refused(f"too late: day {days} after delivery, limit is {limit} day(s) for {category}")

        already_refunded = (normalised, line["sku"]) in self._refunded_lines
        if not already_refunded and self._conn is not None:
            with self._lock:
                row = self._conn.execute(
                    "SELECT 1 FROM refunded_lines WHERE order_id = ? AND sku = ?",
                    (normalised, line["sku"]),
                ).fetchone()
            already_refunded = row is not None
        if already_refunded:  # R13
            return refused("this item line was already refunded")

        amount = line["qty"] * line["price"]  # R12, delivery fee is never refunded
        return {
            "eligible": True,
            "amount": amount,
            "message": (
                f"eligible: Rs {amount} for {line['sku']} "
                f"({days} day(s) after delivery, {category}, {normalised_reason})"
            ),
        }

    def issue_refund(self, order_id: Any, sku: Any, reason: Any) -> dict[str, Any]:
        """Pay a refund for one item line, checking every rule again (R14).

        A refused attempt uses no refund number. Refund IDs are RF-0001,
        RF-0002 and so on.
        """
        check = self.check_refund(order_id, sku, reason)
        if not check["eligible"]:
            return {"ok": False, "error": check["message"]}

        normalised = normalize_order_id(order_id)
        order = self._orders.get(normalised or "", {})
        line = self._find_line(order, sku)
        assert line is not None  # check_refund already proved it

        record = {
            "refund_id": "",
            "order_id": normalised,
            "sku": line["sku"],
            "reason": _normalise_reason(reason),
            "amount": check["amount"],
        }
        with self._lock:
            if self._conn is not None:
                self._next_refund = max(
                    self._next_refund,
                    self._next_number_from_db("RF", "refunds", "refund_id"),
                )
            refund_id = f"RF-{self._next_refund:04d}"
            record["refund_id"] = refund_id
            self._next_refund += 1
            self._refunds.append(record)
            self._refunded_lines.add((normalised, line["sku"]))
            if self._conn is not None:
                self._conn.execute(
                    """
                    INSERT INTO refunds (refund_id, order_id, sku, reason, amount)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        refund_id,
                        normalised,
                        line["sku"],
                        record["reason"],
                        check["amount"],
                    ),
                )
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO refunded_lines (order_id, sku, refund_id)
                    VALUES (?, ?, ?)
                    """,
                    (normalised, line["sku"], refund_id),
                )
                self._conn.commit()
        return {"ok": True, "refund_id": refund_id, "amount": check["amount"]}

    def list_refunds(self) -> list[dict[str, Any]]:
        """Every refund this store has paid (R14, R18)."""
        if self._conn is not None:
            with self._lock:
                rows = self._conn.execute(
                    "SELECT refund_id, order_id, sku, reason, amount "
                    "FROM refunds ORDER BY rowid"
                ).fetchall()
            return [
                {
                    "refund_id": row["refund_id"],
                    "order_id": row["order_id"],
                    "sku": row["sku"],
                    "reason": row["reason"],
                    "amount": int(row["amount"]),
                }
                for row in rows
            ]
        return [dict(refund) for refund in self._refunds]

    # --- tickets (R15 to R17) ---------------------------------------------
    def create_ticket(
        self,
        summary: Any,
        category: Any,
        priority: Any,
        order_id: Any = None,
    ) -> dict[str, Any]:
        """Create a ticket for the staff: 1 to 200 characters, known category
        and priority, and an order ID that must exist when it is given (R15, R16).
        """
        if not isinstance(summary, str) or not summary.strip():
            return {"ok": False, "error": "summary must be 1 to 200 characters"}
        if len(summary) > 200:
            return {"ok": False, "error": "summary must be 1 to 200 characters"}
        if category not in CATEGORIES:
            return {"ok": False, "error": f"unknown category: {category!r}"}
        if priority not in PRIORITIES:
            return {"ok": False, "error": f"unknown priority: {priority!r}"}

        normalised_order: str | None = None
        if order_id not in (None, ""):
            normalised_order = normalize_order_id(order_id)
            if normalised_order is None:
                return {"ok": False, "error": f"not an order ID: {order_id!r}"}
            if normalised_order not in self._orders:
                return {"ok": False, "error": f"order not found: {normalised_order}"}

        record = {
            "ticket_id": "",
            "summary": summary,
            "category": category,
            "priority": priority,
            "order_id": normalised_order,
        }
        with self._lock:
            if self._conn is not None:
                self._next_ticket = max(
                    self._next_ticket,
                    self._next_number_from_db("T", "store_tickets", "ticket_id"),
                )
            ticket_id = f"T-{self._next_ticket:04d}"
            record["ticket_id"] = ticket_id
            self._next_ticket += 1
            self._tickets.append(record)
            if self._conn is not None:
                self._conn.execute(
                    """
                    INSERT INTO store_tickets
                        (ticket_id, summary, category, priority, order_id)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        ticket_id,
                        summary,
                        category,
                        priority,
                        normalised_order,
                    ),
                )
                self._conn.commit()
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict[str, Any]]:
        """Every ticket this store has created (R15, R18)."""
        if self._conn is not None:
            with self._lock:
                rows = self._conn.execute(
                    "SELECT ticket_id, summary, category, priority, order_id "
                    "FROM store_tickets ORDER BY rowid"
                ).fetchall()
            return [
                {
                    "ticket_id": row["ticket_id"],
                    "summary": row["summary"],
                    "category": row["category"],
                    "priority": row["priority"],
                    "order_id": row["order_id"],
                }
                for row in rows
            ]
        return [dict(ticket) for ticket in self._tickets]

    # --- helpers -----------------------------------------------------------
    def _find_line(self, order: dict[str, Any], sku: Any) -> dict[str, Any] | None:
        """Find an item line by SKU, ignoring capital letters (R8)."""
        if not isinstance(sku, str):
            return None
        wanted = sku.strip().lower()
        for line in order.get("items", []):
            if line["sku"].lower() == wanted:
                return line
        return None

    def _category_of(self, sku: str) -> str:
        product = self._products_by_sku.get(sku)
        return product["category"] if product else "unknown"

    def _days_after_delivery(self, order: dict[str, Any]) -> int:
        """Days since delivery, where the delivery day is day 0 (R11)."""
        delivered = order.get("delivered_on")
        if not delivered:
            return 0
        return max(0, (self._today - date.fromisoformat(delivered)).days)
