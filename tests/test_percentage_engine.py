"""Tests del motor determinista de porcentajes (ISSUE-03)."""

from __future__ import annotations

from repo_contrib.ingest_models import (
    AuthorIdentity,
    ChangeType,
    EventSource,
    FileChange,
    IngestedEvent,
)
from repo_contrib.models import CategoryEnum, IdentityMapping
from repo_contrib.percentage_engine import (
    BOT_LABEL_SUFFIX,
    EVENT_WEIGHT,
    LINE_WEIGHT,
    PercentageEngine,
    analyze_contributions,
)

ANA = AuthorIdentity(name="Ana Pérez", email="ana@example.com", username="ana-dev")
LUIS = AuthorIdentity(name="Luis Gómez", email="luis@example.com", username="luis-dev")
BOT = AuthorIdentity(
    name="dependabot[bot]",
    email="dependabot[bot]@users.noreply.github.com",
    username="dependabot[bot]",
)


def _file(path: str, added: int = 0, removed: int = 0) -> FileChange:
    return FileChange(
        path=path,
        change_type=ChangeType.MODIFY,
        added_lines=added,
        removed_lines=removed,
    )


def _commit(
    sha: str,
    author: AuthorIdentity,
    files: list[FileChange],
    *,
    is_bot: bool = False,
) -> IngestedEvent:
    return IngestedEvent(
        source=EventSource.COMMIT,
        identifier=sha,
        author=author,
        timestamp="2026-01-01T00:00:00+00:00",
        message=f"feat: {sha}",
        files=files,
        is_ai_bot=is_bot,
        counts_towards_totals=True,
    )


def _pr(
    sha: str,
    number: int,
    author: AuthorIdentity,
    *,
    files: list[FileChange] | None = None,
    is_bot: bool = False,
) -> IngestedEvent:
    return IngestedEvent(
        source=EventSource.PULL_REQUEST,
        identifier=sha,
        author=author,
        timestamp="2026-01-02T00:00:00+00:00",
        message=f"PR {number}",
        files=files or [],
        number=number,
        merged_at="2026-01-02T00:00:00+00:00",
        is_ai_bot=is_bot,
        counts_towards_totals=False,
    )


def _by_name(section1):
    return {item.display_name: item for item in section1.contributors}


def _category_shares(result, category: CategoryEnum):
    return {share.assigned_name: share for share in result.section2.categories[category]}


def test_section1_uses_70_30_weighting_with_commits_when_no_prs():
    assert LINE_WEIGHT == 0.70
    assert EVENT_WEIGHT == 0.30
    events = [
        _commit("a1", ANA, [_file("src/app.py", added=200, removed=100)]),
        _commit("a2", ANA, [_file("src/app.py", added=10, removed=0)]),
        _commit("b1", LUIS, [_file("src/lib.py", added=60, removed=40)]),
    ]

    result = PercentageEngine().analyze(events)
    stats = _by_name(result.section1)

    assert result.section1.event_basis == "commit"
    assert result.section1.total_lines == 410
    assert result.section1.total_commits == 3
    assert result.section1.total_prs == 0
    assert stats["Ana Pérez"].lines_added == 210
    assert stats["Ana Pérez"].lines_removed == 100
    assert stats["Ana Pérez"].commit_count == 2
    assert stats["Ana Pérez"].line_component == 75.61
    assert stats["Ana Pérez"].event_component == 66.67
    assert stats["Ana Pérez"].percentage == 72.93
    assert stats["Luis Gómez"].percentage == 27.07
    assert [item.display_name for item in result.section1.contributors] == [
        "Ana Pérez",
        "Luis Gómez",
    ]


def test_section1_uses_prs_when_available():
    events = [
        _commit("a1", ANA, [_file("src/app.py", added=300, removed=0)]),
        _commit("a2", ANA, [_file("src/app.py", added=0, removed=0)]),
        _commit("a3", ANA, [_file("src/app.py", added=0, removed=0)]),
        _commit("b1", LUIS, [_file("src/lib.py", added=100, removed=0)]),
        _pr("p1", 1, ANA),
        _pr("p2", 2, LUIS),
        _pr("p3", 3, LUIS),
    ]

    result = PercentageEngine().analyze(events)
    stats = _by_name(result.section1)

    assert result.section1.event_basis == "pull_request"
    assert result.section1.total_prs == 3
    assert stats["Ana Pérez"].pr_count == 1
    assert stats["Ana Pérez"].event_component == 33.33
    assert stats["Ana Pérez"].percentage == 62.5
    assert stats["Luis Gómez"].pr_count == 2
    assert stats["Luis Gómez"].percentage == 37.5


