"""Cargador de configuración YAML validado con Pydantic v2."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from repo_contrib.models import CategoryEnum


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
