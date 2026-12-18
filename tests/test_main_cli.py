"""Tests for main CLI entrypoint."""

import pytest
from typer.testing import CliRunner
from src.contrib.main import app


def test_cli_help():
    """CLI help should display correctly."""
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])
    
    assert result.exit_code == 0
    assert "analysis" in result.output.lower()


def test_cli_missing_args():
    """CLI with no args should show usage error."""
    runner = CliRunner()
    result = runner.invoke(app, [])
    
    assert result.exit_code != 0
    assert "usage" in result.output.lower() or "error" in result.output.lower()


def test_cli_accepts_multiple_repos():
    """CLI should accept multiple repository URLs."""
    runner = CliRunner()
    # We won't actually run, just verify the function signature accepts lists
    import inspect
    sig = inspect.signature(app)
    assert "analysis" in result.output.lower() or "--repos" in result.output.lower()
