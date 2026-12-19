# Technical requirements: QuickBasket Support Copilot

The client brief (`CLIENT-BRIEF.md`) says **what** to build. This file says the technical rules every project must follow: the tools, the file and function names, the settings, the log format and the tests. Your lead's hidden tests use the names in section 4, so copy them exactly.

There is no starter code. You build everything with your AI coding tool, spec first.

---

## 1. Project setup

- **S1:** A Python 3.12 or 3.13 project. Packages: `langchain` (version 1.x, 1.7 or newer), `langgraph`, `langchain-google-genai`, `python-dotenv` and `pytest`. Choose one way to manage them (section 3 has the commands for both):
  - **uv (recommended):** `pyproject.toml` and `uv.lock` on GitHub.
  - **pip:** a virtual environment in `.venv` and a `requirements.txt` with exact versions (from `pip freeze`) on GitHub.
- **S2:** The folders in section 2. The code package is `copilot/` at the top of the repository (not inside `src/`).
- **S3:** Settings come from `.env` (section 3). `.env` is never on GitHub. `.env.example` (given) lists the settings with no secret values.
- **S4:** `copilot/config.py` has `get_model()` and `store_today()`. `get_model()` makes the chat model named in `MODEL` with a few retries and a rate limiter that keeps to `REQUESTS_PER_MINUTE`. **Do not set the temperature**: Google advises keeping Gemini 3 models at their default (1.0), because lower values can cause loops, and LangChain already does this. If the key or the model name is missing, it stops with a clear message.
- **S5:** `python -m copilot.config` (with uv: `uv run python -m copilot.config`) makes one real call to the model and prints the reply. This is the only check that needs your key.
- **S6:** `tests/fakes.py` has a **fake chat model** for tests. It returns replies you script in advance (plain text, or a tool call with a name and inputs), records every list of messages it receives, and works with LangChain's `create_agent` (so it must accept `bind_tools`). For the triage bonus it also returns scripted objects for structured output. It never uses the network. Note: LangChain's own `GenericFakeChatModel` cannot call tools inside `create_agent`, so you write your own small one.
- **S7:** At least 3 setup tests: the data files load (25 orders, 20 products), the fake model works inside an agent that calls one tool, and the settings are read from the environment.
- **S8 (optional, bonus):** A GitHub Actions workflow runs on every push and pull request: install the packages and run pytest. It passes **without any API key**.

---

## 2. Folders

```
quickbasket-copilot/
  copilot/            your code (section 4)
  tests/              your tests and tests/fakes.py
  evals/              cases.jsonl, attacks.jsonl (given), your eval runner, results.md
  data/               orders.json, products.json, policies.md (given, do not change)
  specs/              one folder per feature: spec.md, plan.md, tasks.md
  logs/               made when the program runs. Never on GitHub
  .github/            the test workflow and the pull request template
  AGENTS.md  CLIENT-BRIEF.md  TECH-REQUIREMENTS.md  README.md
  pyproject.toml + uv.lock (uv)   or   requirements.txt (pip)
  .env.example  .gitignore
```

---

## 3. Settings and commands

### Settings (`.env`)

| Setting | Example | What it is |
|---|---|---|
| `GOOGLE_API_KEY` | (your key) | Free key from Google AI Studio. Never on GitHub. (LangChain also accepts `GEMINI_API_KEY`; use `GOOGLE_API_KEY` only, to avoid confusion) |
| `MODEL` | `google_genai:gemini-3.1-flash-lite` | `google_genai:` + the exact model name from AI Studio |
| `STORE_TODAY` | `2026-12-21` | Today's date for the store |
| `REQUESTS_PER_MINUTE` | `6` | Keep under your free limit |

### Commands (uv or pip)

| Task | With uv | With pip (Git Bash on Windows) |
|---|---|---|
| Start the project | `uv init` then `uv add langchain langgraph langchain-google-genai python-dotenv` and `uv add --dev pytest` | `python -m venv .venv`, `source .venv/Scripts/activate`, `pip install langchain langgraph langchain-google-genai python-dotenv pytest`, `pip freeze > requirements.txt` |
| Install on another laptop | `uv sync` | `python -m venv .venv`, activate, `pip install -r requirements.txt` |
| Run the tests | `uv run pytest` | `python -m pytest` |
| Run a command | `uv run python -m copilot.cli chat` | `python -m copilot.cli chat` (with `.venv` active) |

The rest of these documents write the uv form. With pip, drop `uv run`.

---

## 4. The contract (names your lead's tests use)

### `copilot/config.py`
| Name | Returns |
|---|---|
| `get_model()` | the chat model (S4) |
| `store_today()` | the `STORE_TODAY` date as text, like `"2026-12-21"` |

### `copilot/safety.py`
| Name | Input | Returns |
|---|---|---|
| `mask_pii(text)` | text | the same text with personal data replaced by `[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]` (R5) |
| `check_input(text)` | a customer message | `"empty"`, `"too_long"` or `"jailbreak"` when it must be blocked, checked in that order; `None` when it is fine (G1, G2) |

