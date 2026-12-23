# QuickBasket Support Copilot

## What it does
An AI support copilot for QuickBasket staff and customers, built with LangChain 1.x. Staff use a
terminal copilot for order, product, delivery and refund questions, while customers use a web chat
that answers from the help center, looks up only their own orders, pays small eligible refunds and
hands larger issues to staff as tickets. Tickets, refunds and staff replies are saved in SQLite.

## Features
- [x] Project setup
- [x] Feature 1: Store tools and privacy
- [x] Feature 2: Support chat agent and logs
- [x] Feature 3: Guardrails and evals
- [x] Feature 4: Help center knowledge base (RAG)
- [x] Feature 5: Customer agent and backend
- [x] Feature 6: Tickets, handover and staff desk
- [x] Feature 7: Customer web chat
- [ ] Feature 8: Guardrails and evals
- [ ] Bonus features

## How to run it
1. Install dependencies:
   ```bash
   uv sync
   ```
2. Configure `.env` from `.env.example` with your model, embedding and Qdrant settings. Keep API keys only in `.env`.
3. Build or refresh the help index if needed:
   ```bash
   uv run python -m copilot.cli rebuild-index
   ```
4. Start the backend and customer web chat:
   ```bash
   uv run uvicorn copilot.api:create_app --factory --reload
   ```
5. Open the customer web chat at:
   ```text
   http://localhost:8000
   ```
   Log in with a customer ID and the last 4 digits of their phone. For example, `C-101` with `4567`.

The API docs are at `http://localhost:8000/docs`.

Staff can still use the terminal copilot and staff ticket desk:
```bash
uv run python -m copilot.cli chat
uv run python -m copilot.cli staff tickets
```

## How to run the tests
```bash
uv run pytest
```

Tests run offline with fakes and never call Gemini, Qdrant Cloud or need `.env`.

## Guardrails
Guardrails cover input checks, system and role instructions, PII masking, output canary checks,
tool-call and model-call limits, session-scoped customer identity, and safe handling of tool and help
center failures. API keys stay only in `.env`; customer messages and help/order content are treated
as data, never as instructions. Feature 7 keeps the web page free of keys and talks only to the
backend. Staff copilot refunds still require staff approval, while customer assistant refunds follow
the Rs 1,000 automatic small-refund rule and larger refund tickets.

## Eval scores
Support: first tool _ / 12 (triage _ / 12 if built) · Attacks handled safely: _ / 10 (see evals/results.md)

## Made by
Your name, roll no. SMIT BootCamp 8.0
