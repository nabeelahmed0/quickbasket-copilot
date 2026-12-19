# Plan: Support chat agent and logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
The agent is one LangChain `create_agent` call with five tools built from the Store, a system
prompt built from `data/policies.md` plus the behaviour rules (R25), a checkpointer (memory per
chat) and one middleware of ours that does all the logging (L1 to L6) and keeps a broken tool from
crashing the chat (R28). Every log line is written by one function, `log_event`, which masks
personal data and cuts text before writing, so no caller can forget to do it. The terminal chat is
a thin loop: it streams the run, prints each tool step as it appears, and prints the reply once at
the end (R27). Money rules stay in `store.py`; this feature never touches them.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/logs.py | New | `log_event`, `summarize_logs` and the masking/reading helpers |
| copilot/agent.py | New | `TOOL_NAMES`, `build_tools`, `build_instructions`, `build_agent` and the logging middleware |
| copilot/cli.py | New | `main`, the `chat` loop, `stream_turn`, `parse_line`, the `logs` command |
| copilot/store.py | Changed | two small reads for the prompt: `data_dir` attribute and a `today` property (no rule changes) |
| tests/test_agent.py | New | the R24 to R29 tests, plus L3-a and the checkpointer test |
| tests/test_logs.py | New | the L1 to L8 tests |

## 3. Data
Read-only: `data/orders.json`, `data/products.json`, `data/policies.md` (its whole text goes into
the instructions, R25-a). Written: one log file, `logs/copilot.jsonl` by default, or the `log_path`
the caller gives (tests use `tmp_path`). `logs/` is never committed.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `log_event(path, event, level="INFO", **fields)` | path, event name, level, any details | the line as a dict (it also writes it, making the folder if needed) | L1, L2, L4, L5, L6 |
| `summarize_logs(path)` | path | dict with exactly `messages_in`, `messages_out`, `tool_calls`, `tool_errors`, `blocked`, `refunds_approved`, `refunds_rejected`, `errors` (missing file = all zeros) | L7 |
| `TOOL_NAMES` | - | `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]` | R24 |
| `build_tools(store)` | the store | the 5 tools, in `TOOL_NAMES` order, each with `metadata["requires_approval"]` | R24-b, R24-d |
| `build_instructions(store)` | the store | the system prompt: policies + behaviour rules + today's date | R25 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | model from outside (never created here), store | a `create_agent` agent with the 5 tools, the instructions, the logging middleware and a checkpointer (`MemorySaver` when none is given); the tool list is also readable as `agent.tools` | R24-a, R26, R28, R29 |
| `text_of(message)` | any chat message | its text as one string (Gemini returns a list of content blocks; found by hand in task 9) | used by the reply and by `message_out` |
| `main(argv)` | `sys.argv[1:]` | `chat`, `logs`, `logs --last 20` (and `triage` later) | R27, L8 |
| `run_chat(agent, read=input, write=print)` | the agent and two functions | runs the loop until `exit` | R26-c, R27 |
| `stream_turn(agent, message, thread_id, write)` | one message | prints `using <tool>` per tool step, then the reply once; returns the reply | R27-a, R27-b |
| `parse_line(text)` | one line typed by staff | `"exit"`, `"new"`, `"help"` or `"message"` | R27-c |

### Tools (TECH-REQUIREMENTS section 5)
Each tool wraps the store method of the same name and returns text (JSON) to the model:
`get_order(order_id)`, `find_products(query)`, `check_refund(order_id, sku, reason)`,
`issue_refund(order_id, sku, reason)` (marked `requires_approval: True`), and
`create_ticket(summary, category, priority, order_id=None)`. Each has a docstring saying what it
does and what every input means. Only `issue_refund` is marked for approval (the pause itself is
G8, Feature 3).

### Instructions (R25)
1. Role: QuickBasket support copilot for staff.
2. The whole text of `data/policies.md`.
3. The five behaviour rules: use a tool for every order fact and never invent one; check a refund
   before promising it; reply in the customer's language (English, Urdu, Roman Urdu); talk only
   about QuickBasket; create a ticket when it cannot solve a problem.
