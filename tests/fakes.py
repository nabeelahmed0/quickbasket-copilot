"""A fake chat model for tests (TECH-REQUIREMENTS S6).

LangChain's own GenericFakeChatModel cannot call tools inside create_agent, so
this is our own small one. It:

- returns replies you script in advance (plain text, or a tool call with a name
  and inputs, or an object for structured output);
- records every list of messages it receives, so tests can assert what the
  model saw;
- works with LangChain's create_agent, because it accepts bind_tools;
- never uses the network, never needs .env and never costs quota.
"""

from __future__ import annotations

from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AnyMessage, AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel, Field, PrivateAttr
from qdrant_client import QdrantClient


def _message_from_reply(reply: Any, call_number: int) -> AnyMessage:
    """Turn one scripted reply into the message the model should send.

    Accepted scripts:
    - "some text"                 -> a normal AI text reply
    - AIMessage(...)               -> used as it is
    - {"tool": "get_order", "args": {"order_id": "QB-1001"}} -> a tool call
    - {"json": {...}}             -> an AI message whose structured payload is that dict
    - any other object            -> its repr as text (structured output objects)
    """
    if isinstance(reply, AIMessage):
        return reply
    if isinstance(reply, dict) and "tool" in reply:
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": reply["tool"],
                    "args": reply.get("args", {}),
                    "id": f"call_{call_number}",
                    "type": "tool_call",
                }
            ],
        )
    if isinstance(reply, dict) and "text" in reply:
        return AIMessage(content=str(reply["text"]))
    if isinstance(reply, str):
        return AIMessage(content=reply)
    return AIMessage(content=str(reply))


class _FakeStructuredOutput:
    """What model.with_structured_output(Schema) returns: scripted, no network."""

    def __init__(self, model: "FakeChatModel", schema: type[BaseModel]) -> None:
        self._model = model
        self._schema = schema

    def invoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        self._model.structured_inputs.append(input)
        reply = self._model._next_reply()
        if isinstance(reply, self._schema):
            return reply
        if isinstance(reply, dict):
            return self._schema.model_validate(reply)
        if hasattr(reply, "model_dump"):
            return self._schema.model_validate(reply.model_dump())
        raise AssertionError(
            f"FakeChatModel: script a {self._schema.__name__} dict, got {reply!r}"
        )


class FakeChatModel(BaseChatModel):
    """A pretend chat model: fixed answers, fast, free, the same every time."""

    replies: list[Any] = Field(
        default_factory=list,
        description="Scripted replies, consumed one per model call.",
    )

    _recorded: list[list[AnyMessage]] = PrivateAttr(default_factory=list)
    _structured_inputs: list[Any] = PrivateAttr(default_factory=list)

    # -- what the tests read -------------------------------------------------
    @property
    def recorded(self) -> list[list[AnyMessage]]:
        """Every list of messages the model received, in order."""
        return self._recorded

    @property
    def call_count(self) -> int:
        """How many times the model was called."""
        return len(self._recorded)

    @property
    def last_messages(self) -> list[AnyMessage]:
        """The last list of messages the model received."""
        if not self._recorded:
            raise AssertionError("FakeChatModel was never called")
        return self._recorded[-1]

    @property
    def structured_inputs(self) -> list[Any]:
        """Inputs passed to with_structured_output(...).invoke(...) (triage bonus)."""
        return self._structured_inputs

    def say(self, reply: Any) -> "FakeChatModel":
        """Append one scripted reply and return self (handy for chaining)."""
        self.replies.append(reply)
        return self

    # -- LangChain interface -------------------------------------------------
    @property
    def _llm_type(self) -> str:
        return "quickbasket-fake"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "FakeChatModel":
        """Accept any tool list: our replies are scripted, tools are not bound."""
        return self

    def with_structured_output(self, schema: type[BaseModel], **kwargs: Any) -> _FakeStructuredOutput:
        """Return a scripted structured result for the given Pydantic schema."""
        return _FakeStructuredOutput(self, schema)

    def _next_reply(self) -> Any:
        if self.replies:
            return self.replies.pop(0)
        return "fake reply"

    def _generate(
        self,
        messages: list[AnyMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self._recorded.append(list(messages))
        message = _message_from_reply(self._next_reply(), len(self._recorded))
        return ChatResult(generations=[ChatGeneration(message=message)])

    async def _agenerate(
        self,
        messages: list[AnyMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return self._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


ScriptedChatModel = FakeChatModel
"""The Phase 2 name for the same scripted fake chat model (section 8)."""


class FakeDesk:
    """An offline stand-in for Feature 6's TicketDesk used by Feature 5 tests."""

    def __init__(self) -> None:
        self._tickets: list[dict[str, Any]] = []
        self._next = 1

    @property
    def tickets(self) -> list[dict[str, Any]]:
        return [dict(ticket) for ticket in self._tickets]

    def seed(
        self,
        customer_id: str,
        ticket_id: str | None = None,
        *,
        status: str = "open",
        summary: str = "Test ticket",
        order_id: str | None = None,
        staff_reply: str | None = None,
        internal_note: str = "",
        reason: str = "not_found",
        priority: str = "normal",
    ) -> dict[str, Any]:
        ticket_id = ticket_id or f"T-{self._next:04d}"
        self._tickets.append(
            {
                "ticket_id": ticket_id,
                "customer_id": customer_id,
                "status": status,
                "summary": summary,
                "order_id": order_id,
                "staff_reply": staff_reply,
                "internal_note": internal_note,
                "reason": reason,
                "priority": priority,
            }
        )
        try:
            number = int(ticket_id.split("-")[-1])
            self._next = max(self._next, number + 1)
        except ValueError:
            pass
        return {"ticket_id": ticket_id, "status": status}

    def create(
        self,
        customer_id: str,
        reason: str,
        summary: str,
        category: str = "other",
        priority: str | None = None,
        order_id: str | None = None,
        chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        for ticket in self._tickets:
            same_order = order_id is not None and ticket["order_id"] == order_id
            same_reason = order_id is None and ticket["reason"] == reason
            if (
                ticket["customer_id"] == customer_id
                and ticket["status"] == "open"
                and (same_order or same_reason)
            ):
                ticket["internal_note"] += f"\nDuplicate: {summary}"
                return {
                    "ok": True,
                    "ticket_id": ticket["ticket_id"],
                    "status": ticket["status"],
                    "existing": True,
                }
        ticket_id = f"T-{self._next:04d}"
        self._next += 1
        self._tickets.append(
            {
                "ticket_id": ticket_id,
                "customer_id": customer_id,
                "status": "open",
                "summary": summary,
                "order_id": order_id,
                "staff_reply": None,
                "internal_note": "",
                "reason": reason,
                "priority": priority or "normal",
                "category": category,
                "chat_summary": chat_summary,
                "refund": refund,
            }
        )
        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "open",
            "existing": False,
        }

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        return [
            {
                "ticket_id": ticket["ticket_id"],
                "status": ticket["status"],
                "summary": ticket["summary"],
                "order_id": ticket["order_id"],
                "staff_reply": ticket["staff_reply"],
            }
            for ticket in self._tickets
            if ticket["customer_id"] == customer_id
        ]


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Return small deterministic embeddings for tests (P4)."""
    return DeterministicFakeEmbedding(size=64)


def memory_qdrant() -> QdrantClient:
    """Return an in-memory Qdrant client for tests (P4)."""
    return QdrantClient(":memory:")
