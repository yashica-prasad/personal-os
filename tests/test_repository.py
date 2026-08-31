from __future__ import annotations

import pytest


def test_create_project_adds_created_timeline_entry(repo):
    p = repo.create_project("FPGA Exchange Simulator", kind="project",
                            topics=["fpga", "trading"], technologies=["verilog"])
    assert p.id is not None
    assert [e.entry_type for e in p.timeline] == ["created"]


def test_get_project_by_id_title_and_substring(repo):
    p = repo.create_project("FPGA Exchange Simulator")
    assert repo.get_project(p.id).id == p.id
    assert repo.get_project(str(p.id)).id == p.id
    assert repo.get_project("fpga exchange simulator").id == p.id
    assert repo.get_project("Exchange").id == p.id
    assert repo.get_project("nonexistent") is None


def test_update_project_appends_ideas_without_duplicates(repo):
    p = repo.create_project("Substack", ideas=["weekly cadence"])
    repo.update_project(p.id, add_ideas=["weekly cadence", "promotion plan"],
                        priority="high")
    assert p.ideas == ["weekly cadence", "promotion plan"]
    assert p.priority == "high"


def test_update_project_autologs_timeline(repo):
    p = repo.create_project("Substack", description="old")
    repo.update_project(p.id, description="new description", status="future",
                        add_ideas=["promotion plan"])
    types = [e.entry_type for e in p.timeline]
    assert types == ["created", "description_changed", "status_changed",
                     "direction_added"]
    # unchanged values are not logged again
    repo.update_project(p.id, status="future", priority="low")
    assert [e.entry_type for e in p.timeline] == types


def test_update_missing_project_raises(repo):
    with pytest.raises(ValueError):
        repo.update_project(999, description="x")


def test_fts_search_matches_topics_and_description(repo):
    repo.create_project("Order Book", description="matching engine on hardware",
                        topics=["fpga", "networking"])
    repo.create_project("Garden Planner", description="plants",
                        topics=["gardening"])
    hits = repo.search_projects("fpga networking")
    assert [p.title for p in hits] == ["Order Book"]
    hits = repo.search_projects("matching engine")
    assert [p.title for p in hits] == ["Order Book"]


def test_fts_search_reflects_updates(repo):
    p = repo.create_project("Untitled", description="nothing yet")
    assert repo.search_projects("ebpf") == []
    repo.update_project(p.id, description="deep dive into eBPF tracing")
    assert [x.id for x in repo.search_projects("ebpf")] == [p.id]


def test_search_falls_back_to_like_for_symbol_queries(repo):
    repo.create_project("C++ Systems", description="c++ things")
    # tokens-only FTS query for "+++" is empty -> LIKE fallback path
    assert repo.search_projects("+++") == []


def test_link_projects_and_bidirectional_listing(repo):
    a = repo.create_project("iOS Game 1")
    b = repo.create_project("iOS Game 2")
    repo.link_projects(b.id, a.id, "depends_on")
    links_b = repo.get_project_links(b.id)
    assert links_b == [{"project_id": a.id, "title": "iOS Game 1",
                        "status": "active", "relation": "depends_on"}]
    links_a = repo.get_project_links(a.id)
    assert links_a[0]["relation"] == "depended_on_by"


def test_link_project_to_itself_raises(repo):
    a = repo.create_project("Solo")
    with pytest.raises(ValueError):
        repo.link_projects(a.id, a.id)


def test_add_resource_upserts_on_same_url(repo):
    r1 = repo.add_resource("https://x.test/paper", "Paper v1", topics=["fpga"])
    r2 = repo.add_resource("https://x.test/paper", "Paper v2",
                           reading_status="read")
    assert r1.id == r2.id
    assert r2.title == "Paper v2"
    assert r2.reading_status == "read"
    assert len(repo.list_resources()) == 1


def test_resource_search_and_status_filters(repo):
    repo.add_resource("https://a.test", "eBPF networking guide",
                      topics=["ebpf", "networking"])
    repo.add_resource("https://b.test", "Sourdough basics", topics=["baking"],
                      reading_status="read")
    assert [r.title for r in repo.search_resources("ebpf")] == ["eBPF networking guide"]
    assert [r.title for r in repo.list_resources(reading_status="read")] == ["Sourdough basics"]
    assert [r.title for r in repo.list_resources(topic="networking")] == ["eBPF networking guide"]


