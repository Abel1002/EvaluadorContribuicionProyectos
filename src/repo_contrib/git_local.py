"""Ingesta Git local determinista: URLs, caché, commits y diffs (ISSUE-02)."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from repo_contrib.ingest_models import (
    AuthorIdentity,
    ChangeType,
    EventSource,
    FileChange,
    IngestedEvent,
    to_utc_iso,
)

DEFAULT_TIMEOUT_SECONDS = 300.0

_HTTPS_GITHUB_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
_SSH_GITHUB_RE = re.compile(
    r"^git@github\.com:(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)

LOCKFILES = frozenset(
    {
        "package-lock.json",
        "npm-shrinkwrap.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "bun.lockb",
        "bun.lock",
        "uv.lock",
        "poetry.lock",
        "pipfile.lock",
        "cargo.lock",
        "composer.lock",
        "gemfile.lock",
        "flake.lock",
        "packages.lock.json",
        "mix.lock",
        "go.sum",
    }
)

EXCLUDED_DIRS = frozenset(
    {
        "node_modules",
        ".venv",
        "venv",
        "dist",
        "build",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".next",
        ".nuxt",
        "coverage",
        ".tox",
        ".cache",
        ".parcel-cache",
        "target",
        ".eggs",
        "site-packages",
    }
)

BINARY_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".ico",
        ".webp",
        ".tiff",
        ".tif",
        ".psd",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".jar",
        ".war",
        ".class",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".pyc",
        ".pyo",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".mp3",
        ".mp4",
        ".mov",
        ".avi",
        ".wav",
        ".ogg",
        ".webm",
        ".sqlite",
        ".db",
        ".pth",
        ".pt",
        ".h5",
        ".pb",
        ".pkl",
        ".pickle",
        ".onnx",
        ".mlmodel",
        ".parquet",
        ".feather",
        ".arrow",
        ".wasm",
    }
)

LOG_FORMAT = "%H%x1f%an%x1f%ae%x1f%aI%x1f%s%x1f%b%x1e"
_CO_AUTHOR_RE = re.compile(
    r"^\s*co-authored-by:\s*(.*?)\s*<([^<>\s]+)>\s*$",
    re.IGNORECASE | re.MULTILINE,
)


class GitIngestError(RuntimeError):
    """Error base de la ingesta con Git local."""


class GitCommandError(GitIngestError):
    """Un comando de Git terminó con código de salida distinto de cero."""

    def __init__(self, args: list[str], returncode: int, stderr: str) -> None:
        self.command = [str(arg) for arg in args]
        self.returncode = returncode
        self.stderr = stderr
        command_text = " ".join(self.command)
        message = f"Comando Git falló (código {returncode}): {command_text}"
        if stderr:
            message = f"{message} — {stderr}"
        super().__init__(message)


class GitTimeoutError(GitIngestError):
    """Un comando de Git excedió el timeout configurado."""

    def __init__(self, args: list[str], timeout: float) -> None:
        self.command = [str(arg) for arg in args]
        self.timeout = timeout
        command_text = " ".join(self.command)
        super().__init__(
            f"Tiempo de espera agotado ({timeout}s) ejecutando: {command_text}"
        )


def parse_github_url(url: str) -> str:
    """Normaliza una URL de GitHub HTTPS o SSH a ``owner/repo``."""
    raw = (url or "").strip()
    for pattern in (_HTTPS_GITHUB_RE, _SSH_GITHUB_RE):
        match = pattern.match(raw)
        if match is not None:
            owner = match.group("owner").strip()
            repo = match.group("repo").strip()
            if owner and repo:
                return f"{owner}/{repo}"
    raise ValueError(f"URL no válida para GitHub: {url}")


def cache_dir_for(repo_slug: str, cache_root: Path) -> Path:
    """Calcula y crea el directorio de caché ``<cache_root>/<owner>-<repo>``."""
    safe_name = repo_slug.replace("/", "-").lower()
    path = Path(cache_root) / safe_name
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_excluded_path(path: str) -> bool:
    """True si la ruta es lockfile o pertenece a directorios generados/excluidos."""
    normalized = path.replace("\\", "/").strip().strip("/")
    if not normalized:
        return True
    parts = [part for part in normalized.lower().split("/") if part]
    if not parts:
        return True
    basename = parts[-1]
    if basename in LOCKFILES or basename.endswith(".lock"):
        return True
    directories = parts[:-1]
    if any(directory in EXCLUDED_DIRS for directory in directories):
        return True
    return any(directory.endswith(".egg-info") for directory in directories)


def is_binary_path(path: str) -> bool:
    """True si la extensión o el nombre del archivo corresponde a un binario conocido."""
    normalized = path.replace("\\", "/").strip().lower()
    if not normalized:
        return False
    basename = normalized.rsplit("/", 1)[-1]
    if basename in {".ds_store", "thumbs.db"}:
        return True
    return Path(basename).suffix in BINARY_EXTENSIONS


def parse_co_authored_by(message: str) -> list[AuthorIdentity]:
    """Extrae trailers ``Co-Authored-By: Nombre <email>`` como metadatos.

    Si el nombre falta, se usa la parte local del email. Nunca decide si un
    autor es bot (DEC-05).
    """
    if not message:
        return []
    coauthors: list[AuthorIdentity] = []
    seen: set[tuple[str, str]] = set()
    for match in _CO_AUTHOR_RE.finditer(message):
        raw_name = match.group(1).strip()
        email = match.group(2).strip()
        if not email:
            continue
        name = raw_name or email.split("@", 1)[0].strip()
        if not name:
            continue
        key = (name.casefold(), email.casefold())
        if key in seen:
            continue
        seen.add(key)
        coauthors.append(AuthorIdentity(name=name, email=email))
    return coauthors


class GitLocalIngestor:
    """Clona/actualiza un repositorio y extrae eventos de commit deterministas."""

    def __init__(
        self,
        repo_url: str,
        cache_root: Path | str = Path("cache"),
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        runner: Callable[..., Any] | None = None,
    ) -> None:
        self.repo_url = repo_url
        self.cache_root = Path(cache_root)
        self.timeout = timeout
        self._runner = runner
        self.warnings: list[str] = []

    @property
    def repo_slug(self) -> str:
        return parse_github_url(self.repo_url)

    @property
    def repo_path(self) -> Path:
        return cache_dir_for(self.repo_slug, self.cache_root).resolve()

    def _run(self, args: list[str]) -> str:
        """Único punto de invocación de procesos: siempre lista de argumentos."""
        runner = self._runner or subprocess.run
        try:
            completed = runner(
                args,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise GitTimeoutError(args, self.timeout) from exc
        except FileNotFoundError as exc:
            raise GitIngestError("Git no está instalado o no está en PATH") from exc

        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        if completed.returncode != 0:
            raise GitCommandError(args, completed.returncode, stderr.strip()[:2000])
        return stdout

    def _resolve_default_branch(self, repo_path: Path) -> str:
        base = ["git", "-C", str(repo_path)]
        try:
            output = self._run(
                [*base, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"]
            )
            branch = output.strip()
            if branch:
                return branch
        except GitCommandError:
            pass
        for candidate in ("origin/main", "origin/master"):
            try:
                self._run([*base, "rev-parse", "--verify", candidate])
                return candidate
            except GitCommandError:
                continue
        fallback_args = [
            *base,
            "symbolic-ref",
            "--quiet",
            "--short",
            "refs/remotes/origin/HEAD",
        ]
        raise GitCommandError(
            fallback_args,
            1,
            f"No se pudo determinar la rama por defecto en {repo_path}",
        )

    def ensure_repo(self) -> Path:
        """Clona el repositorio si falta o lo actualiza con fetch + reset --hard."""
        repo_path = self.repo_path
        if not (repo_path / ".git").exists():
            self._run(["git", "clone", "--quiet", self.repo_url, str(repo_path)])
            return repo_path

        self._run(
            ["git", "-C", str(repo_path), "fetch", "--prune", "--quiet", "origin"]
        )
        branch = self._resolve_default_branch(repo_path)
        self._run(
            ["git", "-C", str(repo_path), "reset", "--hard", "--quiet", branch]
        )
        return repo_path

    def _log_args(self, max_commits: int | None) -> list[str]:
        args = [
            "git",
            "-C",
            str(self.repo_path),
            "-c",
            "core.quotepath=false",
            "log",
            "--no-merges",
            "--date=iso-strict",
            f"--format={LOG_FORMAT}",
        ]
        if max_commits is not None:
            args.extend(["-n", str(max_commits)])
        return args

    def _iter_log_records(
        self, output: str, *, collect_warnings: bool
    ) -> list[tuple[str, str, str, str, str, str]]:
        records: list[tuple[str, str, str, str, str, str]] = []
        for raw in output.split("\x1e"):
            trimmed = raw.strip("\r\n")
            if not trimmed.strip():
                continue
            fields = [field.strip() for field in trimmed.split("\x1f")]
            if len(fields) != 6:
                if collect_warnings:
                    self.warnings.append(
                        f"Registro de git log malformado ignorado ({len(fields)} campos)."
                    )
                continue
            sha, name, email, date, subject, body = fields
            if not sha or not name:
                if collect_warnings:
                    self.warnings.append(
                        "Registro de git log sin sha o autor; ignorado."
                    )
                continue
            records.append((sha, name, email, date, subject, body))
        return records

    def list_commit_shas(self, *, max_commits: int | None = None) -> list[str]:
        """SHA de commits sin merges en el orden de ``git log``, sin duplicados."""
        output = self._run(self._log_args(max_commits))
        seen: set[str] = set()
        shas: list[str] = []
        for raw in output.split("\x1e"):
            trimmed = raw.strip("\r\n")
            if not trimmed.strip():
                continue
            sha = trimmed.split("\x1f", 1)[0].strip()
            if sha and sha not in seen:
                seen.add(sha)
                shas.append(sha)
        return shas

    def _commit_files(self, sha: str) -> list[FileChange]:
        base = [
            "git",
            "-C",
            str(self.repo_path),
            "-c",
            "core.quotepath=false",
            "diff-tree",
            "--no-commit-id",
            "-r",
            "--root",
            "--no-renames",
        ]
        name_status_output = self._run([*base, "--name-status", sha])
        numstat_output = self._run([*base, "--numstat", sha])

        stats: dict[str, tuple[int, int, bool]] = {}
        for line in numstat_output.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            added_raw = parts[0].strip()
            removed_raw = parts[1].strip()
            path = parts[-1].strip()
            if not path:
                continue
            if added_raw == "-" or removed_raw == "-":
                stats[path] = (0, 0, True)
                continue
            try:
                stats[path] = (
                    max(int(added_raw), 0),
                    max(int(removed_raw), 0),
                    False,
                )
            except ValueError:
                stats[path] = (0, 0, True)

        files: list[FileChange] = []
        seen: set[str] = set()
        for line in name_status_output.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            status = parts[0].strip().upper()
            path = parts[-1].strip()
            if not path or path in seen:
                continue
            seen.add(path)
            if is_excluded_path(path) or is_binary_path(path):
                continue
            added, removed, is_binary = stats.get(path, (0, 0, False))
            if is_binary:
                continue
            if status.startswith("A"):
                change_type = ChangeType.ADD
            elif status.startswith("D"):
                change_type = ChangeType.DELETE
            else:
                change_type = ChangeType.MODIFY
            files.append(
                FileChange(
                    path=path,
                    change_type=change_type,
                    added_lines=added,
                    removed_lines=removed,
                )
            )
        return files

    def extract_events(self, *, max_commits: int | None = None) -> list[IngestedEvent]:
        """Extrae commits con autor, fecha UTC, archivos, tipos y líneas."""
        self.warnings = []
        output = self._run(self._log_args(max_commits))
        events: list[IngestedEvent] = []
        for sha, name, email, date, subject, body in self._iter_log_records(
            output, collect_warnings=True
        ):
            try:
                timestamp = to_utc_iso(date)
            except ValueError:
                self.warnings.append(
                    f"Fecha inválida en commit {sha}; registro ignorado."
                )
                continue
            message = subject if not body else f"{subject}\n\n{body}"
            files = self._commit_files(sha)
            events.append(
                IngestedEvent(
                    source=EventSource.COMMIT,
                    identifier=sha,
                    author=AuthorIdentity(name=name, email=email or None),
                    timestamp=timestamp,
                    message=message,
                    files=files,
                    co_authored_by=parse_co_authored_by(body),
                    counts_towards_totals=True,
                )
            )
        events.sort(key=lambda event: (event.timestamp, event.source.value, event.identifier))
        return events
