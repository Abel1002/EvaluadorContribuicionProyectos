"""Clasificador determinista de rutas en las 5 categorías técnicas (ISSUE-03)."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from repo_contrib.models import CategoryEnum

DOC_EXTENSIONS = frozenset(
    {".md", ".markdown", ".rst", ".adoc", ".txt", ".pdf", ".doc", ".docx"}
)
MEDIA_EXTENSIONS = frozenset(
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
        ".svg",
        ".psd",
        ".heic",
        ".mp3",
        ".wav",
        ".ogg",
        ".mp4",
        ".mov",
        ".avi",
        ".webm",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
    }
)

DOC_DIRS = frozenset({"docs", "doc", "documentation"})
DOC_BASENAME_PREFIXES = (
    "readme",
    "license",
    "licence",
    "changelog",
    "contributing",
    "code_of_conduct",
    "authors",
    "notice",
)

GENERIC_CONFIG_BASENAMES = frozenset(
    {
        "pyproject.toml",
        "setup.cfg",
        "setup.py",
        "tox.ini",
        "pytest.ini",
        "alembic.ini",
        ".gitignore",
        ".gitattributes",
        ".editorconfig",
        ".dockerignore",
        ".gitlab-ci.yml",
        "package.json",
        "package-lock.json",
        "npm-shrinkwrap.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "bun.lockb",
        "bun.lock",
        "uv.lock",
        "poetry.lock",
        "pipfile",
        "pipfile.lock",
        "tsconfig.json",
        "tsconfig.base.json",
        "composer.json",
        "composer.lock",
        "gemfile",
        "gemfile.lock",
        "go.mod",
        "go.sum",
        "cargo.toml",
        "cargo.lock",
        "pom.xml",
        "build.gradle",
        "settings.gradle",
        "makefile",
        ".npmrc",
        ".nvmrc",
        ".python-version",
        ".tool-versions",
        ".prettierrc",
        ".eslintrc",
        "flake.lock",
        "requirements.txt",
    }
)
GENERIC_CONFIG_PREFIXES = (
    ".env",
    "requirements",
    "tsconfig.",
    "vite.config.",
    "webpack.config.",
    "eslint.config.",
    "jest.config.",
    "babel.config.",
    "next.config.",
    "postcss.config.",
    "tailwind.config.",
    "prettier.config.",
)
GENERIC_CONFIG_EXACT_OR_PREFIXES = (".prettierrc", ".eslintrc", ".babelrc")

FRONTEND_EXTENSIONS = frozenset(
    {
        ".html",
        ".htm",
        ".css",
        ".scss",
        ".sass",
        ".less",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".vue",
        ".svelte",
        ".astro",
        ".ejs",
        ".pug",
        ".jade",
        ".hbs",
        ".twig",
        ".wxml",
        ".wxss",
    }
)
BACKEND_EXTENSIONS = frozenset(
    {
        ".py",
        ".java",
        ".go",
        ".rs",
        ".c",
        ".cpp",
        ".cc",
        ".h",
        ".hpp",
        ".cs",
        ".php",
        ".rb",
        ".swift",
        ".kt",
        ".kts",
        ".scala",
        ".pl",
        ".lua",
        ".r",
        ".dart",
    }
)

ML_DIRS = frozenset(
    {
        "ml",
        "ai",
        "notebooks",
        "notebook",
        "training",
        "models",
        "agents",
        "prompts",
        "pipelines",
        "automations",
        "automation",
        "inference",
    }
)
ML_STEM_TOKENS = (
    "train",
    "model",
    "inference",
    "predict",
    "llm",
    "agent",
    "prompt",
    "automation",
)
DATA_DIRS = frozenset(
    {"etl", "migrations", "migration", "data", "scripts", "seeds"}
)
DATA_EXTENSIONS = frozenset(
    {".sql", ".csv", ".tsv", ".jsonl", ".ndjson", ".sh", ".bash", ".zsh", ".ps1", ".bat"}
)
DATA_STEM_PREFIXES = (
    "clean",
    "etl",
    "migrat",
    "seed",
    "normalize",
    "sanitize",
    "backup",
)
CONNECTIONS_DIRS = frozenset(
    {
        "webhooks",
        "sockets",
        "integrations",
        "k8s",
        "kubernetes",
        "helm",
        "gateway",
        "gateways",
    }
)
CONNECTIONS_EXTENSIONS = frozenset({".graphql", ".gql", ".proto", ".wsdl", ".avsc"})
CONNECTIONS_PATTERNS = (
    re.compile(r"^openapi.*\.(ya?ml|json)$"),
    re.compile(r"^swagger.*\.(ya?ml|json)$"),
    re.compile(r"^docker-compose.*\.ya?ml$"),
    re.compile(r"^dockerfile.*$"),
    re.compile(r".*\.dockerfile$"),
    re.compile(r".*_server\.py$"),
    re.compile(r".*server.*\.py$"),
    re.compile(r".*-service\.ts$"),
    re.compile(r".*_socket\.(js|ts|jsx|tsx|py)$"),
    re.compile(r".*api.*\.(js|ts|jsx|tsx)$"),
)


def _split_path(path: str) -> tuple[list[str], str]:
    normalized = path.replace("\\", "/").strip().strip("/").lower()
    parts = [part for part in normalized.split("/") if part]
    basename = parts[-1] if parts else ""
    return parts[:-1], basename


def _stem(basename: str) -> str:
    return PurePosixPath(basename).stem


def _has_token(stem: str, tokens: tuple[str, ...]) -> bool:
    for token in tokens:
        pattern = rf"(^|[_\-.]){re.escape(token)}([_\-.\d]|$)"
        if re.search(pattern, stem):
            return True
    return False


def _is_docs_or_generic_config(dirs: list[str], basename: str, suffix: str) -> bool:
    if any(directory in DOC_DIRS for directory in dirs):
        return True
    if basename.startswith(DOC_BASENAME_PREFIXES):
        return True
    if suffix in DOC_EXTENSIONS or suffix in MEDIA_EXTENSIONS:
        return True
    if basename in GENERIC_CONFIG_BASENAMES:
        return True
    if basename.startswith(GENERIC_CONFIG_PREFIXES):
        return True
    if basename.startswith(GENERIC_CONFIG_EXACT_OR_PREFIXES):
        return True
    return False


def classify_path(path: str) -> CategoryEnum | None:
    """Clasifica una ruta en una de las 5 categorías; ``None`` si queda fuera."""
    dirs, basename = _split_path(path)
    if not basename:
        return None
    suffix = PurePosixPath(basename).suffix
    stem = _stem(basename)

    if _is_docs_or_generic_config(dirs, basename, suffix):
        return None

    # Reglas específicas por ruta/nombre (prioridad sobre la extensión).
    if suffix == ".ipynb":
        return CategoryEnum.ML_IA_AUTOMATIZACIONES
    if any(directory in ML_DIRS for directory in dirs):
        return CategoryEnum.ML_IA_AUTOMATIZACIONES
    if ".github" in dirs and "workflows" in dirs and suffix in {".yml", ".yaml"}:
        return CategoryEnum.ML_IA_AUTOMATIZACIONES
    if _has_token(stem, ML_STEM_TOKENS):
        return CategoryEnum.ML_IA_AUTOMATIZACIONES

    if suffix in DATA_EXTENSIONS:
        return CategoryEnum.DATA_CLEANUP
    if any(directory in DATA_DIRS for directory in dirs):
        return CategoryEnum.DATA_CLEANUP
    if stem.startswith(DATA_STEM_PREFIXES):
        return CategoryEnum.DATA_CLEANUP

    if suffix in CONNECTIONS_EXTENSIONS:
        return CategoryEnum.CONNECTIONS_API_SERVERS
    if any(directory in CONNECTIONS_DIRS for directory in dirs):
        return CategoryEnum.CONNECTIONS_API_SERVERS
    if any(pattern.match(basename) for pattern in CONNECTIONS_PATTERNS):
        return CategoryEnum.CONNECTIONS_API_SERVERS
    if "api" in dirs and suffix in {".js", ".ts", ".jsx", ".tsx"}:
        return CategoryEnum.CONNECTIONS_API_SERVERS

    if suffix in FRONTEND_EXTENSIONS:
        return CategoryEnum.FRONTEND
    if suffix in BACKEND_EXTENSIONS:
        return CategoryEnum.BACKEND
    return None


classify_file = classify_path
