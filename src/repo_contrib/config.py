"""Cargador de configuración YAML validado con Pydantic v2."""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from repo_contrib.models import CategoryEnum

DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "qwen3.5:9b"
DEFAULT_CLAUDE_MODEL = "sonnet"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
DEFAULT_LLM_TIMEOUT = 120.0


class LLMProviderName(StrEnum):
    """Proveedores LLM admitidos para la narrativa cualitativa."""

    OLLAMA = "ollama"
    CLAUDE_CLI = "claude-cli"
    ANTHROPIC = "anthropic"


class LLMConfig(BaseModel):
    """Bloque opcional ``llm:`` del YAML. Los defaults son locales (ollama)."""

    model_config = ConfigDict(extra="forbid")

    provider: LLMProviderName = LLMProviderName.OLLAMA
    model: str = Field(default=DEFAULT_OLLAMA_MODEL, min_length=1)
    claude_model: str = Field(default=DEFAULT_CLAUDE_MODEL, min_length=1)
    anthropic_model: str = Field(default=DEFAULT_ANTHROPIC_MODEL, min_length=1)
    ollama_url: str = DEFAULT_OLLAMA_BASE_URL
    timeout_seconds: float = Field(default=DEFAULT_LLM_TIMEOUT, gt=0)


class CategorySchema(BaseModel):
    """Descripción de una categoría dentro de la configuración YAML."""

    model_config = ConfigDict(extra="forbid")

    name: CategoryEnum
    description: str = ""
    weight_multiplier: float = Field(default=1.0, ge=0.0)


class BotConfig(BaseModel):
    """Patrón de usuario que debe excluirse del análisis humano."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1)
    is_bot: bool = True

    def matches(self, username: str) -> bool:
        """Compara un username con el patrón, admitiendo '*' como comodín.

        Además, cualquier cuenta con sufijo ``[bot]`` se considera bot para no
        producir falsos negativos ante patrones demasiado estrechos.
        """
        candidate = username.strip()
        pattern = re.escape(self.username.strip()).replace(r"\*", ".*")
        if re.fullmatch(pattern, candidate, flags=re.IGNORECASE) is not None:
            return True
        return "[bot]" in candidate.lower()


class ConfigLoader(BaseModel):
    """Configuración completa: categorías técnicas y bots excluidos."""

    model_config = ConfigDict(extra="forbid")

    categories: list[CategorySchema] = Field(default_factory=list)
    bots: list[BotConfig] = Field(default_factory=list)
    llm: LLMConfig = Field(default_factory=LLMConfig)

    @model_validator(mode="after")
    def _reject_duplicate_categories(self) -> "ConfigLoader":
        """Las categorías deben ser únicas dentro del mismo archivo."""
        names = [category.name for category in self.categories]
        if len(names) != len(set(names)):
            raise ValueError("Las categorías no pueden repetirse.")
        return self

    @classmethod
    def load_from_yaml(cls, path: Path | str) -> "ConfigLoader":
        """Carga y valida un archivo YAML desde una ruta Path o str."""
        config_path = Path(path)
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        return cls.model_validate(raw)

    def is_bot(self, username: str) -> bool:
        """Indica si el username coincide con algún patrón de bot activo."""
        return any(bot.is_bot and bot.matches(username) for bot in self.bots)
