"""Contratos Pydantic v2 del núcleo de análisis de contribución.

Los modelos describen las cinco categorías técnicas, los contribuyentes
crudos, los registros de commit/PR, el mapeo de identidades asignadas, la
contribución global, el desglose por categoría, la narrativa por persona y
el informe final en PDF.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CategoryEnum(str, Enum):
    """Las cinco categorías técnicas del análisis."""

    FRONTEND = "frontend"
    BACKEND = "backend"
    CONNECTIONS_API_SERVERS = "conexiones_api_servidores"
    DATA_CLEANUP = "limpieza_datos"
    ML_IA_AUTOMATIZACIONES = "ml_ia_automatizaciones"


class RawContributor(BaseModel):
    """Contribuyente humano tal y como lo entrega Git, sin normalizar."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1)
    email: str | None = None
    events_count: int = Field(default=0, ge=0)


class CommitRecord(BaseModel):
    """Registro básico de un commit atribuido a un autor humano."""

    model_config = ConfigDict(extra="forbid")

    sha: str = Field(min_length=1)
    timestamp: str = Field(min_length=1)
    changed_files: list[str]


class PullRequestRecord(BaseModel):
    """Registro básico de un pull request atribuido a un autor humano."""

    model_config = ConfigDict(extra="forbid")

    sha: str = Field(min_length=1)
    title: str = Field(min_length=1)
    merged_at: str | None
    changed_files: list[str]


class IdentityMapping(BaseModel):
    """Mapeo de un alias crudo de Git/GitHub a un nombre real asignado."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1)
    assigned_name: str = Field(min_length=1)
    email: str | None = None

    @property
    def is_normalized(self) -> bool:
        """El nombre está normalizado cuando no es el placeholder 'anonymous'."""
        return self.assigned_name != "anonymous"


class GlobalContribution(BaseModel):
    """Porcentaje global del proyecto por cada contribuyente humano."""

    model_config = ConfigDict(extra="forbid")

    humans: dict[str, float] = Field(default_factory=dict)
    grand_total: int = Field(default=0, ge=0)

    @field_validator("humans")
    @classmethod
    def _validate_percentages(cls, humans: dict[str, float]) -> dict[str, float]:
        """Cada porcentaje debe estar en el rango cerrado [0, 100]."""
        if any(value < 0 or value > 100 for value in humans.values()):
            raise ValueError("Los porcentajes deben estar entre 0 y 100.")
        return humans

    def to_json(self) -> str:
        """Serializa la contribución global a JSON."""
        return self.model_dump_json()


class CategoryBreakdown(BaseModel):
    """Desglose por categoría de los cambios humanos, con los bots aparte."""

    model_config = ConfigDict(extra="forbid")

    humans: dict[str, dict[CategoryEnum, int]] = Field(default_factory=dict)
    bots: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _reject_bot_overlap(self) -> "CategoryBreakdown":
        """Un bot nunca puede figurar simultáneamente como humano."""
        overlap = set(self.humans) & set(self.bots)
        if overlap:
            raise ValueError(
                "Los bots no pueden aparecer en el desglose humano: "
                f"{', '.join(sorted(overlap))}"
            )
        return self

    @classmethod
    def from_counts(
        cls,
        counts: dict[str, dict[CategoryEnum, int]],
        bot_usernames: set[str] | None = None,
    ) -> "CategoryBreakdown":
        """Separa estrictamente los bots de los contribuyentes humanos."""
        excluded = bot_usernames or set()
        humans: dict[str, dict[CategoryEnum, int]] = {}
        bots: dict[str, int] = {}

        for username, categories in counts.items():
            if username in excluded:
                bots[username] = sum(categories.values())
            else:
                humans[username] = dict(categories)

        return cls(humans=humans, bots=bots)

    def to_dict(self) -> dict[str, Any]:
        """Serializa el desglose con los nombres de categoría en texto."""
        return {
            "humans": {
                username: {
                    category.value: count
                    for category, count in categories.items()
                }
                for username, categories in self.humans.items()
            },
            "bots": dict(self.bots),
        }


class PersonNarrative(BaseModel):
    """Narrativa cualitativa de una persona, usando solo su nombre asignado."""

    model_config = ConfigDict(extra="forbid")

    assigned_name: str = Field(min_length=1)
    contributions_summary: str = Field(min_length=1)

    @classmethod
    def from_contributor(
        cls,
        author: IdentityMapping,
        total_contribution: int,
    ) -> "PersonNarrative":
        """Construye el resumen sin exponer username ni email crudos."""
        return cls(
            assigned_name=author.assigned_name,
            contributions_summary=f"{author.assigned_name}: {total_contribution} cambios",
        )


class FinalPdfReport(BaseModel):
    """Contenido del informe PDF final, listo para fpdf2."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    subtitle: str = Field(min_length=1)
    author_data: list[PersonNarrative] = Field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serializa el informe a un diccionario listo para fpdf2."""
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "author_data": [narrative.model_dump() for narrative in self.author_data],
        }
