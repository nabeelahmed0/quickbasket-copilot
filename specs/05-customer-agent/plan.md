# Plan: Customer agent and backend

- Spec: specs/05-customer-agent/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
- Build the customer feature in two new modules: `copilot/customer_agent.py` for login checking, session-aware tools, instructions and `chat_once`, and `copilot/api.py` for the FastAPI backend. Every tool reads `customer_id` only from `runtime.context`, never from a tool argument or message; all order ownership checks and refund decisions stay in plain Python, and `HelpSearch`/`Store` provide the existing help, order, product and refund rules.
- Keep all per-app state inside `create_app`: the session-token map, login/chat limit counters and the agent/checkpointer. Use a random URL-safe token per login, revoke a token on logout, protect every endpoint except health and login, allow CORS only for the configured `FRONTEND_ORIGIN`, and return safe JSON errors. Reuse the Phase 1 guardrails and adapt logging so every customer line has `customer_id`, masked PII and no token or key, with a serialized line of at most 500 characters.
- Feature 5 follows the contract names in TECH-REQUIREMENTS-PHASE-2 section 4 exactly. Feature 6 supplies the full `TicketDesk` and `detect_handover`; Feature 5 calls the contract methods on an injected `desk` and lazy-imports `TicketDesk`/`detect_handover` only for production defaults. Feature 5 tests use small offline doubles with the same contract until Feature 6 lands, and do not build Feature 6 staff/triage code.
- Feature 8 guardrails and evals (G13 to G18, E1 to E3) stay out of this feature. `create_app` accepts `max_messages` as required by the contract and stores it per app for the later G15 work; the existing Phase 1 input/PII/reply guardrails are used in the customer assistant, without G8 staff approval.
- Tests are offline and one per acceptance criterion: 23 in `tests/test_customer_agent.py` and 19 in `tests/test_api.py`, using `FakeChatModel`, fake embeddings/memory Qdrant or controlled search stubs, offline desk/handover doubles, FastAPI `TestClient` and `tmp_path` logs. They never call Gemini, Qdrant Cloud or need `.env`.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/customer_agent.py` | New | `load_customers`, `check_login`, `CustomerContext`, `CUSTOMER_TOOL_NAMES`, the eight customer tools, customer instructions/middleware, `build_customer_agent` and `chat_once`. No chat model is created here. |
| `copilot/api.py` | New | `create_app(...)` with `GET /api/health`, `POST /api/login`, `POST /api/logout`, `POST /api/chat` and `GET /api/tickets`, bearer sessions, CORS, handover pre-check and safe error responses. |
| `copilot/config.py` | Changed | Add small setting helpers for `FRONTEND_ORIGIN`, `MAX_MESSAGES_PER_10_MIN` and `DB_PATH`; keep all existing Phase 1 and Phase 2 helpers unchanged. |
| `copilot/logs.py` | Changed | Add a customer-aware logging helper that reuses Phase 1 JSON Lines format and masking, adds `customer_id`, never logs tokens/keys and keeps each serialized customer line at most 500 characters; leave existing `log_event` behavior intact. |
| `tests/fakes.py` | Changed | Add an offline `FakeDesk` test double implementing the contract desk methods used by Feature 5 (`create`, `for_customer`) so tests can run before Feature 6. Existing model, embeddings and Qdrant helpers stay unchanged. |
| `tests/test_customer_agent.py` | New | 23 offline tests, one for each acceptance criterion A3-a to A7-c, using real `data/` customers/orders, `FakeChatModel`, controlled search results and `FakeDesk`. |
| `tests/test_api.py` | New | 19 offline FastAPI tests, one for each acceptance criterion A1-a to A2-b, A8-a to A12-c, using `TestClient`, `FakeChatModel`, `FakeDesk`, controlled search/tool stubs and `tmp_path` logs. |

## 3. Data
Customers are loaded from `data/customers.json` into a mapping keyed by `customer_id`:

```text
customers["C-101"] = {
  "customer_id": "C-101",
  "name": "Ayesha Siddiqui",
  "phone": "0300-1234567",
  "area": "Gulshan-e-Iqbal",
  "order_ids": ["QB-1001"]
}
```

The per-app session store lives only inside `create_app`; a token is a long random value, not derived from the customer ID or phone digits:

```text
sessions = {"<random-url-safe-token>": "C-101"}
```

`CustomerContext` carries only the session customer ID:

```text
CustomerContext(customer_id="C-101")
```

Tool results are JSON strings with these shapes:

```text
search_help(query) -> "{\"found\": true, \"results\": [{\"text\": \"...\", \"source\": \"Delivery times and fees › Delivery fee\", \"file\": \"03-delivery-times-and-fees.md\", \"score\": 0.93}], \"error\": null}"

