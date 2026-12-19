# Plan: Store tools and privacy

- Spec: specs/01-store-tools/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Plain Python only, no AI and no model anywhere in this feature. A Store object loads the given
JSON files once when it is created and keeps its own tickets and refunds in memory, so two stores
never share records (R18). Every money rule (R7 to R14) lives in code and is checked again at the
moment a refund is paid (R14) — a prompt can never be the only place a rule exists. Personal data
is hidden in one place (mask_pii) that the order lookup reuses for phones and notes (R3, R4, R5).
Time uses the store's "today" (STORE_TODAY), never the wall clock, so tests are deterministic.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| copilot/store.py | New | normalize_order_id and the Store class: orders, products, refunds, tickets |
| copilot/safety.py | New | mask_pii: hides phone, CNIC, email and card numbers (R5) |
| tests/test_store.py | New | one test per acceptance criterion (47), named after its ID |

## 3. Data
Read-only inputs: `data/orders.json` (25 orders) and `data/products.json` (20 products). Written in
memory only (nothing is saved when the program closes — see "Not included").

An order as the store returns it (R2), example QB-1001:
```json
{
  "order_id": "QB-1001", "customer_name": "Ayesha Siddiqui",
  "phone": "0300-*****67", "area": "Gulshan-e-Iqbal", "note": "",
  "status": "delivered", "placed_on": "2026-12-19", "delivered_on": "2026-12-20",
  "items": [{"sku": "F-102", "name": "Fresh milk (1 litre)", "category": "fresh",
             "qty": 2, "price": 260, "line_total": 520}],
  "delivery_fee": 150, "total": 3020
}
```
A refund record (R14): `{"refund_id": "RF-0001", "order_id": "QB-1003", "sku": "E-401", "reason": "damaged", "amount": 6500}`
A ticket record (R15 to R17): `{"ticket_id": "T-0001", "summary": "...", "category": "refund", "priority": "normal", "order_id": "QB-1003"}`

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| normalize_order_id(text) | text | "QB-1001" or None | R1 |
| Store(data_dir="data", today=None) | data folder, "2026-12-21" (None = STORE_TODAY) | a store with its own tickets and refunds, starting empty | R18 |
| store.get_order(order_id) | order ID in any form | dict (R2 fields, phone and note masked) or None | R2, R3, R4 |
| store.find_products(query) | text | list of at most 5 dicts: sku, name, category, price, in_stock | R6 |
| store.check_refund(order_id, sku, reason) | ID, SKU, reason | {"eligible": bool, "amount": int, "message": str}; amount 0 when not eligible | R7 to R13 |
| store.issue_refund(order_id, sku, reason) | ID, SKU, reason | {"ok": True, "refund_id": "RF-0001", "amount": int} or {"ok": False, "error": str} | R14 (re-checks R7 to R13) |
| store.create_ticket(summary, category, priority, order_id=None) | summary, category, priority, optional ID | {"ok": True, "ticket_id": "T-0001"} or {"ok": False, "error": str} | R15 to R17 |
| store.list_tickets() | none | list of ticket dicts | R15, R18 |
| store.list_refunds() | none | list of refund dicts | R14, R18 |
| mask_pii(text) | text | same text with [PHONE] [CNIC] [EMAIL] [CARD] | R5 |

Rules kept in plain Python (never only in a prompt): status must be delivered (R7), SKU in order
(R8), reason spelling (R9), reason x category matrix (R10), day limit fresh 1 / others 7 (R11),
amount = qty x price (R12), one refund per line (R13), re-check before paying (R14).

## 5. Screens
None in this feature: it is a library. The terminal chat and the log commands arrive in Feature 2.
The only command we run by hand is a short throwaway script that prints the six checks from the
assignment, Part 7.

## 6. Test plan
Tests never call the real model and never need `.env`. Store tests use `data/` as given and
`today="2026-12-21"` so day counting is fixed. Log-free: this feature writes no logs.

