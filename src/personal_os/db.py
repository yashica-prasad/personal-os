"""Engine/session setup and schema creation, including FTS5 tables and sync triggers.

SQLAlchemy cannot model FTS5 virtual tables, so they and their triggers are
created with raw DDL after ``Base.metadata.create_all``.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings
from .models import Base


def _fts_ddl(fts: str, content: str, columns: list[str]) -> list[str]:
    cols = ", ".join(columns)
    new_vals = ", ".join(f"new.{c}" for c in columns)
    old_vals = ", ".join(f"old.{c}" for c in columns)
    return [
        f"CREATE VIRTUAL TABLE IF NOT EXISTS {fts} USING fts5("
        f"{cols}, content='{content}', content_rowid='id')",
        f"CREATE TRIGGER IF NOT EXISTS {content}_fts_insert AFTER INSERT ON {content} BEGIN "
        f"INSERT INTO {fts}(rowid, {cols}) VALUES (new.id, {new_vals}); END",
        f"CREATE TRIGGER IF NOT EXISTS {content}_fts_delete AFTER DELETE ON {content} BEGIN "
        f"INSERT INTO {fts}({fts}, rowid, {cols}) VALUES ('delete', old.id, {old_vals}); END",
        f"CREATE TRIGGER IF NOT EXISTS {content}_fts_update AFTER UPDATE ON {content} BEGIN "
        f"INSERT INTO {fts}({fts}, rowid, {cols}) VALUES ('delete', old.id, {old_vals}); "
        f"INSERT INTO {fts}(rowid, {cols}) VALUES (new.id, {new_vals}); END",
    ]


FTS_DDL = _fts_ddl(
    "projects_fts", "projects", ["title", "description", "motivation", "topics", "technologies"]
) + _fts_ddl(
    "resources_fts", "resources", ["title", "description", "topics", "notes"]
) + _fts_ddl("ideas_fts", "ideas", ["title", "summary", "topics"])


def init_db(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for stmt in FTS_DDL:
            conn.exec_driver_sql(stmt)


def create_db_engine(db_path: Path | str) -> Engine:
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{db_path}")

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    init_db(engine)
    return engine


def get_session_factory(settings: Settings) -> sessionmaker[Session]:
    engine = create_db_engine(settings.db_path)
    return sessionmaker(engine, expire_on_commit=False)
