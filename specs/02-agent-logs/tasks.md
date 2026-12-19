# Tasks: Support chat agent and logs

- Plan: specs/02-agent-logs/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (L1 to L8): Write tests/test_logs.py, one test per acceptance criterion, named after its ID (for example test_L7a_the_summary_counts_every_kind_of_line) | Files: tests/test_logs.py | Done when: `uv run pytest` runs them and they fail (no copilot/logs.py yet), and the file is committed
- [x] 2 (L1, L2, L4): Build log_event: JSON line, time/level/event/thread_id, mask every text (also inside dicts and lists), hide anything key-shaped, cut `text` to the limit for the event | Files: copilot/logs.py | Done when: the L1, L2 and L4 tests pass
- [x] 3 (L5, L6, L7): Build the line shapes for tool_call and approval, and summarize_logs with its eight exact counts (missing file = zeros) | Files: copilot/logs.py | Done when: the L5, L6 and L7 tests pass
- [x] 4 (R24, R25): Write tests/test_agent.py (the R24 to R29 and L3-a tests) | Files: tests/test_agent.py | Done when: they run and fail (no copilot/agent.py yet), and the file is committed
- [x] 5 (R24, R25): Build TOOL_NAMES, build_tools (5 tools, exact input names, only issue_refund marked) and build_instructions (policies, behaviour rules, today) | Files: copilot/agent.py | Done when: the R24 and R25 tests pass
- [x] 6 (R26, R28): Build build_agent: create_agent with the tools, the instructions, our logging middleware and a checkpointer (MemorySaver when none is given); the middleware logs every call and turns a broken tool into an apology | Files: copilot/agent.py | Done when: the R26, R28 and L3-a tests pass
- [x] 7 (R27): Build copilot/cli.py: `chat` loop (new, exit, help), stream_turn (tool steps while it works, the reply once at the end), and `logs` / `logs --last 20` | Files: copilot/cli.py | Done when: the R27 and L8 tests pass
- [x] 8 (R29): Search our own code for a second model creator or a leaked key | Files: none (a test) | Done when: the R29 test passes
- [x] 9: Try it by hand with the real model: `uv run python -m copilot.cli chat` (ask where order QB-1005 is, ask a refund question, type new, type exit), then `uv run python -m copilot.cli logs` and `uv run python -m copilot.cli logs --last 20` | Files: none | Done when: the tool step shows before the reply, the reply appears once at the end, and the log file has message_in, tool_call, message_out lines with no personal data. **Found by hand:** a real model reply is a list of content blocks, not a string, so the staff saw a Python repr; added `text_of()` (copilot/agent.py), used by the reply and by message_out, with a regression test.
- [x] Last: run `uv run pytest`, set the spec's Status to Done | Done when: all tests are green and everything is committed
