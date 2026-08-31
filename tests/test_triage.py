from __future__ import annotations

from personal_os.agent.triage import run_triage
from personal_os.schemas import (
    TriageAction,
    TriageExtraction,
    TriageItem,
    TriagePlan,
)


def _item(title: str, topics: list[str] | None = None) -> TriageItem:
    return TriageItem(summary=f"{title} summary", suggested_title=title,
                      topics=topics or [], search_terms=title)


def test_triage_empty_inbox_makes_no_llm_calls(repo, fake_provider_cls):
    provider = fake_provider_cls([])  # any LLM call would raise
    report = run_triage(provider, repo)
    assert report.empty


def test_triage_creates_new_idea_not_project(repo, fake_provider_cls):
    repo.add_thought("internet archiving and how the wayback machine works")
    provider = fake_provider_cls([
        TriageExtraction(items=[_item("Internet Archiving", ["archiving"])]),
        TriagePlan(actions=[TriageAction(action="new_idea",
                                         title="Internet Archiving",
                                         note="how wayback preserves the web",
                                         topics=["archiving"])]),
    ])
    report = run_triage(provider, repo)
    assert report.new_ideas == ["Internet Archiving"]
    assert repo.list_projects() == []          # never auto-creates projects
    assert repo.list_thoughts(unprocessed_only=True) == []
    idea = repo.get_idea("Internet Archiving")
    assert idea.summary == "how wayback preserves the web"


def test_triage_merges_into_existing_idea(repo, fake_provider_cls):
    existing = repo.create_idea("Internet Archiving", topics=["archiving"])
    repo.add_thought("more about the wayback machine crawlers")
    provider = fake_provider_cls([
        TriageExtraction(items=[_item("Wayback Crawlers", ["archiving"])]),
        TriagePlan(actions=[TriageAction(action="merge_into_idea",
                                         target_id=existing.id,
                                         note="wayback crawler internals",
                                         topics=["crawlers"])]),
    ])
    report = run_triage(provider, repo)
    assert report.merged == [("Wayback Crawlers", "Internet Archiving")]
    assert existing.notes == ["wayback crawler internals"]
    assert existing.mentions == 2
    assert repo.list_ideas() == [existing]     # no duplicate idea


def test_triage_attaches_to_existing_project(repo, fake_provider_cls):
    project = repo.create_project("Substack", topics=["writing"])
    repo.add_thought("post about eBPF on the substack")
    provider = fake_provider_cls([
        TriageExtraction(items=[_item("Substack post idea", ["writing"])]),
        TriagePlan(actions=[TriageAction(action="attach_to_project",
                                         target_id=project.id,
                                         note="post about eBPF")]),
    ])
    report = run_triage(provider, repo)
    assert report.attached == [("Substack post idea", "Substack")]
    assert "post about eBPF" in project.ideas


def test_invalid_target_falls_back_to_new_idea(repo, fake_provider_cls):
    repo.add_thought("something unrelated")
    provider = fake_provider_cls([
        TriageExtraction(items=[_item("Unrelated Thing")]),
        TriagePlan(actions=[TriageAction(action="attach_to_project",
                                         target_id=999,   # not a candidate
                                         note="whatever")]),
    ])
    report = run_triage(provider, repo)
    assert report.attached == []
    assert report.new_ideas == ["Unrelated Thing"]


def test_missing_actions_default_to_new_idea(repo, fake_provider_cls):
    repo.add_thought("two thoughts in one dump")
    provider = fake_provider_cls([
        TriageExtraction(items=[_item("First"), _item("Second")]),
        TriagePlan(actions=[TriageAction(action="new_idea", title="First",
                                         note="first")]),  # model dropped one
    ])
    report = run_triage(provider, repo)
    assert report.new_ideas == ["First", "Second"]


def test_batch_processes_all_thoughts_with_two_calls(repo, fake_provider_cls):
    for text in ("thought one", "thought two", "thought three"):
        repo.add_thought(text)
    provider = fake_provider_cls([
        TriageExtraction(items=[_item("Merged Topic")]),
        TriagePlan(actions=[TriageAction(action="new_idea", title="Merged Topic",
                                         note="merged")]),
    ])
    report = run_triage(provider, repo)
    assert report.thoughts_processed == 3
    assert provider.responses == []            # exactly the 2 scripted calls used
    assert repo.list_thoughts(unprocessed_only=True) == []
