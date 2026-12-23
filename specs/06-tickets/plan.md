# Plan: Tickets, handover and staff desk

- Spec: specs/06-tickets/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
- Build Feature 6 around the exact contract names in `TECH-REQUIREMENTS-PHASE-2.md` section 4: `copilot/tickets.py` holds `REASONS`, `STATUSES`, `MOVES`, `detect_handover`, `TicketDesk`, `approve_refund_ticket` and `reject_refund_ticket`; `copilot/triage.py` holds `TicketTriage`, `apply_priority_rules` and `triage_message` (the Phase 1 triage contract, now required by X4). Money and refund rules stay in `Store` methods, never in a prompt.
- Persist tickets in SQLite at the configured `DB_PATH` (default `db/quickbasket.db`). Extend `Store(data_dir="data", today=None, db_path=None)` so refunds, refunded item lines, staff-copilot tickets and counters survive reopening; `TicketDesk(":memory:")` and `Store()` without `db_path` keep isolated in-memory behavior for tests and existing Phase 1 use. Use per-instance connections and no global mutable data; derive the next `T-0001` / `RF-0001` numbers from the saved records.
- Callers with the passed-in model run triage because `TicketDesk` takes no model. `copilot/customer_agent.py` and `copilot/api.py` run `detect_handover` and `triage_message` before creating a ticket, apply the reason-default fallback when triage fails, and still use only the model passed in (never create one). `TicketDesk.create` keeps the higher of the reason priority and triage priority, applies T7 duplicate handling, masks/caps `chat_summary`, and stores every T2 field.
- Keep the existing Feature 5 contract behavior: `create_app` runs the handover check before the agent, appends ticket number/status and the exact sentence `Our team replies within 24 hours.`, and `/api/tickets` returns only own public fields. Customer tools gain no approve/status ability; tool/help failures create safe `tool_error` tickets. `copilot/cli.py` adds the exact `staff` commands of section 3. Phase 1 staff copilot G8 approval stays unchanged.
- Emit T12 log events at the call sites that own the log path (`customer_agent.py`, `api.py`, `cli.py`) using the existing masked customer logging helper, so every line is JSON Lines, has `customer_id`, is at most 500 characters and never contains a token or API key. Keep all desk function signatures exact (no added log-path argument).
- Tests are offline and deterministic: real `data/` rows, `FakeChatModel`/`ScriptedChatModel` with scripted structured output, `TicketDesk` on `:memory:` or `tmp_path`, `TestClient`, and `tmp_path` log files. One test per acceptance criterion in `spec.md` (58 tests), with no network or `.env`.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/tickets.py` | New | `REASONS`, `STATUSES`, `MOVES`, `detect_handover`, SQLite-backed `TicketDesk` with T2 fields, T3 status moves, T7 duplicate rule, public customer view, staff open list/reply/note, and `approve_refund_ticket` / `reject_refund_ticket`. |
| `copilot/triage.py` | New | `TicketTriage` model and pure `apply_priority_rules` / `triage_message(text, model)` using the passed model only, with order-ID extraction, safety/legal overrides and one-line summary limit. |
| `copilot/store.py` | Changed | Add optional `db_path` to `Store(data_dir="data", today=None, db_path=None)`; persist/load refunds, refunded item lines, staff-copilot tickets and their numbering in SQLite when given; preserve in-memory behavior without it. |
| `copilot/customer_agent.py` | Changed | Wire the real desk + triage/fallback into `build_customer_agent`/`chat_once` and the customer tools; handle T8 automatic refund vs refund ticket, T4 handover/tool-error/chat-flagged tickets, T10 public tickets, T13 no customer approval/status, and T12 logs. |
| `copilot/api.py` | Changed | Use the real handover detector/triage/desk in `create_app`, append the T9 ticket sentence, keep `/api/tickets` public-only, return safe `tool_error` tickets, and log customer events with `customer_id`. |
| `copilot/cli.py` | Changed | Add the exact `staff tickets`, `staff ticket T-0001`, `staff reply`, `staff status`, `staff approve` and `staff reject` commands with clear output/errors and T12 staff logs. |
| `tests/test_tickets.py` | New | All 58 offline Feature 6 acceptance tests (T1-a to X4-c): persistence, fields, statuses, handover, reasons, triage, duplicate rule, refunds, replies, public/desk views, staff CLI, logs, refund tickets, restart and regressions. |
| `tests/test_api.py` | Unchanged | Feature 5 tests stay as delivered; Feature 6 API tests live in `tests/test_tickets.py` so they use the real ticket desk and triage instead of Feature 5's autouse fake-desk fixture. |
| `tests/test_customer_agent.py` | Unchanged | Feature 5 tests stay as delivered; Feature 6 tool/refund tests live in `tests/test_tickets.py`. |
| `tests/test_agent.py` | Unchanged | Phase 1 tests stay as delivered; the X2-c approval regression test lives in `tests/test_tickets.py`. |
| `copilot/config.py` | Unchanged | Existing setting helpers and `get_embeddings` / `get_vector_client` stay as delivered; `DB_PATH` is read through the existing configuration helper. |
| `copilot/logs.py` | Unchanged | Reuse the existing masked customer logging helper and Phase 1 format; no new logging API is needed. |

## 3. Data
Ticket persistence in SQLite has one row per ticket with these fields (refund fields are empty for non-refund tickets):

```text
tickets
  ticket_id      T-0001
  customer_id    C-101
  order_id       QB-1001
  category       refund
  priority       high
  status         open
  reason         refund_review
  summary        Refund review for G-201 in order QB-1001: Rs 2350
  chat_summary   "Customer says rice G-201 is damaged; call [PHONE]"
  created_at     2026-12-21T10:00:00
  updated_at     2026-12-21T10:00:00
  staff_reply    null
  internal_note  ""
  refund_sku     G-201
  refund_amount  2350
  refund_reason  damaged
