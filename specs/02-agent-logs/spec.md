# Spec: Support chat agent and logs

- Feature: 02 Support chat agent and logs
- Status: Checked

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
Staff must be able to chat with the copilot in the terminal and trust what it says: it looks up
every order fact with a tool, remembers the current chat, follows the store policies, and never
crashes when something breaks. Everything that happens is written to one log file that a person
can read and a program can count, with no customer personal data in it - so we can see what
happened in a chat, spot trouble later, and count refunds.

## 2. User stories
- As a support agent, I want to ask "where is my order QB-1005?" in plain words and get the real answer, so that I do not open the admin system for every question.
- As a support agent, I want the copilot to remember what we already said in this chat, so that "and what was in it?" makes sense.
- As a support agent, I want to see which tool it is using while it works, so that I can tell it is looking something up and not guessing.
- As a support agent, I want a broken tool to produce a polite apology and an offer of a ticket instead of a crash, so that the chat keeps going.
- As the owner, I want one log file with one line per event and no personal data in it, so that I can review a chat and count refunds without leaking customer details.

## 3. Rules
- R24: The copilot has exactly these 5 tools: get_order (looks up an order), find_products (searches products), check_refund (says if an item can be refunded and how much), issue_refund (pays a refund for one item line, needs staff approval) and create_ticket (creates a ticket for the staff). The tool names and their inputs never change.
- R25: Its instructions contain our policies (data/policies.md) and how to behave: use a tool for every order fact and never invent one; check a refund before promising it; reply in the customer's language (English, Urdu or Roman Urdu); talk only about QuickBasket; create a ticket when it cannot solve a problem.
- R26: It remembers earlier messages of the same chat. Different chats share nothing. Staff can start a new chat at any time.
- R27: Staff chat with it in the terminal. While it works it shows which tools it is using. The reply appears only after the whole run (so Feature 3 can check it first). Typing new starts a new chat; exit ends it.
- R28: If a tool breaks (an error), the copilot apologises, offers a ticket, and the chat continues. It never crashes.
- R29: The AI model is chosen in the settings, never written in the code. The API key is never in the code.
- L1: Everything goes into one log file, one line per event, in a format programs can read (JSON Lines).
- L2: Every line has the time, a level (INFO, WARNING or ERROR), the event name and the chat's ID.
- L3: The events are message_in and message_out (INFO), tool_call (INFO), approval (INFO), guardrail_blocked and prompt_leak_blocked (WARNING), chat_flagged (WARNING) and error (ERROR). Feature 2 produces message_in, message_out, tool_call and error; the other events arrive with Feature 3, in the same format.
- L4: Personal data is hidden in every line using the R5 labels. The API key is never logged. Message text is cut to at most 500 characters.
- L5: For each tool call we see the tool, its inputs, whether it worked and how long it took in milliseconds.
- L6: Staff decisions are logged: approve or reject, and the reason. (The pause for approval arrives with Feature 3; the log line exists and is tested here.)
- L7: A summary counts: messages_in, messages_out, tool_calls, tool_errors, blocked messages (both kinds), refunds_approved, refunds_rejected and errors.
- L8: Staff can see the summary, and the last few log lines in an easy-to-read form, from the terminal.

