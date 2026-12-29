# Plan: Customer web chat

- Spec: specs/07-web-chat/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Build a plain HTML, CSS and JavaScript single-page chat in `web/` and serve it from the existing FastAPI backend at `/`, with assets under `/web/`. Use the existing login, logout, chat and tickets endpoints with relative `/api/...` requests only, so the page is same-origin and needs no new packages, no frontend framework and no API keys.

Keep the session token and conversation only in browser memory; never use cookies, `localStorage`, `sessionStorage` or the URL for the token. Render all user, assistant, source and ticket text with safe DOM text nodes. "Talk to a person" sends the customer message `I want to talk to a person` through the normal chat endpoint, letting the existing handover detection create or reuse the `asked_for_human` ticket. Make the layout mobile-first so every screen works at 375 pixels wide without horizontal scrolling.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `web/index.html` | New | One page with meta viewport and separate login view, chat view and "My tickets" view. Contains the login form, conversation list, message input, Send, "Talk to a person", "My tickets", "New chat", "Log out", typing note, error/status regions. Loads only local `/web/styles.css` and `/web/app.js`; no CDNs, inline keys or external provider calls. |
| `web/styles.css` | New | Mobile-first responsive styles: single column, max-width readable layout, viewport width boxes, wrapping for long messages and names, wrapped header buttons, visible focus states and touch-friendly controls. No fixed widths wider than a phone screen. |
| `web/app.js` | New | Browser state and behaviour for W1 to W8: login/logout, chat send with pending state and `typing…`, per-message sources, ticket badge from the chat response, fresh "My tickets" fetch, "Talk to a person", "New chat", 401 handling, safe error display and text-only rendering. |
| `copilot/api.py` | Changed | Serve `web/index.html` at `GET /` and mount the `web/` assets at `/web` using FastAPI/Starlette response and static-file support. Keep the `create_app(...)` signature, existing API routes, CORS and response shapes unchanged. |
| `tests/test_web_chat.py` | New | Offline smoke tests for the served page/assets, required control markers, mobile viewport, relative-only backend requests and absence of secrets or external AI/vector endpoints. |
| `README.md` | Changed | Fill in the short project description/features and exact "How to run it" steps for starting the backend and opening the web chat, including the rebuild-index prerequisite, example login `C-101` / `4567`, and the test command. |
| `specs/07-web-chat/tasks.md` | Changed | Implementation tasks plus the manual browser checklist for W1 to W8; tick each item only after trying it in the browser. |

## 3. Data
Browser state lives only in memory for the open tab:

```json
{
  "token": "<session token kept only in memory>",
  "customer": {"customer_id": "C-101", "name": "Ayesha Siddiqui"},
  "chatId": "chat-1",
  "pending": false,
  "messages": [
    {
      "role": "user",
      "text": "What is the delivery fee?"
    },
    {
      "role": "assistant",
      "text": "The delivery fee is Rs 150 per order... From: Delivery times and fees › Delivery fee",
      "sources": ["Delivery times and fees › Delivery fee"],
      "ticket": null
    },
    {
      "role": "assistant",
      "text": "... Ticket T-0001 (open). Our team replies within 24 hours.",
      "sources": [],
      "ticket": {"ticket_id": "T-0001", "status": "open"}
    }
  ]
}
```

- Login response supplies `token`, `customer_id` and `name`; the page keeps them in memory only.
- Chat response supplies `chat_id`, `reply`, `sources` and `ticket`; each assistant message stores its own `sources` and `ticket` from that response.
- "My tickets" reads the backend's public ticket fields (`ticket_id`, `status`, `summary`, `order_id`, `staff_reply`) and renders only those; internal notes and chat summaries are never requested or displayed by the page.
- `chatId` is created per new chat and replaced when "New chat" is pressed, so old chat history is not reused.
- No new persisted storage is added; tickets, refunds and logs stay in the existing backend database.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `create_app(...)` in `copilot/api.py` | Existing arguments | FastAPI app with existing API plus `GET /` and `/web` static assets | W8 |
| Root page route in `copilot/api.py` | None | `FileResponse` for `web/index.html` resolved from the project root, not the process working directory | W8 |
| Static assets mount in `copilot/api.py` | Requests under `/web/...` | `styles.css` and `app.js` with correct content types | W8 |
| `apiRequest(path, options)` in `web/app.js` | Relative `/api/...` path and fetch options | Parsed JSON or throws a safe error; adds `Authorization: Bearer <token>` when logged in; on 401 clears state and shows login | W1, W7, W8 |
| `showView(view)` in `web/app.js` | `"login"`, `"chat"` or `"tickets"` | Shows only that view and hides the others | W1, W5 |
| `handleLogin(event)` in `web/app.js` | Login form submit | Calls `POST /api/login`; success stores token/customer in memory, starts a fresh chat and shows chat; failure stays on login and shows the backend detail `Wrong customer ID or digits.` | W1 |
| `generateChatId()` in `web/app.js` | None | A fresh chat ID for a login/new chat | W7 |
| `sendMessage(text)` in `web/app.js` | Customer message text | Ignores when pending or blank; appends user message, sets pending, disables Send and shows `typing…`, calls `POST /api/chat`, appends assistant message with its own `sources` and `ticket`, then clears pending/typing and re-enables controls; on error shows a safe message and re-enables controls | W2, W3, W4, W8 |
| `renderConversation()` in `web/app.js` | Current messages | Renders user/assistant messages in order, sources only under assistant messages that have a non-empty `sources` list, and a visible ticket number/status badge for any ticket on a response | W2, W3, W4 |
| `handleTalkToPerson()` in `web/app.js` | Click | Calls `sendMessage("I want to talk to a person")`; while pending ignores extra clicks; renders the returned ticket number/status and 24-hour reply | W6 |
| `handleNewChat()` in `web/app.js` | Click | Clears the visible conversation, sets a new `chatId`, and resets pending UI | W7 |
| `loadTickets()` in `web/app.js` | Click/refresh | Calls `GET /api/tickets` fresh; renders each ticket's number, status, summary/order if present and staff reply, or `No staff reply yet.`; shows `No tickets yet.` when empty | W5 |
| `handleLogout()` in `web/app.js` | Click | Calls `POST /api/logout` with the current token (best effort), clears token/customer/chat/messages from memory, returns to login, and ignores late responses from the old session | W7 |
| `createTicketBadge(ticket)` in `web/app.js` | `{"ticket_id", "status"}` or null | Text-only badge showing the exact ticket number and status returned by the backend | W4, W6 |
| `renderSources(sources)` in `web/app.js` | List of source strings | Under the reply only when non-empty; nothing when empty | W3 |

