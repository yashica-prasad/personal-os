"""Pydantic models: tool argument schemas and structured LLM outputs.

Literal types are used instead of Enums so the generated JSON schemas stay
inline and simple for the local model.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["project", "learning", "commitment"]
ProjectStatus = Literal["active", "future", "completed", "archived"]
Priority = Literal["high", "medium", "low"]
Relation = Literal["related", "depends_on"]
TimelineType = Literal[
    "created", "direction_added", "concept_discovered", "resource_linked",
    "description_changed", "status_changed", "note",
]
ResourceType = Literal["paper", "article", "docs", "book", "blog", "video", "repo", "other"]
ReadingStatus = Literal["unread", "reading", "read"]


# ------------------------------------------------------------ tool arguments

class SearchProjectsArgs(BaseModel):
    query: str = Field(description="Free-text search over titles, descriptions, topics, technologies")
    limit: int = 10


class GetProjectArgs(BaseModel):
    project: str = Field(description="Project id or title")


class CreateProjectArgs(BaseModel):
    title: str
    description: str = ""
    motivation: str = ""
    kind: Kind = "project"
    status: ProjectStatus = "active"
    priority: Priority = "medium"
    cadence: str | None = Field(default=None, description="For commitments, e.g. 'weekly'")
    topics: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    ideas: list[str] = Field(default_factory=list, description="Potential directions")


class UpdateProjectArgs(BaseModel):
    project: str = Field(description="Project id or title")
    title: str | None = None
    description: str | None = None
    motivation: str | None = None
    kind: Kind | None = None
    status: ProjectStatus | None = None
    priority: Priority | None = None
    cadence: str | None = None
    topics: list[str] | None = None
    technologies: list[str] | None = None
    add_ideas: list[str] | None = Field(default=None, description="Ideas/directions to append")


class AppendTimelineArgs(BaseModel):
    project: str = Field(description="Project id or title")
    entry_type: TimelineType = "note"
    text: str = Field(description="Short description of what changed or was discovered")


class LinkProjectsArgs(BaseModel):
    project: str = Field(description="Project id or title")
    related_project: str = Field(description="The other project's id or title")
    relation: Relation = Field(
        default="related",
        description="'depends_on' means the first project builds on skills from the second",
    )


class SearchResourcesArgs(BaseModel):
    query: str
    limit: int = 10


class GetResourceArgs(BaseModel):
    resource: str = Field(description="Resource id, URL, or title")


class AddResourceArgs(BaseModel):
    url: str
    title: str
    resource_type: ResourceType = "article"
    description: str = ""
    topics: list[str] = Field(default_factory=list)
    reading_status: ReadingStatus = "unread"
    notes: str = ""


class UpdateResourceArgs(BaseModel):
    resource: str = Field(description="Resource id, URL, or title")
    title: str | None = None
    resource_type: ResourceType | None = None
    description: str | None = None
    topics: list[str] | None = None
    reading_status: ReadingStatus | None = None
    notes: str | None = None


class RecommendResourcesArgs(BaseModel):
    query: str | None = Field(default=None, description="Optional topic/interest to match")
    reading_status: ReadingStatus | None = "unread"
    limit: int = 5


class LinkResourceArgs(BaseModel):
    project: str = Field(description="Project id or title")
    resource: str = Field(description="Resource id, URL, or title")


# --------------------------------------------------------- structured output

class TriageItem(BaseModel):
    summary: str = Field(description="One-sentence restatement of this distinct thought")
    suggested_title: str = Field(description="Short title for this thought as an idea")
    topics: list[str] = Field(default_factory=list)
    search_terms: str = Field(
        description="A few key words to search existing projects and ideas with"
    )


class TriageExtraction(BaseModel):
    items: list[TriageItem]


class TriageAction(BaseModel):
    """One filing decision per extracted item, in the same order as the items."""

    action: Literal["attach_to_project", "merge_into_idea", "new_idea"]
    target_id: int | None = Field(
        default=None,
        description="Candidate project id (attach_to_project) or idea id (merge_into_idea)",
    )
    title: str = Field(default="", description="Idea title (new_idea)")
    note: str = Field(
        default="", description="The thought itself, as a short note to record"
    )
    topics: list[str] = Field(default_factory=list)


class TriagePlan(BaseModel):
    actions: list[TriageAction]


class ResourceEnrichment(BaseModel):
    title: str
    resource_type: ResourceType
    description: str = Field(description="One or two sentences on what this resource covers")
    topics: list[str]


class ProjectLinkDecision(BaseModel):
    project_ids: list[int] = Field(
        description="Ids of existing projects this resource is genuinely relevant to (may be empty)"
    )