def test_recommend_resources_prefers_unread_matches(repo):
    repo.add_resource("https://a.test", "FPGA timing closure", topics=["fpga"])
    repo.add_resource("https://b.test", "FPGA book", topics=["fpga"],
                      reading_status="read")
    recs = repo.recommend_resources(query="fpga")
    assert [r.title for r in recs] == ["FPGA timing closure"]


def test_link_resource_records_timeline_entry(repo):
    p = repo.create_project("FPGA Exchange Simulator")
    r = repo.add_resource("https://a.test", "Matching engines in hardware")
    repo.link_resource(p.id, r.id)
    repo.link_resource(p.id, r.id)  # idempotent
    assert [x.id for x in p.resources] == [r.id]
    entries = [e for e in p.timeline if e.entry_type == "resource_linked"]
    assert len(entries) == 1


# ------------------------------------------------------- thoughts (inbox)

def test_add_and_list_thoughts(repo):
    t = repo.add_thought("wayback archives and paywall bypass")
    assert t.id is not None and t.processed_at is None
    assert [x.id for x in repo.list_thoughts()] == [t.id]


def test_mark_thought_processed_excludes_from_pending(repo):
    t = repo.add_thought("some passing thought")
    repo.mark_thought_processed(t.id, "new idea 'Some Thought'")
    assert repo.list_thoughts(unprocessed_only=True) == []
    processed = repo.list_thoughts(unprocessed_only=False)
    assert processed[0].outcome == "new idea 'Some Thought'"
    with pytest.raises(ValueError):
        repo.mark_thought_processed(999)


# ---------------------------------------------------------- ideas (pool)

def test_create_get_and_search_idea(repo):
    i = repo.create_idea("Internet Archiving", summary="how wayback works",
                         topics=["archiving", "wayback"])
    assert repo.get_idea(i.id).id == i.id
    assert repo.get_idea("internet archiving").id == i.id
    assert repo.get_idea("Archiving").id == i.id
    assert [x.id for x in repo.search_ideas("wayback")] == [i.id]


def test_update_idea_appends_and_bumps_mentions(repo):
    i = repo.create_idea("Internet Archiving", topics=["archiving"])
    repo.update_idea(i.id, add_notes=["also crawl deduplication"],
                     add_topics=["archiving", "crawling"])
    assert i.notes == ["also crawl deduplication"]
    assert i.topics == ["archiving", "crawling"]
    assert i.mentions == 2
    # plain field updates do not bump mentions
    repo.update_idea(i.id, summary="new summary")
    assert i.mentions == 2


def test_search_ideas_excludes_promoted(repo):
    i = repo.create_idea("Paywall Tools", topics=["paywalls"])
    repo.promote_idea(i.id)
    assert repo.search_ideas("paywall") == []


def test_promote_idea_creates_project_and_marks_idea(repo):
    i = repo.create_idea("Internet Archiving", summary="how wayback works",
                         topics=["archiving"], notes=["crawl dedup"])
    p = repo.promote_idea(i.id, kind="learning", status="future")
    assert p.title == "Internet Archiving"
    assert p.kind == "learning" and p.status == "future"
    assert p.topics == ["archiving"] and p.ideas == ["crawl dedup"]
    assert i.status == "promoted" and i.promoted_project_id == p.id
    assert any("Promoted from idea" in e.text for e in p.timeline)
    assert repo.list_ideas(status="open") == []
    with pytest.raises(ValueError):
        repo.promote_idea(i.id)  # cannot promote twice


def test_random_resource_prefers_unread_falls_back_to_read(repo):
    assert repo.random_resource() is None                    # empty library
    r_read = repo.add_resource("https://a.test", "Read one", reading_status="read")
    assert repo.random_resource().id == r_read.id            # only read → falls back
    r_unread = repo.add_resource("https://b.test", "Unread one")
    for _ in range(10):                                      # unread always wins
        assert repo.random_resource().id == r_unread.id
