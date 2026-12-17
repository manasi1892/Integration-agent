# Integration Incident Agent

Milestones 1 and 2 provide local mock Shop and Billing services, injectable delivery faults, SQLite delivery history, and a read-only stdio MCP server. The remaining system is specified in [`docs/SPEC.md`](docs/SPEC.md) and is intentionally not implemented yet.

## Requirements

- macOS or Linux
- `uv`
- Python 3.12 (uv can install it)

## Setup

From the repository root:

```sh
uv python install 3.12
uv sync --python 3.12 --extra dev
```

## Run

```sh
uv run --python 3.12 uvicorn mock_services.app:app --reload
```

The API is available at `http://127.0.0.1:8000`; interactive API docs are at `http://127.0.0.1:8000/docs`. SQLite data is written to `integration_agent.sqlite3` in the current directory. Set `INTEGRATION_AGENT_DB` to use another path.

## Run the MCP server

The MCP server exposes read-only tools for recent failed deliveries, a recorded payload, and the mock Billing API contract. It uses stdio, so an MCP host should launch it as a subprocess. Configure the host to run:

```sh
uv run --python 3.12 python -m mcp_server.server
```

Set `INTEGRATION_AGENT_DB` in the MCP host environment to the same database path used by the mock API. The MCP server does not expose fix, replay, or other mutation tools.

## Agent configuration

Milestone 3 adds the investigation loop as a Python component; the API endpoint that starts it arrives in milestone 4. To configure its OpenAI-compatible client, set `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` in the process environment. The agent tests use a fake LLM and do not require these values.

## Try a delivery

Create an order (normal delivery by default):

```sh
curl -X POST http://127.0.0.1:8000/shop/orders \
  -H 'Content-Type: application/json' \
  -d '{"order_id":"order-1001","customer_id":"customer-42","amount_cents":2599}'
```

Inject one fault at a time:

```sh
curl -X PUT http://127.0.0.1:8000/mock/fault \
  -H 'Content-Type: application/json' \
  -d '{"fault":"expired_token"}'
```

Supported fault names are `none`, `expired_token`, `renamed_field`, `rate_limit`, `timeout`, and `duplicate_delivery`. Create another order to observe that fault, then clear it with `{"fault":"none"}`. The timeout is simulated immediately as a `504` so tests and local runs do not wait. Duplicate delivery sends the same event twice; Billing accepts the order only once while recording both attempts.

Inspect recent deliveries and accepted Billing orders:

```sh
curl 'http://127.0.0.1:8000/shop/deliveries'
curl 'http://127.0.0.1:8000/billing/orders'
```

## Test and lint

```sh
uv run --python 3.12 pytest
uv run --python 3.12 ruff check .
```

Tests use the in-process FastAPI test client and require no API key, LLM, external service, or pre-existing database.
