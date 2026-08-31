"""Provider-agnostic chat types and the LLMProvider protocol.

The agent depends only on this module, so a new backend (OpenAI-compatible,
llama.cpp, ...) only needs to implement `chat` and `structured`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

ModelT = TypeVar("ModelT", bound=BaseModel)


@dataclass
class ToolCall:
    name: str
    arguments: dict


@dataclass
class ChatMessage:
    role: str  # system | user | assistant | tool
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_name: str | None = None  # set on role="tool" messages


@dataclass
class ChatResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)


@runtime_checkable
class LLMProvider(Protocol):
    def chat(self, messages: list[ChatMessage],
             tools: list[dict] | None = None) -> ChatResponse: ...

    def structured(self, messages: list[ChatMessage],
                   schema: type[ModelT]) -> ModelT: ...
