"""Cargador de configuración YAML validado con Pydantic v2."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from repo_contrib.config import (
    BotConfig,
    CategorySchema,
    ConfigLoader,
    LLMConfig,
    LLMProviderName,
)
from repo_contrib.models import CategoryEnum


def test_load_from_yaml_accepts_path(config_path: Path):
    """El cargador acepta un Path y lee el YAML real del proyecto."""
    config = ConfigLoader.load_from_yaml(config_path)

    assert len(config.categories) == 5
    assert {category.name for category in config.categories} == set(CategoryEnum)
    assert all(category.weight_multiplier == 1.0 for category in config.categories)
    assert any(bot.username == "dependabot[bot]" for bot in config.bots)


def test_load_from_yaml_accepts_string_path(tmp_path: Path):
    """También acepta una ruta en formato str, como la que entrega un CLI."""
    path = tmp_path / "config.yaml"
    path.write_text(
        """
categories:
  - name: frontend
    description: Interfaz de usuario.
    weight_multiplier: 2.0
bots:
  - username: claude-*
    is_bot: true
""",
        encoding="utf-8",
    )

    config = ConfigLoader.load_from_yaml(str(path))

    assert len(config.categories) == 1
    assert config.categories[0].name == CategoryEnum.FRONTEND
    assert config.categories[0].description == "Interfaz de usuario."
    assert config.categories[0].weight_multiplier == 2.0
    assert config.bots[0].username == "claude-*"
    assert config.bots[0].is_bot is True


def test_load_from_yaml_applies_defaults(minimal_config_yaml: Path):
    """Descripción y multiplicador tienen defaults; las 5 categorías son válidas."""
    config = ConfigLoader.load_from_yaml(minimal_config_yaml)

    assert [category.name for category in config.categories] == list(CategoryEnum)
    assert all(category.description == "" for category in config.categories)
    assert all(category.weight_multiplier == 1.0 for category in config.categories)
    assert config.bots == []


def test_load_from_yaml_rejects_unknown_category(tmp_path: Path):
    """Una categoría fuera de CategoryEnum rompe la validación."""
    path = tmp_path / "bad.yaml"
    path.write_text(
        """
categories:
  - name: base_de_datos
    description: No permitida.
""",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        ConfigLoader.load_from_yaml(path)


def test_load_from_yaml_rejects_unknown_keys(tmp_path: Path):
    """El esquema es estricto: las claves no declaradas se rechazan."""
    path = tmp_path / "bad.yaml"
    path.write_text(
        """
categories: []
bots: []
excluded_authors: []
""",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        ConfigLoader.load_from_yaml(path)


def test_load_from_yaml_rejects_duplicate_categories(tmp_path: Path):
    """No se permite repetir una categoría dentro del mismo YAML."""
    path = tmp_path / "duplicated.yaml"
    path.write_text(
        """
categories:
  - name: frontend
  - name: frontend
""",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        ConfigLoader.load_from_yaml(path)


def test_category_schema_rejects_unknown_name():
    """CategorySchema valida el nombre contra las 5 categorías exactas."""
    with pytest.raises(ValidationError):
        CategorySchema(name="base_de_datos", description="No permitida.")


def test_bot_config_defaults_and_matching(config_path: Path):
    """Los patrones de bots distinguen literales y comodines."""
    bot = BotConfig(username="claude-*")

    assert bot.is_bot is True
    assert bot.matches("claude-3") is True
    assert bot.matches("copilot-chat") is False

    config = ConfigLoader.load_from_yaml(config_path)

    assert config.is_bot("dependabot[bot]") is True
    assert config.is_bot("claude-3") is True
    assert config.is_bot("copilot-chat") is True
    assert config.is_bot("ana-dev") is False


def test_bot_matching_detects_known_bots_without_false_negatives(config_path: Path):
    """claude, claudedev[bot], copilot y cualquier *[bot]* se detectan como bot."""
    config = ConfigLoader.load_from_yaml(config_path)

    assert config.is_bot("claude") is True
    assert config.is_bot("claude-3") is True
    assert config.is_bot("claudedev[bot]") is True
    assert config.is_bot("copilot") is True
    assert config.is_bot("copilot-swe-agent[bot]") is True
    assert config.is_bot("github copilot") is True
    assert config.is_bot("dependabot[bot]") is True
    assert config.is_bot("renovate[bot]") is True
    assert config.is_bot("github-actions[bot]") is True
    assert config.is_bot("cualquier-cuenta[bot]") is True
    assert config.is_bot("ana-dev") is False

    wildcard = BotConfig(username="claude*")
    assert wildcard.matches("claude") is True
    assert wildcard.matches("claudedev[bot]") is True
    assert wildcard.matches("ana-dev") is False


def test_config_yaml_llm_block_loads_safe_defaults(config_path: Path):
    """El YAML del proyecto declara el bloque llm con ollama como proveedor por defecto."""
    config = ConfigLoader.load_from_yaml(config_path)

    assert isinstance(config.llm, LLMConfig)
    assert config.llm.provider == LLMProviderName.OLLAMA
    assert config.llm.model == "qwen3.5:9b"
    assert config.llm.claude_model == "sonnet"
    assert config.llm.anthropic_model == "claude-sonnet-5-5"
    assert config.llm.ollama_url == "http://localhost:11434"
    assert config.llm.timeout_seconds == 120


def test_config_without_llm_block_uses_ollama_defaults(minimal_config_yaml: Path):
    """Si falta el bloque llm, se usan los defaults locales (ollama)."""
    config = ConfigLoader.load_from_yaml(minimal_config_yaml)

    assert config.llm.provider == LLMProviderName.OLLAMA
    assert config.llm.timeout_seconds == 120


def test_config_llm_block_accepts_claude_cli_provider(tmp_path: Path):
    path = tmp_path / "llm.yaml"
    path.write_text(
        """
llm:
  provider: claude-cli
  claude_model: opus
  timeout_seconds: 45
""",
        encoding="utf-8",
    )

    config = ConfigLoader.load_from_yaml(path)

    assert config.llm.provider == LLMProviderName.CLAUDE_CLI
    assert config.llm.claude_model == "opus"
    assert config.llm.timeout_seconds == 45


def test_config_llm_block_rejects_unknown_provider(tmp_path: Path):
    path = tmp_path / "bad_llm.yaml"
    path.write_text("llm:\n  provider: openai\n", encoding="utf-8")

    with pytest.raises(ValidationError):
        ConfigLoader.load_from_yaml(path)
