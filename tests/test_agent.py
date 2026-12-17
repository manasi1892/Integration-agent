import json
from typing import Any

import pytest

from agent.loop import InvestigationAgent
from agent.models import AssistantTurn, RequestedToolCall
from mcp_server.server import create_server
from mock_services.storage import SQLiteStore


class FakeLLM:
    def __init__(self, turns: list[AssistantTurn]) -> None:
        self.turns = turns
        self.requests: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> AssistantTurn:
        self.requests.append((messages.copy(), tools.copy()))
        return self.turns.pop(0)


def make_tool_call(call_id: str, name: str, arguments: dict[str, Any]) -> RequestedToolCall:
    return RequestedToolCall(
        id=call_id,
        name=name,
        arguments=json.dumps(arguments),
    )


@pytest.fixture
def investigation_store(tmp_path) -> SQLiteStore:
    store = SQLiteStore(tmp_path / "agent.sqlite3")
    payload = {
        "event_id": "event-agent-test",
        "order_id": "order-agent-test",
        "customer_id": "customer-1",
        "amount_cents": 2500,
    }
    store.record_attempt(
        payload,
        attempt=1,
        status_code=429,
        outcome="billing rate limit exceeded",
    )
    return store


@pytest.fixture
def diagnosis_turn() -> AssistantTurn:
    return AssistantTurn(
        content=json.dumps(
            {
                "root_cause": "Billing rate-limited the webhook.",
                "evidence": ["The delivery attempt returned HTTP 429."],
                "confidence": 0.94,
                "proposed_fix": {
                    "action": "retry_with_backoff",
                    "description": "Retry after a short delay.",
                    "diff": "Add bounded backoff before the next delivery attempt.",
                },
            }
        )
    )


@pytest.mark.anyio
async def test_agent_calls_mcp_tools_and_returns_structured_diagnosis(
    investigation_store: SQLiteStore,
    diagnosis_turn: AssistantTurn,
) -> None:
    llm = FakeLLM(
        [
            AssistantTurn(
                tool_calls=[
                    make_tool_call("call-1", "get_failed_deliveries", {"limit": 10})
                ]
            ),
            AssistantTurn(
                tool_calls=[
                    make_tool_call(
                        "call-2", "get_payload", {"event_id": "event-agent-test"}
                    ),
                    make_tool_call("call-3", "get_api_spec", {}),
                ]
            ),
            diagnosis_turn,
        ]
    )
    agent = InvestigationAgent(llm, create_server(investigation_store), max_steps=4)

    events = [event async for event in agent.investigate("event-agent-test")]
    diagnosis = events[-1]

    assert diagnosis.kind == "diagnosis"
    assert diagnosis.data["root_cause"] == "Billing rate-limited the webhook."
    assert diagnosis.data["confidence"] == 0.94
    assert diagnosis.data["proposed_fix"]["action"] == "retry_with_backoff"
    assert [event.kind for event in events].count("tool_call") == 3
    assert any(
        '"status_code": 429' in str(message["content"])
        for message in llm.requests[-1][0]
    )
    assert len(investigation_store.list_attempts()) == 1
    assert investigation_store.list_orders() == []


@pytest.mark.anyio
async def test_agent_stops_at_configured_tool_call_limit(
    investigation_store: SQLiteStore,
) -> None:
    llm = FakeLLM(
        [
            AssistantTurn(
                tool_calls=[
                    make_tool_call("call-1", "get_failed_deliveries", {"limit": 10})
                ]
            ),
            AssistantTurn(
                tool_calls=[
                    make_tool_call("call-2", "get_failed_deliveries", {"limit": 10})
                ]
            ),
        ]
    )
    agent = InvestigationAgent(llm, create_server(investigation_store), max_steps=1)

    events = [event async for event in agent.investigate("event-agent-test")]

    assert events[-1].kind == "step_limit"
    assert events[-1].data["diagnosis"]["confidence"] == 0
    assert [event.kind for event in events].count("tool_call") == 1
    assert len(investigation_store.list_attempts()) == 1


def test_llm_client_requires_environment_configuration(monkeypatch) -> None:
    from agent.llm import OpenAICompatibleLLM

    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    with pytest.raises(ValueError, match="LLM_BASE_URL, LLM_MODEL, LLM_API_KEY"):
        OpenAICompatibleLLM.from_env()
