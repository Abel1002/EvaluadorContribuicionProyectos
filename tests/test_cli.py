"""Tests de la CLI interactiva y su flujo E2E (ISSUE-05)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from typer.testing import CliRunner

from repo_contrib import cli as cli_module
from repo_contrib.cli import app

REPO_URL = "https://github.com/owner/repo.git"
PULLS_URL = "https://api.github.com/repos/owner/repo/pulls"
EVENTS_URL = "https://api.github.com/repos/owner/repo/events"
OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"


def _git_record(
    sha: str,
    name: str,
    email: str,
    timestamp: str,
    subject: str = "feat: cambio",
) -> str:
    return "\x1f".join([sha, name, email, timestamp, subject, ""]) + "\x1e"


class FakeGit:
    """Simula ``subprocess.run`` para los comandos Git locales."""

    def __init__(
        self,
        records: list[str],
        name_status: dict[str, str],
        numstat: dict[str, str],
    ) -> None:
        self.log_output = "".join(records)
        self.name_status = name_status
        self.numstat = numstat
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        if "log" in args:
            return subprocess.CompletedProcess(
                args,
                0,
                stdout=self.log_output,
                stderr="",
            )
        sha = args[-1]
        if "--name-status" in args:
            return subprocess.CompletedProcess(
                args,
                0,
                stdout=self.name_status.get(sha, ""),
                stderr="",
            )
        if "--numstat" in args:
            return subprocess.CompletedProcess(
                args,
                0,
                stdout=self.numstat.get(sha, ""),
                stderr="",
            )
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")


def _pr_json(
    number: int = 7,
    login: str = "luis-dev",
    merge_sha: str = "merge777",
) -> dict[str, Any]:
    return {
        "number": number,
        "title": "Añade frontend",
        "user": {"login": login},
        "merge_commit_sha": merge_sha,
        "head": {"sha": "head777"},
        "merged_at": "2026-01-02T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
        "created_at": "2026-01-01T00:00:00Z",
        "state": "closed",
    }


def _mock_github(
    pulls: list[dict[str, Any]] | None = None,
    events: list[dict[str, Any]] | None = None,
    files_by_pr: dict[int, list[dict[str, Any]]] | None = None,
    router: Any = respx,
) -> None:
    """Registra las rutas de GitHub en ``router`` (por defecto el router global de respx)."""
    router.get(PULLS_URL).mock(
        return_value=httpx.Response(200, json=list(pulls or []))
    )
    for number, files in (files_by_pr or {}).items():
        router.get(f"{PULLS_URL}/{number}/files").mock(
            return_value=httpx.Response(200, json=list(files))
        )
    router.get(EVENTS_URL).mock(
        return_value=httpx.Response(200, json=list(events or []))
    )


def _ollama_handler(request: httpx.Request) -> httpx.Response:
    payload = json.loads(request.content.decode("utf-8"))
    user_content = payload["messages"][1]["content"]
    name = user_content.splitlines()[0].removeprefix("Nombre asignado: ").strip()
    content = f"{name} ha contribuido en las áreas técnicas del proyecto."
    return httpx.Response(
        200,
        json={"message": {"role": "assistant", "content": content}},
    )


def _capture_reports(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    captured: list[Any] = []
    original = cli_module.write_report_pdf

    def wrapper(report, output_dir, *, now=None):
        captured.append(report)
        return original(report, output_dir, now=now)

    monkeypatch.setattr(cli_module, "write_report_pdf", wrapper)
    return captured


def test_help_shows_analyze_command_and_options():
    runner = CliRunner()

    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "analyze" in result.output

    result = runner.invoke(app, ["analyze", "--help"])
    assert result.exit_code == 0
    assert "--model" in result.output
    assert "--out" in result.output
    assert "--hide-bots" in result.output
    assert "qwen3.5:9b" in result.output


def test_e2e_analyze_mocks_github_ollama_and_git_generates_pdf(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_git = FakeGit(
        records=[
            _git_record(
                "sha1",
                "Ana Pérez",
                "ana@example.com",
                "2026-01-01T10:00:00+00:00",
            )
        ],
        name_status={"sha1": "A\tsrc/app.py\nM\tREADME.md\n"},
        numstat={"sha1": "100\t20\tsrc/app.py\n30\t0\tREADME.md\n"},
    )
    monkeypatch.setattr("subprocess.run", fake_git)
    out_dir = tmp_path / "informes"
    cache_dir = tmp_path / "cache"
    runner = CliRunner()

    with respx.mock:
        _mock_github(
            pulls=[_pr_json()],
            events=[],
            files_by_pr={
                7: [
                    {
                        "filename": "src/ui.tsx",
                        "status": "added",
                        "additions": 80,
                        "deletions": 0,
                    }
                ]
            },
        )
        ollama_route = respx.post(OLLAMA_CHAT_URL).mock(side_effect=_ollama_handler)
        result = runner.invoke(
            app,
            [
                "analyze",
                REPO_URL,
                "--model",
                "qwen3.5:9b",
                "--out",
                str(out_dir),
                "--cache-dir",
                str(cache_dir),
            ],
            input="Ana Pérez\nLuis Gómez\nEquipo Alpha\n",
        )

    assert result.exit_code == 0, result.output
    assert "Informe PDF generado:" in result.output
    assert "Análisis contribución de trabajo (Equipo Alpha)" in result.output
    assert "Ana Pérez" in result.output
    assert "IA/Bot" not in result.output

    pdfs = list(out_dir.glob("analisis_contribucion_equipo-alpha_*.pdf"))
    assert len(pdfs) == 1
    pdf = pdfs[0]
    assert re.fullmatch(
        r"analisis_contribucion_equipo-alpha_\d{8}_\d{6}\.pdf",
        pdf.name,
    )
    data = pdf.read_bytes()
    assert data.startswith(b"%PDF-")
    assert len(data) > 1000
    assert data.rstrip().endswith(b"%%EOF")
    assert fake_git.calls

    assert len(ollama_route.calls) == 2
    payloads = [
        json.loads(call.request.content.decode("utf-8"))
        for call in ollama_route.calls
    ]
    for payload in payloads:
        assert payload["model"] == "qwen3.5:9b"
        assert payload["stream"] is False
    prompts = " ".join(
        message["content"]
        for payload in payloads
        for message in payload["messages"]
    )
    assert "Ana Pérez" in prompts
    assert "Luis Gómez" in prompts
    assert "ana@example.com" not in prompts
    assert "luis-dev" not in prompts.lower()


def test_cli_reuses_mappings_across_repositories_without_reprompting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_git = FakeGit(
        records=[
            _git_record(
                "sha1",
                "Ana Pérez",
                "ana@example.com",
                "2026-01-01T10:00:00+00:00",
            )
        ],
        name_status={"sha1": "M\tsrc/app.py\n"},
        numstat={"sha1": "100\t20\tsrc/app.py\n"},
    )
    monkeypatch.setattr("subprocess.run", fake_git)
    captured = _capture_reports(monkeypatch)
    runner = CliRunner()

    with respx.mock:
        _mock_github()
        ollama_route = respx.post(OLLAMA_CHAT_URL).mock(side_effect=_ollama_handler)
        result = runner.invoke(
            app,
            [
                "analyze",
                REPO_URL,
                REPO_URL,
                "--out",
                str(tmp_path / "informes"),
                "--cache-dir",
                str(tmp_path / "cache"),
            ],
            input="Ana Pérez\nEquipo Multi\n",
        )

    assert result.exit_code == 0, result.output
    assert len(captured) == 1
    report = captured[0]
    assert [row.display_name for row in report.section1_rows] == ["Ana Pérez"]
    assert report.section1_rows[0].percentage == 100.0
    assert report.section1_total_lines == 240
    assert [item.assigned_name for item in report.section3_narratives] == [
        "Ana Pérez"
    ]
    assert len(ollama_route.calls) == 1


def test_cli_fuses_aliases_and_ignores_contributor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_git = FakeGit(
        records=[
            _git_record(
                "sha1",
                "Ana Dev",
                "ana@example.com",
                "2026-01-01T10:00:00+00:00",
            ),
            _git_record(
                "sha2",
                "Ana Old",
                "ana.old@example.com",
                "2026-01-02T10:00:00+00:00",
            ),
            _git_record(
                "sha3",
                "Luis Dev",
                "luis@example.com",
                "2026-01-03T10:00:00+00:00",
            ),
        ],
        name_status={
            "sha1": "A\tsrc/a.py\n",
            "sha2": "M\tsrc/a.py\n",
            "sha3": "A\tsrc/b.py\n",
        },
        numstat={
            "sha1": "100\t0\tsrc/a.py\n",
            "sha2": "50\t0\tsrc/a.py\n",
            "sha3": "50\t0\tsrc/b.py\n",
        },
    )
    monkeypatch.setattr("subprocess.run", fake_git)
    captured = _capture_reports(monkeypatch)
    runner = CliRunner()

    with respx.mock:
        _mock_github()
        respx.post(OLLAMA_CHAT_URL).mock(side_effect=_ollama_handler)
        result = runner.invoke(
            app,
            [
                "analyze",
                REPO_URL,
                "--out",
                str(tmp_path / "informes"),
                "--cache-dir",
                str(tmp_path / "cache"),
            ],
            input="Ana Pérez\nANA PEREZ\nignorar\nEquipo Alpha\n",
        )

    assert result.exit_code == 0, result.output
    report = captured[0]
    assert [row.display_name for row in report.section1_rows] == ["Ana Pérez"]
    assert report.section1_rows[0].percentage == 100.0
    assert report.section1_rows[0].lines_added == 150
    assert report.section1_total_lines == 150
    assert report.subtitle == "(Ana Pérez)"
    assert [item.assigned_name for item in report.section3_narratives] == [
        "Ana Pérez"
    ]
    assert "Luis" not in report.subtitle


def test_report_contains_no_raw_emails_or_usernames(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_git = FakeGit(
        records=[
            _git_record(
                "sha1",
                "Ana Dev",
                "ana@example.com",
                "2026-01-01T10:00:00+00:00",
            ),
        ],
        name_status={"sha1": "A\tsrc/app.py\n"},
        numstat={"sha1": "100\t0\tsrc/app.py\n"},
    )
    monkeypatch.setattr("subprocess.run", fake_git)
    captured = _capture_reports(monkeypatch)
    runner = CliRunner()

    with respx.mock:
        _mock_github(
            pulls=[_pr_json(login="ana-dev")],
            files_by_pr={
                7: [
                    {
                        "filename": "src/ui.tsx",
                        "status": "added",
                        "additions": 80,
                        "deletions": 0,
                    }
                ]
            },
        )
        respx.post(OLLAMA_CHAT_URL).mock(side_effect=_ollama_handler)
        result = runner.invoke(
            app,
            [
                "analyze",
                REPO_URL,
                "--out",
                str(tmp_path / "informes"),
                "--cache-dir",
                str(tmp_path / "cache"),
            ],
            input="Ana Pérez\nAna Pérez\nEquipo Alpha\n",
        )

    assert result.exit_code == 0, result.output
    serialized = captured[0].model_dump_json()
    assert "@" not in serialized
    assert "ana@example.com" not in serialized
    assert "ana-dev" not in serialized
    assert "luis-dev" not in serialized


def test_cli_batch_mode_assigns_all_names_at_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_git = FakeGit(
        records=[
            _git_record(
                "sha1",
                "Ana Dev",
                "ana@example.com",
                "2026-01-01T10:00:00+00:00",
            ),
            _git_record(
                "sha2",
                "Luis Dev",
                "luis@example.com",
                "2026-01-02T10:00:00+00:00",
            ),
        ],
        name_status={"sha1": "A\tsrc/a.py\n", "sha2": "A\tsrc/b.py\n"},
        numstat={"sha1": "100\t0\tsrc/a.py\n", "sha2": "100\t0\tsrc/b.py\n"},
    )
    monkeypatch.setattr("subprocess.run", fake_git)
    captured = _capture_reports(monkeypatch)
    runner = CliRunner()

    with respx.mock:
        _mock_github()
        ollama_route = respx.post(OLLAMA_CHAT_URL).mock(side_effect=_ollama_handler)
        result = runner.invoke(
            app,
            [
                "analyze",
                REPO_URL,
                "--out",
                str(tmp_path / "informes"),
                "--cache-dir",
                str(tmp_path / "cache"),
            ],
            input=(
                "batch\n"
                "ana@example.com=Ana Pérez; luis@example.com=Luis Gómez\n"
                "Equipo Alpha\n"
            ),
        )

    assert result.exit_code == 0, result.output
    report = captured[0]
    assert report.subtitle == "(Ana Pérez, Luis Gómez)"
    names = sorted(row.display_name for row in report.section1_rows)
    assert names == ["Ana Pérez", "Luis Gómez"]
    assert [item.assigned_name for item in report.section3_narratives] == [
        "Ana Pérez",
        "Luis Gómez",
    ]
    assert len(ollama_route.calls) == 2


def test_cli_hide_bots_excludes_bot_from_section1_and_prompts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_git = FakeGit(
        records=[
            _git_record(
                "sha1",
                "Ana Pérez",
                "ana@example.com",
                "2026-01-01T10:00:00+00:00",
            ),
            _git_record(
                "bot1",
                "dependabot[bot]",
                "dependabot[bot]@users.noreply.github.com",
                "2026-01-02T10:00:00+00:00",
                subject="chore: deps",
            ),
        ],
        name_status={
            "sha1": "A\tsrc/app.py\n",
            "bot1": "A\tsrc/bot.py\n",
        },
        numstat={
            "sha1": "100\t0\tsrc/app.py\n",
            "bot1": "100\t0\tsrc/bot.py\n",
        },
    )
    monkeypatch.setattr("subprocess.run", fake_git)
    captured = _capture_reports(monkeypatch)
    runner = CliRunner()

    with respx.mock:
        _mock_github()
        ollama_route = respx.post(OLLAMA_CHAT_URL).mock(side_effect=_ollama_handler)
        hidden_result = runner.invoke(
            app,
            [
                "analyze",
                REPO_URL,
                "--out",
                str(tmp_path / "informes-hidden"),
                "--cache-dir",
                str(tmp_path / "cache"),
                "--hide-bots",
            ],
            input="Ana Pérez\nEquipo Alpha\n",
        )
        visible_result = runner.invoke(
            app,
            [
                "analyze",
                REPO_URL,
                "--out",
                str(tmp_path / "informes-visible"),
                "--cache-dir",
                str(tmp_path / "cache"),
            ],
            input="Ana Pérez\nEquipo Alpha\n",
        )

    assert hidden_result.exit_code == 0, hidden_result.output
    assert visible_result.exit_code == 0, visible_result.output
    assert len(captured) == 2
    hidden_report, visible_report = captured
    assert [row.display_name for row in hidden_report.section1_rows] == [
        "Ana Pérez"
    ]
    assert all(row.is_bot is False for row in hidden_report.section1_rows)
    assert hidden_report.section1_total_lines == 100
    visible_names = [row.display_name for row in visible_report.section1_rows]
    assert visible_names == ["Ana Pérez", "dependabot[bot] [IA/Bot]"]
    assert visible_report.section1_total_lines == 200
    assert [item.assigned_name for item in hidden_report.section3_narratives] == [
        "Ana Pérez"
    ]
    assert "IA/Bot" in visible_result.output
    assert len(ollama_route.calls) == 2


ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


def _single_author_git() -> FakeGit:
    return FakeGit(
        records=[
            _git_record(
                "sha1",
                "Ana Dev",
                "ana@example.com",
                "2026-01-01T10:00:00+00:00",
            )
        ],
        name_status={"sha1": "A\tsrc/app.py\n"},
        numstat={"sha1": "100\t0\tsrc/app.py\n"},
    )


def test_help_shows_provider_option():
    runner = CliRunner()

    result = runner.invoke(app, ["analyze", "--help"])

    assert result.exit_code == 0
    assert "--provider" in result.output
    assert "claude-cli" in result.output
    assert "anthropic" in result.output


def test_cli_rejects_unknown_provider(tmp_path: Path):
    runner = CliRunner()

    result = runner.invoke(
        app,
        ["analyze", REPO_URL, "--provider", "openai", "--out", str(tmp_path / "informes")],
    )

    assert result.exit_code != 0


def test_cli_claude_cli_without_model_uses_claude_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    fake_git = _single_author_git()
    claude_calls: list[list[str]] = []

    def fake_run(args, **kwargs):
        if args and args[0] == "claude":
            claude_calls.append(list(args))
            return subprocess.CompletedProcess(
                args,
                0,
                stdout="Ana Pérez ha trabajado en backend.",
                stderr="",
            )
        return fake_git(args, **kwargs)

    monkeypatch.setattr("subprocess.run", fake_run)
    captured = _capture_reports(monkeypatch)
    runner = CliRunner()

    with respx.mock:
        _mock_github()
        ollama_route = respx.post(OLLAMA_CHAT_URL).mock(side_effect=_ollama_handler)
        result = runner.invoke(
            app,
            [
                "analyze",
                REPO_URL,
                "--provider",
                "claude-cli",
                "--out",
                str(tmp_path / "informes"),
                "--cache-dir",
                str(tmp_path / "cache"),
            ],
            input="Ana Pérez\nEquipo Alpha\n",
        )

    assert result.exit_code == 0, result.output
    assert "claude-cli" in result.output
    assert claude_calls == [["claude", "-p", "--model", "sonnet"]]
    assert len(ollama_route.calls) == 0
    assert len(captured) == 1
    assert [item.assigned_name for item in captured[0].section3_narratives] == ["Ana Pérez"]


def test_cli_anthropic_without_key_generates_pdf_with_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr("subprocess.run", _single_author_git())
    captured = _capture_reports(monkeypatch)
    runner = CliRunner()

    with respx.mock(assert_all_called=False) as mock:
        _mock_github(router=mock)
        anthropic_route = mock.post(ANTHROPIC_URL).mock(
            return_value=httpx.Response(200, json={"content": []})
        )
        result = runner.invoke(
            app,
            [
                "analyze",
                REPO_URL,
                "--provider",
                "anthropic",
                "--out",
                str(tmp_path / "informes"),
                "--cache-dir",
                str(tmp_path / "cache"),
            ],
            input="Ana Pérez\nEquipo Alpha\n",
        )

    assert result.exit_code == 0, result.output
    assert "Informe PDF generado:" in result.output
    assert anthropic_route.called is False
    assert len(captured) == 1
    assert [item.assigned_name for item in captured[0].section3_narratives] == ["Ana Pérez"]
