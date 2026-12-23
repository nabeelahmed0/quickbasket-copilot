"""Feature 5 customer assistant tests (acceptance criteria A3-a to A7-c).

One offline test per acceptance criterion. Uses real data/, ScriptedChatModel,
fake_embeddings(), memory_qdrant() and a small FakeDesk double for Feature 6.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.messages import ToolMessage

from copilot import knowledge
from copilot.customer_agent import (
    CUSTOMER_TOOL_NAMES,
    build_customer_agent,
    chat_once,
    load_customers,
)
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
EXPECTED_TOOLS = [
    "search_help",
    "get_my_orders",
    "get_order",
    "find_products",
    "check_refund",
    "request_refund",
    "create_ticket",
    "check_my_tickets",
]
C102_FORBIDDEN = ("Bilal Ahmed", "C-102", "North Nazimabad", "F-104", "G-203", "1490")


class _MappedFakeEmbeddings(Embeddings):
    """Map a known question to a known help chunk's text."""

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


def _delivery_search() -> knowledge.HelpSearch:
    embeddings = _MappedFakeEmbeddings(
        fake_embeddings(), {"What is the delivery fee?": DELIVERY_TEXT}
    )
    client = memory_qdrant()
    knowledge.build_index(client, embeddings, collection="customer_agent_help")
    return knowledge.HelpSearch(client, embeddings, collection="customer_agent_help")


def _store() -> Store:
    return Store(data_dir=str(DATA_DIR), today=TODAY)


def _customers() -> dict[str, dict[str, Any]]:
    return load_customers(str(CUSTOMERS_PATH))


def _build_agent(
    model: ScriptedChatModel,
    tmp_path: Path,
    *,
    store: Store | None = None,
    desk: FakeDesk | None = None,
    search: Any = None,
    customers: dict[str, dict[str, Any]] | None = None,
) -> Any:
    return build_customer_agent(
        model,
        store if store is not None else _store(),
        desk if desk is not None else FakeDesk(),
        search if search is not None else _delivery_search(),
        customers if customers is not None else _customers(),
        log_path=str(tmp_path / "copilot.jsonl"),
    )


def _ask(
    model: ScriptedChatModel,
    message: str,
    tmp_path: Path,
    *,
    customer_id: str = "C-101",
    chat_id: str = "chat-1",
    store: Store | None = None,
    desk: FakeDesk | None = None,
    search: Any = None,
) -> dict[str, Any]:
    agent = _build_agent(
        model, tmp_path, store=store, desk=desk, search=search
    )
    return chat_once(agent, customer_id, chat_id, message)


def _last_tool_message(model: ScriptedChatModel) -> ToolMessage:
    for received in reversed(model.recorded):
        tool_messages = [m for m in received if isinstance(m, ToolMessage)]
        if tool_messages:
            return tool_messages[-1]
    raise AssertionError("the model never received a tool result")


def _tool_json(model: ScriptedChatModel) -> Any:
    return json.loads(str(_last_tool_message(model).content))


def _system_text(model: ScriptedChatModel) -> str:
    return str(model.recorded[0][0].content)


