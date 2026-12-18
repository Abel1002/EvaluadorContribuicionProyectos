"""Contratos Pydantic v2 del núcleo de análisis de contribución.

Los modelos describen: las 5 categorías técnicas, los bots excluidos,
los registros de commit/PR, el mapeo de identidades asignadas, la
contribución global por persona y el desglose por categoría.
"""

from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Categoría técnica
# ---------------------------------------------------------------------------


class CategoryEnum(str, Enum):
    """Las cinco categorías técnicas del análisis."""

    frontend = "frontend"
    backend = "backend"
    conexiones_api_servidores = "conexiones_api_servidores"
    limpieza_datos = "limpieza_datos"
    ml_ia_automatizaciones = "ml_ia_automatizaciones"


class CategorySchema(BaseModel):
    """Descripción de una categoría dentro de la configuración YAML."""

    name: str
    description: str
    weight_multiplier: float = Field(default=1.0)


# ---------------------------------------------------------------------------
# Contribuyentes (datos crudos antes de asignar nombres)
# ---------------------------------------------------------------------------


class RawContributor(BaseModel):
    """Contribuyente humano identificado por username y email."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(default="")
    email: str = Field(default="")
    total_contribution: int = Field(default=0, ge=0)

    @property
    def is_human(self) -> bool:
        """Un contribuyente es humano cuando tiene username y email."""
        return bool(self.username) and bool(self.email)


class CommitRecord(BaseModel):
    """Un commit atribuido a un autor humano."""

    model_config = ConfigDict(extra="forbid")

    sha: str
    author_username: str
    author_email: str
    message: str
    files_changed: int = Field(default=0, ge=0)
    change_type: Annotated[Literal["add", "modify", "delete"], Field(description="Tipo de cambio")]
    commit_date: str


class PullRequestRecord(BaseModel):
    """Un pull request atribuido a un autor humano."""

    model_config = ConfigDict(extra="forbid")

    number: int
    author_username: str
    author_email: str
    title: str
    files_changed: int = Field(default=0, ge=0)
    change_type: Annotated[Literal["add", "modify", "delete"], Field(description="Tipo de cambio")]
    pull_request_date: str


# ---------------------------------------------------------------------------
# Mapeo de identidades y agregados
# ---------------------------------------------------------------------------


class IdentityMapping(BaseModel):
    """Nombre asignado + aliases (usernames/emails) fusionados."""

    model_config = ConfigDict(extra="forbid")

    assigned_name: str
    usernames: list[str] = Field(default_factory=list)
    emails: list[str] = Field(default_factory=list)

    def is_normalized(self) -> bool:
        """El nombre está normalizado cuando no es el placeholder 'anonymous'."""
        return self.assigned_name != "anonymous"


class GlobalContribution(BaseModel):
    """Contribución global de un autor humano: commits, PRs y desglose."""

    model_config = ConfigDict(extra="forbid")

    username: str
    email: str
    commits: list[CommitRecord] = Field(default_factory=list)
    pull_requests: list[PullRequestRecord] = Field(default_factory=list)

    def total_contribution(self) -> int:
        """Suma de archivos tocados entre commits y pull requests."""
        return sum(item.files_changed for item in self.commits) + sum(
            item.files_changed for item in self.pull_requests
        )


class CategoryBreakdown(BaseModel):
    """Desglose por categoría de los cambios de un contribuyente humano."""

    model_config = ConfigDict(extra="forbid")

    # Per-username per-category counts.
    _counts: dict[str, dict[str, int]] = Field(default_factory=dict)

    @classmethod
    def from_dicts(cls, breakdowns: list[dict[str, int]], bot_usernames: set[str] | None = None) -> "CategoryBreakdown":
        """Construye desde dicts {username: {category: count}}."""
        per_user: dict[str, dict[str, int]] = {}
        for user_data in breakdowns:
            for username, cats in user_data.items():
                per_user.setdefault(username, {}).update(cats)
        return cls(_counts=per_user, bot_usernames=bot_usernames or set())

    def add(self, username: str, category: str, count: int) -> None:
        """Agrega `count` archivos a la categoría de `username`."""
        self._counts.setdefault(username, {})[category] = (
            self._counts[username].get(category, 0) + count
        )

    @property
    def humans(self) -> dict[str, int]:
        """Cambios por contribuyente humano, agrupados por username."""
        return {
            username: sum(cats.values())
            for username, cats in self._counts.items()
        }

    @property
    def bots(self) -> dict[str, int]:
        """Cambios de bots/IA por username (excluidos del análisis humano)."""
        return {
            username: sum(cats.values())
            for username, cats in self._counts.items()
            if username in self.bot_usernames
        }

    @property
    def total(self) -> int:
        """Total de cambios humanos y bots."""
        return sum(sum(cats.values()) for cats in self._counts.values())

    def to_dict(self) -> dict[str, int]:
        """Serialización compacta: {'humans': {...}, 'bots': {...}}."""
        return {"humans": self.humans, "bots": self.bots}

    def __init__(
        self,
        _counts: dict[str, dict[str, int]] = None,
        bot_usernames: set[str] = None,
        **kwargs,
    ):
        if _counts is None:
            _counts = {}
        if bot_usernames is None:
            bot_usernames = set()
        super().__init__(_counts=_counts, bot_usernames=bot_usernames, **kwargs)


class PersonNarrative(BaseModel):
    """Texto narrativo de lo que hizo cada persona, con nombres asignados."""

    model_config = ConfigDict(extra="forbid")

    assigned_name: str
    contributions_summary: str

    @classmethod
    def from_contributor(
        cls,
        author: RawContributor,
        raw_data: GlobalContribution,
        categories: CategoryBreakdown,
    ) -> "PersonNarrative":
        """Construye el resumen narrativo a partir del autor y sus datos."""
        return cls(
            assigned_name=author.username,
            contributions_summary=(
                f"{author.username} ({author.email}): "
                f"{raw_data.total_contribution} cambios"
            ),
        )


class FinalPdfReport(BaseModel):
    """Informe final listo para PDF (contenido generado antes de renderizar)."""

    model_config = ConfigDict(extra="forbid")

    title: str
    contributors: list[IdentityMapping] = Field(default_factory=list)
    narratives: list[PersonNarrative] = Field(default_factory=list)
    category_breakdown: CategoryBreakdown

    def to_dict(self) -> dict:
        """Serialización del informe para la generación del PDF."""
        return {
            "title": self.title,
            "contributors": [item.model_dump() for item in self.contributors],
            "narratives": [item.contributions_summary for item in self.narratives],
            "category_breakdown": self.category_breakdown.to_dict(),
        }