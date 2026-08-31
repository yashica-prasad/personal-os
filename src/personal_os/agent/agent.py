"""Generic tool-calling loop: chat with the model, execute requested tools
against the repository, feed results back, until the model answers in prose.
"""

from __future__ import annotations

from typing import Callable

from ..llm.base import ChatMessage, LLMProvider
from ..repository import Repository
from .tools import dispatch, tool_definitions

MAX_ITERATIONS = 12

# on_event(tool_name, arguments) — lets the CLI show live tool activity
EventCallback = Callable[[str, dict], None]


def run_agent(
    provider: LLMProvider,
    repo: Repository,
    system_prompt: str,
    user_message: str,
    tool_names: list[str] | None = None,
    max_iterations: int = MAX_ITERATIONS,
    on_event: EventCallback | None = None,
) -> str:
    messages = [
        ChatMessage(role="system", content=system_prompt),
        ChatMessage(role="user", content=user_message),
    ]
    tools = tool_definitions(tool_names)

    for _ in range(max_iterations):
        response = provider.chat(messages, tools=tools)
        if not response.tool_calls:
            return response.content
        messages.append(ChatMessage(role="assistant", content=response.content,
                                    tool_calls=response.tool_calls))
        for tc in response.tool_calls:
            if on_event:
                on_event(tc.name, tc.arguments)
            result = dispatch(repo, tc.name, tc.arguments)
            messages.append(ChatMessage(role="tool", content=result, tool_name=tc.name))

    return ("Reached the tool-use limit before finishing. "
            "Work done so far has been saved.")