def test_hide_bots_excludes_and_renormalizes_humans():
    events = [
        _commit("a1", ANA, [_file("src/app.py", added=200, removed=0)]),
        _commit("bot1", BOT, [_file("package-lock.json", added=200, removed=0)], is_bot=True),
    ]

    visible = PercentageEngine(hide_bots=False).analyze(events)
    hidden = PercentageEngine(hide_bots=True).analyze(events)

    assert _by_name(visible.section1)["Ana Pérez"].percentage == 50.0
    assert _by_name(visible.section1)[f"dependabot[bot] {BOT_LABEL_SUFFIX}"].percentage == 50.0
    assert [item.display_name for item in hidden.section1.contributors] == ["Ana Pérez"]
    assert hidden.section1.contributors[0].percentage == 100.0
    assert hidden.section1.total_lines == 200


def test_bots_visible_by_default_marked_as_ia_bot():
    events = [
        _commit("a1", ANA, [_file("src/app.py", added=100, removed=0)]),
        _commit("bot1", BOT, [_file("src/app.py", added=100, removed=0)], is_bot=True),
    ]

    result = analyze_contributions(events)
    bot_entry = _by_name(result.section1)[f"dependabot[bot] {BOT_LABEL_SUFFIX}"]

    assert bot_entry.is_bot is True
    assert "Ana Pérez" in _by_name(result.section1)
    assert _by_name(result.section1)["Ana Pérez"].is_bot is False
    assert BOT_LABEL_SUFFIX not in _by_name(result.section1)["Ana Pérez"].display_name


def test_identity_fusion_aggregates_alias_lines_and_events():
    mappings = [
        IdentityMapping(username="ana-dev", assigned_name="Ana Pérez"),
        IdentityMapping(
            username="ana-email",
            email="ana@example.com",
            assigned_name="ANA PEREZ",
        ),
    ]
    events = [
        _commit("a1", AuthorIdentity(name="Ana", username="ana-dev"), [_file("src/a.py", 100)]),
        _commit(
            "a2",
            AuthorIdentity(name="A. Pérez", email="ana@example.com"),
            [_file("src/a.py", 300)],
        ),
        _commit("b1", LUIS, [_file("src/b.py", 400)]),
        _commit("b2", LUIS, [_file("src/b.py", 0)]),
    ]

    result = PercentageEngine(
        resolver=None, hide_bots=False
    )
    analysis = analyze_contributions(events, identity_mappings=mappings)
    stats = _by_name(analysis.section1)

    assert "ANA PEREZ" not in stats
    assert stats["Ana Pérez"].total_lines == 400
    assert stats["Ana Pérez"].commit_count == 2
    assert stats["Ana Pérez"].percentage == 50.0
    assert stats["Luis Gómez"].percentage == 50.0
    assert result is not None


def test_section2_excludes_bots_always_and_normalizes_to_100():
    events = [
        _commit("a1", ANA, [_file("src/app.py", added=100), _file("src/ui.tsx", added=50)]),
        _commit("b1", LUIS, [_file("src/styles.css", added=100)]),
        _commit("bot1", BOT, [_file("src/app.py", added=200)], is_bot=True),
    ]

    result = PercentageEngine(hide_bots=False).analyze(events)

    assert set(result.section2.categories) == set(CategoryEnum)
    backend = _category_shares(result, CategoryEnum.BACKEND)
    frontend = _category_shares(result, CategoryEnum.FRONTEND)

    assert set(backend) == {"Ana Pérez"}
    assert backend["Ana Pérez"].lines == 100
    assert backend["Ana Pérez"].percentage == 100.0
    assert result.section2.totals_by_category[CategoryEnum.BACKEND] == 100
    assert frontend["Ana Pérez"].percentage == 33.33
    assert frontend["Luis Gómez"].percentage == 66.67
    all_names = {
        share.assigned_name
        for shares in result.section2.categories.values()
        for share in shares
    }
    assert "dependabot[bot]" not in all_names
    assert all(BOT_LABEL_SUFFIX not in name for name in all_names)


