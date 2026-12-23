# Tasks: Customer web chat

- Plan: specs/07-web-chat/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [ ] 1 (W1 to W8): Write and later run the browser verification checklist below for Feature 7, at least one check per rule W1 to W8, using a real browser against the local QuickBasket backend and real data such as customer `C-101` / digits `4567` / order `QB-1001`. Leave every checklist box unticked until the corresponding browser check is tried and passes. | Files: `specs/07-web-chat/tasks.md` | Done when: the W1 to W8 checklist exists with expected results from the spec and every box is ticked only after trying it in the browser.

## Browser verification checklist (tick while trying it)

> Start the backend and open the web chat in a real browser at desktop width, then repeat the layout check at 375px phone width. Tick a box only after seeing the expected result.

### W1 — Login screen and clear refusal
- [ ] W1-a: Given the login screen is open, when `C-101` enters customer ID `C-101` and last 4 phone digits `4567`, then login succeeds, the chat screen opens for Ayesha Siddiqui (`C-101`), and no other customer's data is shown.
- [ ] W1-b: Given the login screen is open, when `C-101` enters `C-101` with wrong digits `0000`, and separately someone enters unknown ID `C-999` with `4567`, then both attempts stay on the login screen and show the same clear message `Wrong customer ID or digits.` with no chat, order or ticket data shown. Also check blank or non-4-digit input is refused clearly.

### W2 — Chat screen, Send and typing state
- [ ] W2-a: Given `C-101` is logged in with an open chat, when she types `When was order QB-1001 delivered?` and clicks Send, then her message appears in the conversation, Send is disabled and `typing…` is visible while the assistant works, and when the reply arrives it appears and Send is enabled again.
- [ ] W2-b: Given `C-101`'s message about `QB-1001` is still waiting for a reply and Send is disabled, when she clicks Send again, then no duplicate second message is sent and only one copy appears. Sending an empty or whitespace-only message does nothing.

### W3 — Sources under each answer
- [ ] W3-a: Given `C-101` asks `What is the delivery fee?`, when the answer appears, then it states the Rs 150 delivery fee and shows the source `Delivery times and fees › Delivery fee` directly under that answer.
- [ ] W3-b: Given `C-101` already sees `Delivery times and fees › Delivery fee` under the delivery-fee answer, when she next sends `Thanks` and that reply uses no sources, then no source is shown under the `Thanks` reply and the earlier source is not repeated there.

### W4 — Ticket number and status in chat
- [ ] W4-a: Given `C-101` is discussing delivered order `QB-1001`, when her Rs 2350 `G-201` refund request creates refund ticket `T-0001` with status `open`, then the chat shows `T-0001`, `open` and `Our team replies within 24 hours.`
- [ ] W4-b: Given `C-101` already sees open ticket `T-0001` for order `QB-1001`, when a second handover returns the same existing ticket `T-0001` with status `open`, then the chat shows `T-0001` and `open` again and does not invent a new number such as `T-0002`.

### W5 — My tickets view
- [ ] W5-a: Given `C-101` has her own ticket `T-0001` about `QB-1001` with status `waiting_on_customer` and staff reply `Your replacement is on the way.`, while `C-102` has ticket `T-0002` and an internal note, when `C-101` opens `My tickets`, then she sees `T-0001` with `waiting_on_customer` and `Your replacement is on the way.`, and never sees `T-0002`, `C-102`, `Bilal Ahmed` or any internal note.
- [ ] W5-b: Given `C-101` is logged in and has no tickets, when she opens `My tickets`, then a clear empty message such as `No tickets yet.` is shown and no ticket from `C-102`'s order `QB-1002` appears. After a staff reply or status change, reopening `My tickets` shows the latest status and staff reply.

### W6 — Talk to a person
- [ ] W6-a: Given `C-101` is logged in in a chat about `QB-1001`, when she clicks `Talk to a person`, then the page hands over through the backend, ticket `T-0001` is created with reason `asked_for_human` and status `open`, and the chat shows `T-0001`, `open` and `Our team replies within 24 hours.`
- [ ] W6-b: Given `C-101` already has open ticket `T-0001` with reason `asked_for_human` and no order, when she clicks `Talk to a person` again or double-clicks it, then the chat shows the same `T-0001` and its status, no `T-0002` is created, and no duplicate tickets are made.

### W7 — New chat and Log out
- [ ] W7-a: Given `C-101` used a chat to discuss order `QB-1001` and its `2026-12-20` delivery date, when she clicks `New chat`, then the conversation clears and a fresh chat starts; when she asks `When was it delivered?` without naming an order, the assistant does not answer `2026-12-20` from the old chat's memory.
- [ ] W7-b: Given `C-101` is logged in, when she clicks `Log out`, then the page returns to the login screen, her session is forgotten, later chat or ticket requests using the old session are refused with 401, refreshing shows login, and using browser Back does not reveal the old `QB-1001` conversation.

### W8 — No secrets, backend-only, phone-sized screen
- [ ] W8-a: Given the web page is loaded with browser developer tools open, when page source, downloaded web files, storage, cookies and network requests are inspected while `C-101` logs in with `4567` and chats about `QB-1001`, then no API keys, service secrets or embedded session tokens appear in any web file, no token is kept in storage/cookies/URL, and every login, chat and ticket request goes only to the QuickBasket backend at `http://localhost:8000`, never directly to an AI or vector-search provider.
- [ ] W8-b: Given the web page is open at a 375-pixel-wide phone viewport, when `C-101` logs in with `4567`, sends a chat message about `QB-1001`, opens `My tickets`, and uses `Talk to a person`, `New chat` and `Log out`, then all content, messages, sources, ticket badges and buttons stay inside the screen, remain readable and are usable without horizontal scrolling.

### Notes from browser checks
- Browser/version and date: ______________________
- Failures found and fixes retested: ______________________