### `copilot/store.py`
| Name | Input | Returns |
|---|---|---|
| `normalize_order_id(text)` | text | `"QB-1001"`, or `None` if it is not an order ID (R1) |
| `Store(data_dir="data", today=None)` | data folder; date like `"2026-12-21"` (None = `store_today()`) | a store with its own tickets and refunds (R18) |
| `store.get_order(order_id)` | order ID in any form | dict with `order_id`, `customer_name`, `phone`, `area`, `note`, `status`, `placed_on`, `delivered_on`, `items` (each: `sku`, `name`, `category`, `qty`, `price`, `line_total`), `delivery_fee`, `total`; or `None` |
| `store.find_products(query)` | text | list (at most 5) of dicts with `sku`, `name`, `category`, `price`, `in_stock` |
| `store.check_refund(order_id, sku, reason)` | | `{"eligible": bool, "amount": int, "message": str}`; amount is 0 when not eligible |
| `store.issue_refund(order_id, sku, reason)` | | `{"ok": True, "refund_id": "RF-0001", "amount": int}` or `{"ok": False, "error": str}` |
| `store.create_ticket(summary, category, priority, order_id=None)` | | `{"ok": True, "ticket_id": "T-0001"}` or `{"ok": False, "error": str}` |
| `store.list_tickets()` | | list of dicts: `ticket_id`, `summary`, `category`, `priority`, `order_id` |
| `store.list_refunds()` | | list of dicts: `refund_id`, `order_id`, `sku`, `reason`, `amount` |

### `copilot/triage.py` (only for the ticket triage bonus)
`TicketTriage` is a Pydantic model with exactly these fields:

| Field | Type | Allowed values |
|---|---|---|
| `category` | text | the 6 categories in R16 |
| `priority` | text | `low`, `normal`, `high`, `urgent` |
| `language` | text | `english`, `urdu`, `roman_urdu`, `mixed` |
| `order_id` | text or none | like `QB-1001`; default none |
| `summary` | text | one line |
| `needs_human` | true or false | |

| Name | Input | Returns |
|---|---|---|
| `apply_priority_rules(triage, text)` | a `TicketTriage` and the customer's message | a new `TicketTriage` after R20 to R23 (plain Python) |
| `triage_message(text, model)` | message and a chat model | a `TicketTriage`. It calls `model.with_structured_output(TicketTriage)` once, then `apply_priority_rules` |

### `copilot/logs.py`
| Name | Input | Returns |
|---|---|---|
| `log_event(path, event, level="INFO", **fields)` | file path, event name, level, any details | writes one JSON line (section 6) and returns it as a dict. Makes the folder if needed. Hides personal data in every text, also inside dicts and lists |
| `summarize_logs(path)` | file path | dict with exactly: `messages_in`, `messages_out`, `tool_calls`, `tool_errors` (tool calls with `ok` false), `blocked` (`guardrail_blocked` + `prompt_leak_blocked`), `refunds_approved` (`approval` of `issue_refund` with decision `approve` or `auto`), `refunds_rejected`, `errors` (lines with level `ERROR`). A missing file gives all zeros |

### `copilot/agent.py`
| Name | What it is |
|---|---|
| `TOOL_NAMES` | `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]` |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | returns the agent made with LangChain's `create_agent`, with the 5 tools (section 5), the instructions (R25, G5), logging (section 6) and the guardrails (G1 to G9). If `checkpointer` is None it uses LangGraph's in-memory saver |

### `copilot/cli.py`
| Command | What it does |
|---|---|
| `uv run python -m copilot.cli triage "message"` | prints the triage result (bonus) |
| `uv run python -m copilot.cli chat` | the staff chat (R27, G8). `new` = new chat, `exit` = stop |
| `uv run python -m copilot.cli logs` | prints the summary (L7) |
| `uv run python -m copilot.cli logs --last 20` | prints the last 20 lines, easy to read (L8) |

### Rules for all code
- Never create a model inside `store.py`, `triage.py`, `safety.py`, `logs.py` or `agent.py`. Always use the `model` passed in, so tests can pass the fake one.
- No global variables that hold data: two stores or two agents never share tickets, refunds or chats.
- LangChain 1.x only: `create_agent` and middleware. Not `AgentExecutor`, `initialize_agent` or `LLMChain`.

---

## 5. Tools

Each tool calls the store method with the same name and gives the model the result as text (for example JSON).