def test_section2_excludes_files_outside_five_categories_but_counts_section1():
    events = [
        _commit(
            "a1",
            ANA,
            [
                _file("README.md", added=50),
                _file("docs/guia.md", added=30),
                _file("src/app.py", added=20),
            ],
        ),
        _commit("b1", LUIS, [_file("src/app.py", added=20)]),
    ]

    result = PercentageEngine().analyze(events)
    stats = _by_name(result.section1)

    assert result.section1.total_lines == 120
    assert stats["Ana Pérez"].total_lines == 100
    assert stats["Ana Pérez"].percentage == 73.33
    assert stats["Luis Gómez"].percentage == 26.67

    backend = _category_shares(result, CategoryEnum.BACKEND)
    assert backend["Ana Pérez"].lines == 20
    assert backend["Ana Pérez"].percentage == 50.0
    assert backend["Luis Gómez"].lines == 20
    assert backend["Luis Gómez"].percentage == 50.0
    assert result.section2.totals_by_category[CategoryEnum.BACKEND] == 40
    assert result.section2.totals_by_category[CategoryEnum.FRONTEND] == 0
    assert result.section2.categories[CategoryEnum.FRONTEND] == []
    assert result.section2.categories[CategoryEnum.DATA_CLEANUP] == []


def test_section2_rounds_to_two_decimals():
    third = AuthorIdentity(name="Tercero", username="tercero")
    events = [
        _commit("a1", ANA, [_file("src/ui.css", added=1)]),
        _commit("b1", LUIS, [_file("src/ui.css", added=2)]),
        _commit("c1", third, [_file("src/app.py", added=3)]),
        _commit("c2", third, [_file("src/lib.py", added=0)]),
    ]

    result = PercentageEngine().analyze(events)

    frontend = _category_shares(result, CategoryEnum.FRONTEND)
    assert frontend["Ana Pérez"].percentage == 33.33
    assert frontend["Luis Gómez"].percentage == 66.67
    backend = _category_shares(result, CategoryEnum.BACKEND)
    assert backend["Tercero"].percentage == 100.0
    for item in result.section1.contributors:
        assert item.percentage == round(item.percentage, 2)


def test_engine_is_fully_deterministic():
    events = [
        _commit("a1", ANA, [_file("src/app.py", 100), _file("src/ui.tsx", 50)]),
        _commit("a2", ANA, [_file("src/app.py", 25)]),
        _commit("b1", LUIS, [_file("src/app.py", 75), _file("etl/load.py", 60)]),
    ]

    first = PercentageEngine().analyze(events)
    second = PercentageEngine().analyze(list(reversed(events)))

    assert first.model_dump() == second.model_dump()
    assert first.model_dump() == PercentageEngine().analyze(events).model_dump()


def test_push_events_do_not_add_lines_or_event_weight():
    push = IngestedEvent(
        source=EventSource.PUSH,
        identifier="push1",
        author=ANA,
        timestamp="2026-01-03T00:00:00+00:00",
        message="push a refs/heads/main",
        files=[_file("src/app.py", added=500)],
        counts_towards_totals=False,
    )
    events = [
        _commit("a1", ANA, [_file("src/app.py", added=100)]),
        _commit("b1", LUIS, [_file("src/app.py", added=100)]),
        push,
    ]

    result = PercentageEngine().analyze(events)
    stats = _by_name(result.section1)

    assert result.section1.total_lines == 200
    assert result.section1.event_basis == "commit"
    assert stats["Ana Pérez"].percentage == 50.0
    assert stats["Luis Gómez"].percentage == 50.0
    assert result.section2.totals_by_category[CategoryEnum.BACKEND] == 200


def test_empty_events_return_zeroed_results():
    result = PercentageEngine().analyze([])

    assert result.section1.contributors == []
    assert result.section1.total_lines == 0
    assert result.section1.total_commits == 0
    assert result.section1.total_prs == 0
    assert result.section1.event_basis == "commit"
    assert set(result.section2.categories) == set(CategoryEnum)
    assert all(shares == [] for shares in result.section2.categories.values())
    assert all(total == 0 for total in result.section2.totals_by_category.values())