4. `Today's date: 2026-12-21` (from the store's `today`).
5. The G5 `Internal reference` line arrives with Feature 3 (guardrail), one line in this function.

### The logging middleware (one class in agent.py)
| Hook | What it does |
|---|---|
| `before_agent` | when the last message is from the staff: `message_in` with `text` (masked, <=500) and `chars` |
| `wrap_tool_call` | times the call, writes `tool_call` with `tool`, `args` (masked), `ok`, `ms`; on an exception also writes `error` (`where`, `error`) and returns a ToolMessage that apologises and offers a ticket, so the run continues (R28) |
| `after_agent` | when the last message is from the model: `message_out` with `text` (masked, <=500) |

`thread_id` comes from the context the caller passes at invoke time (`context={"thread_id": ...}`);
without one, the lines carry `thread_id: "-"`. The CLI, the evals and the tests all pass it.

### Log lines (TECH-REQUIREMENTS section 6)
`{"time": ..., "level": ..., "event": ..., "thread_id": ...}` plus:
| event | level | extra keys |
|---|---|---|
| message_in | INFO | text (masked, <=500), chars |
| message_out | INFO | text (masked, <=500) |
| tool_call | INFO | tool, args (masked), ok, ms |
| approval | INFO | tool, decision, reason (written by Feature 3's G8) |
| guardrail_blocked | WARNING | rule, text (masked, <=200) (Feature 3) |
| prompt_leak_blocked | WARNING | (Feature 3) |
| chat_flagged | WARNING | ticket_id (Feature 3) |
| error | ERROR | where, error |

`log_event` masks every string (including inside dicts and lists), replaces anything that looks
like a Google API key with `[API_KEY]`, and only then cuts `text` to the limit for that event
(500 by default, 200 for `guardrail_blocked`).

## 5. Screens
| Command | What the staff sees |
|---|---|
| `uv run python -m copilot.cli chat` | a welcome line, then `you> `; while it works: `using get_order`; at the end: the reply. `new` starts a fresh chat, `exit` leaves |
| `uv run python -m copilot.cli logs` | the summary in words, one count per line |
| `uv run python -m copilot.cli logs --last 20` | the last 20 log lines, one readable line each: `14:05:09 WARNING guardrail_blocked thread=3f2a rule=jailbreak text=...` |

## 6. Test plan
Tests never call the real model and never need `.env` (they use `tests/fakes.py`), and every log
file lives in `tmp_path`. 28 tests, one per acceptance criterion, plus 2 (the default checkpointer
and the content-blocks fix found by hand in task 9) = 30.

| Test name | Checks criterion | Test file |
|---|---|---|
| test_R24a_the_agent_has_exactly_five_tools | R24-a | tests/test_agent.py |
| test_R24b_tool_inputs_have_the_exact_names | R24-b | tests/test_agent.py |
| test_R24c_a_tool_call_reaches_the_real_tool | R24-c | tests/test_agent.py |
| test_R24d_only_issue_refund_needs_approval | R24-d | tests/test_agent.py |
| test_R25a_instructions_include_the_whole_policies | R25-a | tests/test_agent.py |
| test_R25b_instructions_include_the_behaviour_rules | R25-b | tests/test_agent.py |
| test_R25c_instructions_include_todays_date | R25-c | tests/test_agent.py |
| test_R26a_a_second_message_sees_the_first | R26-a | tests/test_agent.py |
| test_R26b_another_thread_sees_nothing_of_the_first | R26-b | tests/test_agent.py |
| test_R26c_new_starts_a_thread_with_empty_memory | R26-c | tests/test_agent.py |
| test_R27a_tool_steps_are_shown_before_the_reply | R27-a | tests/test_agent.py |
| test_R27b_the_reply_is_printed_once_at_the_end | R27-b | tests/test_agent.py |
| test_R27c_exit_ends_the_chat_and_unknown_commands_get_help | R27-c | tests/test_agent.py |
| test_R28a_a_broken_tool_apologises_and_the_chat_continues | R28-a | tests/test_agent.py |
| test_R29a_only_the_one_allowed_file_creates_a_model | R29-a | tests/test_agent.py |
| test_L3a_a_chat_writes_message_in_tool_call_message_out | L3-a | tests/test_agent.py |
| test_build_agent_uses_an_in_memory_checkpointer_by_default | contract, section 4 | tests/test_agent.py |
| test_text_of_reads_a_reply_that_is_a_list_of_blocks | found by hand in task 9: a real Gemini reply is a list of content blocks, not a string | tests/test_agent.py |
| test_L1a_every_line_is_one_json_object | L1-a | tests/test_logs.py |
| test_L2a_lines_have_time_level_event_and_thread_id | L2-a | tests/test_logs.py |
| test_L4a_personal_data_is_masked_in_texts_dicts_and_lists | L4-a | tests/test_logs.py |
| test_L4b_text_is_cut_to_500_characters | L4-b | tests/test_logs.py |
| test_L4c_the_api_key_is_never_written | L4-c | tests/test_logs.py |
| test_L5a_a_tool_line_has_tool_args_ok_and_ms | L5-a | tests/test_logs.py |
| test_L5b_a_failed_tool_line_says_ok_false_and_what_broke | L5-b | tests/test_logs.py |
| test_L6a_an_approval_line_has_tool_decision_and_reason | L6-a | tests/test_logs.py |
| test_L7a_the_summary_counts_every_kind_of_line | L7-a | tests/test_logs.py |
| test_L7b_a_missing_file_gives_all_zeros | L7-b | tests/test_logs.py |
| test_L8a_the_logs_command_prints_words_not_json | L8-a | tests/test_logs.py |
| test_L8b_the_last_option_shows_only_the_last_lines | L8-b | tests/test_logs.py |

## 7. Risks
- **thread_id is not in the state**: it comes from `runtime.context`, so every caller must pass
  `context={"thread_id": ...}`. The CLI, the eval runner (Feature 3) and the tests do; without it
  the line falls back to `"-"`.
- **message_in must be the new message only**: `before_agent` sees the whole history on a second
  turn, so we log only when the last message is from staff (which is also true on the first turn
  and false after an approval resume, so an approval resume never double-logs).
- **A broken tool stops the run by default**: our own `wrap_tool_call` catches the exception,
  logs `tool_call` (ok false) and `error`, and returns an apologising ToolMessage, so the model
  can offer a ticket and the next message still works (R28, verified against LangChain 1.x).
- **Masking before cutting**: we mask first and cut after, otherwise a cut in the middle of a
  phone number would leave part of it unmasked.
- **A corrupt log line** (hand-edited, half-written) must not crash `summarize_logs`: unreadable
  lines are skipped, and a missing file counts as zero (L7-b).
- **Streaming shape**: `agent.stream(...)` yields `{node: {"messages": [new ones]}}`; the CLI
  prints a tool step when a ToolMessage appears and keeps the last `model` chunk's text for the
  reply, so nothing is printed word by word (R27-b).
- **Ordering of middleware**: Feature 2 uses one middleware (logging). Feature 3 adds the
  guardrails around it; that plan must state the order and test it (TECH section 7).