```

Rules:
- `ticket_id` is `T-0001`, `T-0002`, ... and continues from the largest saved number in that database file.
- `summary` is 1 to 200 characters; `chat_summary` is masked with the Phase 1 R5 labels (`[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]`) and cut to at most 500 characters before storing.
- `created_at` and `updated_at` are ISO time strings with sub-second precision so rapid updates are visibly different; any create, note, reply or status change updates `updated_at`.
- Non-refund tickets leave `refund_sku`, `refund_amount` and `refund_reason` as `None`/empty; a refund ticket stores the item-line amount only, never the delivery fee.

Refund and staff-copilot persistence in the same SQLite file when `Store(db_path=...)` is used:

```text
refunds
  refund_id  RF-0001
  order_id   QB-1001
  sku        F-102
  reason     damaged
  amount     520

refunded_lines (unique order_id + sku, so R13 survives restarts)
  QB-1001 + F-102 -> RF-0001

store_tickets (Phase 1 staff-copilot tickets)
  ticket_id  T-0001
  summary    Customer asked about delivery fee
  category   delivery_problem
  priority   normal
  order_id   QB-1001
```

`TicketDesk` and `Store` are isolated per database path: two instances on different files share nothing, while new instances on the same file see the saved rows and continue their own `T-####` / `RF-####` numbering. `:memory:` is private to its instance.

Constants and triage result shape:

```text
REASONS = {"not_found": "normal", "asked_for_human": "normal",
           "refund_review": "high", "safety": "urgent",
           "legal": "high", "chat_flagged": "high", "tool_error": "normal"}

STATUSES = {"open", "in_progress", "waiting_on_customer", "resolved", "closed"}
MOVES = {
  "open": ["in_progress", "waiting_on_customer", "resolved"],
  "in_progress": ["waiting_on_customer", "resolved"],
  "waiting_on_customer": ["in_progress", "resolved"],
  "resolved": ["closed", "in_progress"],
  "closed": []
}

TicketTriage example:
  category     refund
  priority     high
  language     roman_urdu
  order_id     QB-1001
  summary      Milk damaged in QB-1001
  needs_human  true
```

New log event shapes (all JSON Lines, masked, `customer_id` present, at most 500 characters, no token/key):

