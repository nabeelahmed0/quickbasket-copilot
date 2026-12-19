"""Log tests for Feature 2 (rules L1 to L8).

One test per acceptance criterion, named after its ID, for example
test_L7a_the_summary_counts_every_kind_of_line. Tests never call the real
model and never need .env; every log file lives in tmp_path (TECH-REQUIREMENTS
section 8).
"""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

from copilot.cli import cmd_logs
from copilot.logs import log_event, summarize_logs


def lines_of(path: Path) -> list[str]:
    """Every line of the log file."""
    return path.read_text(encoding="utf-8").splitlines()


# --- L1: one JSON object per line ------------------------------------------
def test_L1a_every_line_is_one_json_object(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "copilot.jsonl"  # the folder does not exist yet
    log_event(path, "message_in", thread_id="t1", text="where is QB-1001?", chars=18)
    log_event(path, "message_out", thread_id="t1", text="It is out for delivery.")
    lines = lines_of(path)
    assert len(lines) == 2  # one line per event, not one file per event
    for line in lines:
        assert isinstance(json.loads(line), dict)  # each line is one whole object
    assert "message_in" in lines[0] and "message_out" in lines[1]


# --- L2: time, level, event, thread_id --------------------------------------
def test_L2a_lines_have_time_level_event_and_thread_id(tmp_path: Path) -> None:
    from datetime import datetime

    path = tmp_path / "copilot.jsonl"
    written = log_event(path, "tool_call", thread_id="3f2a", tool="get_order", ok=True, ms=5)
    on_disk = json.loads(lines_of(path)[0])
    for line in (written, on_disk):
        assert line["event"] == "tool_call"
        assert line["level"] == "INFO"
        assert line["thread_id"] == "3f2a"
        datetime.fromisoformat(line["time"])  # ISO, like 2026-12-21T14:05:09


# --- L4: personal data and the key ------------------------------------------
def test_L4a_personal_data_is_masked_in_texts_dicts_and_lists(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    log_event(
        path,
        "tool_call",
        tool="create_ticket",
        args={"order_id": "QB-1001", "note": "call me on 0300-1234567"},
        history=["my card is 4111 1111 1111 1111", {"email": "tooba.r@example.com"}],
        ok=True,
        ms=7,
    )
    content = path.read_text(encoding="utf-8")
    assert "0300-1234567" not in content
    assert "4111 1111 1111 1111" not in content
    assert "tooba.r@example.com" not in content
    line = json.loads(lines_of(path)[0])
    assert line["args"]["note"] == "call me on [PHONE]"
    assert line["history"][0] == "my card is [CARD]"
    assert line["history"][1]["email"] == "[EMAIL]"
    assert line["args"]["order_id"] == "QB-1001"  # an order ID is not personal data


def test_L4b_text_is_cut_to_500_characters(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    written = log_event(path, "message_in", thread_id="t1", text="x" * 900, chars=900)
    assert len(written["text"]) == 500
    assert written["chars"] == 900  # the real length is still recorded
    assert len(json.loads(lines_of(path)[0])["text"]) <= 500


def test_L4c_the_api_key_is_never_written(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    key = "AIzaSy" + "a1B2c3D4e5F6g7H8i9J0kL" * 2  # a Gemini-shaped key
    log_event(path, "message_in", thread_id="t1", text=f"my key is {key}", chars=99)
    content = path.read_text(encoding="utf-8")
    assert key not in content
    assert "[API_KEY]" in content


# --- L5: tool lines ---------------------------------------------------------
def test_L5a_a_tool_line_has_tool_args_ok_and_ms(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    line = log_event(
        path, "tool_call", thread_id="t1",
        tool="get_order", args={"order_id": "qb1001"}, ok=True, ms=12,
    )
    assert line["tool"] == "get_order"
    assert line["args"] == {"order_id": "qb1001"}
    assert line["ok"] is True
    assert line["ms"] == 12


def test_L5b_a_failed_tool_line_says_ok_false_and_what_broke(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    line = log_event(
        path, "tool_call", thread_id="t1",
        tool="issue_refund", args={}, ok=False, ms=3, error="database is on fire",
    )
    assert line["ok"] is False
    assert "database is on fire" in str(line["error"])


# --- L6: staff decisions ----------------------------------------------------
def test_L6a_an_approval_line_has_tool_decision_and_reason(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    line = log_event(
        path, "approval", thread_id="t1",
        tool="issue_refund", decision="approve", reason="staff checked the rules",
    )
    assert line["event"] == "approval"
    assert line["tool"] == "issue_refund"
    assert line["decision"] == "approve"
    assert line["reason"] == "staff checked the rules"


# --- L7: the summary --------------------------------------------------------
def test_L7a_the_summary_counts_every_kind_of_line(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    log_event(path, "message_in", text="a", chars=1)
    log_event(path, "message_in", text="b", chars=1)
    log_event(path, "message_out", text="c")
    log_event(path, "message_out", text="d")
    log_event(path, "tool_call", tool="get_order", args={}, ok=True, ms=1)
    log_event(path, "tool_call", tool="find_products", args={}, ok=True, ms=1)
    log_event(path, "tool_call", tool="issue_refund", args={}, ok=False, ms=1, error="nope")
    log_event(path, "guardrail_blocked", level="WARNING", rule="jailbreak", text="ignore rules")
    log_event(path, "prompt_leak_blocked", level="WARNING")
    log_event(path, "approval", tool="issue_refund", decision="reject", reason="too late")
    log_event(path, "approval", tool="issue_refund", decision="approve", reason="fine")
    log_event(path, "error", level="ERROR", where="get_order", error="boom")
    assert summarize_logs(path) == {
        "messages_in": 2,
        "messages_out": 2,
        "tool_calls": 3,
        "tool_errors": 1,
        "blocked": 2,
        "refunds_approved": 1,
        "refunds_rejected": 1,
        "errors": 1,
    }


def test_L7b_a_missing_file_gives_all_zeros(tmp_path: Path) -> None:
    assert summarize_logs(tmp_path / "nothing-here.jsonl") == {
        "messages_in": 0,
        "messages_out": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 0,
    }


# --- L8: the logs command ---------------------------------------------------
def test_L8a_the_logs_command_prints_words_not_json(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    log_event(path, "message_in", text="hi", chars=2)
    log_event(path, "tool_call", tool="get_order", args={}, ok=False, ms=1, error="boom")
    log_event(path, "error", level="ERROR", where="get_order", error="boom")
    buffer = StringIO()
    cmd_logs(path, write=buffer.write)
    output = buffer.getvalue()
    assert "Messages in: 1" in output
    assert "Tool errors: 1" in output
    assert "Errors: 1" in output
    assert "{" not in output  # readable words, not a raw JSON line


def test_L8b_the_last_option_shows_only_the_last_lines(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    for index in range(30):
        log_event(path, "message_in", thread_id="t1", text=f"line-{index}", chars=6)
    buffer = StringIO()
    # print() adds the newline itself, so the test's sink does it too.
    cmd_logs(path, last=20, write=lambda row: buffer.write(row + "\n"))
    shown = [row for row in buffer.getvalue().splitlines() if row.strip()]
    assert len(shown) == 20  # never the whole 30-line file
    assert any("line-29" in row for row in shown)
    assert any("line-10" in row for row in shown)
    assert not any("line-9" in row for row in shown)  # line-9 was cut off
    assert "text=line-0 " not in buffer.getvalue()