## 5. Screens
- **Login screen:** QuickBasket title, customer ID field, last 4 digits field (`inputmode="numeric"`, max 4 digits), Log in button, visible error region. No chat, order or ticket content is visible before login. On success it switches to the chat screen.
- **Chat screen:** header with customer name/ID and buttons "My tickets", "New chat" and "Log out". Conversation area shows user and assistant bubbles; each assistant bubble shows its sources underneath, and any ticket returned with the reply as a visible badge with number and status. Composer has message input and Send; while waiting, Send (and Talk to a person/New chat) are disabled and a `typing…` note appears. "Talk to a person" sits beside the composer or under it and triggers the handover message.
- **My tickets view:** header/back to chat control, list of the customer's own tickets with ticket number, status, summary/order ID if returned and staff reply. Empty state "No tickets yet."; safe error state if loading fails. Opening the view always loads a fresh list.
- **Logged-out/expired state:** any 401 returns to the login screen, removes old chat messages and tickets from view, and shows a short session message on login. A full page refresh while logged out always shows login because no token is saved.
- **Phone layout:** at 375px wide, one column, no horizontal scrolling; long replies and source names wrap; action buttons wrap onto another line instead of overflowing; message box remains readable and usable.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_W8a_page_served_without_secrets_or_external_calls` | W8-a: `GET /` and `/web/app.js`, `/web/styles.css` return 200; HTML includes W1-W7 controls; web files contain no API keys or service secrets and no direct AI/vector provider URLs; only relative `/api/...` calls | `tests/test_web_chat.py` |
| `test_W8b_page_has_mobile_viewport_and_responsive_rules` | W8-b smoke: HTML has `name="viewport"` and stylesheet has wrapping/mobile layout rules | `tests/test_web_chat.py` |
| `test_W1a_to_W7b_browser_checklist` | W1-a to W8-b in a real browser at desktop and 375px width, with backend running and real data `C-101` / `4567` / `QB-1001`; ticks each item in `specs/07-web-chat/tasks.md` while trying it | Manual checklist in `specs/07-web-chat/tasks.md` |
| Existing `tests/test_api.py` and `tests/test_tickets.py` | Backend login, chat, handover, ticket reply and tickets contracts stay unchanged while `/` and `/web` are added | `tests/test_api.py`, `tests/test_tickets.py` |

Automated tests remain offline with fakes and `tmp_path`, never call the real model or Qdrant, and never need `.env`. The browser checklist is run with the real local backend and is the minimum proof that each user action works in a browser.

## 7. Risks
- **Secret or provider call leaking into web files:** keep every key in backend `.env` only; smoke tests scan web files for secrets/external provider calls, and the page uses only relative `/api/...` URLs.
- **Token persisted across reload/logout:** store the token only in a JS variable; never write it to cookies, web storage or the URL; test refresh and back-button behaviour in the browser.
- **Unsafe rendering of replies:** render user, assistant, source and ticket text with `textContent`, never `innerHTML`, so prompt-style text or HTML in data cannot run.
- **Double send or race after logout/new chat:** guard with the pending flag, disable controls while waiting, and ignore late responses from an old session/chat generation.
- **Sources carried to the wrong answer:** store `sources` on each individual assistant message from that response; render only that message's list.
- **Old chat memory after "New chat":** generate a new chat ID each time and clear the in-memory messages before the next send.
- **Phone overflow:** use border-box sizing, constrained max-widths, wrapping text and flexible buttons; manually verify 375px wide with no horizontal scrollbar.
- **Assets not found when started from another folder:** resolve the `web/` folder from `copilot/api.py`'s project path rather than the current working directory.
- **Breaking existing API contract:** add page/static routes only; do not change `create_app(...)`, existing routes, CORS, fakes or response shapes; run the full pytest suite.
- **README still showing placeholders:** update it with exact runnable start commands and verify by following those commands in a fresh terminal.
