import pytest
from fastapi.testclient import TestClient
from mcp import Client

from mcp_server.server import create_server
from mock_services.app import create_app


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / "test.sqlite3")


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def inject_fault(client: TestClient, fault: str) -> None:
    response = client.put("/mock/fault", json={"fault": fault})
    assert response.status_code == 200
    assert response.json() == {"fault": fault}


def create_order(client: TestClient, order_id: str = "order-1"):
    return client.post(
        "/shop/orders",
        json={"order_id": order_id, "customer_id": "customer-1", "amount_cents": 2500},
    )


def test_normal_order_is_delivered_and_persisted(client: TestClient) -> None:
    response = create_order(client)

    assert response.status_code == 201
    delivery = response.json()["deliveries"][0]
    assert delivery["status_code"] == 200
    assert delivery["outcome"] == "order accepted"
    assert len(client.get("/shop/deliveries").json()) == 1
    assert len(client.get("/billing/orders").json()) == 1


@pytest.mark.parametrize(
    ("fault", "expected_status", "expected_text"),
    [
        ("expired_token", 401, "expired authorization"),
        ("renamed_field", 422, "customer_ref"),
        ("rate_limit", 429, "rate limit"),
        ("timeout", 504, "timed out"),
    ],
)
def test_injected_delivery_fault_is_logged(
    client: TestClient, fault: str, expected_status: int, expected_text: str
) -> None:
    inject_fault(client, fault)

    response = create_order(client, f"order-{fault}")
    delivery = response.json()["deliveries"][0]

    assert response.status_code == 201
    assert delivery["status_code"] == expected_status
    assert expected_text in delivery["outcome"]
    assert client.get("/billing/orders").json() == []
    assert len(client.get("/shop/deliveries").json()) == 1


def test_duplicate_delivery_records_both_attempts_but_accepts_once(
    client: TestClient,
) -> None:
    inject_fault(client, "duplicate_delivery")

    response = create_order(client, "order-duplicate")
    deliveries = response.json()["deliveries"]
    accepted_orders = client.get("/billing/orders").json()

    assert [delivery["status_code"] for delivery in deliveries] == [200, 200]
    assert deliveries[0]["event_id"] == deliveries[1]["event_id"]
    assert deliveries[1]["outcome"].startswith("duplicate delivery ignored")
    assert len(client.get("/shop/deliveries").json()) == 2
    assert len(accepted_orders) == 1
    assert accepted_orders[0]["order_id"] == "order-duplicate"


def test_order_validation_rejects_invalid_amount(client: TestClient) -> None:
    response = client.post(
        "/shop/orders",
        json={"order_id": "order-invalid", "customer_id": "customer-1", "amount_cents": 0},
    )

    assert response.status_code == 422
    assert client.get("/shop/deliveries").json() == []


@pytest.mark.anyio
async def test_mcp_exposes_only_read_only_investigation_tools(app, client: TestClient) -> None:
    inject_fault(client, "rate_limit")
    create_order(client, "order-mcp")
    server = create_server(app.state.store)

    async with Client(server, raise_exceptions=True) as mcp_client:
        tools = await mcp_client.list_tools()
        tool_names = {tool.name for tool in tools.tools}

        assert tool_names == {"get_failed_deliveries", "get_payload", "get_api_spec"}
        assert all(tool.annotations.read_only_hint for tool in tools.tools)

        failures = await mcp_client.call_tool("get_failed_deliveries", {})
        failed_delivery = failures.structured_content["result"][0]
        assert failed_delivery["order_id"] == "order-mcp"
        assert failed_delivery["status_code"] == 429

        payload_result = await mcp_client.call_tool(
            "get_payload", {"event_id": failed_delivery["event_id"]}
        )
        assert payload_result.structured_content["found"] is True
        assert payload_result.structured_content["payload"]["order_id"] == "order-mcp"

        api_spec = await mcp_client.call_tool("get_api_spec", {})
        assert api_spec.structured_content["required_fields"]["customer_id"] == "string"

    assert len(client.get("/shop/deliveries").json()) == 1
    assert client.get("/billing/orders").json() == []
