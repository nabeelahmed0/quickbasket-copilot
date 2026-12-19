# Plan: Borrow and return books

- Spec: specs/01-loans/spec.md

## 1. Approach
Put all rules in one Python class with no AI and no screen code. A small terminal app calls it. Write a test for each acceptance criterion first, then build the methods one by one.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| library/loans.py | changed | Library class: lend, give_back, due_date, late_fee |
| tests/test_loans.py | new | tests for L1 to L5 |
| library/cli.py | new | the terminal app |

## 3. Data
```
loans = [{"student": "Sara", "copy": "B-12", "borrowed": "2026-12-01", "returned": None}]
unpaid = {"Ali": 30}
```

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| lend(student, copy, date) | names and date | {"ok": True} or {"ok": False, "error": ...} | L1, L4, L5 |
| due_date(date) | borrow date | date 14 days later | L2 |
| give_back(copy, date) | copy and date | {"ok": True, "fee": int} | L3 |

## 5. Screens
A terminal menu: lend, return, list. The fee shows after a return.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| test_L1a_third_book_is_accepted | L1-a | tests/test_loans.py |
| test_L1b_fourth_book_is_refused | L1-b | tests/test_loans.py |
| test_L2a_due_date_is_14_days_later | L2-a | tests/test_loans.py |
| test_L3a_no_fee_on_the_due_date | L3-a | tests/test_loans.py |
| test_L3b_fee_is_30_after_3_late_days | L3-b | tests/test_loans.py |
| test_L4a_unpaid_fee_blocks_borrowing | L4-a | tests/test_loans.py |
| test_L5a_copy_that_is_out_cannot_be_lent | L5-a | tests/test_loans.py |

## 7. Risks
- Date maths across months (30 Nov to 1 Dec). Test L2 with an end-of-month date too.
