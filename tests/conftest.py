"""Fixtures compartidas para los tests de ISSUE-01."""

from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project_root() -> Path:
    """Raíz del proyecto."""
    return PROJECT_ROOT


@pytest.fixture
def config_path(project_root: Path) -> Path:
    """Ruta al YAML real de categorías y bots del proyecto."""
    return project_root / "config" / "categories_and_bots.yaml"


@pytest.fixture
def minimal_config_yaml(tmp_path: Path) -> Path:
    """YAML mínimo con las 5 categorías exactas y sin campos opcionales."""
    path = tmp_path / "categories_and_bots.yaml"
    path.write_text(
        "\n".join(
            [
                "categories:",
                "  - name: frontend",
                "  - name: backend",
                "  - name: conexiones_api_servidores",
                "  - name: limpieza_datos",
                "  - name: ml_ia_automatizaciones",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path
