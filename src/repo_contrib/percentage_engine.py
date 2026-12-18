"""Motor determinista de porcentajes por contribuidor y por categoría (ISSUE-03)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from repo_contrib.classifier import classify_path
from repo_contrib.identity import IdentityResolver, build_identity_mappings, normalize_name_key
from repo_contrib.ingest_models import EventSource, IngestedEvent
from repo_contrib.models import CategoryEnum, IdentityMapping

LINE_WEIGHT = 0.70
EVENT_WEIGHT = 0.30
BOT_LABEL_SUFFIX = "[IA/Bot]"


class ContributorGlobalStats(BaseModel):
    """Estadísticas deterministas de un contribuidor en la Sección 1."""

    model_config = ConfigDict(extra="forbid")

    key: str
    display_name: str
    is_bot: bool = False
    lines_added: int = 0
    lines_removed: int = 0
    commit_count: int = 0
    pr_count: int = 0
    line_component: float = 0.0
    event_component: float = 0.0
    percentage: float = 0.0

    @property
    def total_lines(self) -> int:
        return self.lines_added + self.lines_removed


class Section1Result(BaseModel):
    """Resultado global (Sección 1) con fórmula ponderada 70/30."""

    model_config = ConfigDict(extra="forbid")

    contributors: list[ContributorGlobalStats] = Field(default_factory=list)
    total_lines: int = 0
    total_commits: int = 0
    total_prs: int = 0
    event_basis: str = "commit"


class CategoryShare(BaseModel):
    """Porcentaje normalizado de un humano dentro de una categoría."""

    model_config = ConfigDict(extra="forbid")

    assigned_name: str
    lines: int = 0
    percentage: float = 0.0


class CategoryBreakdownResult(BaseModel):
    """Resultado por categoría (Sección 2), solo contribuidores humanos."""

    model_config = ConfigDict(extra="forbid")

    categories: dict[CategoryEnum, list[CategoryShare]]
    totals_by_category: dict[CategoryEnum, int]


class AnalysisResult(BaseModel):
    """Agregado determinista de Sección 1 y Sección 2."""

    model_config = ConfigDict(extra="forbid")

    section1: Section1Result
    section2: CategoryBreakdownResult


@dataclass
class _Accumulator:
    key: str
    display_name: str
    is_bot: bool
    lines_added: int = 0
    lines_removed: int = 0
    commit_count: int = 0
    pr_count: int = 0

    @property
    def total_lines(self) -> int:
        return self.lines_added + self.lines_removed


class PercentageEngine:
    """Calcula porcentajes 100 % deterministas en Python; nunca usa LLM."""

    def __init__(
        self,
        resolver: IdentityResolver | None = None,
        *,
        hide_bots: bool = False,
    ) -> None:
        self.resolver = resolver
        self.hide_bots = hide_bots

    def _resolve_human(self, event: IngestedEvent) -> tuple[str, str]:
        if self.resolver is not None:
            assigned = self.resolver.assigned_name_for(event.author)
            if assigned:
                key = normalize_name_key(assigned) or event.author.match_key
                return key, assigned
        display = event.author.name
        key = normalize_name_key(display) or event.author.match_key
        return key, display

    def _section1(self, events: Sequence[IngestedEvent]) -> Section1Result:
        grouped: dict[str, _Accumulator] = {}
        total_commits = 0
        total_prs = 0

        for event in events:
            if event.source == EventSource.PUSH:
                continue
            if event.is_ai_bot:
                if self.hide_bots:
                    continue
                key = f"bot:{event.author.match_key}"
                display_name = f"{event.author.name} {BOT_LABEL_SUFFIX}"
                is_bot = True
            else:
                key, display_name = self._resolve_human(event)
                is_bot = False

            accumulator = grouped.get(key)
            if accumulator is None:
                accumulator = _Accumulator(
                    key=key,
                    display_name=display_name,
                    is_bot=is_bot,
                )
                grouped[key] = accumulator
            elif display_name < accumulator.display_name:
                accumulator.display_name = display_name

            if event.counts_towards_totals:
                for file_change in event.files:
                    accumulator.lines_added += file_change.added_lines
                    accumulator.lines_removed += file_change.removed_lines

            if event.source == EventSource.COMMIT and event.counts_towards_totals:
                accumulator.commit_count += 1
                total_commits += 1
            elif event.source == EventSource.PULL_REQUEST:
                accumulator.pr_count += 1
                total_prs += 1

        total_lines = sum(item.total_lines for item in grouped.values())
        event_basis = "pull_request" if total_prs > 0 else "commit"
        total_events = total_prs if event_basis == "pull_request" else total_commits

        contributors: list[ContributorGlobalStats] = []
        for item in grouped.values():
            line_component = (
                item.total_lines / total_lines * 100 if total_lines > 0 else 0.0
            )
            event_value = item.pr_count if event_basis == "pull_request" else item.commit_count
            event_component = (
                event_value / total_events * 100 if total_events > 0 else 0.0
            )
            percentage = round(
                LINE_WEIGHT * line_component + EVENT_WEIGHT * event_component,
                2,
            )
            contributors.append(
                ContributorGlobalStats(
                    key=item.key,
                    display_name=item.display_name,
                    is_bot=item.is_bot,
                    lines_added=item.lines_added,
                    lines_removed=item.lines_removed,
                    commit_count=item.commit_count,
                    pr_count=item.pr_count,
                    line_component=round(line_component, 2),
                    event_component=round(event_component, 2),
                    percentage=percentage,
                )
            )

        contributors.sort(key=lambda stat: (-stat.percentage, stat.display_name))
        return Section1Result(
            contributors=contributors,
            total_lines=total_lines,
            total_commits=total_commits,
            total_prs=total_prs,
            event_basis=event_basis,
        )

    def _section2(self, events: Sequence[IngestedEvent]) -> CategoryBreakdownResult:
        by_category: dict[CategoryEnum, dict[str, list[object]]] = {
            category: {} for category in CategoryEnum
        }

        for event in events:
            if event.is_ai_bot or not event.counts_towards_totals:
                continue
            if event.source == EventSource.PUSH:
                continue

            assigned: str | None = None
            if self.resolver is not None:
                assigned = self.resolver.assigned_name_for(event.author)
            if assigned:
                display_name = assigned
                key = normalize_name_key(assigned) or event.author.match_key
            else:
                display_name = event.author.name
                key = normalize_name_key(display_name) or event.author.match_key

            for file_change in event.files:
                category = classify_path(file_change.path)
                if category is None:
                    continue
                lines = file_change.added_lines + file_change.removed_lines
                if lines <= 0:
                    continue
                existing = by_category[category].get(key)
                if existing is None:
                    by_category[category][key] = [display_name, lines]
                else:
                    existing[1] = int(existing[1]) + lines

        categories: dict[CategoryEnum, list[CategoryShare]] = {}
        totals_by_category: dict[CategoryEnum, int] = {}
        for category in CategoryEnum:
            entries = by_category[category]
            total = sum(int(entry[1]) for entry in entries.values())
            totals_by_category[category] = total
            shares: list[CategoryShare] = []
            for entry in entries.values():
                display_name = str(entry[0])
                lines = int(entry[1])
                percentage = round(lines / total * 100, 2) if total > 0 else 0.0
                shares.append(
                    CategoryShare(
                        assigned_name=display_name,
                        lines=lines,
                        percentage=percentage,
                    )
                )
            shares.sort(key=lambda share: (-share.percentage, share.assigned_name))
            categories[category] = shares

        return CategoryBreakdownResult(
            categories=categories,
            totals_by_category=totals_by_category,
        )

    def analyze(self, events: Sequence[IngestedEvent]) -> AnalysisResult:
        """Analiza los eventos y devuelve Sección 1 y Sección 2 deterministas."""
        ordered = list(events)
        return AnalysisResult(
            section1=self._section1(ordered),
            section2=self._section2(ordered),
        )


def analyze_contributions(
    events: Sequence[IngestedEvent],
    *,
    identity_mappings: Sequence[IdentityMapping] | Mapping[str, str] | None = None,
    hide_bots: bool = False,
) -> AnalysisResult:
    """Fachada de cálculo con fusión de identidades opcional."""
    resolver: IdentityResolver | None = None
    if identity_mappings:
        if isinstance(identity_mappings, Mapping):
            mappings = build_identity_mappings(identity_mappings)
        else:
            mappings = list(identity_mappings)
        resolver = IdentityResolver(mappings)
    return PercentageEngine(resolver, hide_bots=hide_bots).analyze(events)
