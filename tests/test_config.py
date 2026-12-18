"""Cargador de configuración YAML validado con Pydantic."""

from pathlib import Path

import pytest
import yaml

from repo_contrib.config import ConfigLoader


def test_load_categories_from_yaml(tmp_path):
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

    config = ConfigLoader.load_from_yaml(path.read_text())
    assert len(config.categories) == 2
    assert config.categories[0].weight_multiplier == 2.0
    assert config.categories[1].weight_multiplier == 1.0
    assert len(config.bots) == 2
    assert config.bots[0].username == "dependabot[bot]"
    assert config.bots[1].username == "claude-*"


def test_load_categories_from_yaml_defaults(tmp_path):
    """Sin campos explícitos, el loader aplica nombres y multiplicadores por defecto."""
    path = tmp_path / "min.yaml"
    path.write_text(
        """
categories:
  - name: frontend
  - name: backend
  - name: conexiones_api_servidores
  - name: limpieza_datos
  - name: ml_ia_automatizaciones
"""
    )

    config = ConfigLoader.load_from_yaml(path.read_text())
    assert len(config.categories) == 5
    assert all(cat.weight_multiplier == 1.0 for cat in config.categories)
    assert all(cat.name in {
        "frontend",
        "backend",
        "conexiones_api_servidores",
        "limpieza_datos",
        "ml_ia_automatizaciones",
    } for cat in config.categories)


def test_load_categories_from_yaml_rejects_unknown_category(tmp_path):
    """Un nombre de categoría desconocido debe ser rechazado por el modelo."""
    path = tmp_path / "bad.yaml"
    path.write_text(
        """
categories:
  - name: base_de_datos
    description: Base de datos.
    weight_multiplier: 1.0
"""
    )

    with pytest.raises(ValueError):
        ConfigLoader.load_from_yaml(path.read_text())