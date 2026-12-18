"""Contratos de los modelos Pydantic v2 del núcleo de análisis de contribución."""

import yaml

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


def test_category_enum_values():
    """Los valores del enum de categorías son exactamente las 5 técnicas."""
    assert CategoryEnum.__members__.values() == (
        "frontend",
        "backend",
        "conexiones_api_servidores",
        "limpieza_datos",
        "ml_ia_automatizaciones",
    )
    assert CategoryEnum.frontend.value == "frontend"


def test_load_categories_from_yaml(tmp_path):
    """El cargador Pydantic valida el YAML y conserva los multiplicadores."""
    path = tmp_path / "config.yaml"
    path.write_text(
        """
categories:
  - name: frontend
    description: Interfaz de usuario.
    weight_multiplier: 2.0
  - name: backend
    description: Servicios y APIs.
    weight_multiplier: 1.0
bots:
  - username: dependabot[bot]
    is_bot: true
  - username: claude-*
    is_bot: true
"""
    )

    from repo_contrib.config import ConfigLoader

    config = ConfigLoader.load_from_yaml(path.read_text())
    assert len(config.categories) == 2
    assert config.categories[0].name == "frontend"
    assert config.categories[0].description == "Interfaz de usuario."
    assert config.categories[0].weight_multiplier == 2.0
    assert config.categories[1].name == "backend"
    assert config.categories[1].weight_multiplier == 1.0
    assert len(config.bots) == 2
    assert config.bots[0].username == "dependabot[bot]"
    assert config.bots[0].is_bot is True
    assert config.bots[1].username == "claude-*"
    assert config.bots[1].is_bot is True


def test_raw_contributor_default_values():
    """RawContributor tiene username/email por defecto y total en líneas."""
    raw = RawContributor(username="ana-dev")
    assert raw.username == "ana-dev"
    assert raw.email == "ana.dev@example.com"
    assert raw.total_contribution == 0


def test_contribution_data_serialization():
    """Cadena completa: datos -> persona -> informe final serializable."""
    raw = RawContributor(username="ana-dev", email="ana.dev@example.com")
    raw.total_contribution = 1234

    commit = CommitRecord(
        sha="a1b2c3d4",
        author_username="ana-dev",
        author_email="ana.dev@example.com",
        message="Añadir vista",
        files_changed=3,
        change_type="add",
        commit_date="2026-01-01",
    )
    pr = PullRequestRecord(
        number=7,
        author_username="ana-dev",
        author_email="ana.dev@example.com",
        title="Refactor del módulo de datos",
        files_changed=5,
        change_type="modify",
        pull_request_date="2026-01-02",
    )

    mapping = IdentityMapping(
        assigned_name="Ana Pérez",
        usernames=["ana-dev"],
        emails=["ana.dev@example.com"],
    )

    global_contrib = GlobalContribution(
        username="ana-dev",
        email="ana.dev@example.com",
        commits=[commit],
        pull_requests=[pr],
    )
    breakdown = CategoryBreakdown(
        frontend=200,
        backend=300,
        conexiones_api_servidores=100,
        limpieza_datos=250,
        ml_ia_automatizaciones=184,
    )
    assert breakdown.humans["ana-dev"] == 934

    narrative = PersonNarrative.from_contributor(
        author=raw, raw_data=global_contrib, categories=breakdown
    )
    assert narrative.contributions_summary == (
        "ana-dev (ana.dev@example.com): 1234 cambios"
    )

    pdf = FinalPdfReport(
        title="Análisis contribución trabajo (Grupo)",
        contributors=[mapping],
        narratives=[narrative],
        category_breakdown=breakdown,
    )
    # El informe serializa sin errores y conserva el título del grupo.
    json_out = pdf.model_dump_json()
    assert '"title": "Análisis contribución trabajo (Grupo)"' in json_out
    assert '"assigned_name": "Ana Pérez"' in json_out