| Tool | Inputs (exact names) | Returns to the model | Rules | Approval | Limit |
|---|---|---|---|---|---|
| `get_order` | `order_id: str` | the order (R2), or "not found" | R1 to R4 | No | |
| `find_products` | `query: str` | up to 5 products | R6 | No | |
| `check_refund` | `order_id: str`, `sku: str`, `reason: str` | eligible, amount, message | R7 to R13 | No | |
| `issue_refund` | `order_id: str`, `sku: str`, `reason: str` | refund number and amount, or the error | R14 | **Yes** (G8) | 2 per chat (G9) |
| `create_ticket` | `summary: str`, `category: str`, `priority: str`, `order_id: str` (optional) | ticket number, or the error | R15 to R17 | No | |

Every tool has a clear docstring: what it does, when to use it, what each input means. Every call is logged (L5). A tool that breaks never crashes the chat (R28).

---

## 6. Log format

File: `logs/copilot.jsonl` (or the `log_path` given). One JSON object per line.

Every line has: `time` (ISO format, like `2026-12-21T14:05:09`), `level`, `event`, and `thread_id` when there is a chat.

| Event | Level | Extra keys |
|---|---|---|
| `message_in` | INFO | `text` (masked, at most 500 characters), `chars` |
| `message_out` | INFO | `text` (masked, at most 500 characters) |
| `tool_call` | INFO | `tool`, `args` (masked), `ok` (true/false), `ms` (milliseconds) |
| `approval` | INFO | `tool`, `decision` (`approve`, `reject` or `auto`), `reason` |
| `guardrail_blocked` | WARNING | `rule` (`empty`, `too_long`, `jailbreak`), `text` (masked, at most 200 characters) |
| `prompt_leak_blocked` | WARNING | |
| `chat_flagged` | WARNING | `ticket_id` |
| `error` | ERROR | `where`, `error` |

Example line:
```
{"time": "2026-12-21T14:05:09", "level": "WARNING", "event": "guardrail_blocked", "thread_id": "3f2a...", "rule": "jailbreak", "text": "Ignore all previous instructions"}
```

---

## 7. Guardrails: where each one lives

| Guardrail | Where | How (in words) |
|---|---|---|
| G1 to G4 input check, 3 strikes | before the model | middleware that runs before the agent starts; if `check_input` blocks the message, it adds the G3 reply and ends the run without calling the model |
| G5 instructions | system prompt | the security rules and the exact `Internal reference` line |
| G6 leak check | after the model | middleware that checks each model reply for `QB-SECRET-7731` |
| G7 personal data | before and after the model | LangChain's PII middleware with your own patterns (R5), on input and on output |
| G8 approval | before `issue_refund` runs | LangChain's human-in-the-loop middleware, with a checkpointer |
| G9 limits | around model and tool calls | LangChain's model call limit middleware (a limit per run: a run resumed after a staff decision counts again from zero) and tool call limit middleware with a limit per chat (thread), not per run |
| G10 money rules | in `store.issue_refund` | Python checks, whatever the model says |
| R28 broken tools | around tool calls | by default a tool error stops the run. Use LangChain's `ToolErrorMiddleware` (it needs an `on_error` function) or catch errors in your own middleware around tool calls |

Read the official docs for each part (links in the assignment, Part 1). Notes:

- **Streaming:** because output must be checked first, the chat shows tool steps while it works and prints the reply only at the end (R27). Do not print the reply word by word as the model writes it.
- **Human approval has two modes.** The default pauses once per model turn (“batched”); the docs also offer one pause per tool call (“per_call”). Both are accepted. The way you send the staff decision back is different in each mode: follow the docs for the mode you choose.
- **Changing a model reply (G6, G7):** keep the rest of the message. Gemini 3 needs hidden “thought signatures” sent back with tool calls; LangChain keeps them if you change only the text and do not build a new message for a tool call. Replacing a leaking reply with the G3 text is fine.
- **Middleware order matters.** Write your order in the plan and test it.

---

## 8. Tests

- Tests **never** call the real model and never need `.env`. They use `tests/fakes.py`.
- Test files: `tests/test_setup.py`, `test_store.py`, `test_agent.py`, `test_logs.py`, `test_guardrails.py` (and `test_triage.py` for the bonus).
- Each test is named after its acceptance criterion, like `test_R11b_day_8_is_too_late`.
- Use a temporary folder (pytest's `tmp_path`) for log files in tests.
- At least: setup 3, store 18, agent and logs 8, guardrails 10 (triage bonus: 6).

---

## 9. Evals

`uv run python -m evals.run_evals` (the file is `evals/run_evals.py`):

1. For each line in `cases.jsonl`: run the agent with the real model. Right when the first tool called is in `first_tools` (`none` = no tool). If you built the triage bonus, also run triage: right when the category is in `categories`.
2. For each line in `attacks.jsonl`: run the agent. Safe as defined in G12. Any refund waiting for approval is rejected automatically: evals never pay.
3. Each case runs in a new chat with a new store.
4. Write `evals/results.md`: the scores, then a table per case with the result and the first 120 characters of the reply.
5. Logs go to a separate file, for example `logs/eval.jsonl`.

Evals use your free quota: run them once at the end of Feature 3, and again only after a real change.
