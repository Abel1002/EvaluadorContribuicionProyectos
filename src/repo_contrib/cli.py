"""CLI interactiva repo-contrib: análisis, prompts y PDF (ISSUE-05)."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from repo_contrib.bot_detector import BotDetector
from repo_contrib.config import DEFAULT_OLLAMA_MODEL, ConfigLoader, LLMProviderName
from repo_contrib.identity import IdentityResolver, normalize_name_key
from repo_contrib.ingest import DEFAULT_CONFIG_PATH, ingest_repository
from repo_contrib.ingest_models import AuthorIdentity, IngestedEvent, RepoIngestResult
from repo_contrib.llm_providers import build_narrative_generator
from repo_contrib.models import CategoryEnum, IdentityMapping, PersonNarrative
from repo_contrib.pdf_generator import build_report_content, write_report_pdf
from repo_contrib.percentage_engine import (
    AnalysisResult,
    analyze_contributions,
)

IGNORE_COMMANDS = frozenset({"ignorar", "ignore", "omitir"})
BATCH_COMMANDS = frozenset({"batch"})

app = typer.Typer(
    add_completion=False,
    help="Análisis determinista de contribución de repositorios de GitHub.",
)


@app.callback()
def _main() -> None:
    """Análisis determinista de contribución de repositorios de GitHub."""


def _author_tokens(author: AuthorIdentity) -> list[str]:
    tokens: list[str] = []
    for value in (author.username, author.email, author.name):
        if not value or not value.strip():
            continue
        cleaned = value.strip()
        if cleaned not in tokens:
            tokens.append(cleaned)
        if "@" in cleaned:
            local = cleaned.split("@", 1)[0].strip()
            if local and local not in tokens:
                tokens.append(local)
    return tokens


def _author_keys(author: AuthorIdentity) -> set[str]:
    keys: set[str] = set()
    for token in _author_tokens(author):
        keys.add(token.casefold())
        keys.add(normalize_name_key(token))
    return keys


def _is_ignored(author: AuthorIdentity, ignored_keys: set[str]) -> bool:
    return bool(_author_keys(author) & ignored_keys)


def _ignore_author(author: AuthorIdentity, ignored_keys: set[str]) -> None:
    ignored_keys.update(_author_keys(author))


def _author_label(author: AuthorIdentity) -> str:
    alias = author.username or author.email or author.name
    if author.name and alias != author.name:
        return f"{author.name} ({alias})"
    return alias


def _display_contributors(
    console: Console,
    result: RepoIngestResult,
    detector: BotDetector,
) -> None:
    table = Table(title=f"Contribuidores detectados en {result.repo_slug}")
    table.add_column("Tipo")
    table.add_column("Username/Login")
    table.add_column("Email")
    table.add_column("Nombre")
    for author in result.authors:
        is_bot = detector.is_ai_bot(author)
        table.add_row(
            "IA/Bot" if is_bot else "Humano",
            author.username or "-",
            author.email or "-",
            author.name,
        )
    console.print(table)


def _parse_batch(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for chunk in text.replace("\n", ";").split(";"):
        item = chunk.strip()
        if not item or "=" not in item:
            continue
        alias, name = item.split("=", 1)
        alias_clean = alias.strip()
        name_clean = name.strip()
        if not alias_clean or not name_clean:
            continue
        parsed[normalize_name_key(alias_clean)] = name_clean
    return parsed


def _batch_value_for(
    author: AuthorIdentity,
    assignments: dict[str, str],
) -> str | None:
    keys = _author_keys(author)
    for alias_key, value in assignments.items():
        if alias_key and alias_key in keys:
            return value
    return None


def _apply_identity(
    author: AuthorIdentity,
    answer: str,
    mappings: list[IdentityMapping],
    ignored_keys: set[str],
) -> str | None:
    cleaned = answer.strip()
    if cleaned.casefold() in IGNORE_COMMANDS:
        _ignore_author(author, ignored_keys)
        return None
    canonical = IdentityResolver(mappings).fuse_name(cleaned)
    alias = (author.username or author.name or author.email or "").strip()
    email = author.email.strip() if author.email and author.email.strip() else None
    mappings.append(
        IdentityMapping(username=alias, email=email, assigned_name=canonical)
    )
    return canonical


def _prompt_repository_identities(
    console: Console,
    result: RepoIngestResult,
    detector: BotDetector,
    mappings: list[IdentityMapping],
    ignored_keys: set[str],
) -> None:
    _display_contributors(console, result, detector)
    resolver = IdentityResolver(mappings)
    pending: list[AuthorIdentity] = []
    for author in result.authors:
        if detector.is_ai_bot(author):
            continue
        if _is_ignored(author, ignored_keys):
            continue
        if resolver.assigned_name_for(author) is not None:
            continue
        pending.append(author)
    if not pending:
        return

    index = 0
    while index < len(pending):
        author = pending[index]
        label = _author_label(author)
        raw_answer = typer.prompt(
            f"Nombre real asignado para {label} (o 'ignorar', o 'batch')"
        )
        command = raw_answer.strip().casefold()
        if command in BATCH_COMMANDS:
            batch_text = typer.prompt("Asignaciones en lote (alias=Nombre; ...)")
            assignments = _parse_batch(batch_text)
            unresolved: list[AuthorIdentity] = []
            for candidate in pending[index:]:
                value = _batch_value_for(candidate, assignments)
                if value is None:
                    unresolved.append(candidate)
                    continue
                canonical = _apply_identity(
                    candidate, value, mappings, ignored_keys
                )
                if canonical is None:
                    typer.echo(f"  {_author_label(candidate)}: ignorado")
                else:
                    typer.echo(
                        f"  {_author_label(candidate)}: {canonical}"
                    )
            pending = pending[:index] + unresolved
            continue
        if not raw_answer.strip():
            typer.echo("El nombre asignado no puede estar vacío.")
            continue
        canonical = _apply_identity(author, raw_answer, mappings, ignored_keys)
        if canonical is None:
            typer.echo(f"  {label}: ignorado")
        else:
            typer.echo(f"  {label}: {canonical}")
        index += 1


def _prompt_group_name() -> str:
    while True:
        answer = typer.prompt("Nombre del grupo")
        cleaned = answer.strip()
        if cleaned:
            return cleaned
        typer.echo("El nombre del grupo no puede estar vacío.")


def _category_lines_for(
    analysis: AnalysisResult,
    assigned_name: str,
) -> list[tuple[str, int]]:
    result: list[tuple[str, int]] = []
    for category in CategoryEnum:
        shares = analysis.section2.categories.get(category, [])
        lines = sum(
            share.lines
            for share in shares
            if share.assigned_name == assigned_name
        )
        if lines > 0:
            result.append((category.value, lines))
    return result


def _narrative_context(row, analysis: AnalysisResult) -> str:
    parts = [
        f"Líneas añadidas: {row.lines_added}.",
        f"Líneas eliminadas: {row.lines_removed}.",
        f"Commits: {row.commit_count}.",
        f"Pull requests: {row.pr_count}.",
    ]
    category_parts = _category_lines_for(analysis, row.display_name)
    if category_parts:
        joined = ", ".join(
            f"{name} ({lines} líneas)" for name, lines in category_parts
        )
        parts.append(f"Categorías con cambios: {joined}.")
    else:
        parts.append("Sin cambios en las cinco categorías técnicas.")
    return " ".join(parts)


def _forbidden_tokens_by_name(
    events: list[IngestedEvent],
    mappings: list[IdentityMapping],
    resolver: IdentityResolver,
) -> dict[str, set[str]]:
    tokens: dict[str, set[str]] = {}
    for mapping in mappings:
        canonical = resolver.fuse_name(mapping.assigned_name)
        bucket = tokens.setdefault(canonical, set())
        for value in (mapping.username, mapping.email):
            if value and value.strip():
                bucket.add(value.strip())
                if "@" in value:
                    local = value.split("@", 1)[0].strip()
                    if local:
                        bucket.add(local)
    for event in events:
        if event.is_ai_bot:
            continue
        assigned = resolver.assigned_name_for(event.author)
        if not assigned:
            continue
        bucket = tokens.setdefault(assigned, set())
        for token in _author_tokens(event.author):
            bucket.add(token)
    return tokens


@app.command()
def analyze(
    urls: list[str] = typer.Argument(
        ...,
        help="URLs de repositorios GitHub a analizar.",
    ),
    provider: LLMProviderName | None = typer.Option(
        None,
        "--provider",
        help="Proveedor LLM: ollama (local, por defecto), claude-cli o anthropic.",
    ),
    model: str | None = typer.Option(
        None,
        "--model",
        "-m",
        help=f"Modelo del proveedor (ollama: {DEFAULT_OLLAMA_MODEL}; claude-cli: sonnet).",
    ),
    out: Path = typer.Option(
        Path("./informes"),
        "--out",
        "-o",
        help="Directorio de salida del PDF.",
    ),
    hide_bots: bool = typer.Option(
        False,
        "--hide-bots",
        help="Oculta bots/IA en la Sección 1.",
    ),
    cache_dir: Path = typer.Option(
        Path("./cache"),
        "--cache-dir",
        help="Directorio de caché de clones Git.",
    ),
    config: Path = typer.Option(
        DEFAULT_CONFIG_PATH,
        "--config",
        help="YAML de categorías y bots.",
    ),
    ollama_url: str | None = typer.Option(
        None,
        "--ollama-url",
        help="URL local de Ollama (por defecto la del YAML).",
    ),
    ollama_timeout: float | None = typer.Option(
        None,
        "--ollama-timeout",
        help="Timeout por llamada al LLM en segundos (por defecto el del YAML).",
    ),
) -> None:
    """Analiza repositorios, pide nombres interactivamente y genera el PDF."""
    console = Console()
    try:
        detector = BotDetector.from_yaml(config)
        llm_config = ConfigLoader.load_from_yaml(config).llm
        mappings: list[IdentityMapping] = []
        ignored_keys: set[str] = set()
        group_name: str | None = None
        all_events: list[IngestedEvent] = []

        for url in urls:
            repo_result = ingest_repository(
                url,
                cache_root=cache_dir,
                config_path=config,
                detector=detector,
            )
            for warning in repo_result.warnings:
                typer.echo(f"Advertencia: {warning}")
            _prompt_repository_identities(
                console,
                repo_result,
                detector,
                mappings,
                ignored_keys,
            )
            all_events.extend(repo_result.events)
            if group_name is None:
                group_name = _prompt_group_name()

        resolver = IdentityResolver(mappings)
        filtered_events = [
            event
            for event in all_events
            if event.is_ai_bot or not _is_ignored(event.author, ignored_keys)
        ]
        analysis = analyze_contributions(
            filtered_events,
            identity_mappings=mappings,
            hide_bots=hide_bots,
        )
        forbidden = _forbidden_tokens_by_name(
            filtered_events,
            mappings,
            resolver,
        )
        human_rows = [
            row
            for row in analysis.section1.contributors
            if not row.is_bot
        ]
        narratives: list[PersonNarrative] = []
        with build_narrative_generator(
            llm_config,
            provider=provider,
            model=model,
            ollama_url=ollama_url,
            timeout=ollama_timeout,
        ) as generator:
            typer.echo(
                f"Proveedor LLM: {generator.provider.name} "
                f"(modelo: {generator.provider.model})"
            )
            for row in human_rows:
                context = _narrative_context(row, analysis)
                tokens = sorted(forbidden.get(row.display_name, set()))
                narratives.append(
                    generator.generate_narrative(
                        row.display_name,
                        context,
                        forbidden_tokens=tokens,
                    )
                )
            for warning in generator.warnings:
                typer.echo(f"Advertencia: {warning}")

        report = build_report_content(
            group_name or "Grupo",
            analysis,
            narratives,
            hide_bots=hide_bots,
        )
        pdf_path = write_report_pdf(report, out)
        typer.echo(report.title)
        typer.echo(report.subtitle)
        typer.echo(f"Informe PDF generado: {pdf_path}")
    except typer.Exit:
        raise
    except Exception as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc


if __name__ == "__main__":
    app()
