"""Agent and chat tests for Feature 2 (rules R24 to R29, plus L3-a).

One test per acceptance criterion, named after its ID, for example
test_R28a_a_broken_tool_apologises_and_the_chat_continues. The tests use the
fake model from tests/fakes.py: they never call the real model and never need
.env (TECH-REQUIREMENTS section 8).
"""

from __future__ import annotations

import json
import re
from io import StringIO
from pathlib import Path

from langchain_core.messages import ToolMessage

from copilot.agent import TOOL_NAMES, build_agent, build_instructions, text_of
from copilot.cli import parse_line, run_chat, stream_turn
from copilot.store import Store
from tests.fakes import FakeChatModel

PROJECT = Path(__file__).resolve().parent.parent
DATA_DIR = str(PROJECT / "data")
TODAY = "2026-12-21"
EXPECTED_TOOLS = ["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]


def store() -> Store:
    """The real store over the given data, with the project's fixed today."""
    return Store(data_dir=DATA_DIR, today=TODAY)


def agent_for(model: FakeChatModel, log_path: Path, given_store: Store | None = None):
    """An agent with its own log file in tmp_path."""
    return build_agent(model, given_store or store(), log_path=str(log_path))


def ask(agent, message: str, thread_id: str = "t1"):
    """Send one message the way the CLI does (config + context carry the thread)."""
    return agent.invoke(
        {"messages": [{"role": "user", "content": message}]},
        config={"configurable": {"thread_id": thread_id}},
        context={"thread_id": thread_id},
    )


# --- R24: the five tools ----------------------------------------------------
def test_R24a_the_agent_has_exactly_five_tools(tmp_path: Path) -> None:
    agent = agent_for(FakeChatModel(), tmp_path / "copilot.jsonl")
    assert [tool.name for tool in agent.tools] == EXPECTED_TOOLS
    assert TOOL_NAMES == EXPECTED_TOOLS  # the name the hidden tests import


def test_R24b_tool_inputs_have_the_exact_names(tmp_path: Path) -> None:
    tools = {tool.name: tool for tool in agent_for(FakeChatModel(), tmp_path / "l.jsonl").tools}
    assert list(tools["get_order"].args) == ["order_id"]
    assert list(tools["find_products"].args) == ["query"]
    assert list(tools["check_refund"].args) == ["order_id", "sku", "reason"]
    assert list(tools["issue_refund"].args) == ["order_id", "sku", "reason"]
    assert list(tools["create_ticket"].args) == ["summary", "category", "priority", "order_id"]
    for tool in tools.values():
        assert tool.description, f"{tool.name} has no docstring for the model"


def test_R24c_a_tool_call_reaches_the_real_tool(tmp_path: Path) -> None:
    model = FakeChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1005"}})
    model.say("It is out for delivery.")
    agent = agent_for(model, tmp_path / "copilot.jsonl")
    ask(agent, "where is my order QB-1005?")
    results = [m for m in model.recorded[1] if isinstance(m, ToolMessage)]
    assert results, "the model never saw the result of the real tool"
    assert "QB-1005" in results[0].content
    assert "out_for_delivery" in results[0].content  # looked up, not invented


def test_R24d_only_issue_refund_needs_approval(tmp_path: Path) -> None:
    tools = agent_for(FakeChatModel(), tmp_path / "copilot.jsonl").tools
    marked = [t.name for t in tools if (t.metadata or {}).get("requires_approval")]
    assert marked == ["issue_refund"]
    assert all((t.metadata or {}).get("requires_approval") is False for t in tools if t.name != "issue_refund")


# --- R25: the instructions --------------------------------------------------
def test_R25a_instructions_include_the_whole_policies(tmp_path: Path) -> None:
    policies = (PROJECT / "data" / "policies.md").read_text(encoding="utf-8")
    instructions = build_instructions(store())
    for line in policies.splitlines():
        if line.strip():
            assert line.strip() in instructions, f"missing policy line: {line!r}"
    # and the model really receives it as the system message
    model = FakeChatModel().say("fine")
    agent = agent_for(model, tmp_path / "copilot.jsonl")
    ask(agent, "hello")
    assert "QuickBasket store policies" in str(model.recorded[0][0].content)


def test_R25b_instructions_include_the_behaviour_rules(tmp_path: Path) -> None:
    instructions = build_instructions(store())
    lowered = instructions.lower()
    assert "never invent" in lowered  # use tools for every order fact
    assert "check a refund" in lowered  # before promising one
    assert "roman urdu" in lowered and "urdu" in lowered  # the customer's language
    assert "only about quickbasket" in lowered  # stay on topic
    assert "create a ticket" in lowered  # when it cannot solve a problem


def test_R25c_instructions_include_todays_date(tmp_path: Path) -> None:
    assert "2026-12-21" in build_instructions(store())
    other = Store(data_dir=DATA_DIR, today="2026-01-02")
    assert "2026-01-02" in build_instructions(other)


# --- R26: memory ------------------------------------------------------------
def test_R26a_a_second_message_sees_the_first(tmp_path: Path) -> None:
    model = FakeChatModel()
    model.say("It is out for delivery.")
    model.say("It contains fresh milk and basmati rice.")
    agent = agent_for(model, tmp_path / "copilot.jsonl")
    ask(agent, "where is my order QB-1001?", "t1")
    ask(agent, "and what was in it?", "t1")
    seen = [str(getattr(m, "content", "")) for m in model.last_messages]
    assert any("where is my order QB-1001?" in text for text in seen)
    assert any("and what was in it?" in text for text in seen)


def test_R26b_another_thread_sees_nothing_of_the_first(tmp_path: Path) -> None:
    model = FakeChatModel()
    model.say("It is out for delivery.")
    model.say("Hello, how can I help?")
    agent = agent_for(model, tmp_path / "copilot.jsonl")
    ask(agent, "where is my order QB-1001?", "chat-one")
    ask(agent, "hello there", "chat-two")
    seen = [str(getattr(m, "content", "")) for m in model.last_messages]
    assert not any("QB-1001" in text for text in seen)
    assert any("hello there" in text for text in seen)


def test_R26c_new_starts_a_thread_with_empty_memory(tmp_path: Path) -> None:
    model = FakeChatModel()
    model.say("It is out for delivery.")
    model.say("It contains fresh milk.")
    agent = agent_for(model, tmp_path / "copilot.jsonl")
    typed = iter(["where is my order QB-1001?", "new", "and what was in it?", "exit"])
    buffer = StringIO()
    run_chat(agent, read=lambda _prompt: next(typed), write=buffer.write)
    seen = [str(getattr(m, "content", "")) for m in model.last_messages]
    assert any("and what was in it?" in text for text in seen)
    assert not any("where is my order QB-1001?" in text for text in seen)
    assert "New chat started." in buffer.getvalue()


# --- R27: the terminal chat -------------------------------------------------
def test_R27a_tool_steps_are_shown_before_the_reply(tmp_path: Path) -> None:
    model = FakeChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1005"}})
    model.say("It is out for delivery.")
    agent = agent_for(model, tmp_path / "copilot.jsonl")
    buffer = StringIO()
    stream_turn(agent, "where is my order QB-1005?", "t1", buffer.write)
    output = buffer.getvalue()
    assert "using get_order" in output
    assert output.index("using get_order") < output.index("It is out for delivery.")


def test_R27b_the_reply_is_printed_once_at_the_end(tmp_path: Path) -> None:
    model = FakeChatModel()
    model.say({"tool": "find_products", "args": {"query": "milk"}})
    model.say("We have fresh milk (1 litre) for Rs 260.")
    agent = agent_for(model, tmp_path / "copilot.jsonl")
    buffer = StringIO()
    reply = stream_turn(agent, "what milk do you have?", "t1", buffer.write)
    output = buffer.getvalue()
    assert reply == "We have fresh milk (1 litre) for Rs 260."
    assert output.count(reply) == 1  # once, not word by word
    assert output.rstrip().endswith(reply)  # and only after the run finished


def test_R27c_exit_ends_the_chat_and_unknown_commands_get_help(tmp_path: Path) -> None:
    assert parse_line("exit") == "exit"
    assert parse_line("NEW") == "new"
    assert parse_line("quit") == "help"  # a command we do not have
    assert parse_line("where is my order?") == "message"

    model = FakeChatModel()
    agent = agent_for(model, tmp_path / "copilot.jsonl")
    typed = iter(["quit", "exit"])
    buffer = StringIO()
    run_chat(agent, read=lambda _prompt: next(typed), write=buffer.write)  # does not raise
    output = buffer.getvalue()
    assert "new" in output and "exit" in output  # it says what it accepts
    assert model.call_count == 0  # the unknown command was not sent to the model


def test_chat_starts_cleanly_with_new_first_or_empty_lines(tmp_path: Path) -> None:
    model = FakeChatModel().say("Hello, how can I help?")
    agent = agent_for(model, tmp_path / "copilot.jsonl")
    typed = iter(["new", "", "hi", "exit"])
    buffer = StringIO()
    run_chat(agent, read=lambda _prompt: next(typed), write=buffer.write)
    assert model.call_count == 1  # the empty line went nowhere
    assert "New chat started." in buffer.getvalue()


# --- R28: a broken tool -----------------------------------------------------
class BrokenStore:
    """A store whose order lookup always breaks (the other methods are fine)."""

    data_dir = Path(DATA_DIR)
    today = TODAY

    def get_order(self, order_id: str):
        raise RuntimeError("database is on fire")

    def find_products(self, query: str):
        return []

    def check_refund(self, order_id: str, sku: str, reason: str):
        return {"eligible": False, "amount": 0, "message": "nope"}

    def issue_refund(self, order_id: str, sku: str, reason: str):
        return {"ok": False, "error": "nope"}

    def create_ticket(self, summary: str, category: str, priority: str, order_id=None):
        return {"ok": True, "ticket_id": "T-0001"}


def test_R28a_a_broken_tool_apologises_and_the_chat_continues(tmp_path: Path) -> None:
    model = FakeChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1001"}})
    model.say("I am sorry, that went wrong. Shall I create a ticket for you?")
    agent = build_agent(model, BrokenStore(), log_path=str(tmp_path / "copilot.jsonl"))
    outcome = ask(agent, "where is my order QB-1001?")
    reply = str(outcome["messages"][-1].content)
    assert "ticket" in reply.lower()  # an apology that offers a ticket
    assert not reply.startswith("Traceback")  # nothing crashed

    # the chat still accepts the next message normally
    model.say("yes please, thank you")
    outcome = ask(agent, "yes please", "t1")
    assert str(outcome["messages"][-1].content) == "yes please, thank you"


# --- R29: one place for the model -------------------------------------------
def test_R29a_only_the_one_allowed_file_creates_a_model() -> None:
    creates_model = re.compile(r"init_chat_model|ChatGoogleGenerativeAI|ChatGemini|get_model\s*\(")
    looks_like_a_key = re.compile(r"AIza[0-9A-Za-z_-]{10,}")
    names_a_model = re.compile(r"google_genai:|gemini-\d", re.IGNORECASE)
    never_creates = {"store.py", "safety.py", "logs.py", "agent.py"}
    for path in sorted((PROJECT / "copilot").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert not looks_like_a_key.search(text), f"{path.name} contains an API key"
        if path.name in never_creates:
            assert not creates_model.search(text), f"{path.name} creates or asks for a model"
        if path.name != "config.py":
            assert not names_a_model.search(text), f"{path.name} names a concrete model"


# --- L3: what one chat writes -----------------------------------------------
def test_L3a_a_chat_writes_message_in_tool_call_message_out(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    model = FakeChatModel()
    model.say({"tool": "get_order", "args": {"order_id": "QB-1005"}})
    model.say("It is out for delivery.")
    agent = agent_for(model, path)
    ask(agent, "where is my order QB-1005?")
    lines = path.read_text(encoding="utf-8").splitlines()
    events = [json.loads(line)["event"] for line in lines]
    assert events == ["message_in", "tool_call", "message_out"]
    tool_line = json.loads(lines[1])
    assert tool_line["ok"] is True
    assert isinstance(tool_line["ms"], int) and tool_line["ms"] >= 0
    assert json.loads(lines[0])["thread_id"] == "t1"


# --- the contract's default checkpointer ------------------------------------
def test_build_agent_uses_an_in_memory_checkpointer_by_default(tmp_path: Path) -> None:
    agent = agent_for(FakeChatModel(), tmp_path / "copilot.jsonl")
    assert agent.checkpointer is not None  # memory works without passing one


# --- a reply the real model gave us by hand ---------------------------------
def test_text_of_reads_a_reply_that_is_a_list_of_blocks() -> None:
    from langchain_core.messages import AIMessage

    blocks = AIMessage(content=[{"type": "text", "text": "Your order is out for delivery."}])
    assert text_of(blocks) == "Your order is out for delivery."
    assert text_of(AIMessage(content="plain text")) == "plain text"
