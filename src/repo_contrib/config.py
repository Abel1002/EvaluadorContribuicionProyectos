"""Cargador de configuración YAML validado con Pydantic."""

from pathlib import Path
from typing import Annotated

import yaml

from pydantic import BaseModel, Field

from repo_contrib.models import CategoryEnum

# ---------------------------------------------------------------------------
# Esquemas de configuración
# ---------------------------------------------------------------------------

_ConfigCategories = Annotated[
    list[CategorySchema], Field(description="Categorías técnicas del análisis")
]

_ConfigBots = Annotated[
    list[BotConfig], Field(description="Patrones de exclusión de bots/IA")
]


class CategorySchema(BaseModel):
    """Descripción de una categoría dentro de la configuración YAML."""

    name: str
    description: str
    weight_multiplier: float = Field(default=1.0)


class BotConfig(BaseModel):
    """Un patrón de usuario que debe excluirse del análisis."""

    username: str
    is_bot: bool = Field(default=True)


class ConfigLoader(BaseModel):
    """Configuración completa: categorías + bots de exclusión."""

    model_config = ConfigDict(extra="forbid")

    categories: _ConfigCategories = Field(default_factory=list)
    bots: _ConfigBots = Field(default_factory=list)

    @classmethod
    def load_from_yaml(cls, content: str) -> "ConfigLoader":
        """Carga y valida un bloque YAML completo."""
        return cls.model_validate(yaml.safe_load(content))


def load_config(path: Path | str) -> "ConfigLoader":
    """Carga un archivo YAML completo y lo valida con Pydantic."""
    if isinstance(path, str):
        path = Path(path)
    return ConfigLoader.load_from_yaml(path.read_text(encoding="utf-8"))