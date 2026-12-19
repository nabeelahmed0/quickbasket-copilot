"""The terminal commands: the staff chat and the log reader (R27, L8).

Usage:
    uv run python -m copilot.cli chat
    uv run python -m copilot.cli logs
    uv run python -m copilot.cli logs --last 20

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

from copilot.agent import build_agent, text_of
from copilot.config import ModelConfigError, get_model
from copilot.logs import summarize_logs
from copilot.store import Store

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


def stream_turn(
    agent: Any,
    message: str,
    thread_id: str,
    write: Callable[[str], None],
) -> str:
    """Run one message and show the work: tool steps while it runs, the reply once (R27).

    Args:
        agent: the agent from build_agent.
        message: what the staff typed.
        thread_id: this chat's ID, used for memory and for the log lines.
        write: where the output goes (print in the terminal, a buffer in tests).

    Returns:
        the reply, after the whole run has finished.
    """
    reply = ""
    for chunk in agent.stream(
        {"messages": [{"role": "user", "content": message}]},
        config={"configurable": {"thread_id": thread_id}},
        context={"thread_id": thread_id},
    ):
        for update in chunk.values():
            if not isinstance(update, dict):
                continue
            for item in update.get("messages", []):
                if isinstance(item, ToolMessage):
                    write(f"using {item.name or 'a tool'}")
                elif isinstance(item, AIMessage):
                    text = text_of(item)
                    if text:
                        reply = text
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
        stream_turn(agent, typed, thread_id, write)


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
