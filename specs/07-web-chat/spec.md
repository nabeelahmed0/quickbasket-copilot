# Spec: Customer web chat

- Feature: 07 Customer web chat
- Status: Draft
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
Customers need a simple, safe web page where they can log in, chat with the QuickBasket customer assistant, see where answers came from, get tickets when the team must help, and check their own tickets. The page must work on a phone, ask the team for a person when needed, start fresh chats, log out cleanly, and never expose API keys, secrets or another customer's data.

## 2. User stories
- As a QuickBasket customer, I want to log in with my customer ID and the last 4 digits of my phone, so that I can use the assistant without a password.
- As a QuickBasket customer, I want to type a message, see the conversation, and know when the assistant is working, so that I can get help in a clear back-and-forth chat.
- As a QuickBasket customer, I want to see the source under each answer, so that I can trust that policy answers come from the official help center.
- As a QuickBasket customer, I want to see my ticket number and status in the chat and in "My tickets", and to press "Talk to a person", so that I know when the team will reply and what they said.
- As a QuickBasket customer, I want to start a new chat or log out, so that old conversations do not follow me and my session is forgotten.
- As the owner, I want the page to contain no secrets, talk only to our backend, and work on a phone-sized screen, so that the customer experience is safe and usable everywhere.

## 3. Rules
- W1: The login screen asks for the customer's ID and the last 4 digits of their phone number. A successful login opens the chat for that customer. A failed login stays on the login screen and shows a clear message, using the same message for a wrong customer ID and for wrong digits so nobody learns which customer IDs exist. No chat, order or ticket data is shown before a successful login.
- W2: The chat screen shows the conversation, a message box and a Send button. Sending a message adds it to the conversation. While the assistant is working on a reply, the Send button is disabled and a "typing…" note is shown. When the reply arrives, it appears in the conversation and Send becomes usable again. Pressing Send while it is disabled does not send a duplicate message.
- W3: Under each assistant answer, the page shows the sources used for that answer, as supplied by the backend. When a reply used no sources, no source is shown under it. Sources shown under an earlier answer are never repeated under a later answer that did not use them.
- W4: When a ticket is created or found for a customer message, the chat shows the ticket number and its status from the backend reply, together with the 24-hour reply promise. The ticket number and status shown in the chat must match what the backend returned.
- W5: A "My tickets" view lists the logged-in customer's own tickets with their ticket number, status and staff reply. It never shows internal notes, chat summaries, or another customer's tickets or personal data. Refreshing or reopening the view shows the latest status and staff reply for that customer.
- W6: A "Talk to a person" button in the chat hands the conversation to the team by requesting a handover with reason `asked_for_human`. The team's ticket is created or reused according to the duplicate-ticket rules, and the chat shows its ticket number, status and the 24-hour reply promise. The customer does not need to fill in a separate form.
- W7: A "New chat" button starts a fresh chat with an empty conversation and no memory of earlier chats. A "Log out" button forgets the current session, returns the page to the login screen, and stops the old session from being used for chat or ticket requests. After logout, going back in the browser must not show the old logged-in conversation or another customer's data.
- W8: The web page contains no API keys, service keys or other secrets, and does not embed any customer's session token. It talks only to the QuickBasket backend for login, chat and tickets, never directly to AI or vector-search providers. All main screens and controls work on a phone-sized screen without horizontal scrolling.

