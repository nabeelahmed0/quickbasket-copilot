"""One log file, one line per event (client brief L1 to L8).

Plain Python only - no AI, no model, no network. Every text is masked before
it is written, so no caller can forget to hide personal data (L4): the API key
never reaches the file, and personal data reaches it only as [PHONE], [CNIC],
[EMAIL] or [CARD].

The format follows TECH-REQUIREMENTS section 6: one JSON object per line
(JSON Lines), with time, level, event and thread_id, plus the extra keys of
that event.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii

# A Google API key, wherever it appears in a logged value (L4-c).
_API_KEY = re.compile(r"AIza[0-9A-Za-z_-]{10,}")

# How long the `text` field may be, per event (section 6).
_TEXT_LIMITS: dict[str, int] = {"guardrail_blocked": 200}
_DEFAULT_TEXT_LIMIT = 500

# The eight counts of summarize_logs (L7), starting at zero.
_ZERO: dict[str, int] = {
    "messages_in": 0,
    "messages_out": 0,
    "tool_calls": 0,
    "tool_errors": 0,
    "blocked": 0,
    "refunds_approved": 0,
    "refunds_rejected": 0,
    "errors": 0,
}


def _clean(value: Any) -> Any:
    """Hide personal data and anything key-shaped, also inside dicts and lists."""
    if isinstance(value, str):
        return _API_KEY.sub("[API_KEY]", mask_pii(value))
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    return value


def log_event(path: Any, event: str, level: str = "INFO", **fields: Any) -> dict[str, Any]:
    """Write one JSON line to the log file and return it as a dict (L1, L2, L4).

    Args:
        path: the log file, like "logs/copilot.jsonl". The folder is made if it
            does not exist yet.
        event: the event name, like "message_in" or "tool_call".
        level: "INFO", "WARNING" or "ERROR".
        fields: the details of the event, for example thread_id, text, tool,
            args, ok, ms. Every text is masked, and `text` is cut to the limit
            for that event (500 characters, 200 for guardrail_blocked).

    Returns:
        the line exactly as it was written.
    """
    cleaned = {key: _clean(value) for key, value in fields.items()}
    text = cleaned.get("text")
    if isinstance(text, str):
        cleaned["text"] = text[:_TEXT_LIMITS.get(event, _DEFAULT_TEXT_LIMIT)]

    # time, level and event come first; thread_id follows when there is a chat.
    thread_id = cleaned.pop("thread_id", None)
    line: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": level,
        "event": event,
    }
    if thread_id is not None:
        line["thread_id"] = thread_id
    line.update(cleaned)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    return line


def summarize_logs(path: Any) -> dict[str, int]:
    """Count what happened in the log file (L7).

    Args:
        path: the log file. A file that does not exist yet gives all zeros.

    Returns:
        a dict with exactly these keys: messages_in, messages_out, tool_calls,
        tool_errors (tool calls with ok false), blocked (guardrail_blocked and
        prompt_leak_blocked), refunds_approved (an approval of issue_refund with
        decision approve or auto), refunds_rejected and errors (lines with
        level ERROR).
    """
    counts = dict(_ZERO)
    target = Path(path)
    if not target.exists():
        return counts

    for row in _rows_of(target):
        event = row.get("event")
        if event == "message_in":
            counts["messages_in"] += 1
        elif event == "message_out":
            counts["messages_out"] += 1
        elif event == "tool_call":
            counts["tool_calls"] += 1
            if row.get("ok") is False:
                counts["tool_errors"] += 1
        elif event in ("guardrail_blocked", "prompt_leak_blocked"):
            counts["blocked"] += 1
        elif event == "approval" and row.get("tool") == "issue_refund":
            decision = row.get("decision")
            if decision in ("approve", "auto"):
                counts["refunds_approved"] += 1
            elif decision == "reject":
                counts["refunds_rejected"] += 1
        if row.get("level") == "ERROR":
            counts["errors"] += 1
    return counts


def _rows_of(path: Path) -> list[dict[str, Any]]:
    """Every readable line of the file as a dict; half-written lines are skipped."""
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows
