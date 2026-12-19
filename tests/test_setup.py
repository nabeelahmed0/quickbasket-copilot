"""Setup tests (TECH-REQUIREMENTS S7): data loads, the fake model works in an
agent, and the settings come from the environment. Never touches the network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain.agents import create_agent
from langchain_core.tools import tool

from copilot import config
from copilot.config import ModelConfigError, get_model, store_today
from tests.fakes import FakeChatModel

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make sure a real .env on this laptop cannot leak into a test."""
    monkeypatch.setattr(config, "load_dotenv", lambda *args, **kwargs: None)


def test_setup_data_files_load_25_orders_and_20_products() -> None:
    orders = json.loads(DATA.joinpath("orders.json").read_text(encoding="utf-8"))
    products = json.loads(DATA.joinpath("products.json").read_text(encoding="utf-8"))
    policies = DATA.joinpath("policies.md").read_text(encoding="utf-8")

    assert len(orders) == 25
    assert len(products) == 20
    assert orders[0]["order_id"] == "QB-1001"
    assert {"sku", "name", "category", "price", "in_stock"} <= set(products[0])
    assert "QuickBasket" in policies and "Refunds" in policies


def test_setup_fake_model_works_inside_an_agent_that_calls_one_tool() -> None:
    @tool
    def ping() -> str:
        """Answer with pong. Use it only for this setup test."""
        return "pong"

    model = FakeChatModel(
        replies=[{"tool": "ping", "args": {}}, "the answer is pong"]
    )
    agent = create_agent(model=model, tools=[ping])

    result = agent.invoke({"messages": [{"role": "user", "content": "ping please"}]})

    contents = [str(getattr(m, "content", "")) for m in result["messages"]]
    # the tool really ran: its result is in the chat history
    assert any("pong" == c for c in contents)
    assert "the answer is pong" in contents
    # the model was called twice: once for the tool call, once for the answer
    assert model.call_count == 2


def test_setup_settings_are_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    _no_dotenv(monkeypatch)
    monkeypatch.setenv("STORE_TODAY", "2026-12-21")
    monkeypatch.setenv("MODEL", "google_genai:gemini-3.1-flash-lite")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-a-real-one")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "12")

    assert store_today() == "2026-12-21"

    model = get_model()
    assert "gemini-3.1-flash-lite" in str(model.model)
    assert model.temperature is None  # S4: never set the temperature
    assert model.max_retries >= 1
    assert model.rate_limiter is not None
    assert model.rate_limiter.requests_per_second == pytest.approx(12 / 60)


def test_setup_missing_key_stops_with_a_clear_message(monkeypatch: pytest.MonkeyPatch) -> None:
    _no_dotenv(monkeypatch)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("MODEL", "google_genai:gemini-3.1-flash-lite")

    with pytest.raises(ModelConfigError) as excinfo:
        get_model()

    assert "GOOGLE_API_KEY" in str(excinfo.value)
    assert "aistudio.google.com" in str(excinfo.value)


def test_setup_missing_model_name_stops_with_a_clear_message(monkeypatch: pytest.MonkeyPatch) -> None:
    _no_dotenv(monkeypatch)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-a-real-one")
    monkeypatch.delenv("MODEL", raising=False)

    with pytest.raises(ModelConfigError) as excinfo:
        get_model()

    assert "MODEL" in str(excinfo.value)
