"""Ollama implementation of the LLMProvider protocol."""

from __future__ import annotations

import ollama

from ..config import Settings
from .base import ChatMessage, ChatResponse, ModelT, ToolCall


class OllamaProvider:
    def __init__(self, model: str, host: str | None = None,
                 think: bool = False, num_ctx: int = 16384):
        self.model = model
        self.think = think
        self.num_ctx = num_ctx
        self.client = ollama.Client(host=host)

    @classmethod
    def from_settings(cls, settings: Settings) -> "OllamaProvider":
        return cls(model=settings.model, host=settings.ollama_host,
                   think=settings.think, num_ctx=settings.num_ctx)

    def _to_ollama(self, messages: list[ChatMessage]) -> list[dict]:
        out = []
        for m in messages:
            msg: dict = {"role": m.role, "content": m.content}
            if m.tool_calls:
                msg["tool_calls"] = [
                    {"function": {"name": tc.name, "arguments": tc.arguments}}
                    for tc in m.tool_calls
                ]
            if m.role == "tool" and m.tool_name:
                msg["tool_name"] = m.tool_name
            out.append(msg)
        return out

    def chat(self, messages: list[ChatMessage],
             tools: list[dict] | None = None) -> ChatResponse:
        response = self.client.chat(
            model=self.model,
            messages=self._to_ollama(messages),
            tools=tools or None,
            think=self.think,
            options={"num_ctx": self.num_ctx},
        )
        message = response.message
        tool_calls = [
            ToolCall(name=tc.function.name, arguments=dict(tc.function.arguments or {}))
            for tc in (message.tool_calls or [])
        ]
        # `thinking` (qwen3) is intentionally dropped; only final content is used.
        return ChatResponse(content=message.content or "", tool_calls=tool_calls)

    def structured(self, messages: list[ChatMessage], schema: type[ModelT]) -> ModelT:
        response = self.client.chat(
            model=self.model,
            messages=self._to_ollama(messages),
            format=schema.model_json_schema(),
            think=self.think,
            options={"num_ctx": self.num_ctx},
        )
        return schema.model_validate_json(response.message.content or "{}")
