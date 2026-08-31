"""Typer CLI. Entry points: `pos` (all subcommands) plus standalone `brain` and
`add-resource` scripts for frictionless capture.
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .agent.prompts import ENRICH_RESOURCE_PROMPT, LINK_RESOURCE_PROMPT
from .agent.triage import run_triage
from .config import get_settings
from .db import get_session_factory
from .ingest.metadata import fetch_metadata
from .llm.base import ChatMessage
from .llm.ollama_provider import OllamaProvider
from .repository import Repository
from .schemas import ProjectLinkDecision, ResourceEnrichment

app = typer.Typer(no_args_is_help=True, add_completion=False,
                  help="Local-first personal technical curiosity assistant.")
console = Console()


@contextmanager
def _repo():
    settings = get_settings()
    factory = get_session_factory(settings)
    session = factory()
    try:
        yield settings, Repository(session)
        session.commit()
    finally:
        session.close()


def _provider(settings):
    return OllamaProvider.from_settings(settings)


def _llm_fail(settings, error: Exception):
    console.print(f"[red]LLM call failed:[/] {error}")
    console.print(f"Is Ollama running with model [bold]{settings.model}[/]? "
                  f"Try: [cyan]ollama serve[/] / [cyan]ollama pull {settings.model}[/]")
    raise typer.Exit(1)


def _gather_text(words: Optional[list[str]], prompt_hint: str) -> str:
    if words:
        return " ".join(words)
    if sys.stdin.isatty():
        console.print(f"[dim]{prompt_hint} Finish with Ctrl-D on an empty line.[/]")
    text = sys.stdin.read().strip()
    if not text:
        console.print("[yellow]Nothing to do — no input given.[/]")
        raise typer.Exit(0)
    return text


# ------------------------------------------------------------------ commands

@app.command()
def brain(text: Optional[list[str]] = typer.Argument(None, help="Your brain dump; omit to type/pipe multi-line input"),
          now: bool = typer.Option(False, "--now", help="Triage immediately after capturing")):
    """Capture a thought instantly (no LLM); file it later with `pos triage`."""
    dump = _gather_text(text, "Type your brain dump.")
    with _repo() as (_settings, repo):
        repo.add_thought(dump)
        repo.session.commit()
        pending = len(repo.list_thoughts(unprocessed_only=True))
    console.print(f"[green]✓ captured[/] [dim]({pending} unprocessed — "
                  f"run 'pos triage' to file them)[/]")
    if now:
        triage()


def _print_triage_report(report):
    if report.empty:
        console.print("[dim]Inbox is empty — nothing to triage.[/]")
        return
    lines = []
    for title in report.new_ideas:
        lines.append(f"[green]•[/] new idea: [bold]{title}[/]")
    for item_title, idea_title in report.merged:
        lines.append(f"[cyan]•[/] merged into idea [bold]{idea_title}[/]: {item_title}")
    for item_title, project_title in report.attached:
        lines.append(f"[magenta]•[/] attached to project [bold]{project_title}[/]: {item_title}")
    if not lines:
        lines.append("[dim]Nothing actionable found in the dumps.[/]")
    lines.append(f"\n[dim]{report.thoughts_processed} thought(s) processed. "
                 "No projects created — promote ideas with 'pos promote <idea>'.[/]")
    console.print(Panel("\n".join(lines), title="triage", border_style="green"))


@app.command()
def triage():
    """Batch-process the inbox: file thoughts into ideas or existing projects."""
    with _repo() as (settings, repo):
        provider = _provider(settings)
        try:
            with console.status("Triaging your inbox (2 LLM calls)..."):
                report = run_triage(provider, repo)
        except Exception as e:
            _llm_fail(settings, e)
        _print_triage_report(report)


@app.command()
def inbox(all: bool = typer.Option(False, "--all", help="Include processed thoughts")):
    """List captured brain dumps awaiting triage."""
    with _repo() as (_settings, repo):
        rows = repo.list_thoughts(unprocessed_only=not all)
        if not rows:
            console.print("[dim]Inbox is empty. Try: brain \"some passing thought\"[/]")
            return
        table = Table(title="Inbox")
        for col in ("id", "captured", "thought", "status"):
            table.add_column(col, overflow="fold")
        for t in rows:
            status = f"filed: {t.outcome}" if t.processed_at else "[yellow]pending[/]"
            table.add_row(str(t.id), t.created_at.date().isoformat(),
                          t.text[:120], status)
        console.print(table)


@app.command()
def ideas(status: Optional[str] = typer.Option("open", help="open|promoted|dropped")):
    """List the idea pool (space held for things that aren't projects yet)."""
    with _repo() as (_settings, repo):
        rows = repo.list_ideas(status=status)
        if not rows:
            console.print("[dim]No ideas yet. Capture with brain, then run pos triage.[/]")
            return
        table = Table(title="Ideas")
        for col in ("id", "title", "topics", "mentions", "updated"):
            table.add_column(col, overflow="fold")
        for i in rows:
            table.add_row(str(i.id), i.title, ", ".join(i.topics),
                          str(i.mentions), i.updated_at.date().isoformat())
        console.print(table)


@app.command()
def promote(ref: list[str] = typer.Argument(..., help="Idea title or id"),
            kind: str = typer.Option("project", help="project|learning|commitment"),
            status: str = typer.Option("active", help="active|future"),
            priority: str = typer.Option("medium", help="high|medium|low"),
            cadence: Optional[str] = typer.Option(None, help="For commitments, e.g. 'weekly'")):
    """Deliberately turn an idea into a real project."""
    with _repo() as (_settings, repo):
        idea = repo.get_idea(" ".join(ref))
        if idea is None:
            console.print(f"[red]No idea matching '{' '.join(ref)}'. See: pos ideas[/]")
            raise typer.Exit(1)
        try:
            project = repo.promote_idea(idea.id, kind=kind, status=status,
                                        priority=priority, cadence=cadence)
        except ValueError as e:
            console.print(f"[red]{e}[/]")
            raise typer.Exit(1)
        repo.session.commit()
        console.print(Panel(f"[bold]{project.title}[/] is now a {project.kind} "
                            f"({project.status}, priority {project.priority}).\n"
                            f"[dim]See it with: pos project {project.id}[/]",
                            title="promoted", border_style="green"))


def _resource_lines(r) -> list[str]:
    lines = [f"[bold]{r.title}[/]  [dim]({r.resource_type}, {r.reading_status})[/]",
             f"{r.url}"]
    if r.topics:
        lines.append(f"[dim]topics: {', '.join(r.topics)}[/]")
    if r.description:
        lines.append(f"[dim]{r.description}[/]")
    return lines


@app.command()
def read(query: Optional[list[str]] = typer.Argument(None, help="Topic to match; omit for a random unread pick")):
    """Recommend from your library — no LLM. Topic → closest matches; no topic → wildcard."""
    with _repo() as (_settings, repo):
        if query:
            q = " ".join(query)
            rows = repo.recommend_resources(q, limit=3)
            if not rows:  # nothing unread matched; consider the whole library
                rows = repo.recommend_resources(q, reading_status=None, limit=3)
            if not rows:
                console.print(f"[yellow]Nothing in your library matches '{q}'.[/] "
                              "[dim]Browse with: pos resources[/]")
                raise typer.Exit(0)
            lines: list[str] = []
            for r in rows:
                if lines:
                    lines.append("")
                lines += _resource_lines(r)
            title = f"closest matches for '{q}'"
        else:
            r = repo.random_resource()
            if r is None:
                console.print("[dim]Your library is empty. Try: add-resource <url>[/]")
                raise typer.Exit(0)
            lines = _resource_lines(r)
            title = "wildcard pick"
        console.print(Panel("\n".join(lines), title=title, border_style="blue"))


@app.command(name="add-resource")
def add_resource(url: str, notes: str = typer.Option("", "--notes", "-n", help="Your notes on it")):
    """Save a resource (paper, article, video, repo...) by URL."""
    with _repo() as (settings, repo):
        with console.status("Fetching metadata..."):
            meta = fetch_metadata(url)
        if meta.fetch_error:
            console.print(f"  [yellow]Could not fetch page ({meta.fetch_error}); "
                          "saving with best-effort metadata.[/]")

        provider = _provider(settings)
        title = meta.title or meta.url
        resource_type, description, topics = meta.resource_type, meta.description or "", []
        try:
            with console.status("Classifying..."):
                enrichment = provider.structured(
                    [ChatMessage("system", ENRICH_RESOURCE_PROMPT),
                     ChatMessage("user",
                                 f"URL: {meta.url}\nTitle: {meta.title}\n"
                                 f"Description: {meta.description}\nExtra: {meta.extra}\n"
                                 f"Type guess: {meta.resource_type}")],
                    ResourceEnrichment,
                )
            title = enrichment.title or title
            resource_type = enrichment.resource_type
            description = enrichment.description or description
            topics = enrichment.topics
        except Exception as e:
            console.print(f"  [yellow]LLM enrichment skipped ({e}).[/]")

        resource = repo.add_resource(url=meta.url, title=title,
                                     resource_type=resource_type,
                                     description=description, topics=topics,
                                     notes=notes)
        repo.session.commit()

        # offer the resource to related projects
        linked: list[str] = []
        candidates = repo.search_projects(" ".join([title, *topics]), limit=5)
        if candidates:
            try:
                with console.status("Checking related projects..."):
                    decision = provider.structured(
                        [ChatMessage("system", LINK_RESOURCE_PROMPT),
                         ChatMessage("user",
                                     f"Resource: {title} — {description} "
                                     f"(topics: {topics})\nCandidate projects:\n"
                                     + "\n".join(f"- id={p.id}: {p.title} ({p.status}) "
                                                 f"topics={list(p.topics)}"
                                                 for p in candidates))],
                        ProjectLinkDecision,
                    )
                candidate_ids = {p.id for p in candidates}
                for pid in decision.project_ids:
                    if pid in candidate_ids:
                        repo.link_resource(pid, resource.id)
                        linked.append(next(p.title for p in candidates if p.id == pid))
            except Exception:
                pass  # linking is best-effort

        lines = [f"[bold]{resource.title}[/]", f"{resource.url}",
                 f"type: {resource.resource_type}   topics: {', '.join(resource.topics) or '—'}"]
        if resource.description:
            lines.append(resource.description)
        if linked:
            lines.append(f"linked to: {', '.join(linked)}")
        console.print(Panel("\n".join(lines), title="saved", border_style="green"))


@app.command()
def projects(status: Optional[str] = typer.Option(None, help="active|future|completed|archived"),
             kind: Optional[str] = typer.Option(None, help="project|learning|commitment")):
    """List your projects, learning interests, and commitments."""
    with _repo() as (_settings, repo):
        rows = repo.list_projects(status=status, kind=kind)
        if not rows:
            console.print("[dim]No projects yet. Try: brain \"I want to learn eBPF\"[/]")
            return
        table = Table(title="Projects")
        for col in ("id", "title", "kind", "status", "priority", "topics"):
            table.add_column(col)
        for p in rows:
            table.add_row(str(p.id), p.title, p.kind, p.status, p.priority,
                          ", ".join(p.topics))
        console.print(table)


@app.command()
def project(ref: list[str] = typer.Argument(..., help="Project title or id")):
    """Show one project's full living proposal, including its timeline."""
    with _repo() as (_settings, repo):
        p = repo.get_project(" ".join(ref))
        if p is None:
            console.print(f"[red]No project matching '{' '.join(ref)}'.[/]")
            raise typer.Exit(1)
        d = repo.project_detail(p)
        lines = [f"[bold]{d['title']}[/]  ({d['kind']}, {d['status']}, priority {d['priority']})"]
        if d["cadence"]:
            lines.append(f"[bold]cadence:[/] {d['cadence']}")
        if d["description"]:
            lines.append(f"\n{d['description']}")
        if d["motivation"]:
            lines.append(f"\n[bold]motivation:[/] {d['motivation']}")
        if d["topics"]:
            lines.append(f"[bold]topics:[/] {', '.join(d['topics'])}")
        if d["technologies"]:
            lines.append(f"[bold]technologies:[/] {', '.join(d['technologies'])}")
        if d["ideas"]:
            lines.append("\n[bold]ideas / directions:[/]")
            lines += [f"  • {i}" for i in d["ideas"]]
        if d["related_projects"]:
            lines.append("\n[bold]related projects:[/]")
            lines += [f"  • {r['title']} ({r['relation']})" for r in d["related_projects"]]
        if d["resources"]:
            lines.append("\n[bold]resources:[/]")
            lines += [f"  • {r['title']}  [dim]{r['url']}[/]" for r in d["resources"]]
        if d["timeline"]:
            lines.append("\n[bold]timeline:[/]")
            lines += [f"  {e['date']}  [dim]{e['type']}[/]  {e['text']}"
                      for e in d["timeline"]]
        console.print(Panel("\n".join(lines), border_style="cyan"))


@app.command()
def resources(status: Optional[str] = typer.Option(None, help="unread|reading|read"),
              topic: Optional[str] = typer.Option(None, help="Filter by topic")):
    """List your reading library."""
    with _repo() as (_settings, repo):
        rows = repo.list_resources(reading_status=status, topic=topic)
        if not rows:
            console.print("[dim]No resources yet. Try: add-resource <url>[/]")
            return
        table = Table(title="Reading library")
        for col in ("id", "title", "type", "status", "topics", "url"):
            table.add_column(col, overflow="fold")
        for r in rows:
            table.add_row(str(r.id), r.title, r.resource_type, r.reading_status,
                          ", ".join(r.topics), r.url)
        console.print(table)


# ------------------------------------------------------- standalone scripts

def brain_entry():
    typer.run(brain)


def add_resource_entry():
    typer.run(add_resource)


if __name__ == "__main__":
    app()
