"""Contratos Pydantic v2 del núcleo de análisis de contribución."""

import json

import pytest
from pydantic import ValidationError

from repo_contrib.models import (
    CategoryBreakdown,
    CategoryEnum,
    CommitRecord,
    FinalPdfReport,
    GlobalContribution,
    IdentityMapping,
    PersonNarrative,
    PullRequestRecord,
    RawContributor,
)


def test_category_enum_has_exactly_five_values():
    """CategoryEnum contiene las 5 categorías técnicas exactas."""
    assert [category.value for category in CategoryEnum] == [
        "frontend",
        "backend",
        "conexiones_api_servidores",
        "limpieza_datos",
        "ml_ia_automatizaciones",
    ]
    assert len(list(CategoryEnum)) == 5


def test_raw_contributor_defaults():
    """RawContributor deja email y contador de eventos con defaults seguros."""
    contributor = RawContributor(username="octocat")

    assert contributor.username == "octocat"
    assert contributor.email is None
    assert contributor.events_count == 0

    with pytest.raises(ValidationError):
        RawContributor(username="")


def test_commit_record_contract():
    """CommitRecord conserva SHA, fecha y archivos tocados."""
    record = CommitRecord(
        sha="a1b2c3d",
        timestamp="2026-12-18T10:00:00+00:00",
        changed_files=["src/app.py", "README.md"],
    )

    assert record.sha == "a1b2c3d"
    assert record.timestamp == "2026-12-18T10:00:00+00:00"
    assert record.changed_files == ["src/app.py", "README.md"]

    with pytest.raises(ValidationError):
        CommitRecord(
            sha="a1b2c3d",
            timestamp="2026-12-18T10:00:00+00:00",
            changed_files=[],
            raw_author="octocat",
        )


def test_pull_request_record_contract():
    """PullRequestRecord acepta un PR todavía no fusionado."""
    record = PullRequestRecord(
        sha="d4e5f6a",
        title="Añadir configuración",
        merged_at=None,
        changed_files=["config/categories_and_bots.yaml"],
    )

    assert record.sha == "d4e5f6a"
    assert record.title == "Añadir configuración"
    assert record.merged_at is None
    assert record.changed_files == ["config/categories_and_bots.yaml"]


def test_identity_mapping_normalization():
    """IdentityMapping expone is_normalized como propiedad booleana."""
    mapping = IdentityMapping(
        username="octocat",
        assigned_name="Ana Pérez",
        email="octocat@github.com",
    )

    assert mapping.is_normalized is True
    assert mapping.email == "octocat@github.com"

    anonymous = IdentityMapping(username="ghost", assigned_name="anonymous")

    assert anonymous.is_normalized is False
    assert anonymous.email is None


def test_global_contribution_serialization():
    """GlobalContribution serializa porcentajes humanos ya calculados."""
    contribution = GlobalContribution(
        humans={"octocat": 75.0, "johndoe": 25.0},
        grand_total=100,
    )

    assert json.loads(contribution.to_json()) == {
        "humans": {"octocat": 75.0, "johndoe": 25.0},
        "grand_total": 100,
    }


def test_category_breakdown_excludes_bots_strictly():
    """Los bots se separan de los humanos y nunca entran en su desglose."""
    counts = {
        "ana": {CategoryEnum.FRONTEND: 10, CategoryEnum.BACKEND: 5},
        "dependabot[bot]": {CategoryEnum.BACKEND: 4},
    }

    breakdown = CategoryBreakdown.from_counts(
        counts,
        bot_usernames={"dependabot[bot]"},
    )

    assert set(breakdown.humans) == {"ana"}
    assert breakdown.humans["ana"][CategoryEnum.FRONTEND] == 10
    assert breakdown.bots == {"dependabot[bot]": 4}
    assert breakdown.to_dict() == {
        "humans": {"ana": {"frontend": 10, "backend": 5}},
        "bots": {"dependabot[bot]": 4},
    }

    with pytest.raises(ValidationError):
        CategoryBreakdown(
            humans={"dependabot[bot]": {CategoryEnum.BACKEND: 1}},
            bots={"dependabot[bot]": 1},
        )

    with pytest.raises(ValidationError):
        CategoryBreakdown(humans={"ana": {"categoria_inventada": 1}}, bots={})


def test_person_narrative_uses_only_assigned_name():
    """La narrativa no filtra username ni email crudos al texto."""
    author = IdentityMapping(
        username="octocat-raw",
        assigned_name="Ana Pérez",
        email="raw-email@example.com",
    )

    narrative = PersonNarrative.from_contributor(author, total_contribution=1234)

    assert narrative.assigned_name == "Ana Pérez"
    assert narrative.contributions_summary == "Ana Pérez: 1234 cambios"
    assert "octocat-raw" not in narrative.contributions_summary
    assert "raw-email@example.com" not in narrative.contributions_summary

    with pytest.raises(ValidationError):
        PersonNarrative(
            assigned_name="Ana Pérez",
            contributions_summary="Ana Pérez: 1234 cambios",
            username="octocat-raw",
        )


def test_final_pdf_report_contract():
    """FinalPdfReport exige título, subtítulo y narrativas por persona."""
    narrative = PersonNarrative(
        assigned_name="Ana Pérez",
        contributions_summary="Ana Pérez: 1234 cambios",
    )

    report = FinalPdfReport(
        title="Análisis contribución de trabajo (Equipo Alpha)",
        subtitle="(Ana Pérez)",
        author_data=[narrative],
    )

    assert report.title == "Análisis contribución de trabajo (Equipo Alpha)"
    assert report.subtitle == "(Ana Pérez)"
    assert report.to_dict() == {
        "title": "Análisis contribución de trabajo (Equipo Alpha)",
        "subtitle": "(Ana Pérez)",
        "author_data": [
            {
                "assigned_name": "Ana Pérez",
                "contributions_summary": "Ana Pérez: 1234 cambios",
            }
        ],
    }
