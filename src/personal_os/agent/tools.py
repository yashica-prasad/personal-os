"""Tool registry: the only actions the LLM can take.

Each tool has a Pydantic argument schema and a handler that calls into the
Repository. `dispatch` never raises — errors come back as JSON strings the
agent can read and recover from.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from .. import schemas as s
from ..repository import Repository


@dataclass
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[[Repository, Any], Any]


TOOLS: dict[str, Tool] = {}


def _register(name: str, description: str, args_model: type[BaseModel]):
    def decorator(fn: Callable[[Repository, Any], Any]):
        TOOLS[name] = Tool(name, description, args_model, fn)
        return fn
    return decorator


def _resolve_project(repo: Repository, ref: str) -> Any:
    project = repo.get_project(ref)
    if project is None:
        raise ValueError(f"No project found matching '{ref}'. Use search_projects first.")
    return project


def _resolve_resource(repo: Repository, ref: str) -> Any:
    resource = repo.get_resource(ref)
    if resource is None:
        raise ValueError(f"No resource found matching '{ref}'. Use search_resources first.")
    return resource


@_register("search_projects",
           "Search existing projects/learning interests/commitments by free text. "
           "ALWAYS use this before creating a project.", s.SearchProjectsArgs)
def search_projects(repo: Repository, args: s.SearchProjectsArgs):
    results = repo.search_projects(args.query, args.limit)
    return {"results": [repo.project_summary(p) for p in results], "count": len(results)}


@_register("get_project", "Get the full detail of one project, including its timeline.",
           s.GetProjectArgs)
def get_project(repo: Repository, args: s.GetProjectArgs):
    return repo.project_detail(_resolve_project(repo, args.project))


@_register("create_project",
           "Create a new project, learning interest (kind='learning'), or periodic "
           "commitment (kind='commitment', set cadence). Only after search_projects "
           "found no suitable existing project.", s.CreateProjectArgs)
def create_project(repo: Repository, args: s.CreateProjectArgs):
    project = repo.create_project(**args.model_dump())
    return repo.project_summary(project)


@_register("update_project",
           "Update fields of an existing project. Only provide fields that change. "
           "Use add_ideas to append new directions.", s.UpdateProjectArgs)
def update_project(repo: Repository, args: s.UpdateProjectArgs):
    project = _resolve_project(repo, args.project)
    fields = args.model_dump(exclude={"project"}, exclude_none=True)
    project = repo.update_project(project.id, **fields)
    return repo.project_summary(project)


@_register("append_project_timeline",
           "Record a meaningful change on a project's chronological timeline "
           "(new direction, discovered concept, description change, note...).",
           s.AppendTimelineArgs)
def append_project_timeline(repo: Repository, args: s.AppendTimelineArgs):
    project = _resolve_project(repo, args.project)
    entry = repo.append_timeline(project.id, args.entry_type, args.text)
    return {"ok": True, "project_id": project.id, "entry_type": entry.entry_type,
            "text": entry.text}


@_register("link_projects",
           "Connect two related projects. relation='depends_on' expresses a skill "
           "progression: the first project builds on the second.", s.LinkProjectsArgs)
def link_projects(repo: Repository, args: s.LinkProjectsArgs):
    a = _resolve_project(repo, args.project)
    b = _resolve_project(repo, args.related_project)
    repo.link_projects(a.id, b.id, args.relation)
    return {"ok": True, "project": a.title, "related_project": b.title,
            "relation": args.relation}


@_register("search_resources",
           "Search the reading library by free text over titles, descriptions, "
           "topics and notes.", s.SearchResourcesArgs)
def search_resources(repo: Repository, args: s.SearchResourcesArgs):
    results = repo.search_resources(args.query, args.limit)
    return {"results": [repo.resource_to_dict(r) for r in results], "count": len(results)}


@_register("get_resource", "Get one saved resource by id, URL, or title.", s.GetResourceArgs)
def get_resource(repo: Repository, args: s.GetResourceArgs):
    return repo.resource_to_dict(_resolve_resource(repo, args.resource))


@_register("add_resource",
           "Save a resource (paper, article, video, repo...) to the reading library. "
           "If the URL already exists it is updated, not duplicated.", s.AddResourceArgs)
def add_resource(repo: Repository, args: s.AddResourceArgs):
    resource = repo.add_resource(**args.model_dump())
    return repo.resource_to_dict(resource)


@_register("update_resource",
           "Update fields of a saved resource (e.g. reading_status, notes).",
           s.UpdateResourceArgs)
def update_resource(repo: Repository, args: s.UpdateResourceArgs):
    resource = _resolve_resource(repo, args.resource)
    fields = args.model_dump(exclude={"resource"}, exclude_none=True)
    resource = repo.update_resource(resource.id, **fields)
    return repo.resource_to_dict(resource)


@_register("recommend_resources",
           "Recommend resources from the user's own library, optionally matching a "
           "query, unread first.", s.RecommendResourcesArgs)
def recommend_resources(repo: Repository, args: s.RecommendResourcesArgs):
    results = repo.recommend_resources(args.query, args.reading_status, args.limit)
    if not results and args.reading_status:
        # nothing unread matched; fall back to the whole library
        results = repo.recommend_resources(args.query, None, args.limit)
    return {"results": [repo.resource_to_dict(r) for r in results], "count": len(results)}


@_register("link_resource_to_project",
           "Associate a saved resource with a project (also records it on the "
           "project timeline).", s.LinkResourceArgs)
def link_resource_to_project(repo: Repository, args: s.LinkResourceArgs):
    project = _resolve_project(repo, args.project)
    resource = _resolve_resource(repo, args.resource)
    repo.link_resource(project.id, resource.id)
    return {"ok": True, "project": project.title, "resource": resource.title}


def tool_definitions(names: list[str] | None = None) -> list[dict]:
    """OpenAI/Ollama-style tool definitions."""
    selected = [TOOLS[n] for n in names] if names else list(TOOLS.values())
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.args_model.model_json_schema(),
            },
        }
        for t in selected
    ]


def dispatch(repo: Repository, name: str, arguments: dict) -> str:
    """Execute one tool call; always returns a JSON string, never raises."""
    tool = TOOLS.get(name)
    if tool is None:
        return json.dumps({"error": f"Unknown tool '{name}'. Available: {sorted(TOOLS)}"})
    try:
        args = tool.args_model.model_validate(arguments or {})
    except ValidationError as e:
        return json.dumps({"error": f"Invalid arguments for {name}: {e.errors(include_url=False)}"},
                          default=str)
    try:
        result = tool.handler(repo, args)
        repo.session.commit()
        return json.dumps(result, default=str)
    except Exception as e:  # surface the failure to the agent, keep the session usable
        repo.session.rollback()
        return json.dumps({"error": str(e)})
