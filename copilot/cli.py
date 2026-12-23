"""The terminal commands: the staff chat and the log reader (R27, L8).

Usage:
    uv run python -m copilot.cli chat
    uv run python -m copilot.cli logs
    uv run python -m copilot.cli logs --last 20
    uv run python -m copilot.cli rebuild-index

The chat streams its work: it shows each tool step while the run is going and
prints the reply once, at the end, because Feature 3 checks the reply before
the staff sees it (R27).
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import Command

from copilot.agent import build_agent, text_of
from copilot.config import (
    ModelConfigError,
    db_path,
    get_embeddings,
    get_model,
    get_vector_client,
    qdrant_collection,
)
from copilot.knowledge import build_index
from copilot.logs import log_customer_event, summarize_logs
from copilot.store import Store
from copilot.tickets import (
    TicketDesk,
    approve_refund_ticket,
    reject_refund_ticket,
)

DEFAULT_LOG_PATH = "logs/copilot.jsonl"
WELCOME = "QuickBasket support copilot. Type new for a new chat, exit to leave."
HELP = "This chat accepts: new (start a new chat) and exit (leave)."
UNKNOWN_COMMAND = "Unknown command. This chat accepts: new (start a new chat) and exit (leave)."

_COMMANDS = {"exit": "exit", "new": "new"}
# Words that are clearly an attempt at a command, not a customer question.
_COMMAND_ATTEMPTS = {"quit", "q", "start", "restart", "help", "?"}

_SUMMARY_LABELS: tuple[tuple[str, str], ...] = (
    ("messages_in", "Messages in"),
    ("messages_out", "Messages out"),
    ("tool_calls", "Tool calls"),
    ("tool_errors", "Tool errors"),
    ("blocked", "Blocked messages"),
    ("refunds_approved", "Refunds approved"),
    ("refunds_rejected", "Refunds rejected"),
    ("errors", "Errors"),
)


def parse_line(text: str | None) -> str:
    """What one typed line means: 'exit', 'new', 'help' or 'message' (R27-c)."""
    cleaned = (text or "").strip().lower()
    if cleaned in _COMMANDS:
        return _COMMANDS[cleaned]
    if cleaned in _COMMAND_ATTEMPTS:
        return "help"
    return "message"


def new_thread_id() -> str:
    """A fresh ID for a fresh chat, so no chat sees another's memory (R26)."""
    return uuid.uuid4().hex[:8]


def _approval_details(action: dict[str, Any]) -> str:
    """The refund details staff need before deciding (G8)."""
    description = action.get("description")
    if isinstance(description, str) and description.strip():
        return description.strip()
    args = action.get("args") or {}
    return f"Tool: {action.get('name', 'tool')}\nArgs: {args}"


def _ask_approval(
    interrupts: list[Any],
    read: Callable[[str], str],
    write: Callable[[str], None],
) -> dict[str, Any]:
    """Show each refund and ask approve or reject with a required reason.

    Returns the LangChain resume payload for the waiting approval pause. A
    blank or unknown decision and a blank reason are asked again.
    """
    decisions: list[dict[str, str]] = []
    for item in interrupts:
        value = getattr(item, "value", item)
        requests = value.get("action_requests", []) if isinstance(value, dict) else []
        for action in requests or [{}]:
            if not isinstance(action, dict):
                action = {"description": str(action)}
            write("Approval needed:")
            write(_approval_details(action))
            inline_reason = ""
            while True:
                typed = (read("approve or reject> ") or "").strip()
                choice, _, rest = typed.partition(" ")
                choice = choice.rstrip(":").lower()
                if choice in ("approve", "reject"):
                    inline_reason = rest.strip()
                    break
                write("Please type approve or reject.")
            reason = inline_reason
            while not reason:
                reason = (read("reason> ") or "").strip()
                if not reason:
                    write("Please type a reason.")
            decisions.append({"type": choice, "message": reason})
    if not decisions:
        decisions = [{"type": "reject", "message": "No approval details were provided."}]
    return {"decisions": decisions}


def stream_turn(
    agent: Any,
    message: str,
    thread_id: str,
    write: Callable[[str], None],
    read: Callable[[str], str] | None = None,
) -> str:
    """Run one message and show the work: tool steps while it runs, the reply once (R27).

    Handles a G8 staff approval pause: shows the refund details, asks for an
    approve or reject decision with a required reason, resumes the run and
    prints the final reply once after the output guardrails.

    Args:
        agent: the agent from build_agent.
        message: what the staff typed.
        thread_id: this chat's ID, used for memory and for the log lines.
        write: where the output goes (print in the terminal, a buffer in tests).
        read: how the next staff answer is read (input in the terminal).

    Returns:
        the reply, after the whole run has finished.
    """
    reader = input if read is None else read
    config = {"configurable": {"thread_id": thread_id}}
    context = {"thread_id": thread_id}
    next_input: Any = {"messages": [{"role": "user", "content": message}]}
    reply = ""

    while True:
        waiting: list[Any] = []
        for chunk in agent.stream(next_input, config=config, context=context):
            if "__interrupt__" in chunk:
                waiting.extend(chunk.get("__interrupt__") or ())
            for key, update in chunk.items():
                if key == "__interrupt__" or not isinstance(update, dict):
                    continue
                for item in update.get("messages", []):
                    if isinstance(item, ToolMessage):
                        if getattr(item, "status", None) == "error":
                            continue  # a rejected/unexecuted tool is not a used tool
                        write(f"using {item.name or 'a tool'}")
                    elif isinstance(item, AIMessage):
                        text = text_of(item)
                        if text:
                            reply = text
        if not waiting:
            break
        next_input = Command(resume=_ask_approval(waiting, reader, write))

    if reply:
        write(reply)
    return reply


