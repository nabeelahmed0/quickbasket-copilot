# Tasks: Store tools and privacy

- Plan: specs/01-store-tools/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (R1 to R18): Write tests/test_store.py with one test per acceptance criterion, named after its ID (for example test_R11b_day_8_is_too_late) | Files: tests/test_store.py | Done when: `uv run pytest` runs them and they all fail (no copilot code yet), and the file is committed
- [ ] 2 (R1, R6): Build normalize_order_id and product search | Files: copilot/store.py | Done when: the R1 and R6 tests pass
- [ ] 3 (R2, R3, R4, R5): Build the order lookup (full header, masked phone and note) and mask_pii | Files: copilot/store.py, copilot/safety.py | Done when: the R2 to R5 tests pass
- [ ] 4 (R7 to R13): Build check_refund: status, SKU, reason spelling, category matrix, day limit, amount, one refund per line | Files: copilot/store.py | Done when: the R7 to R13 tests pass
- [ ] 5 (R14): Build issue_refund: re-check every rule, then number it RF-0001, RF-0002 ... ; a refused attempt uses no number | Files: copilot/store.py | Done when: the R14 tests pass
- [ ] 6 (R15 to R18): Build create_ticket, list_tickets, list_refunds and the per-store counters | Files: copilot/store.py | Done when: the R15 to R18 tests pass
- [ ] 7: Try it by hand: the six calls from the assignment, Part 7 (get_order qb1001, get_order QB-1018, check_refund QB-1003/E-401, QB-1004/H-301, QB-1002/F-104, mask_pii) | Files: none (throwaway script) | Done when: every expected result matches the table
- [ ] Last: run `uv run pytest`, set the spec's Status to Done | Done when: all tests are green and everything is committed
