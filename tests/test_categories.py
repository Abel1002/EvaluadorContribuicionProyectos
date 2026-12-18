"""Tests for category classification module."""

import pytest


def test_category_classification_empty():
    """Empty input should return empty list of categories."""
    from contrib.categories import classify_event
    
    result = classify_event({})
    assert isinstance(result, list)
    assert result == []


@pytest.mark.parametrize(
    "file_path,expected_category",
    [
        # Frontend triggers
        ("index.html", "frontend"),
        ("styles.css", "frontend"),
        ("app.js", "frontend"),
        ("main.tsx", "frontend"),
        ("component.vue", "frontend"),
        ("logo.svg", "frontend"),
        
        # Backend triggers
        ("app.py", "backend"),
        ("server.py", "backend"),
        ("Dockerfile", "backend"),
        ("requirements.txt", "backend"),
        ("pom.xml", "backend"),
        
        # API/infrastructure triggers
        ("api_config.json", "conexiones_api_servidores"),
        ("nginx.conf", "conexiones_api_servidores"),
        ("docker-compose.yml", "conexiones_api_servidores"),
        (".env", "conexiones_api_servidores"),
        
        # Data cleaning triggers
        ("data/records.csv", "limpieza_datos"),
        ("migrate_schema.sql", "limpieza_datos"),
        ("fixtures.json", "limpieza_datos"),
        
        # ML/Automation triggers
        ("model.pkl", "ml_ia_automatizaciones"),
        ("train_pipeline.py", "ml_ia_automatizaciones"),
        ("inferencer.onnx", "ml_ia_automatizaciones"),
    ],
)
def test_file_extension_classification(file_path, expected_category):
    """File path should be classified into correct category."""
    from contrib.categories import classify_event
    
    result = classify_event({
        "files": [file_path],
        "message": ""  # Empty message to rely on filename
    })
    
    assert len(result) == 1
    assert result[0] == expected_category


def test_bot_author_exclusion():
    """Bot authors should be excluded from contribution."""
    from contrib.categories import is_bot_author
    
    bots = ["dependabot[bot]", "github-actions[bot]"]
    
    assert is_bot_author("dependabot[bot]", {})
    assert is_bot_author("renovate-bot", {})
    assert not is_bot_author("alice", {})
    assert not is_bot_author("bob", {})
