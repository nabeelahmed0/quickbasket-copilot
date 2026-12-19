# Spec: Borrow and return books

- Feature: 01 Loans (example from a school library app, not Ration Desk)
- Status: Checked

> A spec says WHAT and WHY. No code, file names or libraries.

## 1. Goal
The school library writes loans on paper, and books go missing. The librarian needs to lend books, take them back and see late fees.

## 2. User stories
- As a librarian, I want to lend a book to a student, so that I know who has it.
- As a librarian, I want to see the late fee when a book comes back, so that I can collect it.

## 3. Rules
- L1: A student can have at most 3 books at the same time.
- L2: A loan lasts 14 days.
- L3: The late fee is Rs 10 for each day after the due date.
- L4: A student with an unpaid fee cannot borrow.
- L5: A copy that is already out cannot be lent again.

## 4. Acceptance criteria
- L1-a: Given Sara has 2 books, when she borrows a third, then it is accepted.
- L1-b: Given Sara has 3 books, when she borrows a fourth, then it is refused with "Limit is 3 books".
- L2-a: Given a book borrowed on 2026-12-01, when we check the due date, then it is 2026-12-15.
- L3-a: Given the due date is 2026-12-15, when the book returns on 2026-12-15, then the fee is Rs 0.
- L3-b: Given the due date is 2026-12-15, when the book returns on 2026-12-18, then the fee is Rs 30.
- L4-a: Given Ali owes Rs 30, when he borrows a book, then it is refused.
- L5-a: Given copy B-12 is out, when someone borrows B-12, then it is refused.

## 5. Edge cases
- Return date before the borrow date: refused.
- A book returned twice: the second return is refused.

## 6. Not included
- Paying fees online
- Book reservations

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Is the fee charged on the due date itself? | No. The first late day is the day after. |
| Can a student return a book on a holiday? | Yes. Holidays count as normal days. |

## 8. Change log
- v1 (2026-12-10): first version