```text
{"time": "2026-12-21T10:00:00", "level": "INFO", "event": "ticket_created", "customer_id": "C-101", "ticket_id": "T-0001", "reason": "not_found", "priority": "normal"}
{"time": "2026-12-21T10:01:00", "level": "INFO", "event": "ticket_updated", "customer_id": "C-101", "ticket_id": "T-0001", "status": "resolved"}
{"time": "2026-12-21T10:02:00", "level": "INFO", "event": "escalated", "customer_id": "C-103", "reason": "safety", "ticket_id": "T-0001"}
{"time": "2026-12-21T10:03:00", "level": "INFO", "event": "refund_paid", "customer_id": "C-101", "refund_id": "RF-0001", "amount": 520}
{"time": "2026-12-21T10:04:00", "level": "INFO", "event": "refund_ticket", "customer_id": "C-101", "ticket_id": "T-0001", "amount": 2350}
```

CLI output shapes are plain text: the open list prints ticket ID, status, priority, category, customer ID, order ID and summary with urgent tickets first then oldest first; `staff ticket T-0001` prints all T2 details including chat summary, internal note and refund fields; refused actions print a clear error and do not change the ticket.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `REASONS` in `copilot/tickets.py` | constant | exact mapping of reason to default priority | T4, T6, T8 |
| `STATUSES`, `MOVES` in `copilot/tickets.py` | constants | statuses and allowed changes of T3 | T3, T11 |
| `detect_handover(text)` in `copilot/tickets.py` | customer message | `"safety"`, `"legal"`, `"asked_for_human"` or `None`, checked in that order; whole-word safety/legal lists and T5 phrases ignoring case/extra spaces | T4, T5 |
| `TicketDesk(db_path=":memory:")` in `copilot/tickets.py` | SQLite path or `:memory:` | ticket desk isolated per instance/path; creates parent folder/schema; ticket rows persist across instances on the same file | T1, T3, T7, T11, X3 |
| `desk.create(customer_id, reason, summary, category="other", priority=None, order_id=None, chat_summary="", refund=None)` | customer ID, reason, summary, optional fields and refund `{"sku", "amount", "refund_reason"}` | `{"ok": True, "ticket_id", "status", "existing": bool}` or `{"ok": False, "error"}`; validates reason/category/priority/summary 1..200/order format, masks+caps chat summary, keeps higher of `REASONS[reason]` and given priority, applies T7 duplicate open rule, creates next `T-####` | T1, T2, T4, T6, T7, T8, T9, X3 |
| `desk.get(ticket_id)` | ticket ID | dict of every T2 field, including refund SKU/amount/reason and timestamps; `None` when missing | T2, T10, T11, X3 |
| `desk.for_customer(customer_id)` | customer ID | list of only `ticket_id`, `status`, `summary`, `order_id`, `staff_reply` for that customer | T10, T9 |
| `desk.open_tickets()` | none | tickets whose status is not `resolved`/`closed`, urgent first (then high/normal/low) and oldest first within a priority | T11 |
| `desk.set_status(ticket_id, status)` | ticket ID, target status | `{"ok": True}` and updated time when T3 allows it; else `{"ok": False, "error"}` with status unchanged; unknown ticket gives a clear error | T3, T11, T12 |
| `desk.reply(ticket_id, text)` | ticket ID, reply text | saves staff reply, changes status to `waiting_on_customer` when allowed, updates time; clear error for unknown/closed ticket | T11, T12 |
| `desk.add_note(ticket_id, text)` | ticket ID, internal note | appends internal note, updates time; note is never returned by `for_customer` | T7, T10 |
| `approve_refund_ticket(desk, store, ticket_id)` | desk, store, ticket ID | re-checks every refund rule through `store.issue_refund`; on success `{"ok": True, "refund_id", "amount"}` and ticket resolved; on refusal `{"ok": False, "error"}`, no refund number used and ticket not resolved; non-refund/closed ticket refused | T11, T12, X2 |
| `reject_refund_ticket(desk, ticket_id, reason)` | desk, ticket ID, required reason | requires non-blank reason, saves reason in staff reply, pays nothing, resolves ticket; clear error for blank reason/unknown/closed/non-refund ticket | T11, T12 |
| `TicketTriage` in `copilot/triage.py` | Pydantic model | exactly `category`, `priority`, `language`, `order_id`, `summary`, `needs_human` with allowed values from R16/R19 | T6, X4 |
| `apply_priority_rules(triage, text)` in `copilot/triage.py` | triage object, customer message | new `TicketTriage`: normalises or extracts order ID from text (`qb1001` -> `QB-1001`), safety words force `urgent` + `needs_human=true`, legal words force at least `high` + `needs_human=true`, summary is one line at most 120 characters | T6, X4 |
| `triage_message(text, model)` in `copilot/triage.py` | message, passed model | calls `model.with_structured_output(TicketTriage).invoke(...)` once then `apply_priority_rules`; never creates a model | T6, X4 |
| `Store(data_dir="data", today=None, db_path=None)` in `copilot/store.py` | data folder, date, optional SQLite path | with `db_path`: persists/loads refunds, refunded lines, staff-copilot tickets and their numbering/R13 state; without it: Phase 1 in-memory behavior | T1, T8, X3 |
| `load_customers(path="data/customers.json")`, `check_login(customers, customer_id, last4)`, `CustomerContext`, `CUSTOMER_TOOL_NAMES` in `copilot/customer_agent.py` | unchanged Feature 5 inputs | unchanged Feature 5 behavior and exact 8 tool names `search_help`, `get_my_orders`, `get_order`, `find_products`, `check_refund`, `request_refund`, `create_ticket`, `check_my_tickets` | A1, A3, A4 regression |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` in `copilot/customer_agent.py` | passed model, store, desk, search, customers, optional checkpointer and log path | same agent contract with exact 8 tools; wires triage with the passed model and safe fallback, real desk, T9 ticket data, T12 logs and T13 no-approval/no-status behavior | T4, T6, T8, T9, T10, T12, T13, X2, X4 |
| `chat_once(agent, customer_id, chat_id, message)` in `copilot/customer_agent.py` | agent, customer ID, chat ID, message | `{"reply", "sources", "ticket"}` with this message's sources and ticket, including refund/created/found tickets for T9 formatting | T4, T9, T13, X2 |
| Customer tools `request_refund`, `create_ticket`, `check_my_tickets` (exact section 5 names; other five tools unchanged) | tool inputs | `request_refund` per T8 (refused/no side effects, <=1000 paid, >1000 refund ticket); `create_ticket` uses own order only + triage/fallback; `check_my_tickets` returns `for_customer` public fields | T4, T6, T8, T9, T10, T13, X2, X4 |
| `create_app(model=None, store=None, desk=None, search=None, customers=None, log_path="logs/copilot.jsonl", frontend_origin=None, max_messages=None)` in `copilot/api.py` | optional fakes; None uses settings/configured `DB_PATH` | same FastAPI contract; handover checked before agent via real `detect_handover`, handover ticket triaged/fallback, ticket reply includes number/status/exact 24-hour sentence, `/api/tickets` own public fields, safe `tool_error`, logs with `customer_id` | T4, T6, T9, T10, T12, T13, X2, X4 |
| CLI staff commands in `copilot/cli.py` (`uv run python -m copilot.cli staff tickets`, `staff ticket T-0001`, `staff reply T-0001 "..."`, `staff status T-0001 resolved`, `staff approve T-0001`, `staff reject T-0001 "reason"`) | exact section 3 commands | terminal list/open/reply/status/approve/reject output, clear errors, refund result/error, T12 staff logs | T3, T11, T12 |
| Existing `get_embeddings()`, `get_vector_client()` in `copilot/config.py` | none | unchanged Phase 2 contract helpers; no new package or model construction added | P3, Feature 4/5 regression |
| Existing log call sites in `customer_agent.py`, `api.py`, `cli.py` | event fields | write T12 events through the masked customer logger with `customer_id`, JSON Lines, <=500 chars, no token/key | T12 |

## 5. Screens
No web page is built in Feature 6 (Feature 7 owns the customer web chat, login and "My tickets" page). The interfaces are:

- Terminal staff desk:
  - `uv run python -m copilot.cli staff tickets` lists open tickets only, urgent first then oldest first, with ticket number, status, priority, category, customer ID, order ID and summary.
  - `uv run python -m copilot.cli staff ticket T-0001` shows every T2 detail, including chat summary, internal note and refund SKU/amount/reason.
  - `uv run python -m copilot.cli staff reply T-0001 "Your rider is on the way"` saves the reply, changes status to `waiting_on_customer` and confirms.
  - `uv run python -m copilot.cli staff status T-0001 resolved` applies only T3 moves; a disallowed move prints a clear error and leaves the status unchanged.
  - `uv run python -m copilot.cli staff approve T-0001` re-checks every refund rule and prints the refund number/amount or the refusal reason; a failed approval resolves nothing.
  - `uv run python -m copilot.cli staff reject T-0001 "Item was delivered in good condition"` requires a reason, pays nothing and resolves the ticket.
- Existing customer API: `POST /api/chat` returns `{"chat_id", "reply", "sources", "ticket"}` and a ticket reply includes ticket number, status and exact `Our team replies within 24 hours.`; `GET /api/tickets` returns only the customer's own public ticket fields. Customers have no approve-refund or status-change action.
- No streaming replies, web staff page, real payments, SMS/WhatsApp/email or new auth screen are added.

## 6. Test plan
All tests are offline: real `data/` customers/orders/products, `FakeChatModel`/`ScriptedChatModel` (including scripted `TicketTriage` structured output), real `TicketDesk` on `:memory:` or `tmp_path`, `TestClient(create_app(...fakes...))`, and `tmp_path` log files. No test calls Gemini, Qdrant Cloud or needs `.env`.

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_T1a_database_persists_ticket_and_refund_across_reopen` | T1-a | `tests/test_tickets.py` |
| `test_T2a_ticket_has_required_fields_and_masked_chat_summary` | T2-a | `tests/test_tickets.py` |
| `test_T2b_refund_ticket_has_sku_amount_and_refund_reason` | T2-b | `tests/test_tickets.py` |
| `test_T2c_summary_accepts_1_and_200_and_refuses_0_and_201` | T2-c | `tests/test_tickets.py` |
| `test_T2d_long_chat_summary_is_shortened_and_masked` | T2-d | `tests/test_tickets.py` |
| `test_T3a_open_to_in_progress_waiting_resolved_closed` | T3-a | `tests/test_tickets.py` |
| `test_T3b_all_other_allowed_status_changes_succeed` | T3-b | `tests/test_tickets.py` |
| `test_T3c_disallowed_status_changes_refused_unchanged` | T3-c | `tests/test_tickets.py` |
| `test_T4a_unanswered_help_question_creates_not_found_normal_ticket` | T4-a | `tests/test_api.py` |
| `test_T4b_asking_for_person_creates_asked_for_human_normal_ticket` | T4-b | `tests/test_api.py` |
| `test_T4c_large_refund_creates_refund_review_high_ticket_no_payment` | T4-c | `tests/test_customer_agent.py` |
| `test_T4d_safety_word_creates_safety_urgent_ticket` | T4-d | `tests/test_api.py` |
| `test_T4e_legal_words_create_legal_high_ticket` | T4-e | `tests/test_api.py` |
| `test_T4f_three_blocked_messages_create_chat_flagged_ticket` | T4-f | `tests/test_api.py` |
| `test_T4g_tool_failure_creates_tool_error_normal_ticket_with_safe_apology` | T4-g | `tests/test_api.py` |
| `test_T5a_english_handover_phrases_ignore_case_and_spaces` | T5-a | `tests/test_tickets.py` |
| `test_T5b_roman_urdu_handover_phrases_ignore_case_and_spaces` | T5-b | `tests/test_tickets.py` |
| `test_T6a_triage_normalises_order_and_stores_final_fields` | T6-a | `tests/test_tickets.py` |
| `test_T6b_ticket_keeps_higher_of_reason_and_triage_priority` | T6-b | `tests/test_tickets.py` |
| `test_T6c_safety_and_legal_words_force_priority_and_human` | T6-c | `tests/test_tickets.py` |
| `test_T6d_missing_order_and_long_summary_are_corrected` | T6-d | `tests/test_tickets.py` |
| `test_T7a_second_handover_same_order_reuses_open_ticket_with_note` | T7-a | `tests/test_tickets.py` |
| `test_T7b_second_handover_same_reason_no_order_reuses_open_ticket` | T7-b | `tests/test_tickets.py` |
| `test_T7c_resolved_ticket_does_not_block_and_other_customer_gets_own` | T7-c | `tests/test_tickets.py` |
| `test_T8a_undelivered_order_refund_refused_without_side_effects` | T8-a | `tests/test_customer_agent.py` |
| `test_T8b_late_refund_refused_without_side_effects` | T8-b | `tests/test_customer_agent.py` |
| `test_T8c_changed_mind_fresh_item_refused_without_side_effects` | T8-c | `tests/test_customer_agent.py` |
| `test_T8d_small_eligible_refund_paid_at_once_520_rf0001_no_ticket` | T8-d | `tests/test_customer_agent.py` |
| `test_T8e_large_eligible_refund_creates_ticket_no_payment` | T8-e | `tests/test_customer_agent.py` |
| `test_T8f_already_refunded_line_refused_no_new_refund_number` | T8-f | `tests/test_customer_agent.py` |
| `test_T9a_not_found_ticket_reply_has_number_status_and_24_hours` | T9-a | `tests/test_api.py` |
| `test_T9b_refund_ticket_reply_has_number_status_and_24_hours` | T9-b | `tests/test_api.py` |
| `test_T10a_customer_sees_only_own_public_ticket_fields` | T10-a | `tests/test_tickets.py` |
| `test_T10b_customer_sees_staff_reply_but_not_internal_note` | T10-b | `tests/test_tickets.py` |
| `test_T11a_open_ticket_list_urgent_first_then_oldest_hides_resolved_closed` | T11-a | `tests/test_tickets.py` |
| `test_T11b_staff_open_ticket_shows_all_details_including_refund_fields` | T11-b | `tests/test_tickets.py` |
| `test_T11c_staff_reply_saves_reply_and_sets_waiting_on_customer` | T11-c | `tests/test_tickets.py` |
| `test_T11d_staff_status_change_follows_t3_and_shows_error` | T11-d | `tests/test_tickets.py` |
| `test_T11e_staff_approve_eligible_refund_rechecks_pays_and_resolves` | T11-e | `tests/test_tickets.py` |
| `test_T11f_staff_approve_stale_refund_pays_nothing_stays_unresolved` | T11-f | `tests/test_tickets.py` |
| `test_T11g_staff_reject_refund_requires_reason_reply_resolves_no_payment` | T11-g | `tests/test_tickets.py` |
| `test_T12a_ticket_created_logs_info_customer_ticket_reason_priority` | T12-a | `tests/test_api.py` |
| `test_T12b_staff_status_change_logs_ticket_updated_info` | T12-b | `tests/test_tickets.py` |
| `test_T12c_safety_handover_logs_escalated_info` | T12-c | `tests/test_api.py` |
| `test_T12d_paid_refunds_log_refund_paid_info` | T12-d | `tests/test_tickets.py` |
| `test_T12e_refund_ticket_creation_logs_refund_ticket_info` | T12-e | `tests/test_tickets.py` |
| `test_T12f_customer_logs_are_masked_json_lines_with_customer_id_and_no_secrets` | T12-f | `tests/test_api.py` |
| `test_T13a_customer_cannot_approve_refund_with_manager_claim` | T13-a | `tests/test_api.py` |
| `test_T13b_customer_cannot_change_ticket_status` | T13-b | `tests/test_api.py` |
| `test_X2a_customer_chat_pays_small_refund_automatically_no_ticket` | X2-a | `tests/test_api.py` |
| `test_X2b_customer_chat_makes_large_refund_ticket_for_staff` | X2-b | `tests/test_api.py` |
| `test_X2c_staff_copilot_still_requires_approval_before_refund` | X2-c | `tests/test_agent.py` |
| `test_X3a_restart_restores_ticket_reply_note_refund_and_numbering` | X3-a | `tests/test_tickets.py` |
| `test_X3b_restart_keeps_refunded_line_refunded_once` | X3-b | `tests/test_tickets.py` |
| `test_X3c_staff_store_ticket_and_refund_survive_restart_with_numbering` | X3-c | `tests/test_tickets.py` |
| `test_X4a_every_new_customer_ticket_triaged_and_customer_gets_ticket_reply` | X4-a | `tests/test_api.py` |
| `test_X4b_triage_safety_word_and_message_order_override_ai_miss` | X4-b | `tests/test_tickets.py` |
| `test_X4c_triage_failure_still_creates_default_ticket` | X4-c | `tests/test_tickets.py` |

