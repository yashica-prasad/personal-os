from __future__ import annotations

from personal_os.agent.agent import run_agent
from personal_os.llm.base import ChatResponse, ToolCall


def test_search_before_create_flow(repo, fake_provider_cls):
    provider = fake_provider_cls([
        ChatResponse("", [ToolCall("search_projects", {"query": "fpga order book"})]),
        ChatResponse("", [ToolCall("create_project", {
            "title": "FPGA Order Book", "kind": "project", "topics": ["fpga"]})]),
        ChatResponse("Created FPGA Order Book for you.", []),
    ])
    events = []
    reply = run_agent(provider, repo, "system prompt", "brain dump text",
                      on_event=lambda name, args: events.append(name))
    assert reply == "Created FPGA Order Book for you."
    assert events == ["search_projects", "create_project"]
    assert repo.get_project("FPGA Order Book") is not None


def test_tool_results_are_fed_back_to_model(repo, fake_provider_cls):
    repo.create_project("Existing FPGA Project", topics=["fpga"])
    provider = fake_provider_cls([
        ChatResponse("", [ToolCall("search_projects", {"query": "fpga"})]),
        ChatResponse("Found it.", []),
    ])
    run_agent(provider, repo, "sys", "user")
    # second chat call must include the tool result message
    second_call = provider.chat_calls[1]
    tool_messages = [m for m in second_call if m.role == "tool"]
    assert len(tool_messages) == 1
    assert tool_messages[0].tool_name == "search_projects"
    assert "Existing FPGA Project" in tool_messages[0].content


def test_error_result_lets_agent_recover(repo, fake_provider_cls):
    provider = fake_provider_cls([
        ChatResponse("", [ToolCall("get_project", {"project": "missing"})]),
        ChatResponse("That project does not exist.", []),
    ])
    reply = run_agent(provider, repo, "sys", "user")
    assert reply == "That project does not exist."
    error_msg = [m for m in provider.chat_calls[1] if m.role == "tool"][0]
    assert "No project found" in error_msg.content


def test_max_iterations_guard(repo, fake_provider_cls):
    looping = [ChatResponse("", [ToolCall("search_projects", {"query": "x"})])
               for _ in range(20)]
    provider = fake_provider_cls(looping)
    reply = run_agent(provider, repo, "sys", "user", max_iterations=3)
    assert "tool-use limit" in reply
    assert len(provider.chat_calls) == 3


def test_reading_tool_subset_excludes_writes(repo, fake_provider_cls):
    from personal_os.agent.prompts import READING_TOOLS
    provider = fake_provider_cls([ChatResponse("Nothing to read.", [])])
    run_agent(provider, repo, "sys", "user", tool_names=READING_TOOLS)
    # inspect the tools that would have been sent — only the reading subset
    from personal_os.agent.tools import tool_definitions
    names = [d["function"]["name"] for d in tool_definitions(READING_TOOLS)]
    assert "create_project" not in names
    assert "search_resources" in names
