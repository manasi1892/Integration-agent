from typing import Any
from uuid import uuid4

from mock_services.models import Fault
from mock_services.storage import SQLiteStore


class BillingService:
    def __init__(self, store: SQLiteStore) -> None:
        self.store = store

    def receive(self, payload: dict[str, Any], fault: Fault, attempt: int) -> dict[str, Any]:
        if fault == Fault.EXPIRED_TOKEN:
            status_code, outcome = 401, "billing rejected expired authorization"
        elif fault == Fault.RENAMED_FIELD:
            status_code, outcome = 422, "billing requires customer_ref; received customer_id"
        elif fault == Fault.RATE_LIMIT:
            status_code, outcome = 429, "billing rate limit exceeded"
        elif fault == Fault.TIMEOUT:
            status_code, outcome = 504, "billing webhook timed out"
        else:
            accepted, outcome = self.store.accept_order(payload)
            status_code = 200
            if not accepted:
                outcome = "duplicate delivery ignored; " + outcome

        return self.store.record_attempt(payload, attempt, status_code, outcome)


class ShopService:
    def __init__(self, store: SQLiteStore, billing: BillingService) -> None:
        self.store = store
        self.billing = billing
        self.fault = Fault.NONE

    def set_fault(self, fault: Fault) -> None:
        self.fault = fault

    def create_order(
        self, order_id: str, customer_id: str, amount_cents: int
    ) -> dict[str, Any]:
        payload = {
            "event_id": str(uuid4()),
            "order_id": order_id,
            "customer_id": customer_id,
            "amount_cents": amount_cents,
        }
        delivery_count = 2 if self.fault == Fault.DUPLICATE_DELIVERY else 1
        attempts = [
            self.billing.receive(payload, self.fault, attempt)
            for attempt in range(1, delivery_count + 1)
        ]
        return {"event_id": payload["event_id"], "order": payload, "deliveries": attempts}