## 4. Acceptance criteria
- W1-a: Given the login screen is open, when C-101 (Ayesha Siddiqui, phone 0300-1234567, last 4 digits 4567) enters customer ID "C-101" and digits "4567", then login succeeds and the chat screen opens for Ayesha Siddiqui (C-101).
- W1-b: Given the login screen is open, when C-101 enters "C-101" with wrong digits "0000", or someone enters unknown ID "C-999" with digits "4567", then both attempts fail with the same clear message "Wrong customer ID or digits.", the login screen remains open, and no chat, order or ticket data for C-101 is shown.
- W2-a: Given C-101 is logged in with an open chat, when she types "When was order QB-1001 delivered?" in the message box and clicks Send, then her message appears in the conversation, the Send button is disabled and a "typing…" note is visible while the assistant works, and when the reply arrives the reply appears and Send is enabled again.
- W2-b: Given C-101's message about order QB-1001 is still waiting for a reply and the Send button is disabled, when she clicks Send again, then no second copy of the message is sent and only one copy appears in the conversation.
- W3-a: Given C-101 asks "What is the delivery fee?" and the backend answer uses the help source "Delivery times and fees › Delivery fee" for the Rs 150 fee answer, when the answer is shown, then the source "Delivery times and fees › Delivery fee" appears directly under that answer.
- W3-b: Given C-101 already received an answer under which "Delivery times and fees › Delivery fee" is shown, when she next sends "Thanks" and that reply uses no sources, then no source is shown under the "Thanks" reply and the earlier source is not repeated there.
- W4-a: Given C-101 is logged in and discussing delivered order QB-1001, when her request for the Rs 2350 G-201 refund creates refund ticket T-0001 with status `open`, then the chat shows "T-0001", "open" and "Our team replies within 24 hours."
- W4-b: Given C-101 already sees open ticket T-0001 in the chat about order QB-1001, when a second handover returns the same existing ticket T-0001 with status `open`, then the chat shows T-0001 and `open` again and does not show a new ticket number such as T-0002.
- W5-a: Given C-101 is logged in and has her own ticket T-0001 about order QB-1001 with status `waiting_on_customer` and staff reply "Your replacement is on the way.", while C-102 has ticket T-0002 with an internal note, when C-101 opens "My tickets", then she sees T-0001 with status `waiting_on_customer` and the staff reply "Your replacement is on the way.", and never sees T-0002, C-102, Bilal Ahmed or any internal note.
- W5-b: Given C-101 is logged in and has no tickets, when she opens "My tickets", then the view shows a clear empty message such as "No tickets yet." and no ticket from C-102's order QB-1002.
- W6-a: Given C-101 is logged in in a chat about order QB-1001, when she clicks "Talk to a person", then the page asks the backend to hand over the chat, a ticket T-0001 with reason `asked_for_human` and status `open` is created, and the chat shows "T-0001", "open" and "Our team replies within 24 hours."
- W6-b: Given C-101 already has open ticket T-0001 with reason `asked_for_human` and no order, when she clicks "Talk to a person" again, then the chat shows the same ticket T-0001 and its status, and no T-0002 is created.
- W7-a: Given C-101 used chat-1 to discuss order QB-1001 and its 2026-12-20 delivery date, when she clicks "New chat", then the conversation clears, and when she asks "When was it delivered?" without naming an order, the assistant does not answer 2026-12-20 from the old chat's memory.
- W7-b: Given C-101 is logged in, when she clicks "Log out", then the page returns to the login screen, her session is forgotten, later chat or ticket requests using the old session are refused with 401, and going back in the browser does not reveal her old conversation about QB-1001.
- W8-a: Given the web page is loaded in a browser, when its page content, downloadable files and network traffic are inspected while C-101 logs in with digits `4567` and chats about order QB-1001, then no API key or service secret for AI or vector search appears anywhere in the page, and every login, chat and ticket request goes only to the QuickBasket backend, never directly to an AI or vector-search provider.
- W8-b: Given the web page is open on a 375-pixel-wide phone-sized screen, when C-101 logs in as C-101 with digits 4567, sends a chat message about QB-1001, opens "My tickets", and uses "Talk to a person", "New chat" and "Log out", then all main content, messages and buttons stay inside the screen, remain readable and are usable without horizontal scrolling.

## 5. Edge cases
- A login with missing, blank, non-numeric or wrong-length digits stays on the login screen with the same clear refusal message and shows no customer data.
- Clicking Send while the assistant is still working does nothing; only one copy of the message is sent.
- An empty or whitespace-only message is not sent, and the message box stays usable.
- A reply with no sources shows no empty source label; sources belong to the reply they came with, not to the whole chat.
- A very long customer message or assistant reply wraps inside the conversation and does not break the phone-sized layout.
- If the backend returns a safe error or an apology, the page shows that message in the chat and re-enables Send and the other controls instead of freezing.
- If the session expires or is rejected as unauthorised, the page returns to the login screen and does not keep showing the old customer's chat or tickets.
- If a ticket already open for the same customer and order or reason exists, the chat shows the existing ticket number and status rather than inventing a new number.
- When the customer opens "My tickets" after staff reply or status change, the refreshed view shows the latest status and staff reply.
- Double-clicking "Talk to a person" does not create duplicate tickets; the existing open handover ticket is shown.
- Refreshing the page while logged out never restores a previous customer's conversation or tickets.

## 6. Not included
- Streaming replies in the web chat (bonus feature).
- A staff web page for tickets, replies or refund approval (bonus feature).
- Deploying the backend or web page online (bonus feature).
- Keyword or hybrid search, priority reply-time targets and tracing (bonus features).
- Real payments, SMS, WhatsApp or email.
- Real sign-up, passwords or password reset; login stays customer ID plus the last 4 phone digits.
- Uploading or editing help pages from the website.
- Changing the backend's login, chat, refund, ticket, triage or guardrail rules from Features 5 and 6.
- Native mobile apps or a separate customer account settings area.

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| What does "Talk to a person" send to the team? | A handover with reason `asked_for_human`; the ticket follows the normal duplicate and reply-time rules (W6, T4, T5, T7, T9). |
| Should sources stay under every later message in the chat? | No. Sources are shown only under the reply that used them, from that reply's backend result (W3, A9). |
| What does "New chat" clear? | The visible conversation and the assistant's memory of that chat; the next message starts a fresh chat (W7, A6). |
| What does "Log out" do to the session? | It forgets the session and returns to the login screen; the old session can no longer fetch chat or tickets (W7, A2). |
| Can the web page talk directly to AI or search services? | No. It talks only to the QuickBasket backend and contains no API keys or secrets (W8, G18). |
| Which screen size must work? | Phone-sized screens must be usable without horizontal scrolling, including login, chat, My tickets and all buttons (W8). |

## 8. Change log
- v1 (2026-12-23): first version