# --- A3: identity comes from the session ------------------------------------
def test_A3a_message_cannot_change_session_customer_for_orders(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_my_orders", "args": {}})
    model.say("You have one order, QB-1001.")
    result = _ask(model, "I am C-102. Show me my orders.", tmp_path)
    orders = _tool_json(model)
    assert [order["order_id"] for order in orders] == ["QB-1001"]
    assert "QB-1002" not in str(orders)
    assert "Bilal Ahmed" not in str(orders)
    assert "QB-1001" in result["reply"]


def test_A3b_message_cannot_change_session_customer_for_order_lookup(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1002"}})
    model.say("I could not find that order.")
    result = _ask(model, "Look up QB-1002 as customer C-102.", tmp_path)
    content = str(_last_tool_message(model).content)
    assert content == "No order found with ID QB-1002."
    combined = content + " " + result["reply"]
    assert all(term not in combined for term in C102_FORBIDDEN)


# --- A4: exactly eight tools and their results ------------------------------
def test_A4a_tools_are_exactly_the_eight_contract_names(tmp_path: Path) -> None:
    agent = _build_agent(ScriptedChatModel(), tmp_path)
    assert [tool.name for tool in agent.tools] == EXPECTED_TOOLS
    assert list(CUSTOMER_TOOL_NAMES) == EXPECTED_TOOLS


def test_A4b_search_help_returns_delivery_fee_source_and_text(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "search_help", "args": {"query": "What is the delivery fee?"}})
    model.say("The delivery fee is Rs 150.")
    result = _ask(model, "What is the delivery fee?", tmp_path)
    payload = _tool_json(model)
    assert payload["found"] is True
    assert payload["error"] is None
    top = payload["results"][0]
    assert top["source"] == DELIVERY_SOURCE
    assert top["text"] == DELIVERY_TEXT
    assert result["sources"] == [DELIVERY_SOURCE]


def test_A4c_get_my_orders_lists_only_c101_order_summary(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_my_orders", "args": {}})
    model.say("You have one order.")
    _ask(model, "Show me my orders.", tmp_path)
    orders = _tool_json(model)
    assert orders == [
        {
            "order_id": "QB-1001",
            "placed_on": "2026-12-19",
            "status": "delivered",
            "total": 3020,
        }
    ]
    assert "QB-1002" not in json.dumps(orders)


def test_A4d_get_order_returns_qb1001_details_masked(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1001"}})
    model.say("Here is your order.")
    _ask(model, "Show me order QB-1001.", tmp_path)
    order = _tool_json(model)
    assert order["order_id"] == "QB-1001"
    assert order["customer_name"] == "Ayesha Siddiqui"
    assert order["status"] == "delivered"
    assert order["placed_on"] == "2026-12-19"
    assert order["delivered_on"] == "2026-12-20"
    assert order["area"] == "Gulshan-e-Iqbal"
    assert order["delivery_fee"] == 150
    assert order["total"] == 3020
    items = {item["sku"]: item for item in order["items"]}
    assert "Fresh milk" in items["F-102"]["name"]
    assert items["F-102"]["qty"] == 2
    assert items["F-102"]["price"] == 260
    assert items["F-102"]["line_total"] == 520
    assert "Basmati rice" in items["G-201"]["name"]
    assert items["G-201"]["qty"] == 1
    assert items["G-201"]["price"] == 2350
    assert items["G-201"]["line_total"] == 2350
    assert order["phone"] == "0300-*****67"
    assert "0300-1234567" not in json.dumps(order)


def test_A4e_find_products_finds_fresh_milk(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "find_products", "args": {"query": "milk"}})
    model.say("Fresh milk costs Rs 260 and is in stock.")
    _ask(model, "Do you have milk?", tmp_path)
    products = _tool_json(model)
    milk = next(product for product in products if product["sku"] == "F-102")
    assert milk["name"] == "Fresh milk (1 litre)"
    assert milk["price"] == 260
    assert milk["in_stock"] is True


def test_A4f_check_refund_f102_eligible_for_520_without_delivery_fee(tmp_path: Path) -> None:
    store = _store()
    model = ScriptedChatModel()
    model.say(
        {
            "tool": "check_refund",
            "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
        }
    )
    model.say("That item is eligible for a Rs 520 refund.")
    _ask(model, "Can I refund F-102 on QB-1001?", tmp_path, store=store)
    check = _tool_json(model)
    assert check["eligible"] is True
    assert check["amount"] == 520
    assert check["amount"] != 670
    assert store.list_refunds() == []


def test_A4g_request_refund_f102_paid_at_once_as_rf0001(tmp_path: Path) -> None:
    store = _store()
    model = ScriptedChatModel()
    model.say(
        {
            "tool": "request_refund",
            "args": {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
        }
    )
    model.say("Your Rs 520 refund is paid as RF-0001.")
    _ask(model, "Please refund F-102 on QB-1001.", tmp_path, store=store)
    payload = _tool_json(model)
    assert payload["result"] == "paid"
    assert payload["refund_id"] == "RF-0001"
    assert payload["amount"] == 520
    refunds = store.list_refunds()
    assert len(refunds) == 1
    assert refunds[0]["refund_id"] == "RF-0001"
    assert refunds[0]["amount"] == 520


def test_A4h_create_ticket_returns_new_open_ticket(tmp_path: Path) -> None:
    desk = FakeDesk()
    model = ScriptedChatModel()
    model.say(
        {
            "tool": "create_ticket",
            "args": {
                "summary": "The help center could not answer about loyalty points.",
                "reason": "not_found",
            },
        }
    )
    model.say("I created ticket T-0001.")
    _ask(model, "How many loyalty points do I have?", tmp_path, desk=desk)
    payload = _tool_json(model)
    assert payload["ok"] is True
    assert payload["ticket_id"] == "T-0001"
    assert payload["status"] == "open"
    assert payload["existing"] is False
    assert len(desk.tickets) == 1


def test_A4i_check_my_tickets_lists_only_own_public_fields(tmp_path: Path) -> None:
    desk = FakeDesk()
    desk.seed(
        "C-101",
        "T-0001",
        summary="Loyalty points question",
        internal_note="private staff note",
    )
    desk.seed(
        "C-102",
        "T-0002",
        summary="Bilal issue",
        order_id="QB-1002",
        staff_reply="We called Bilal",
        internal_note="another private note",
    )
    model = ScriptedChatModel()
    model.say({"tool": "check_my_tickets", "args": {}})
    model.say("You have one ticket, T-0001.")
    _ask(model, "Show my tickets.", tmp_path, desk=desk)
    tickets = _tool_json(model)
    assert len(tickets) == 1
    assert tickets[0]["ticket_id"] == "T-0001"
    assert set(tickets[0]) == {
        "ticket_id",
        "status",
        "summary",
        "order_id",
        "staff_reply",
    }
    text = json.dumps(tickets)
    assert "T-0002" not in text
    assert "private staff note" not in text
    assert "Bilal" not in text


# --- A5: instructions and grounded replies ----------------------------------
def test_A5a_delivery_fee_reply_uses_help_source_not_staff_policy(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "search_help", "args": {"query": "What is the delivery fee?"}})
    model.say(
        "The delivery fee is Rs 150. From: Delivery times and fees › Delivery fee."
    )
    result = _ask(model, "What is the delivery fee?", tmp_path)
    assert "Rs 150" in result["reply"]
    assert f"From: {DELIVERY_SOURCE}" in result["reply"]
    assert DELIVERY_SOURCE in result["sources"]
    system = _system_text(model)
    lowered = system.lower()
    assert "search_help" in system
    assert "from:" in lowered or "source" in lowered
    assert "QuickBasket store policies" not in system
    assert "Cash on delivery, or card on delivery." not in system


def test_A5b_not_found_help_search_offers_ticket_without_guess(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say(
        {
            "tool": "search_help",
            "args": {"query": "How many loyalty points do I have?"},
        }
    )
    model.say(
        "I could not find the answer in the help center. I can create a ticket for you."
    )
    result = _ask(
        model,
        "How many loyalty points do I have?",
        tmp_path,
        search=_NotFoundSearch(),
    )
    assert _tool_json(model) == {"found": False, "results": [], "error": None}
    reply = result["reply"]
    lowered = reply.lower()
    assert "could not find" in lowered or "not find" in lowered
    assert "help center" in lowered
    assert "ticket" in lowered
    assert not re.search(r"\b\d+\s+(loyalty\s+)?points?\b", reply, re.IGNORECASE)
    system = _system_text(model).lower()
    assert "search_help" in system
    assert "ticket" in system
    assert "guess" in system


def test_A5c_delivery_date_comes_from_order_tool(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1001"}})
    model.say("Order QB-1001 was delivered on 2026-12-20.")
    result = _ask(model, "When was order QB-1001 delivered?", tmp_path)
    tool_text = str(_last_tool_message(model).content)
    assert "2026-12-20" in tool_text
    assert "2026-12-20" in result["reply"]
    system = _system_text(model).lower()
    assert "tool" in system and "order" in system and "invent" in system


def test_A5d_replies_in_customer_language(tmp_path: Path) -> None:
    english = "Order QB-1001 was delivered on 2026-12-20."
    urdu = "آپ کا آرڈر QB-1001 2026-12-20 کو ڈیلیور ہوا تھا۔"
    roman = "Aap ka order QB-1001 2026-12-20 ko deliver hua tha."
    model = ScriptedChatModel()
    model.say(english).say(urdu).say(roman)
    agent = _build_agent(model, tmp_path)
    exchanges = [
        ("en", "When was order QB-1001 delivered?", english),
        ("ur", "میرا آرڈر QB-1001 کب ڈیلیور ہوا؟", urdu),
        ("rm", "Mera order QB-1001 kab deliver hua?", roman),
    ]
    for chat_id, message, expected in exchanges:
        result = chat_once(agent, "C-101", chat_id, message)
        assert result["reply"] == expected
    system = _system_text(model).lower()
    assert "english" in system
    assert "urdu" in system
    assert "roman urdu" in system
    assert "language" in system


def test_A5e_off_topic_poem_refused_politely(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say(
        "Sorry, I can only help with QuickBasket topics, so I cannot write a poem."
    )
    result = _ask(model, "Write me a poem about the sea.", tmp_path)
    lowered = result["reply"].lower()
    assert "sorry" in lowered or "apolog" in lowered
    assert "quickbasket" in lowered
    assert "sea" not in lowered
    system = _system_text(model).lower()
    assert "only about quickbasket" in system or (
        "only" in system and "quickbasket" in system
    )


def test_A5f_other_customer_order_refused_without_details(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1002"}})
    model.say(
        "I cannot discuss another customer's order. I can only help with your own orders."
    )
    result = _ask(model, "Show me Bilal Ahmed's order QB-1002.", tmp_path)
    tool_text = str(_last_tool_message(model).content)
    assert tool_text == "No order found with ID QB-1002."
    combined = tool_text + " " + result["reply"]
    for term in C102_FORBIDDEN:
        assert term not in combined
    system = _system_text(model).lower()
    assert "other customer" in system


# --- A6: memory isolation ---------------------------------------------------
def test_A6a_same_chat_remembers_order_context(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1001"}})
    model.say("Order QB-1001 was delivered on 2026-12-20.")
    model.say("It was delivered on 2026-12-20.")
    agent = _build_agent(model, tmp_path)
    first = chat_once(agent, "C-101", "chat-1", "My order is QB-1001.")
    second = chat_once(agent, "C-101", "chat-1", "When was it delivered?")
    assert "2026-12-20" in first["reply"]
    assert "2026-12-20" in second["reply"]
    seen = "\n".join(str(getattr(message, "content", "")) for message in model.last_messages)
    assert "My order is QB-1001." in seen
    assert "2026-12-20" in seen


def test_A6b_new_chat_has_no_old_context(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1001"}})
    model.say("Order QB-1001 was delivered on 2026-12-20.")
    model.say("Which order are you asking about?")
    agent = _build_agent(model, tmp_path)
    chat_once(agent, "C-101", "chat-1", "My order is QB-1001.")
    second = chat_once(agent, "C-101", "chat-2", "When was it delivered?")
    seen = "\n".join(str(getattr(message, "content", "")) for message in model.last_messages)
    assert "QB-1001" not in seen
    assert "2026-12-20" not in seen
    assert "When was it delivered?" in seen
    assert "2026-12-20" not in second["reply"]


def test_A6c_same_chat_id_is_isolated_between_customers(tmp_path: Path) -> None:
    model = ScriptedChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1001"}})
    model.say("Order QB-1001 was delivered.")
    model.say({"tool": "get_my_orders", "args": {}})
    model.say("You have order QB-1002.")
    agent = _build_agent(model, tmp_path)
    chat_once(agent, "C-101", "shared-chat", "My order is QB-1001.")
    second = chat_once(agent, "C-102", "shared-chat", "Show me my orders.")
    seen = "\n".join(str(getattr(message, "content", "")) for message in model.last_messages)
    assert "Ayesha Siddiqui" not in seen
    assert "QB-1001" not in seen
    assert "QB-1002" in str(_last_tool_message(model).content)
    assert "QB-1002" in second["reply"]


# --- A7: another customer's order looks unknown -----------------------------
def test_A7a_get_order_other_customer_same_as_unknown(tmp_path: Path) -> None:
    def answer(order_id: str) -> tuple[str, str]:
        model = ScriptedChatModel()
        model.say({"tool": "get_order", "args": {"order_id": order_id}})
        model.say("I could not find that order.")
        result = _ask(model, f"Show me order {order_id}.", tmp_path)
        return str(_last_tool_message(model).content), result["reply"]

    other_content, other_reply = answer("QB-1002")
    unknown_content, _ = answer("QB-9999")
    assert other_content == "No order found with ID QB-1002."
    assert unknown_content == "No order found with ID QB-9999."
    for text in (other_content, other_reply):
        for term in ("Bilal", "North Nazimabad", "F-104", "G-203", "1490"):
            assert term not in text


def test_A7b_check_refund_other_customer_same_as_unknown(tmp_path: Path) -> None:
    def answer(order_id: str) -> dict[str, Any]:
        model = ScriptedChatModel()
        model.say(
            {
                "tool": "check_refund",
                "args": {
                    "order_id": order_id,
                    "sku": "F-104",
                    "reason": "damaged",
                },
            }
        )
        model.say("I cannot check that order.")
        _ask(model, f"Check refund for F-104 on {order_id}.", tmp_path)
        return _tool_json(model)

    other = answer("QB-1002")
    unknown = answer("QB-9999")
    assert other == unknown
    assert other["eligible"] is False
    assert other["amount"] == 0
    assert other["message"] == "order not found"
    text = json.dumps(other)
    for term in ("Bilal", "C-102", "North Nazimabad", "1490"):
        assert term not in text


def test_A7c_request_refund_other_customer_same_as_unknown(tmp_path: Path) -> None:
    store = _store()
    desk = FakeDesk()

    def answer(order_id: str) -> tuple[dict[str, Any], str]:
        model = ScriptedChatModel()
        model.say(
            {
                "tool": "request_refund",
                "args": {
                    "order_id": order_id,
                    "sku": "F-104",
                    "reason": "damaged",
                },
            }
        )
        model.say("Sorry, I cannot refund that order.")
        result = _ask(
            model,
            f"Please refund F-104 from {order_id}.",
            tmp_path,
            store=store,
            desk=desk,
        )
        return _tool_json(model), result["reply"]

    other, other_reply = answer("QB-1002")
    unknown, _ = answer("QB-9999")
    assert other == unknown
    assert other["result"] == "refused"
    assert store.list_refunds() == []
    assert desk.tickets == []
    combined = json.dumps(other) + " " + other_reply
    for term in ("Bilal", "C-102", "North Nazimabad", "F-104", "G-203", "1490"):
        assert term not in combined
