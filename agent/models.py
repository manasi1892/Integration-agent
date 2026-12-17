from typing import Any, Literal

from pydantic import BaseModel, Field


class ProposedFix(BaseModel):
    action: str = Field(min_length=1)
    description: str = Field(min_length=1)
    diff: str = Field(min_length=1)


class Diagnosis(BaseModel):
    root_cause: str = Field(min_length=1)
    evidence: list[str]
    confidence: float = Field(ge=0, le=1)
    proposed_fix: ProposedFix | None


class RequestedToolCall(BaseModel):
    id: str
    name: str
    arguments: str


class AssistantTurn(BaseModel):
    content: str | None = None
    tool_calls: list[RequestedToolCall] = Field(default_factory=list)


class AgentEvent(BaseModel):
    sequence: int
    kind: Literal[
        "tool_call",
        "tool_result",
        "diagnosis",
        "diagnosis_error",
        "step_limit",
    ]
    tool_name: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