## 4. Acceptance criteria
- R24-a: Given the agent is built, when we list its tools, then they are exactly get_order, find_products, check_refund, issue_refund and create_ticket, in that order, and no sixth tool exists.
- R24-b: Given the inputs of the tools, when we check their names, then they are order_id; query; order_id + sku + reason; order_id + sku + reason; summary + category + priority + order_id (optional) - nothing else.
- R24-c: Given the fake model is scripted to call get_order with order_id "QB-1005", when the agent runs, then the real tool runs and the model receives the order text (the customer sees the lookup, not a guess).
- R24-d: Given the five tools, when we read them, then only issue_refund is marked as needing staff approval (the pause itself is Feature 3, rule G8).
- R25-a: Given the agent's instructions, when we read them, then the whole text of data/policies.md is in them (delivery, refunds, support hours).
- R25-b: Given the instructions, when we read them, then they contain: use tools for every order fact and never invent one, check a refund before promising it, reply in the customer's language (English, Urdu, Roman Urdu), talk only about QuickBasket, create a ticket when it cannot solve a problem.
- R25-c: Given the store's "today" date, when the instructions are built, then today's date is in them, so the model knows what day it is.
- R26-a: Given one chat (one thread), when a second message is sent, then the model sees the first message too (the reply can use "QB-1005" mentioned earlier).
- R26-b: Given a different thread, when the same message is sent, then nothing from the first chat is in the model's messages.
- R26-c: Given staff type new, when the next message is sent, then it goes to a fresh thread with empty memory.
- R27-a: Given a chat where the model calls a tool, when the agent runs, then the staff see a line naming the tool (for example using get_order) before the reply.
- R27-b: Given the run finished, when the reply is shown, then it is printed once, at the end, and never streamed word by word (Feature 3 checks it before this point).
- R27-c: Given staff type exit, then the chat ends without an error; given an unknown command, then the chat says what it accepts and continues.
- R28-a: Given a tool that raises an exception, when the agent runs, then the customer gets a polite apology that offers a ticket, the chat accepts the next message normally, and the process does not crash.
- R29-a: Given every file of our code, when we search them, then only the one place allowed by the technical contract creates a model, and no file contains the API key or a hard-coded model name.
- L1-a: Given any event, when we read the log file, then every line is one complete JSON object on its own line (JSON Lines).
- L2-a: Given a line from a chat, when we read it, then it has time (ISO format like 2026-12-21T14:05:09), level, event and thread_id.
- L3-a: Given a normal chat with one message and one tool call, when we read the file, then it contains message_in, tool_call and message_out in that order, each on its own line.
- L4-a: Given a customer message containing 0300-1234567, when it is logged, then the line contains [PHONE] and never the number (same for CNIC, email and card).
- L4-b: Given a message longer than 500 characters, when it is logged, then the text field is at most 500 characters long.
- L4-c: Given the log file after any run, when we search it for the API key, then nothing is found; the key is never written.
- L5-a: Given a tool call, when we read its line, then it has tool, args (masked), ok (true or false) and ms (a number, the time the call took).
- L5-b: Given a tool that failed, when we read its line, then ok is false and there is an error field saying what broke.
- L6-a: Given a logged staff decision, when we read the line, then it has tool, decision (approve or reject) and reason.
- L7-a: Given a log file with 2 message_in, 2 message_out, 3 tool_calls (one with ok false), 1 guardrail_blocked, 1 prompt_leak_blocked, 1 approval reject, 1 approval approve and 1 error line, when we summarize it, then messages_in 2, messages_out 2, tool_calls 3, tool_errors 1, blocked 2, refunds_approved 1, refunds_rejected 1, errors 1.
- L7-b: Given the log file does not exist, when we summarize it, then every count is 0.
- L8-a: Given staff run the logs command, when it prints, then it shows the summary numbers in words, not raw JSON.
- L8-b: Given staff run the logs command with a "last 20" option, when it prints, then it shows the last 20 lines in an easy-to-read form, and never the whole file if the file is longer.

## 5. Edge cases
- A tool raises an exception halfway through a chat: the reply is a polite apology and the next message still works.
- A message contains a phone number: the chat shows it to the model masked, and the log line shows it masked.
- A reply that would be longer than 500 characters: the log keeps the first 500 characters.
- The log folder does not exist yet: the first event creates it.
- The log file does not exist when the summary is asked for: all counts are zero.
- Two chats running one after another: their messages never mix, and each line carries its own thread_id.
- An empty message, or `new` as the very first input: the chat starts cleanly instead of failing.

## 6. Not included
- Guardrails G1 to G9, the blocked-message reply and the three-strikes ticket (Feature 3).
- Evals and the attack tests (Feature 3).
- The approval pause in the chat (G8, Feature 3) - only the log line for it exists here.
- Ticket triage, backend, frontend, tracing (bonuses).

## 7. Questions and client answers
| Question | Client's answer |
|---|---|
| Does the log keep the reply text in full? | No: like every message, it is masked and cut to 500 characters (L4). |
| Should a blocked message appear as message_out in Feature 2? | No blocked messages exist yet: guardrail_blocked and the blocked reply start in Feature 3 (G3), in the same format. |
| How many log lines does `logs` show without an option? | The summary only; the last lines need the "last 20" option (L7 and L8). |

## 8. Change log
- v1 (2026-12-19): first version
