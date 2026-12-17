from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Fault(StrEnum):
    NONE = "none"
    EXPIRED_TOKEN = "expired_token"
    RENAMED_FIELD = "renamed_field"
    RATE_LIMIT = "rate_limit"
    TIMEOUT = "timeout"
    DUPLICATE_DELIVERY = "duplicate_delivery"


class OrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(min_length=1, max_length=100)
    customer_id: str = Field(min_length=1, max_length=100)
    amount_cents: int = Field(gt=0)


class FaultRequest(BaseModel):
    fault: Fault


class DeliveryAttempt(BaseModel):
    event_id: str
    order_id: str
    attempt: int
    status_code: int
    outcome: str
    created_at: str


class OrderAccepted(BaseModel):
    order_id: str
    customer_id: str
    amount_cents: int
    accepted_at: str
