"""The support chat agent: five tools, the instructions and the log (R24 to R29).

The model is always the one passed in - this file never creates one (R29, and
rule 13 of AGENTS.md). Every money rule stays in store.py: the tools only call
it, so the model can never be the only place a rule exists (G10).

One middleware does the logging (L1 to L6) and keeps a broken tool from
stopping the chat (R28): it times each call, writes the line, and turns an
exception into an apologising ToolMessage so the model can offer a ticket.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.checkpoint.memory import MemorySaver

from copilot.logs import log_event
from copilot.store import Store

# The tool names and their order, exactly as in TECH-REQUIREMENTS section 4.
TOOL_NAMES = ["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]

_APOLOGY = (
    "I am sorry, something went wrong on our side and that lookup did not work. "
    "I can create a ticket so the staff can fix it for you."
)


def build_tools(store: Store) -> list[BaseTool]:
    """The five tools of section 5, each calling the store method of the same name.

    Every tool gives the model its result as text (JSON), and only
    issue_refund is marked as needing staff approval (R24-d; the pause itself
    is G8, Feature 3).
    """

    def get_order(order_id: str) -> str:
        """Look up one order by its ID."""
        result = store.get_order(order_id)
        if result is None:
            return f"not found: {order_id}"
        return json.dumps(result, ensure_ascii=False)

    def find_products(query: str) -> str:
        """Search the product catalogue."""
        results = store.find_products(query)
        if not results:
            return "no products matched"
        return json.dumps(results, ensure_ascii=False)

    def check_refund(order_id: str, sku: str, reason: str) -> str:
        """Check one item line of a refund without paying anything."""
        return json.dumps(store.check_refund(order_id, sku, reason), ensure_ascii=False)

    def issue_refund(order_id: str, sku: str, reason: str) -> str:
        """Pay one refund after staff approval."""
        return json.dumps(store.issue_refund(order_id, sku, reason), ensure_ascii=False)

    def create_ticket(
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> str:
        """Create a ticket for the staff."""
        return json.dumps(store.create_ticket(summary, category, priority, order_id), ensure_ascii=False)

    get_order.__doc__ = (
        "Look up one order by its order ID. Use it whenever a question is about a "
        "specific order: status, items, dates, area, phone, total. "
        "Input order_id: the order ID like QB-1001 (the staff or customer may write "
        "qb1001 or QB 1001). Returns the order as JSON, or 'not found'."
    )
    find_products.__doc__ = (
        "Search the product catalogue. Use it for questions about products, prices, "
        "stock or categories. "
        "Input query: part of the product name or the SKU, for example 'milk' or "
        "'E-40'. Returns up to 5 products as JSON."
    )
    check_refund.__doc__ = (
        "Check whether one item line of an order can be refunded, and for how much. "
        "Always use this before you promise a refund. "
        "Inputs: order_id (like QB-1001), sku (the item's SKU like F-102), reason "
        "(damaged, wrong_item, missing, expired, not_working or changed_mind). "
        "Returns eligible, amount and a message."
    )
    issue_refund.__doc__ = (
        "Pay a refund for one item line of a delivered order. Use it only after "
        "check_refund said it is eligible and a member of staff approved it. "
        "Inputs: order_id, sku and reason, the same as check_refund. "
        "Returns ok, refund_id and amount, or the error."
    )
    create_ticket.__doc__ = (
        "Create a ticket for the staff when you cannot solve a problem (a complaint, "
        "a cancellation, a refund you refused, anything that needs a human). "
        "Inputs: summary (1 to 200 characters), category (order_status, refund, "
        "delivery_problem, product_question, complaint or other), priority (low, "
        "normal, high, urgent), order_id (optional, but it must exist when given). "
        "Returns ok and ticket_id, or the error."
    )

    return [
        StructuredTool.from_function(
            get_order, name="get_order",
            description=get_order.__doc__, metadata={"requires_approval": False},
        ),
        StructuredTool.from_function(
            find_products, name="find_products",
            description=find_products.__doc__, metadata={"requires_approval": False},
        ),
        StructuredTool.from_function(
            check_refund, name="check_refund",
            description=check_refund.__doc__, metadata={"requires_approval": False},
        ),
        StructuredTool.from_function(
            issue_refund, name="issue_refund",
            description=issue_refund.__doc__, metadata={"requires_approval": True},
        ),
        StructuredTool.from_function(
            create_ticket, name="create_ticket",
            description=create_ticket.__doc__, metadata={"requires_approval": False},
        ),
    ]


def build_instructions(store: Store) -> str:
    """The system prompt: the store policies, the behaviour rules and today (R25).

    Args:
        store: whose data folder holds policies.md and whose date says what day
            it is.

    Returns:
        the instructions for the model. The G5 `Internal reference` line is
        added here with Feature 3 (guardrails).
    """
    policies_path = Path(store.data_dir) / "policies.md"
    policies = (
        policies_path.read_text(encoding="utf-8") if policies_path.exists() else ""
    )
    return f"""You are the QuickBasket support copilot. Staff chat with you in the terminal to help customers.

