"""Tests del clasificador determinista de las 5 categorías (ISSUE-03)."""

from __future__ import annotations

import pytest

from repo_contrib.classifier import classify_file, classify_path
from repo_contrib.models import CategoryEnum


@pytest.mark.parametrize(
    "path",
    [
        "src/components/Button.tsx",
        "public/index.html",
        "src/styles/main.css",
        "src/App.vue",
        "src/utils/format.js",
        "src/pages/home.jsx",
        "src/widgets/Chart.svelte",
    ],
)
def test_frontend_extensions(path: str):
    assert classify_path(path) == CategoryEnum.FRONTEND


@pytest.mark.parametrize(
    "path",
    [
        "src/services/user_service.py",
        "src/api/routes.py",
        "api/src/Main.java",
        "internal/db/repo.go",
        "src/domain/order.rb",
    ],
)
def test_backend_extensions(path: str):
    assert classify_path(path) == CategoryEnum.BACKEND


@pytest.mark.parametrize(
    "path",
    [
        "src/api/client.js",
        "src/services/billing-service.ts",
        "src/sockets/chat_socket.js",
        "deploy/app_server.py",
        "schema.graphql",
        "proto/service.proto",
        "Dockerfile",
        "docker-compose.yml",
        "openapi.yaml",
        "src/webhooks/github_handler.py",
    ],
)
def test_api_server_paths_and_protocol_files(path: str):
    assert classify_path(path) == CategoryEnum.CONNECTIONS_API_SERVERS


@pytest.mark.parametrize(
    "path",
    [
        "etl/load_data.py",
        "scripts/backup.sh",
        "migrations/001_init.sql",
        "data/users.csv",
        "src/jobs/clean_users.py",
        "src/etl_pipeline.py",
        "db/seed_data.py",
    ],
)
def test_data_cleanup_paths_and_extensions(path: str):
    assert classify_path(path) == CategoryEnum.DATA_CLEANUP


@pytest.mark.parametrize(
    "path",
    [
        "notebooks/eda.ipynb",
        "ml/train_model.py",
        ".github/workflows/ci.yml",
        "src/agents/planner.py",
        "automation/rpa_flow.py",
        "src/inference/predict.py",
    ],
)
def test_ml_automation_paths_and_notebooks(path: str):
    assert classify_path(path) == CategoryEnum.ML_IA_AUTOMATIZACIONES


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "docs/guia.md",
        "assets/logo.png",
        "src/logo.svg",
        "pyproject.toml",
        "package.json",
        "tsconfig.json",
        ".gitignore",
        ".env.example",
        "requirements.txt",
        "LICENSE",
        "src/config/settings.yaml",
        "CHANGELOG.md",
    ],
)
def test_readme_images_and_generic_configs_are_outside_categories(path: str):
    assert classify_path(path) is None
    assert classify_file(path) is None


def test_classification_is_deterministic_and_case_insensitive():
    assert classify_path("SRC/COMPONENTS/BUTTON.TSX") == CategoryEnum.FRONTEND
    assert classify_path("ETL/Load.py") == CategoryEnum.DATA_CLEANUP
    assert classify_path("ML/Train.py") == CategoryEnum.ML_IA_AUTOMATIZACIONES
    first = classify_path("src/services/user_service.py")
    for _ in range(5):
        assert classify_path("src/services/user_service.py") == first == CategoryEnum.BACKEND