def run_chat(
    agent: Any,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> None:
    """The staff chat loop: one message per turn, `new`, `exit` and help (R27).

    Args:
        agent: the agent from build_agent.
        read: how the next line is read (input in the terminal).
        write: where the output goes.
    """
    thread_id = new_thread_id()
    write(WELCOME)
    while True:
        typed = read("you> ")
        action = parse_line(typed)
        if action == "exit":
            write("Bye.")
            return
        if action == "new":
            thread_id = new_thread_id()
            write("New chat started.")
            continue
        if action == "help":
            write(HELP)
            continue
        if not (typed or "").strip():
            continue  # an empty line goes nowhere
        stream_turn(agent, typed, thread_id, write, read=read)


def cmd_chat(write: Callable[[str], None] = print) -> int:
    """Start the staff chat (`uv run python -m copilot.cli chat`)."""
    try:
        model = get_model()
    except ModelConfigError as exc:
        write(f"Cannot start: {exc}")
        return 1
    agent = build_agent(model, Store(), log_path=DEFAULT_LOG_PATH)
    run_chat(agent, write=write)
    return 0


def cmd_logs(
    path: str = DEFAULT_LOG_PATH,
    last: int | None = None,
    write: Callable[[str], None] = print,
) -> int:
    """Print the summary in words (L7), or the last `last` lines (L8)."""
    if last is None:
        counts = summarize_logs(path)
        for key, label in _SUMMARY_LABELS:
            write(f"{label}: {counts[key]}")
        return 0

    target = Path(path)
    rows = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    for row in rows[-last:]:
        write(_render_line(row))
    return 0


def cmd_rebuild_index(write: Callable[[str], None] = print) -> int:
    """Rebuild the help center collection and print page/chunk counts (K5)."""
    try:
        embeddings = get_embeddings()
        client = get_vector_client()
        counts = build_index(
            client,
            embeddings,
            collection=qdrant_collection(),
        )
    except ModelConfigError as exc:
        write(f"Cannot start: {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 - report rebuild failure clearly
        write(f"Rebuild failed: {type(exc).__name__}")
        return 1
    write(f"Pages: {counts['pages']}")
    write(f"Chunks: {counts['chunks']}")
    return 0


def _staff_log_updated(ticket: dict[str, Any] | None, status: str) -> None:
    """Log a staff status change as a masked customer ticket_updated event."""
    if not isinstance(ticket, dict):
        return
    customer_id = str(ticket.get("customer_id") or "unknown")
    log_customer_event(
        DEFAULT_LOG_PATH,
        customer_id,
        "ticket_updated",
        ticket_id=str(ticket.get("ticket_id") or ""),
        status=status,
    )


def _print_ticket_detail(ticket: dict[str, Any], write: Callable[[str], None]) -> None:
    """Print every T2 ticket field, including refund details."""
    fields = (
        "ticket_id",
        "customer_id",
        "order_id",
        "category",
        "priority",
        "status",
        "reason",
        "summary",
        "chat_summary",
        "created_at",
        "updated_at",
        "staff_reply",
        "internal_note",
        "refund_sku",
        "refund_amount",
        "refund_reason",
    )
    for field in fields:
        write(f"{field}: {ticket.get(field)}")


def cmd_staff(
    args: list[str],
    write: Callable[[str], None] = print,
) -> int:
    """Run the terminal staff desk commands (T11)."""
    if not args:
        write(
            "Usage: staff tickets | ticket T-0001 | reply T-0001 \"text\" | "
            "status T-0001 resolved | approve T-0001 | reject T-0001 \"reason\""
        )
        return 1
    action = args[0]
    desk = TicketDesk(db_path=db_path())
    try:
        if action == "tickets":
            tickets = desk.open_tickets()
            if not tickets:
                write("No open tickets.")
                return 0
            for ticket in tickets:
                write(
                    f"{ticket.get('ticket_id')} | {ticket.get('status')} | "
                    f"{ticket.get('priority')} | {ticket.get('category')} | "
                    f"{ticket.get('customer_id')} | {ticket.get('order_id')} | "
                    f"{ticket.get('summary')}"
                )
            return 0

        if action == "ticket":
            if len(args) < 2:
                write("Usage: staff ticket T-0001")
                return 1
            ticket_id = args[1]
            ticket = desk.get(ticket_id)
            if not isinstance(ticket, dict):
                write(f"Ticket not found: {ticket_id}")
                return 1
            _print_ticket_detail(ticket, write)
            return 0

        if action == "reply":
            if len(args) < 3:
                write('Usage: staff reply T-0001 "Your reply"')
                return 1
            ticket_id = args[1]
            text = " ".join(args[2:]).strip()
            before = desk.get(ticket_id)
            result = desk.reply(ticket_id, text)
            if not isinstance(result, dict) or not result.get("ok"):
                error = (
                    result.get("error", "reply could not be saved")
                    if isinstance(result, dict)
                    else "reply could not be saved"
                )
                write(f"Error: {error}")
                return 1
            after = desk.get(ticket_id)
            ticket = after if isinstance(after, dict) else before
            status = str((ticket or {}).get("status", "waiting_on_customer"))
            _staff_log_updated(
                ticket if isinstance(ticket, dict) else before,
                status,
            )
            write(f"Replied to {ticket_id} ({status}): {text}")
            return 0

        if action == "status":
            if len(args) < 3:
                write("Usage: staff status T-0001 resolved")
                return 1
            ticket_id = args[1]
            status = args[2]
            before = desk.get(ticket_id)
            result = desk.set_status(ticket_id, status)
            if not isinstance(result, dict) or not result.get("ok"):
                error = (
                    result.get("error", "status could not be changed")
                    if isinstance(result, dict)
                    else "status could not be changed"
                )
                write(f"Error: {error}")
                return 1
            _staff_log_updated(before, status)
            write(f"{ticket_id} status: {status}")
            return 0

        if action == "approve":
            if len(args) < 2:
                write("Usage: staff approve T-0001")
                return 1
            ticket_id = args[1]
            before = desk.get(ticket_id)
            if not isinstance(before, dict):
                write(f"Ticket not found: {ticket_id}")
                return 1
            store = Store(db_path=db_path())
            result = approve_refund_ticket(desk, store, ticket_id)
            if not isinstance(result, dict) or not result.get("ok"):
                error = (
                    result.get("error", "refund could not be approved")
                    if isinstance(result, dict)
                    else "refund could not be approved"
                )
                write(f"Refund not paid: {error}")
                return 1
            _staff_log_updated(before, "resolved")
            customer_id = str(before.get("customer_id") or "unknown")
            log_customer_event(
                DEFAULT_LOG_PATH,
                customer_id,
                "refund_paid",
                refund_id=result.get("refund_id"),
                amount=result.get("amount"),
            )
            write(
                f"Refund {result.get('refund_id')} paid: Rs {result.get('amount')}. "
                f"Ticket {ticket_id} is resolved."
            )
            return 0

        if action == "reject":
            if len(args) < 2:
                write('Usage: staff reject T-0001 "reason"')
                return 1
            ticket_id = args[1]
            reason = " ".join(args[2:]).strip() if len(args) >= 3 else ""
            before = desk.get(ticket_id)
            result = reject_refund_ticket(desk, ticket_id, reason)
            if not isinstance(result, dict) or not result.get("ok"):
                error = (
                    result.get("error", "refund could not be rejected")
                    if isinstance(result, dict)
                    else "refund could not be rejected"
                )
                write(f"Error: {error}")
                return 1
            _staff_log_updated(before, "resolved")
            write(f"Ticket {ticket_id} rejected and resolved: {reason}")
            return 0
    except Exception as exc:  # noqa: BLE001 - staff commands must not crash
        write(f"Error: {type(exc).__name__}: {exc}")
        return 1

    write(f"Unknown staff command: {action}")
    return 1


def _render_line(line: str) -> str:
    """One log line as a person reads it: `14:05:09 WARNING event thread=x key=value`."""
    try:
        row = json.loads(line)
    except ValueError:
        return line
    if not isinstance(row, dict):
        return line
    head = f"{row.get('time', '?')} {row.get('level', '?')} {row.get('event', '?')}"
    if row.get("thread_id") is not None:
        head += f" thread={row['thread_id']}"
    extras = " ".join(
        f"{key}={value}"
        for key, value in row.items()
        if key not in ("time", "level", "event", "thread_id")
    )
    return f"{head} {extras}".rstrip()


def main(argv: Iterable[str] | None = None) -> int:
    """Run the command named on the command line."""
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else "chat"

    if command == "chat":
        return cmd_chat()
    if command == "logs":
        last = _last_option(args)
        if last is None and "--last" in args:
            print("logs --last needs a number, for example: logs --last 20")
            return 1
        return cmd_logs(last=last)
    if command == "rebuild-index":
        return cmd_rebuild_index()
    if command == "staff":
        return cmd_staff(args[1:])
    print(UNKNOWN_COMMAND)
    return 1


def _last_option(args: list[str]) -> int | None:
    """The number after --last, or None when it is not there."""
    if "--last" not in args:
        return None
    position = args.index("--last")
    try:
        return int(args[position + 1])
    except (IndexError, ValueError):
        return None


if __name__ == "__main__":
    raise SystemExit(main())