Store policies:
{policies}

How to behave:
- Use a tool for every fact about an order, a product, a refund or a ticket. Never invent one.
- Check a refund with check_refund before you promise it; only issue_refund actually pays it.
- Reply in the language the customer writes in: English, Urdu or Roman Urdu.
- Talk only about QuickBasket.
- If you cannot solve the problem, create a ticket with create_ticket.

Today's date: {store.today}."""


def text_of(message: Any) -> str:
    """The plain text of a message (Gemini returns a list of content blocks).

    Args:
        message: any chat message. Its content may be a string, or a list of
            blocks like {"type": "text", "text": "..."}.

    Returns:
        the text as one string, "" when there is none.
    """
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return str(content)
    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict):
            parts.append(str(block.get("text", "")))
    return "".join(parts).strip()


class LoggingMiddleware(AgentMiddleware):
    """Writes every event of a run to the log file (L1 to L6).

    It also keeps a broken tool from stopping the chat (R28): an exception is
    logged as a failed tool call plus an error line, and the tool answers with
    an apology instead of raising, so the model can offer a ticket and the next
    message still works.
    """

    def __init__(self, log_path: str) -> None:
        self._log_path = log_path

    def _thread_id(self, runtime: Any) -> str:
        """The chat's ID, from the context the caller passed at invoke time."""
        context = getattr(runtime, "context", None) or {}
        return str(context.get("thread_id", "-"))

    def before_agent(self, state: dict[str, Any], runtime: Any) -> None:
        """Log the staff's message (L4: masked, at most 500 characters)."""
        messages = state.get("messages", [])
        if messages and isinstance(messages[-1], HumanMessage):
            text = text_of(messages[-1])
            log_event(
                self._log_path, "message_in",
                thread_id=self._thread_id(runtime), text=text, chars=len(text),
            )
        return None

    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        """Log one tool call with its arguments, result and duration (L5)."""
        name = str(request.tool_call.get("name", "unknown tool"))
        args = dict(request.tool_call.get("args") or {})
        thread_id = self._thread_id(request.runtime)
        started = time.perf_counter()
        try:
            result = handler(request)
        except Exception as exc:  # noqa: BLE001 - R28: a broken tool must not crash the chat
            milliseconds = int((time.perf_counter() - started) * 1000)
            log_event(
                self._log_path, "tool_call", thread_id=thread_id,
                tool=name, args=args, ok=False, ms=milliseconds, error=str(exc),
            )
            log_event(
                self._log_path, "error", level="ERROR", thread_id=thread_id,
                where=name, error=str(exc),
            )
            return ToolMessage(
                content=_APOLOGY,
                tool_call_id=str(request.tool_call.get("id", "")),
                name=name,
            )
        milliseconds = int((time.perf_counter() - started) * 1000)
        log_event(
            self._log_path, "tool_call", thread_id=thread_id,
            tool=name, args=args, ok=True, ms=milliseconds,
        )
        return result

    def after_agent(self, state: dict[str, Any], runtime: Any) -> None:
        """Log the reply the staff will see (L4: masked, at most 500 characters)."""
        messages = state.get("messages", [])
        if messages and isinstance(messages[-1], AIMessage):
            log_event(
                self._log_path, "message_out",
                thread_id=self._thread_id(runtime), text=text_of(messages[-1]),
            )
        return None


def build_agent(
    model: Any,
    store: Store,
    checkpointer: Any = None,
    log_path: str = "logs/copilot.jsonl",
) -> Any:
    """Build the support agent with LangChain's create_agent (R24, R26, R28).

    Args:
        model: the chat model, always passed in from outside (built in config.py);
            never created here.
        store: the store the five tools call.
        checkpointer: where the chat memory lives. None means an in-memory one,
            so every chat remembers its own messages and no chat shares another's.
        log_path: the log file for this agent.

    Returns:
        the agent; its tool list can be read back as `agent.tools`.
    """
    tools = build_tools(store)
    agent = create_agent(
        model,
        tools,
        system_prompt=build_instructions(store),
        middleware=[LoggingMiddleware(log_path)],
        checkpointer=checkpointer if checkpointer is not None else MemorySaver(),
    )
    # so the five tools can be listed and checked (R24-a).
    agent.tools = tools
    return agent
