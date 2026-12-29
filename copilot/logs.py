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

# Bearer/session-token shaped values and key=value or key: value secrets (G18).
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")
_KEY_VALUE = re.compile(
    r"(?i)\b(api[_-]?key|apikey|access[_-]?token|token|secret|password|passwd)"
    r"(\s*[=:]\s*)([\"']?)([A-Za-z0-9._~+/=-]{6,})\3"
)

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


def sanitize_text(value: Any) -> str:
    """Return text with personal data and key/token-shaped values hidden (G18)."""
    text = str(value)
    text = _API_KEY.sub("[API_KEY]", text)
    text = _BEARER.sub("Bearer [TOKEN]", text)
    return _KEY_VALUE.sub(r"\1\2[REDACTED]", text)


def _clean(value: Any) -> Any:
    """Hide personal data and anything key-shaped, also inside dicts and lists."""
    if isinstance(value, str):
        return mask_pii(sanitize_text(value))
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


def log_customer_event(
    path: Any,
    customer_id: Any,
    event: str,
    level: str = "INFO",
    **fields: Any,
) -> dict[str, Any]:
    """Write one masked customer log line, keeping it at most 500 characters (A12)."""
    cleaned = {key: _clean(value) for key, value in fields.items()}
    text = cleaned.get("text")
    if isinstance(text, str):
        cleaned["text"] = text[:_TEXT_LIMITS.get(event, _DEFAULT_TEXT_LIMIT)]

    thread_id = cleaned.pop("thread_id", None)
    line: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": level,
        "event": event,
    }
    if thread_id is not None:
        line["thread_id"] = _clean(thread_id)
    line["customer_id"] = _clean(customer_id)
    for key, value in cleaned.items():
        if key != "customer_id":
            line[key] = value

    _fit_line(line, 500)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    return line


def _fit_line(line: dict[str, Any], limit: int) -> None:
    """Trim the longest unprotected string until the JSON line fits the limit."""
    protected = {"time", "level", "event", "thread_id", "customer_id"}

    def length() -> int:
        return len(json.dumps(line, ensure_ascii=False))

    while length() > limit:
        best_path: tuple[Any, ...] | None = None
        best_text = ""
        stack: list[tuple[tuple[Any, ...], Any]] = [((), line)]
        while stack:
            path, value = stack.pop()
            if isinstance(value, str):
                if len(value) > len(best_text):
                    if not (len(path) == 1 and path[0] in protected):
                        best_path, best_text = path, value
            elif isinstance(value, dict):
                for key, item in value.items():
                    stack.append((path + (key,), item))
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    stack.append((path + (index,), item))
        if best_path is None or not best_text:
            break
        overflow = length() - limit
        keep = max(0, len(best_text) - overflow - 3)
        replacement = best_text[:keep] + "..." if keep > 0 else ""
        if len(replacement) >= len(best_text):
            replacement = best_text[: max(0, len(best_text) - 1)]
        if len(best_path) == 1:
            line[best_path[0]] = replacement
        else:
            parent: Any = line
            for key in best_path[:-1]:
                parent = parent[key]
            parent[best_path[-1]] = replacement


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
