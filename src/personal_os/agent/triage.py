"""Batched triage of captured thoughts: two structured LLM calls, no agent loop.

Call 1 splits the pending dumps into distinct items; code then searches existing
projects and ideas for candidates; call 2 decides, per item, whether to attach
to a project, merge into an idea, or create a new idea. Thoughts never become
projects here — promotion is an explicit user action.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..llm.base import ChatMessage, LLMProvider
from ..repository import Repository
from ..schemas import TriageAction, TriageExtraction, TriageItem, TriagePlan
from .prompts import TRIAGE_DECIDE_PROMPT, TRIAGE_EXTRACT_PROMPT

CANDIDATE_LIMIT = 5


@dataclass
class TriageReport:
    thoughts_processed: int = 0
    # (item title, description of what was done)
    attached: list[tuple[str, str]] = field(default_factory=list)
    merged: list[tuple[str, str]] = field(default_factory=list)
    new_ideas: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return self.thoughts_processed == 0


def _candidates(repo: Repository, item: TriageItem):
    query = " ".join(filter(None, [item.search_terms, item.suggested_title,
                                   *item.topics]))
    projects = repo.search_projects(query, limit=CANDIDATE_LIMIT)
    ideas = repo.search_ideas(query, limit=CANDIDATE_LIMIT)
    return projects, ideas


def _decision_message(items: list[TriageItem],
                      candidates: list[tuple[list, list]]) -> str:
    lines: list[str] = []
    for i, (item, (projects, ideas)) in enumerate(zip(items, candidates), start=1):
        lines.append(f"Item {i}: {item.summary}")
        lines.append(f"  suggested title: {item.suggested_title}  "
                     f"topics: {item.topics}")
        if projects:
            lines.append("  candidate projects:")
            lines += [f"    - project id={p.id}: {p.title} ({p.kind}, {p.status}) "
                      f"topics={list(p.topics)}" for p in projects]
        if ideas:
            lines.append("  candidate ideas:")
            lines += [f"    - idea id={x.id}: {x.title} topics={list(x.topics)}"
                      for x in ideas]
        if not projects and not ideas:
            lines.append("  no candidates found")
    return "\n".join(lines)


def _execute(repo: Repository, item: TriageItem, action: TriageAction,
             project_ids: set[int], idea_ids: set[int],
             report: TriageReport) -> str:
    """Apply one action; invalid targets fall back to new_idea. Returns a
    one-line outcome description."""
    note = action.note or item.summary
    if action.action == "attach_to_project" and action.target_id in project_ids:
        project = repo.update_project(action.target_id, add_ideas=[note])
        report.attached.append((item.suggested_title, project.title))
        return f"attached to project '{project.title}'"
    if action.action == "merge_into_idea" and action.target_id in idea_ids:
        idea = repo.update_idea(action.target_id, add_notes=[note],
                                add_topics=action.topics or item.topics)
        report.merged.append((item.suggested_title, idea.title))
        return f"merged into idea '{idea.title}'"
    idea = repo.create_idea(title=action.title or item.suggested_title,
                            summary=note, topics=action.topics or item.topics)
    report.new_ideas.append(idea.title)
    return f"new idea '{idea.title}'"


def run_triage(provider: LLMProvider, repo: Repository) -> TriageReport:
    report = TriageReport()
    thoughts = repo.list_thoughts(unprocessed_only=True)
    if not thoughts:
        return report

    dumps = "\n\n".join(f"Dump {i} ({t.created_at.date().isoformat()}):\n{t.text}"
                        for i, t in enumerate(thoughts, start=1))
    extraction = provider.structured(
        [ChatMessage("system", TRIAGE_EXTRACT_PROMPT), ChatMessage("user", dumps)],
        TriageExtraction,
    )
    items = extraction.items

    outcomes: list[str] = []
    if items:
        candidates = [_candidates(repo, item) for item in items]
        plan = provider.structured(
            [ChatMessage("system", TRIAGE_DECIDE_PROMPT),
             ChatMessage("user", _decision_message(items, candidates))],
            TriagePlan,
        )
        for i, item in enumerate(items):
            projects, ideas = candidates[i]
            action = (plan.actions[i] if i < len(plan.actions)
                      else TriageAction(action="new_idea"))
            outcomes.append(_execute(repo, item, action,
                                     {p.id for p in projects},
                                     {x.id for x in ideas}, report))

    outcome_text = "; ".join(outcomes) or "nothing actionable found"
    for thought in thoughts:
        repo.mark_thought_processed(thought.id, outcome_text)
    report.thoughts_processed = len(thoughts)
    repo.session.commit()
    return report
