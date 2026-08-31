"""All database operations. The agent's tools call into this layer; nothing else
issues SQL. Search uses SQLite FTS5 with a LIKE fallback for malformed queries.
"""

from __future__ import annotations

import random
import re
from typing import Any, Sequence

from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from .models import Idea, Project, ProjectLink, Resource, Thought, TimelineEntry, utcnow

PROJECT_FIELDS = (
    "title", "description", "motivation", "kind", "status", "priority",
    "cadence", "topics", "technologies", "ideas",
)
IDEA_FIELDS = ("title", "summary", "topics", "notes", "status")
RESOURCE_FIELDS = (
    "title", "resource_type", "description", "topics", "reading_status", "notes",
)


def _fts_query(query: str) -> str:
    """Turn free text into a safe FTS5 OR-query of quoted tokens."""
    tokens = re.findall(r"[A-Za-z0-9_]+", query)
    return " OR ".join(f'"{t}"' for t in tokens)


class Repository:
    def __init__(self, session: Session):
        self.session = session

    # ------------------------------------------------------------- thoughts

    def add_thought(self, text: str) -> Thought:
        thought = Thought(text=text)
        self.session.add(thought)
        self.session.flush()
        return thought

    def list_thoughts(self, unprocessed_only: bool = True) -> Sequence[Thought]:
        stmt = select(Thought).order_by(Thought.created_at)
        if unprocessed_only:
            stmt = stmt.where(Thought.processed_at.is_(None))
        return self.session.scalars(stmt).all()

    def mark_thought_processed(self, thought_id: int, outcome: str = "") -> Thought:
        thought = self.session.get(Thought, thought_id)
        if thought is None:
            raise ValueError(f"No thought with id {thought_id}")
        thought.processed_at = utcnow()
        thought.outcome = outcome
        self.session.flush()
        return thought

    # ---------------------------------------------------------------- ideas

    def create_idea(self, title: str, **fields: Any) -> Idea:
        idea = Idea(title=title)
        for key in IDEA_FIELDS:
            if key in fields and fields[key] is not None:
                setattr(idea, key, fields[key])
        self.session.add(idea)
        self.session.flush()
        return idea

    def get_idea(self, ref: int | str) -> Idea | None:
        """Look up by id, exact title (case-insensitive), or title substring."""
        if isinstance(ref, int) or str(ref).strip().isdigit():
            return self.session.get(Idea, int(str(ref).strip()))
        title = str(ref).strip()
        idea = self.session.scalars(select(Idea).where(Idea.title.ilike(title))).first()
        if idea is None:
            idea = self.session.scalars(
                select(Idea).where(Idea.title.ilike(f"%{title}%"))).first()
        return idea

    def update_idea(self, idea_id: int, add_notes: list[str] | None = None,
                    add_topics: list[str] | None = None, **fields: Any) -> Idea:
        """Update fields; add_notes/add_topics append and bump the mention count."""
        idea = self.session.get(Idea, idea_id)
        if idea is None:
            raise ValueError(f"No idea with id {idea_id}")
        for key in IDEA_FIELDS:
            if key in fields and fields[key] is not None:
                setattr(idea, key, fields[key])
        if add_notes:
            idea.notes = list(idea.notes) + [n for n in add_notes if n not in idea.notes]
        if add_topics:
            idea.topics = list(idea.topics) + [t for t in add_topics if t not in idea.topics]
        if add_notes or add_topics:
            idea.mentions = (idea.mentions or 1) + 1
        self.session.flush()
        return idea

    def list_ideas(self, status: str | None = "open") -> Sequence[Idea]:
        stmt = select(Idea).order_by(Idea.updated_at.desc())
        if status:
            stmt = stmt.where(Idea.status == status)
        return self.session.scalars(stmt).all()

    def search_ideas(self, query: str, limit: int = 10) -> list[Idea]:
        results = self._search(Idea, "ideas_fts", query, limit,
                               like_cols=[Idea.title, Idea.summary, Idea.topics])
        return [i for i in results if i.status == "open"]

    def promote_idea(self, idea_id: int, kind: str = "project",
                     status: str = "active", priority: str = "medium",
                     cadence: str | None = None) -> Project:
        """Turn a held idea into a real project. The only way dumps become projects."""
        idea = self.session.get(Idea, idea_id)
        if idea is None:
            raise ValueError(f"No idea with id {idea_id}")
        if idea.status == "promoted" and idea.promoted_project_id:
            raise ValueError(f"Idea '{idea.title}' was already promoted "
                             f"(project id {idea.promoted_project_id})")
        project = self.create_project(
            title=idea.title, description=idea.summary, kind=kind, status=status,
            priority=priority, cadence=cadence, topics=list(idea.topics),
            ideas=list(idea.notes),
        )
        idea.status = "promoted"
        idea.promoted_project_id = project.id
        self.append_timeline(project.id, "note",
                             f"Promoted from idea (mentioned {idea.mentions} time(s))")
        self.session.flush()
        return project

    def idea_summary(self, i: Idea) -> dict[str, Any]:
        return {
            "id": i.id, "title": i.title, "summary": (i.summary or "")[:300],
            "topics": list(i.topics), "notes": list(i.notes),
            "mentions": i.mentions, "status": i.status,
        }

    # ------------------------------------------------------------- projects

    def create_project(self, title: str, **fields: Any) -> Project:
        project = Project(title=title)
        for key in PROJECT_FIELDS:
            if key in fields and fields[key] is not None:
                setattr(project, key, fields[key])
        self.session.add(project)
        self.session.flush()
        self.append_timeline(project.id, "created", f"Project created: {title}")
        return project

    def get_project(self, ref: int | str) -> Project | None:
        """Look up by id, exact title (case-insensitive), or title substring."""
        if isinstance(ref, int) or str(ref).strip().isdigit():
            return self.session.get(Project, int(str(ref).strip()))
        title = str(ref).strip()
        stmt = select(Project).where(Project.title.ilike(title))
        project = self.session.scalars(stmt).first()
        if project is None:
            stmt = select(Project).where(Project.title.ilike(f"%{title}%"))
            project = self.session.scalars(stmt).first()
        return project

    def update_project(self, project_id: int, **fields: Any) -> Project:
        """Update fields; meaningful changes are auto-logged on the timeline."""
        project = self.session.get(Project, project_id)
        if project is None:
            raise ValueError(f"No project with id {project_id}")
        add_ideas = fields.pop("add_ideas", None)
        log: list[tuple[str, str]] = []
        if fields.get("description") and fields["description"] != project.description:
            log.append(("description_changed", "Project description updated"))
        if fields.get("status") and fields["status"] != project.status:
            log.append(("status_changed", f"Status: {project.status} -> {fields['status']}"))
        for key in PROJECT_FIELDS:
            if key in fields and fields[key] is not None:
                setattr(project, key, fields[key])
        if add_ideas:
            new_ideas = [i for i in add_ideas if i not in project.ideas]
            project.ideas = list(project.ideas) + new_ideas
            for idea in new_ideas:
                log.append(("direction_added", f"New direction: {idea}"))
        self.session.flush()
        for entry_type, entry_text in log:
            self.append_timeline(project.id, entry_type, entry_text)
        return project

    def list_projects(self, status: str | None = None, kind: str | None = None) -> Sequence[Project]:
        stmt = select(Project).order_by(Project.updated_at.desc())
        if status:
            stmt = stmt.where(Project.status == status)
        if kind:
            stmt = stmt.where(Project.kind == kind)
        return self.session.scalars(stmt).all()

    def search_projects(self, query: str, limit: int = 10) -> list[Project]:
        return self._search(Project, "projects_fts", query, limit,
                            like_cols=[Project.title, Project.description, Project.topics])

    def append_timeline(self, project_id: int, entry_type: str, entry_text: str) -> TimelineEntry:
        if self.session.get(Project, project_id) is None:
            raise ValueError(f"No project with id {project_id}")
        entry = TimelineEntry(project_id=project_id, entry_type=entry_type, text=entry_text)
        self.session.add(entry)
        self.session.flush()
        return entry

    def link_projects(self, project_id: int, related_project_id: int,
                      relation: str = "related") -> ProjectLink:
        if project_id == related_project_id:
            raise ValueError("Cannot link a project to itself")
        for pid in (project_id, related_project_id):
            if self.session.get(Project, pid) is None:
                raise ValueError(f"No project with id {pid}")
        link = self.session.get(ProjectLink, (project_id, related_project_id))
        if link is None:
            link = ProjectLink(project_id=project_id,
                               related_project_id=related_project_id, relation=relation)
            self.session.add(link)
        else:
            link.relation = relation
        self.session.flush()
        return link

    def get_project_links(self, project_id: int) -> list[dict[str, Any]]:
        """Links in both directions, each with the other project's summary."""
        out: list[dict[str, Any]] = []
        stmt = select(ProjectLink).where(
            (ProjectLink.project_id == project_id)
            | (ProjectLink.related_project_id == project_id)
        )
        for link in self.session.scalars(stmt):
            other_id = (link.related_project_id if link.project_id == project_id
                        else link.project_id)
            other = self.session.get(Project, other_id)
            if other is None:
                continue
            if link.relation == "depends_on":
                relation = ("depends_on" if link.project_id == project_id
                            else "depended_on_by")
            else:
                relation = "related"
            out.append({"project_id": other.id, "title": other.title,
                        "status": other.status, "relation": relation})
        return out

    # ------------------------------------------------------------ resources

    def add_resource(self, url: str, title: str, **fields: Any) -> Resource:
        """Insert, or update the existing resource with the same URL."""
        resource = self.session.scalars(select(Resource).where(Resource.url == url)).first()
        if resource is None:
            resource = Resource(url=url, title=title)
            self.session.add(resource)
        else:
            resource.title = title
        for key in RESOURCE_FIELDS:
            if key in fields and fields[key] is not None:
                setattr(resource, key, fields[key])
        self.session.flush()
        return resource

    def get_resource(self, ref: int | str) -> Resource | None:
        if isinstance(ref, int) or str(ref).strip().isdigit():
            return self.session.get(Resource, int(str(ref).strip()))
        ref = str(ref).strip()
        stmt = select(Resource).where(Resource.url == ref)
        resource = self.session.scalars(stmt).first()
        if resource is None:
            stmt = select(Resource).where(Resource.title.ilike(f"%{ref}%"))
            resource = self.session.scalars(stmt).first()
        return resource

    def update_resource(self, resource_id: int, **fields: Any) -> Resource:
        resource = self.session.get(Resource, resource_id)
        if resource is None:
            raise ValueError(f"No resource with id {resource_id}")
        for key in RESOURCE_FIELDS:
            if key in fields and fields[key] is not None:
                setattr(resource, key, fields[key])
        self.session.flush()
        return resource

    def list_resources(self, reading_status: str | None = None,
                       topic: str | None = None) -> Sequence[Resource]:
        stmt = select(Resource).order_by(Resource.date_added.desc())
        if reading_status:
            stmt = stmt.where(Resource.reading_status == reading_status)
        resources = self.session.scalars(stmt).all()
        if topic:
            t = topic.lower()
            resources = [r for r in resources
                         if any(t in str(x).lower() for x in r.topics)]
        return resources

    def search_resources(self, query: str, limit: int = 10) -> list[Resource]:
        return self._search(Resource, "resources_fts", query, limit,
                            like_cols=[Resource.title, Resource.description, Resource.topics])

    def recommend_resources(self, query: str | None = None,
                            reading_status: str | None = "unread",
                            limit: int = 5) -> list[Resource]:
        """Library-first recommendations: search hits first, filtered by status."""
        if query:
            hits = self.search_resources(query, limit=limit * 3)
        else:
            hits = list(self.list_resources())
        if reading_status:
            hits = [r for r in hits if r.reading_status == reading_status]
        return hits[:limit]

    def random_resource(self, prefer_unread: bool = True) -> Resource | None:
        """A wildcard pick: random unread resource, falling back to any."""
        pool = list(self.list_resources(reading_status="unread")) if prefer_unread else []
        if not pool:
            pool = list(self.list_resources())
        return random.choice(pool) if pool else None

    def link_resource(self, project_id: int, resource_id: int) -> None:
        project = self.session.get(Project, project_id)
        resource = self.session.get(Resource, resource_id)
        if project is None:
            raise ValueError(f"No project with id {project_id}")
        if resource is None:
            raise ValueError(f"No resource with id {resource_id}")
        if resource not in project.resources:
            project.resources.append(resource)
            self.append_timeline(project_id, "resource_linked",
                                 f"Resource associated: {resource.title}")
        self.session.flush()

    # --------------------------------------------------------------- search

    def _search(self, model: type, fts_table: str, query: str, limit: int,
                like_cols: list) -> list:
        fts = _fts_query(query)
        if fts:
            sql = text(
                f"SELECT rowid FROM {fts_table} WHERE {fts_table} MATCH :q "
                "ORDER BY rank LIMIT :limit"
            )
            try:
                ids = [row[0] for row in
                       self.session.execute(sql, {"q": fts, "limit": limit})]
                found = {obj.id: obj for obj in self.session.scalars(
                    select(model).where(model.id.in_(ids)))}
                return [found[i] for i in ids if i in found]
            except OperationalError:
                self.session.rollback()
        # fallback: LIKE over a few text columns
        pattern = f"%{query.strip()}%"
        stmt = select(model).limit(limit)
        clause = like_cols[0].ilike(pattern)
        for col in like_cols[1:]:
            clause = clause | col.ilike(pattern)
        return list(self.session.scalars(stmt.where(clause)).all())

    # -------------------------------------------------------- serialization

    def project_summary(self, p: Project) -> dict[str, Any]:
        return {
            "id": p.id, "title": p.title, "kind": p.kind, "status": p.status,
            "priority": p.priority, "topics": list(p.topics),
            "description": (p.description or "")[:300],
        }

    def project_detail(self, p: Project) -> dict[str, Any]:
        return {
            **self.project_summary(p),
            "description": p.description,
            "motivation": p.motivation,
            "cadence": p.cadence,
            "technologies": list(p.technologies),
            "ideas": list(p.ideas),
            "related_projects": self.get_project_links(p.id),
            "resources": [{"id": r.id, "title": r.title, "url": r.url}
                          for r in p.resources],
            "timeline": [{"date": e.created_at.date().isoformat(),
                          "type": e.entry_type, "text": e.text}
                         for e in p.timeline],
            "created_at": p.created_at.date().isoformat(),
        }

    def resource_to_dict(self, r: Resource) -> dict[str, Any]:
        return {
            "id": r.id, "title": r.title, "url": r.url,
            "resource_type": r.resource_type, "description": r.description,
            "topics": list(r.topics), "reading_status": r.reading_status,
            "notes": r.notes, "date_added": r.date_added.date().isoformat(),
            "related_projects": [{"id": p.id, "title": p.title} for p in r.projects],
        }
