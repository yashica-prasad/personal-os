"""SQLAlchemy ORM models. All list-valued fields are stored as JSON text."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, String, Table, Text, Column
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


project_resources = Table(
    "project_resources",
    Base.metadata,
    Column("project_id", ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
    Column("resource_id", ForeignKey("resources.id", ondelete="CASCADE"), primary_key=True),
)


class Thought(Base):
    """A raw brain dump, captured instantly and triaged later."""

    __tablename__ = "thoughts"

    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # one-line summary of what triage did with it
    outcome: Mapped[str] = mapped_column(Text, default="")


class Idea(Base):
    """A held-space idea: cheaper than a project, promoted explicitly."""

    __tablename__ = "ideas"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    topics: Mapped[list] = mapped_column(JSON, default=list)
    # fragments appended by later brain dumps
    notes: Mapped[list] = mapped_column(JSON, default=list)
    # how many dumps have touched this idea — a signal for what to promote
    mentions: Mapped[int] = mapped_column(default=1)
    # status: open | promoted | dropped
    status: Mapped[str] = mapped_column(String(20), default="open")
    promoted_project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    motivation: Mapped[str] = mapped_column(Text, default="")
    # kind: project | learning | commitment
    kind: Mapped[str] = mapped_column(String(20), default="project")
    # status: active | future | completed | archived
    status: Mapped[str] = mapped_column(String(20), default="active")
    # priority: high | medium | low
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    # for commitments, e.g. "weekly"
    cadence: Mapped[str | None] = mapped_column(String(100), nullable=True)
    topics: Mapped[list] = mapped_column(JSON, default=list)
    technologies: Mapped[list] = mapped_column(JSON, default=list)
    # ideas / potential directions
    ideas: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    timeline: Mapped[list[TimelineEntry]] = relationship(
        back_populates="project",
        order_by="TimelineEntry.created_at",
        cascade="all, delete-orphan",
    )
    resources: Mapped[list[Resource]] = relationship(
        secondary=project_resources, back_populates="projects"
    )


class TimelineEntry(Base):
    __tablename__ = "timeline_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    # created | direction_added | concept_discovered | resource_linked |
    # description_changed | status_changed | note
    entry_type: Mapped[str] = mapped_column(String(30), default="note")
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    project: Mapped[Project] = relationship(back_populates="timeline")


class ProjectLink(Base):
    __tablename__ = "project_links"

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    related_project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    # related | depends_on  (project_id depends on related_project_id)
    relation: Mapped[str] = mapped_column(String(20), default="related")


class Resource(Base):
    __tablename__ = "resources"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(String(1000), unique=True)
    # paper | article | docs | book | blog | video | repo | other
    resource_type: Mapped[str] = mapped_column(String(20), default="article")
    description: Mapped[str] = mapped_column(Text, default="")
    topics: Mapped[list] = mapped_column(JSON, default=list)
    # unread | reading | read
    reading_status: Mapped[str] = mapped_column(String(20), default="unread")
    notes: Mapped[str] = mapped_column(Text, default="")
    date_added: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    projects: Mapped[list[Project]] = relationship(
        secondary=project_resources, back_populates="resources"
    )