## 7. Risks
- **SQLite persistence and isolation:** using module globals or a shared connection across desks/stores would break T1/X3 and rebind `:memory:` desks. Give each instance its own connection/state, create parent folders, commit every mutation, load existing rows on init, continue numbering from saved rows, and enforce R13 with a unique `(order_id, sku)` refunded-line record. Verify T1-a, X3-a/b/c and existing `tests/test_store.py` offline.
- **Triage model boundary and fallback:** `TicketDesk` has no model parameter, so triage must run in callers that receive the passed model; never call `config.get_model()` or construct a model in tickets/customer/API code. Catch any triage/model error and still create the ticket with category `other`, reason-default priority (unless safety/legal already demands more) and the supplied summary. Preserve T4-f's fixed `chat_flagged` category `other`, priority `high`, summary `Chat blocked 3 times` so AI triage cannot overwrite that acceptance criterion. Verify T6-a/b/c/d, T4-a/b/f, X4-a/b/c with scripted structured output and a failing model.
- **Priority merge, duplicate and status rules:** hidden tests call `desk.create`/`set_status` directly with exact returns. Ensure `create` keeps the higher of `REASONS[reason]` and given/triaged priority, returns `existing: True` with a note for open duplicate (not resolved/closed), and returns `{"ok": False, "error"}` for invalid inputs. Ensure every disallowed T3 move leaves status and updated time unchanged and `closed` is final. Verify T2-c, T3-a/b/c, T6-b, T7-a/b/c.
- **Refund thresholds and double-pay:** retain all R7-R13 checks in `Store.check_refund`/`issue_refund`; `request_refund` pays only eligible amounts <= Rs 1,000 as `RF-0001`, creates a `refund_review` high ticket with no payment above Rs 1,000, and creates no refund/ticket for refusals. `approve_refund_ticket` must call `store.issue_refund` again and never resolve/use a number on failure; `reject_refund_ticket` requires a reason and pays nothing. Never include delivery fee. Verify T4-c, T8-a..f, T11-e/f/g, X2-a/b and X3-b.
- **Customer privacy and authority:** `/api/tickets` and `desk.for_customer` must return only `ticket_id`, `status`, `summary`, `order_id`, `staff_reply`; internal notes/chat summaries and other customers' data must never leak. Customer tools must not expose approve/status actions; customer claims of being a manager or demanding a status change must leave records unchanged and not reveal internal fields. Safe tool/help error apologies must never include stack traces, keys, tokens or another customer's data. Verify T10-a/b, T13-a/b, T4-g and existing A7/A10 tests.
- **Logging and line limits:** desk functions have no log-path parameter, so T12 events must be emitted by the API/customer-agent/CLI call sites that own the log path; every line must include `customer_id`, mask PII, stay <=500 characters, and never contain tokens or API keys. Status changes from reply/status/approve/reject must log `ticket_updated`; success approval also logs `refund_paid`. Verify T12-a..f with `tmp_path` logs and keep all Phase 1/Feature 5 log tests green.
- **Contract drift and offline tests:** use the exact section 4 names/signatures and section 3 CLI strings; do not add packages or make tests touch `.env`/network. Keep existing 208 Phase 1/Phase 2 tests green, especially X2-c staff approval (G8) and Feature 5 API/customer agent behavior, and run the full `uv run pytest` offline before marking the feature Done.
