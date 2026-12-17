import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query

from mock_services.models import FaultRequest, OrderRequest
from mock_services.services import BillingService, ShopService
from mock_services.storage import SQLiteStore


def create_app(database_path: str | Path | None = None) -> FastAPI:
    path = database_path or os.environ.get("INTEGRATION_AGENT_DB", "integration_agent.sqlite3")
    store = SQLiteStore(path)
    billing = BillingService(store)
    shop = ShopService(store, billing)

    app = FastAPI(title="Integration Incident Agent - Mock Services", version="0.1.0")
    app.state.store = store
    app.state.shop = shop

    @app.post("/shop/orders", status_code=201)
    def create_order(order: OrderRequest) -> dict[str, Any]:
        return shop.create_order(order.order_id, order.customer_id, order.amount_cents)

    @app.get("/shop/deliveries")
    def list_deliveries(order_id: str | None = Query(default=None)) -> list[dict[str, Any]]:
        return store.list_attempts(order_id)

    @app.get("/billing/orders")
    def list_billing_orders() -> list[dict[str, Any]]:
        return store.list_orders()

    @app.get("/mock/fault")
    def get_fault() -> dict[str, str]:
        return {"fault": shop.fault.value}

    @app.put("/mock/fault")
    def set_fault(request: FaultRequest) -> dict[str, str]:
        shop.set_fault(request.fault)
        return {"fault": shop.fault.value}

    return app


app = create_app()