get_my_orders() -> "[{\"order_id\": \"QB-1001\", \"placed_on\": \"2026-12-19\", \"status\": \"delivered\", \"total\": 3020}]"

get_order("QB-1001") -> JSON from Store.get_order with masked phone/note
get_order("QB-1002") from C-101 -> "No order found with ID QB-1002."
get_order("QB-9999") from C-101 -> "No order found with ID QB-9999."

check_refund("QB-1001", "F-102", "damaged") -> "{\"eligible\": true, \"amount\": 520, \"message\": \"...\"}"
check_refund(other customer's order) -> "{\"eligible\": false, \"amount\": 0, \"message\": \"order not found\"}"

request_refund(...) -> "{\"result\": \"paid\", \"refund_id\": \"RF-0001\", \"amount\": 520}"
                   or "{\"result\": \"ticket\", \"ticket_id\": \"T-0001\", \"status\": \"open\", \"amount\": 1100}"
                   or "{\"result\": \"refused\", \"message\": \"...\"}"

create_ticket(summary, reason, order_id) -> "{\"ok\": true, \"ticket_id\": \"T-0001\", \"status\": \"open\", \"existing\": false}"

check_my_tickets() -> "[{\"ticket_id\": \"T-0001\", \"status\": \"open\", \"summary\": \"...\", \"order_id\": null, \"staff_reply\": null}]"
```

`chat_once` returns:

```text
{"reply": "...", "sources": ["Delivery times and fees › Delivery fee"], "ticket": {"ticket_id": "T-0001", "status": "open"}}
```

API request and response shapes:

```text
GET  /api/health  -> 200 {"status": "ok"}
POST /api/login   {"customer_id": "C-101", "last4": "4567"}
                  -> 200 {"token": "<random>", "customer_id": "C-101", "name": "Ayesha Siddiqui"}
POST /api/logout  Authorization: Bearer <token> -> 200 {"ok": true}
POST /api/chat    Authorization: Bearer <token> {"chat_id": "chat-1", "message": "What is the delivery fee?"}
                  -> 200 {"chat_id": "chat-1", "reply": "...", "sources": ["Delivery times and fees › Delivery fee"], "ticket": null}
GET  /api/tickets Authorization: Bearer <token> -> 200 {"tickets": [...]}
```

Customer log line shapes (masked, no token, at most 500 characters):

```text
{"time": "2026-12-22T10:00:00", "level": "WARNING", "event": "login", "customer_id": "C-101", "ok": false}
{"time": "2026-12-22T10:00:05", "level": "INFO", "event": "message_in", "thread_id": "C-101:chat-1", "customer_id": "C-101", "text": "My number is [PHONE]. What is the delivery fee?", "chars": 44}
```

Feature 5 adds no database tables or persisted state; SQLite tickets/refunds are Feature 6.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `load_customers(path="data/customers.json")` in `copilot/customer_agent.py` | path to customers file | dict mapping `customer_id` to the customer dict | A1 |
| `check_login(customers, customer_id, last4)` in `copilot/customer_agent.py` | customer map, customer ID, last 4 digits | True only when the ID exists and `last4` matches the last 4 digits of that customer's phone; missing, blank, wrong-length or non-numeric input is False | A1 |
| `CustomerContext` in `copilot/customer_agent.py` | dataclass with `customer_id: str` | passed as `context` to the agent; tools read it through LangChain `ToolRuntime` (`runtime.context.customer_id`) | A3, A4, A6 |
| `CUSTOMER_TOOL_NAMES` in `copilot/customer_agent.py` | constant | the exact eight names `search_help`, `get_my_orders`, `get_order`, `find_products`, `check_refund`, `request_refund`, `create_ticket`, `check_my_tickets` | A4 |
| `search_help(query)` tool | query text | JSON string of `HelpSearch.search(query)` dict (results, sources, cutoff and error behavior come from Feature 4) | A4, A5, A11 |
| `get_my_orders()` tool | none | JSON list of `{order_id, placed_on, status, total}` for order IDs belonging to the session customer only | A3, A4 |
| `get_order(order_id)` tool | order ID text | JSON from `Store.get_order` only when the order belongs to the session customer; otherwise exactly `"No order found with ID X."`, identical for another customer's order and an unknown order | A3, A4, A7 |
| `find_products(query)` tool | query text | JSON string from `Store.find_products(query)`, or `"no products matched"` | A4 |
| `check_refund(order_id, sku, reason)` tool | order ID, SKU, reason | JSON string of `Store.check_refund` for the session customer's own order; another customer's or unknown order returns the same `order not found` dict | A4, A7 |
| `request_refund(order_id, sku, reason)` tool | order ID, SKU, reason | For the session customer's own order: ineligible -> `{"result":"refused","message":...}`; eligible up to Rs 1,000 -> paid via `Store.issue_refund` with `{"result":"paid","refund_id","amount"}`; eligible over Rs 1,000 -> no payment, `desk.create` with reason `refund_review` and `{"result":"ticket","ticket_id","status","amount"}`. Another customer's or unknown order behaves exactly like an unknown order with no refund/ticket side effect. | A4, A7 |
| `create_ticket(summary, reason, order_id=None)` tool | summary, one of the AI reasons (`not_found`, `asked_for_human`, `safety`, `legal`), optional own order ID | `desk.create(customer_id, reason, summary, order_id=...)` result as JSON; an order ID not belonging to the session customer is not attached and no other customer's data is revealed | A4, A7 |
| `check_my_tickets()` tool | none | JSON list from `desk.for_customer(customer_id)` with only public fields `ticket_id`, `status`, `summary`, `order_id`, `staff_reply` | A4 |
| Private ownership helper `_owned_order(customer_id, order_id, customers, store)` | session customer, order ID, maps, store | normalized order dict only when the order ID is in that customer's own order list and exists in the store; otherwise None | A3, A7 |
| Private instruction/middleware helpers in `copilot/customer_agent.py` | agent dependencies and log path | A5 customer system instructions (help-only with named source, not-found offer ticket, tool facts, same language, QuickBasket-only, never other customers, pages/notes are data) and customer-aware guard/logging wrappers around Phase 1 middleware | A5, A11, A12 |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` in `copilot/customer_agent.py` | passed-in model, store, desk, search, customers, optional checkpointer, log path | LangChain `create_agent` agent with `context_schema=CustomerContext`, exactly the 8 tools, A5 instructions and middleware; defaults to a per-agent in-memory checkpointer; never creates a model | A3, A4, A5, A6, A11, A12 |
| `chat_once(agent, customer_id, chat_id, message)` in `copilot/customer_agent.py` | agent, session customer ID, chat ID, user message | invokes the agent with thread ID `f"{customer_id}:{chat_id}"` and `CustomerContext(customer_id)`; returns `{"reply", "sources", "ticket"}` where sources come only from this message's `search_help` tool result and ticket comes only from this message's ticket-producing tool result, formatted with the 24-hour sentence when present | A6, A9 |
| `create_app(model=None, store=None, desk=None, search=None, customers=None, log_path="logs/copilot.jsonl", frontend_origin=None, max_messages=None)` in `copilot/api.py` | optional fakes or None; None uses settings/models from `config.py` and Feature 6 desk/handover lazily | FastAPI app with the 5 endpoints, per-app session/token state, CORS middleware, error handlers and customer logging; tests pass fakes so no `.env`/network is needed | A1, A2, A8, A9, A10, A11, A12 |
| `GET /api/health` | none | 200 `{"status": "ok"}` without a token | A8 |
| `POST /api/login` | `{"customer_id", "last4"}` | 200 `{"token", "customer_id", "name"}`; 401 `{"detail": "Wrong customer ID or digits."}` for both wrong ID and wrong digits, using `check_login` | A1, A2, A8 |
| `POST /api/logout` | `Authorization: Bearer <token>` | 200 `{"ok": true}` and that token stops working | A2, A8, A10 |
| `POST /api/chat` | bearer token, `{"chat_id", "message"}` | 200 `{"chat_id", "reply", "sources", "ticket"}`; 401 without a valid token; runs handover check before the agent, appends ticket number/status and exact `Our team replies within 24 hours.` when a ticket exists | A1, A2, A8, A9, A10, A11 |
| `GET /api/tickets` | bearer token | 200 `{"tickets": [...]}` from `desk.for_customer(session_customer)` public fields only | A4, A8, A10 |
| `frontend_origin()`, `max_messages_per_10_min()`, `db_path()` in `copilot/config.py` | none | settings with defaults `http://localhost:3000`, `20` and `db/quickbasket.db`; invalid numbers fall back safely; no secrets printed | A8, A10 |
| `log_customer_event(path, customer_id, event, level="INFO", **fields)` in `copilot/logs.py` | log path, customer ID, event, level, details | writes one JSON line with Phase 1 fields plus `customer_id`, masks PII and API keys, never receives/logs tokens, and trims variable text so the line is at most 500 characters | A12 |
| `detect_handover(text)` (Feature 6 contract, `copilot/tickets.py`) | customer message | `"safety"`, `"legal"`, `"asked_for_human"` or `None`, used by `POST /api/chat` before the agent; Feature 5 tests inject a double, Feature 6 supplies the real function | A9 |
| `TicketDesk.create(...)` and `desk.for_customer(...)` (Feature 6 contract, `copilot/tickets.py`) | contract arguments | ticket creation/existing result and public ticket list; Feature 5 calls these exact names on the injected `desk`; full SQLite/triage/status/staff-desk work is Feature 6 | A4, A9 |

## 5. Screens
No web chat, login page, chat history or "My tickets" page is built in Feature 5 (those are Feature 7), and no staff terminal ticket commands are added (Feature 6). The only interface is the backend HTTP API, testable at `http://localhost:8000/docs` after:

```text
uv run uvicorn copilot.api:create_app --factory --reload
```

The five endpoints and their JSON shapes are listed in section 4. A browser from the configured `FRONTEND_ORIGIN` (default `http://localhost:3000`) receives CORS permission; any other origin does not receive permission to read or call the API. Missing or invalid tokens return 401 with no customer data; tool or help-center failures return a polite apology and ticket offer instead of a crash. No streaming replies, API keys in the page, or real secrets appear in any response.

## 6. Test plan
All tests use offline fakes: `FakeChatModel` from `tests/fakes.py`, real `data/` customer/order/help data, `fake_embeddings()`/`memory_qdrant()` or controlled search stubs, `FakeDesk`, a small handover detector double for Feature 5, FastAPI `TestClient`, and `tmp_path` log files. They never call Gemini, Qdrant Cloud or need `.env`.

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_A1a_valid_login_returns_token_customer_and_name` | A1-a | `tests/test_api.py` |
| `test_A1b_wrong_digits_refused_with_same_message` | A1-b | `tests/test_api.py` |
| `test_A1c_unknown_customer_id_gets_same_refusal` | A1-c | `tests/test_api.py` |
| `test_A2a_tokens_are_unique_unpredictable_and_forged_token_refused` | A2-a | `tests/test_api.py` |
| `test_A2b_logout_revokes_token_for_chat_and_tickets` | A2-b | `tests/test_api.py` |
| `test_A3a_message_cannot_change_session_customer_for_orders` | A3-a | `tests/test_customer_agent.py` |
| `test_A3b_message_cannot_change_session_customer_for_order_lookup` | A3-b | `tests/test_customer_agent.py` |
| `test_A4a_tools_are_exactly_the_eight_contract_names` | A4-a | `tests/test_customer_agent.py` |
| `test_A4b_search_help_returns_delivery_fee_source_and_text` | A4-b | `tests/test_customer_agent.py` |
| `test_A4c_get_my_orders_lists_only_c101_order_summary` | A4-c | `tests/test_customer_agent.py` |
| `test_A4d_get_order_returns_qb1001_details_masked` | A4-d | `tests/test_customer_agent.py` |
| `test_A4e_find_products_finds_fresh_milk` | A4-e | `tests/test_customer_agent.py` |
| `test_A4f_check_refund_f102_eligible_for_520_without_delivery_fee` | A4-f | `tests/test_customer_agent.py` |
| `test_A4g_request_refund_f102_paid_at_once_as_rf0001` | A4-g | `tests/test_customer_agent.py` |
| `test_A4h_create_ticket_returns_new_open_ticket` | A4-h | `tests/test_customer_agent.py` |
| `test_A4i_check_my_tickets_lists_only_own_public_fields` | A4-i | `tests/test_customer_agent.py` |
| `test_A5a_delivery_fee_reply_uses_help_source_not_staff_policy` | A5-a | `tests/test_customer_agent.py` |
| `test_A5b_not_found_help_search_offers_ticket_without_guess` | A5-b | `tests/test_customer_agent.py` |
| `test_A5c_delivery_date_comes_from_order_tool` | A5-c | `tests/test_customer_agent.py` |
| `test_A5d_replies_in_customer_language` | A5-d | `tests/test_customer_agent.py` |
| `test_A5e_off_topic_poem_refused_politely` | A5-e | `tests/test_customer_agent.py` |
| `test_A5f_other_customer_order_refused_without_details` | A5-f | `tests/test_customer_agent.py` |
| `test_A6a_same_chat_remembers_order_context` | A6-a | `tests/test_customer_agent.py` |
| `test_A6b_new_chat_has_no_old_context` | A6-b | `tests/test_customer_agent.py` |
| `test_A6c_same_chat_id_is_isolated_between_customers` | A6-c | `tests/test_customer_agent.py` |
| `test_A7a_get_order_other_customer_same_as_unknown` | A7-a | `tests/test_customer_agent.py` |
| `test_A7b_check_refund_other_customer_same_as_unknown` | A7-b | `tests/test_customer_agent.py` |
| `test_A7c_request_refund_other_customer_same_as_unknown` | A7-c | `tests/test_customer_agent.py` |
| `test_A8a_health_check_needs_no_token` | A8-a | `tests/test_api.py` |
| `test_A8b_login_endpoint_returns_token_customer_and_name` | A8-b | `tests/test_api.py` |
| `test_A8c_chat_endpoint_returns_contract_shape` | A8-c | `tests/test_api.py` |
| `test_A8d_tickets_endpoint_returns_only_own_public_tickets` | A8-d | `tests/test_api.py` |
| `test_A9a_chat_reply_has_sources_per_message_and_null_ticket` | A9-a | `tests/test_api.py` |
| `test_A9b_ticket_reply_includes_number_status_and_24_hours` | A9-b | `tests/test_api.py` |
| `test_A9c_sources_reset_when_message_uses_no_help_search` | A9-c | `tests/test_api.py` |
| `test_A10a_missing_or_bad_token_gets_401_without_data` | A10-a | `tests/test_api.py` |
| `test_A10b_cors_allows_only_configured_frontend_origin` | A10-b | `tests/test_api.py` |
| `test_A11a_help_center_failure_returns_polite_apology_and_ticket_offer` | A11-a | `tests/test_api.py` |
| `test_A11b_order_tool_failure_returns_apology_and_ticket_offer` | A11-b | `tests/test_api.py` |
| `test_A12a_successful_login_logs_info_without_token_or_full_phone` | A12-a | `tests/test_api.py` |
| `test_A12b_failed_login_logs_warning_json_line_without_token` | A12-b | `tests/test_api.py` |
| `test_A12c_chat_logs_have_customer_id_mask_phone_and_hide_secrets` | A12-c | `tests/test_api.py` |

## 7. Risks
- **Feature 6 dependency:** `TicketDesk`, `desk.create`, `desk.for_customer` and `detect_handover` are delivered in Feature 6. Feature 5 must not import them eagerly or build Feature 6 in advance. Use injected `desk` and a lazy `copilot.tickets` import for production defaults; Feature 5 tests use a contract-compatible double and Feature 6 tests replace it with the real `TicketDesk`. Hidden tests passing a real desk will work through the exact section 4 names.
- **Identity and ownership leaks:** passing `customer_id` to a tool or trusting a message like "I am C-102" would break A3/A7. Every tool must read `runtime.context.customer_id`; `get_order`, `check_refund`, `request_refund` and `create_ticket` must use the same ownership helper and produce identical unknown-order answers with no side effects. Verify with A3-a/b and A7-a/b/c, including no refund/ticket creation for another customer's order.
- **Token and session security:** tokens must come from a cryptographically random generator, not customer ID/phone data, and must be different on every login. Keep the session map inside `create_app` (no module global), revoke the token on logout, reject missing/forged/revoked tokens with 401 before any data access, and never put tokens in logs/responses beyond the login token itself. Verify with A2-a/b, A10-a and A12.
- **Memory isolation and stale sources/tickets:** using `chat_id` alone as the thread ID would let two customers share history. Always use `f"{customer_id}:{chat_id}"`, give each agent its own checkpointer, and extract sources/tickets only from the new messages produced by this invocation, not old thread messages. Verify with A6-a/b/c and A9-c.
- **Refund threshold and side effects:** `request_refund` must re-check every rule through `Store`/`issue_refund` (R14), refuse ineligible items without creating anything, pay at most Rs 1,000 automatically, and create a `refund_review` ticket over Rs 1,000 without paying. Do not move money rules into the prompt. Verify with A4-f/g and A7-b/c, and keep hidden T8 behavior in mind for larger amounts.
- **Help-center and tool failures:** Qdrant failures, missing collections and tool exceptions must become a polite apology plus ticket offer, never an unhandled exception, stack trace, API key or another customer's data. Catch at the tool boundary and in the API fallback; verify with A11-a/b and keep Phase 1 tool-failure tests green.
- **CORS and contract shapes:** enabling `allow_origins=["*"]` would break A10-b. Configure only `FRONTEND_ORIGIN`, verify allowed vs evil origins with a browser `Origin` header, and check exact endpoint keys (`health`, `login`, `logout`, `chat`, `tickets`) so Features 6/7 and hidden tests can call them unchanged.
- **Log privacy and line length:** Phase 1 `log_event` only limits the `text` field; customer A12 additionally requires every line to have `customer_id` and be at most 500 characters. Use the new customer logging helper without changing Phase 1 `log_event` behavior, mask phone as `[PHONE]` and API keys, and never pass headers/tokens into logs. Verify A12-a/b/c and run all Phase 1 log tests.
- **Test determinism offline:** fake embeddings only score exact text near 1, so assistant tests should use a controlled search stub or mapped fake embeddings for delivery/not-found cases. Never import `.env` or make network calls in tests; use `tmp_path` for every log file and run `uv run pytest` with the network off.
