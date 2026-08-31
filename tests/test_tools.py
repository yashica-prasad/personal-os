from __future__ import annotations

import json

from personal_os.agent.tools import TOOLS, dispatch, tool_definitions


def test_registry_exposes_expected_tools():
    expected = {
        "search_projects", "get_project", "create_project", "update_project",
        "append_project_timeline", "link_projects", "search_resources",
        "get_resource", "add_resource", "update_resource",
        "recommend_resources", "link_resource_to_project",
    }
    assert expected == set(TOOLS)


def test_tool_definitions_shape_and_subset():
    defs = tool_definitions()
    assert all(d["type"] == "function" for d in defs)
    subset = tool_definitions(["search_resources", "get_resource"])
    assert [d["function"]["name"] for d in subset] == ["search_resources", "get_resource"]


def test_create_then_search_and_get_project(repo):
    out = json.loads(dispatch(repo, "create_project", {
        "title": "eBPF Deep Dive", "kind": "learning",
        "topics": ["ebpf", "networking"],
    }))
    assert out["kind"] == "learning"
    hits = json.loads(dispatch(repo, "search_projects", {"query": "ebpf"}))
    assert hits["count"] == 1
    detail = json.loads(dispatch(repo, "get_project", {"project": "eBPF Deep Dive"}))
    assert detail["timeline"][0]["type"] == "created"


def test_update_project_and_timeline_by_title(repo):
    dispatch(repo, "create_project", {"title": "Substack"})
    out = json.loads(dispatch(repo, "update_project", {
        "project": "Substack", "add_ideas": ["promotion plan"], "priority": "high",
    }))
    assert out["priority"] == "high"
    out = json.loads(dispatch(repo, "append_project_timeline", {
        "project": "Substack", "entry_type": "concept_discovered",
        "text": "Found a study on newsletter growth",
    }))
    assert out["ok"] is True
    detail = json.loads(dispatch(repo, "get_project", {"project": "Substack"}))
    # add_ideas auto-logged direction_added; explicit append added the discovery
    assert [e["type"] for e in detail["timeline"]] == [
        "created", "direction_added", "concept_discovered"]


def test_link_projects_by_title(repo):
    dispatch(repo, "create_project", {"title": "Game A"})
    dispatch(repo, "create_project", {"title": "Game B"})
    out = json.loads(dispatch(repo, "link_projects", {
        "project": "Game B", "related_project": "Game A", "relation": "depends_on",
    }))
    assert out["ok"] is True
    detail = json.loads(dispatch(repo, "get_project", {"project": "Game B"}))
    assert detail["related_projects"][0]["relation"] == "depends_on"


def test_resource_tools_roundtrip(repo):
    json.loads(dispatch(repo, "add_resource", {
        "url": "https://x.test/ebpf", "title": "eBPF networking",
        "resource_type": "article", "topics": ["ebpf"],
    }))
    recs = json.loads(dispatch(repo, "recommend_resources", {"query": "ebpf"}))
    assert recs["count"] == 1
    out = json.loads(dispatch(repo, "update_resource", {
        "resource": "https://x.test/ebpf", "reading_status": "read",
    }))
    assert out["reading_status"] == "read"
    # everything is read now: recommend falls back past the unread filter
    recs = json.loads(dispatch(repo, "recommend_resources", {"query": "ebpf"}))
    assert recs["count"] == 1


def test_link_resource_to_project(repo):
    dispatch(repo, "create_project", {"title": "FPGA Exchange Simulator"})
    dispatch(repo, "add_resource", {"url": "https://x.test/p", "title": "HW matching engines"})
    out = json.loads(dispatch(repo, "link_resource_to_project", {
        "project": "FPGA Exchange Simulator", "resource": "https://x.test/p",
    }))
    assert out["ok"] is True


def test_unknown_tool_returns_error_string(repo):
    out = json.loads(dispatch(repo, "drop_database", {}))
    assert "Unknown tool" in out["error"]


def test_invalid_args_return_error_not_exception(repo):
    out = json.loads(dispatch(repo, "create_project", {"kind": "project"}))  # missing title
    assert "Invalid arguments" in out["error"]
    out = json.loads(dispatch(repo, "create_project", {"title": "X", "kind": "bogus"}))
    assert "Invalid arguments" in out["error"]


def test_handler_valueerror_returned_to_agent(repo):
    out = json.loads(dispatch(repo, "get_project", {"project": "does-not-exist"}))
    assert "No project found" in out["error"]
    # session still usable afterwards
    out = json.loads(dispatch(repo, "create_project", {"title": "After error"}))
    assert out["title"] == "After error"
