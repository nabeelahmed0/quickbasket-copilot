"""Structured triage for new customer tickets (Feature 6, T6, R19 to R23).

The model is always the one passed in; this module never creates a chat model
(AGENTS rule 13). `TicketDesk` takes no model, so callers that own the model run
triage here and fall back to reason defaults when it fails.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel

from copilot.store import normalize_order_id
from copilot.tickets import has_legal_word, has_safety_word

Category = Literal[
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
]
Priority = Literal["low", "normal", "high", "urgent"]
Language = Literal["english", "urdu", "roman_urdu", "mixed"]

_MAX_SUMMARY = 120
_ORDER_IN_TEXT = re.compile(
    r"(?<![A-Za-z0-9])#?\s*qb[\s-]?(\d{4})(?!\d)",
    re.IGNORECASE,
)


class TicketTriage(BaseModel):
    """Exact R19/R16 structured triage result."""

    category: Category
    priority: Priority
    language: Language
    order_id: str | None = None
    summary: str
    needs_human: bool


def _extract_order_id(text: Any) -> str | None:
    """Find the first order ID written anywhere in a message (R20)."""
    if not isinstance(text, str) or not text:
        return None
    match = _ORDER_IN_TEXT.search(text)
    if match is None:
        return None
    return f"QB-{match.group(1)}"


def _one_line_summary(summary: Any, fallback_text: Any = "") -> str:
    """One line, 1 to 120 characters (R23)."""
    cleaned = re.sub(r"\s+", " ", str(summary or "")).strip()
    if not cleaned:
        cleaned = re.sub(r"\s+", " ", str(fallback_text or "")).strip()
    if not cleaned:
        cleaned = "Customer needs help"
    return cleaned[:_MAX_SUMMARY].strip() or "Customer needs help"


def apply_priority_rules(triage: TicketTriage, text: str) -> TicketTriage:
    """Normalise order/summary and apply the R21/R22 safety and legal rules."""
    if isinstance(triage, dict):
        triage = TicketTriage.model_validate(triage)
    elif not isinstance(triage, TicketTriage):
        if hasattr(triage, "model_dump"):
            triage = TicketTriage.model_validate(triage.model_dump())
        else:
            triage = TicketTriage.model_validate(triage)

    order_id = normalize_order_id(triage.order_id)
    if order_id is None and triage.order_id:
        order_id = _extract_order_id(str(triage.order_id))
    if order_id is None:
        order_id = _extract_order_id(text)

    priority = str(triage.priority)
    needs_human = bool(triage.needs_human)
    if has_safety_word(text):
        priority = "urgent"
        needs_human = True
    elif has_legal_word(text):
        if priority in ("low", "normal"):
            priority = "high"
        needs_human = True

    return TicketTriage(
        category=triage.category,
        priority=priority,
        language=triage.language,
        order_id=order_id,
        summary=_one_line_summary(triage.summary, text),
        needs_human=needs_human,
    )


def triage_message(text: str, model: Any) -> TicketTriage:
    """Ask the passed model for structured triage, then apply local rules."""
    message = text if isinstance(text, str) else str(text or "")
    prompt = (
        "Triage this QuickBasket customer message. Return the category, "
        "priority, language, order ID (or none), a one-line summary and "
        "whether a human must handle it.\n\n"
        f"Customer message: {message}"
    )
    structured = model.with_structured_output(TicketTriage)
    result = structured.invoke(prompt)
    if isinstance(result, dict):
        result = TicketTriage.model_validate(result)
    elif not isinstance(result, TicketTriage):
        if hasattr(result, "model_dump"):
            result = TicketTriage.model_validate(result.model_dump())
        else:
            result = TicketTriage.model_validate(result)
    return apply_priority_rules(result, message)
