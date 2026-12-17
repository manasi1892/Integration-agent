import os
from typing import Any, Protocol

from openai import AsyncOpenAI

from agent.models import AssistantTurn, RequestedToolCall


class LLMProvider(Protocol):
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> AssistantTurn: ...


class OpenAICompatibleLLM:
    def __init__(self, base_url: str, model: str, api_key: str) -> None:
        self.model = model
        self.client = AsyncOpenAI(base_url=base_url, api_key=api_key)

    @classmethod
    def from_env(cls) -> "OpenAICompatibleLLM":
        settings = {
            "LLM_BASE_URL": os.environ.get("LLM_BASE_URL"),
            "LLM_MODEL": os.environ.get("LLM_MODEL"),
            "LLM_API_KEY": os.environ.get("LLM_API_KEY"),
        }
        missing = [name for name, value in settings.items() if not value]
        if missing:
            raise ValueError(f"Missing required LLM environment variables: {', '.join(missing)}")
        return cls(
            base_url=settings["LLM_BASE_URL"] or "",
            model=settings["LLM_MODEL"] or "",
            api_key=settings["LLM_API_KEY"] or "",
        )

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> AssistantTurn:
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )
        message = response.choices[0].message
        return AssistantTurn(
            content=message.content,
            tool_calls=[
                RequestedToolCall(
                    id=tool_call.id,
                    name=tool_call.function.name,
                    arguments=tool_call.function.arguments,
                )
                for tool_call in message.tool_calls or []
            ],
        )

    async def close(self) -> None:
        await self.client.close()