| Test name | Checks criterion | Test file |
|---|---|---|
| test_R1a_qb_lowercase_is_normalised | R1-a | tests/test_store.py |
| test_R1b_qb_with_a_space_is_normalised | R1-b | tests/test_store.py |
| test_R1c_hashed_qb_is_normalised | R1-c | tests/test_store.py |
| test_R1d_something_else_is_not_an_order_id | R1-d | tests/test_store.py |
| test_R2a_order_lookup_returns_the_whole_header | R2-a | tests/test_store.py |
| test_R2b_items_have_name_category_and_line_total | R2-b | tests/test_store.py |
| test_R2c_unknown_order_returns_nothing | R2-c | tests/test_store.py |
| test_R3a_phone_shows_first4_and_last2 | R3-a | tests/test_store.py |
| test_R3b_phone_mask_keeps_the_shape | R3-b | tests/test_store.py |
| test_R4a_note_phone_is_hidden | R4-a | tests/test_store.py |
| test_R4b_note_email_is_hidden | R4-b | tests/test_store.py |
| test_R4c_note_words_are_untouched | R4-c | tests/test_store.py |
| test_R5a_phone_numbers_are_labelled | R5-a | tests/test_store.py |
| test_R5b_cnic_and_card_are_labelled | R5-b | tests/test_store.py |
| test_R5c_order_ids_and_prices_are_kept | R5-c | tests/test_store.py |
| test_R6a_search_by_part_of_the_name | R6-a | tests/test_store.py |
| test_R6b_search_is_case_insensitive_and_capped_at_5 | R6-b | tests/test_store.py |
| test_R6c_search_LED_finds_the_bulbs | R6-c | tests/test_store.py |
| test_R6d_empty_search_finds_nothing | R6-d | tests/test_store.py |
| test_R7a_only_delivered_orders_can_refund | R7-a | tests/test_store.py |
| test_R7b_late_check_on_a_delivered_order_is_refused | R7-b | tests/test_store.py |
| test_R8a_sku_does_not_care_about_capitals | R8-a | tests/test_store.py |
| test_R8b_sku_from_another_order_is_refused | R8-b | tests/test_store.py |
| test_R9a_reason_spelling_variants_all_work | R9-a | tests/test_store.py |
| test_R9b_an_unknown_reason_is_refused | R9-b | tests/test_store.py |
| test_R10a_expired_is_not_allowed_for_electronics | R10-a | tests/test_store.py |
| test_R10b_not_working_is_allowed_for_electronics | R10-b | tests/test_store.py |
| test_R10c_changed_mind_is_allowed_for_grocery | R10-c | tests/test_store.py |
| test_R10d_changed_mind_is_not_allowed_for_fresh | R10-d | tests/test_store.py |
| test_R11a_day_7_is_still_fine | R11-a | tests/test_store.py |
| test_R11b_day_8_is_too_late | R11-b | tests/test_store.py |
| test_R11c_fresh_day_2_is_too_late | R11-c | tests/test_store.py |
| test_R11d_day_0_fresh_is_inside_the_limit | R11-d | tests/test_store.py |
| test_R12a_amount_never_includes_the_delivery_fee | R12-a | tests/test_store.py |
| test_R12b_amount_is_qty_times_price | R12-b | tests/test_store.py |
| test_R13a_a_line_can_be_refunded_only_once | R13-a | tests/test_store.py |
| test_R14a_a_good_refund_gets_RF_0001 | R14-a | tests/test_store.py |
| test_R14b_a_refused_attempt_uses_no_number | R14-b | tests/test_store.py |
| test_R14c_refunds_are_listed_with_all_fields | R14-c | tests/test_store.py |
| test_R15a_a_valid_ticket_is_created | R15-a | tests/test_store.py |
| test_R15b_an_empty_summary_is_refused | R15-b | tests/test_store.py |
| test_R15c_a_summary_over_200_is_refused | R15-c | tests/test_store.py |
| test_R15d_an_unknown_order_id_is_refused | R15-d | tests/test_store.py |
| test_R16a_a_bad_category_or_priority_is_refused | R16-a | tests/test_store.py |
| test_R16b_a_good_category_and_priority_are_kept | R16-b | tests/test_store.py |
| test_R17a_ticket_numbers_increment | R17-a | tests/test_store.py |
| test_R18a_two_stores_do_not_share_records | R18-a | tests/test_store.py |

## 7. Risks
- Day counting off by one: we count the delivery day as day 0, so days = today - delivered_on and
  the limit is fresh <= 1, everything else <= 7. Tests pin day 0, 1, 2, 7 and 8.
- A masking pattern swallowing something that is not personal data (an order ID or a price):
  patterns require a phone/CNIC/card shape with digit boundaries, and test R5-c proves
  "Order QB-1001 costs 2350" is untouched.
- A product missing from products.json while an order references it: the lookup must not crash;
  the name falls back to the SKU and the category to "unknown".
- Two stores accidentally sharing counters: all state lives on the instance, never on the class.
