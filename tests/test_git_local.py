"""Tests de ingesta Git local, parsing de URLs y modelos de ISSUE-02."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from repo_contrib.git_local import (
    GitCommandError,
    GitLocalIngestor,
    GitTimeoutError,
    cache_dir_for,
    is_binary_path,
    is_excluded_path,
    parse_co_authored_by,
    parse_github_url,
)
from repo_contrib.ingest_models import (
    AuthorIdentity,
    ChangeType,
    EventSource,
    FileChange,
    IngestedEvent,
    RepoIngestResult,
    to_utc_iso,
)
from repo_contrib.models import CommitRecord, PullRequestRecord


def _completed(
    args: list[str],
    stdout: str = "",
    stderr: str = "",
    returncode: int = 0,
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args, returncode, stdout, stderr)


def _log_record(
    sha: str,
    name: str = "Ana Pérez",
    email: str = "ana@example.com",
    date: str = "2026-03-01T10:00:00+02:00",
    subject: str = "feat: añade login",
    body: str = "Detalle del cambio",
) -> str:
    fields = [sha, name, email, date, subject, body]
    return "\x1f".join(fields) + "\x1e"


def _fake_diff_runner(
    calls: list[tuple[list[str], dict[str, Any]]],
    name_status: dict[str, str],
    numstat: dict[str, str],
    log_output: str = "",
) -> Any:
    def fake(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((list(args), dict(kwargs)))
        if "log" in args:
            return _completed(args, stdout=log_output)
        sha = args[-1]
        if "--name-status" in args:
            return _completed(args, stdout=name_status.get(sha, ""))
        if "--numstat" in args:
            return _completed(args, stdout=numstat.get(sha, ""))
        return _completed(args)

    return fake


def test_parse_github_url_accepts_https_with_git_suffix():
    assert parse_github_url("https://github.com/owner/repo.git") == "owner/repo"
    assert parse_github_url("https://github.com/owner/repo") == "owner/repo"
    assert parse_github_url("https://github.com/owner/repo/") == "owner/repo"


def test_parse_github_url_accepts_ssh_and_trailing_slash():
    assert parse_github_url("git@github.com:owner/repo.git") == "owner/repo"
    assert parse_github_url("git@github.com:owner/repo/") == "owner/repo"


def test_parse_github_url_rejects_non_github_host():
    with pytest.raises(ValueError, match="URL no válida para GitHub"):
        parse_github_url("https://gitlab.com/owner/repo.git")
    with pytest.raises(ValueError, match="URL no válida para GitHub"):
        parse_github_url("not-a-url")


def test_cache_dir_for_is_lowercase_and_slug_safe(tmp_path: Path):
    cache_root = tmp_path / "cache dir Con Espacios"
    path = cache_dir_for("Owner/MyRepo", cache_root)

    assert path == cache_root / "owner-myrepo"
    assert path.is_dir()


def test_is_excluded_path_matches_lockfiles_and_generated_dirs():
    assert is_excluded_path("package-lock.json") is True
    assert is_excluded_path("frontend/package-lock.json") is True
    assert is_excluded_path("uv.lock") is True
    assert is_excluded_path("Cargo.lock") is True
    assert is_excluded_path("node_modules/react/index.js") is True
    assert is_excluded_path("frontend\\node_modules\\react\\index.js") is True
    assert is_excluded_path(".venv/lib/site-packages/x.py") is True
    assert is_excluded_path("dist/app.js") is True
    assert is_excluded_path("src/app.py") is False
    assert is_excluded_path("README.md") is False


def test_is_binary_path_detects_images_archives_and_models():
    assert is_binary_path("assets/logo.png") is True
    assert is_binary_path("assets/foto.JPG") is True
    assert is_binary_path("release/app.zip") is True
    assert is_binary_path("models/model.pth") is True
    assert is_binary_path("models/model.onnx") is True
    assert is_binary_path("src/app.py") is False
    assert is_binary_path("src/Component.tsx") is False


def test_ensure_repo_clones_when_cache_is_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cache_root = tmp_path / "cache dir"
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def fake(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((list(args), dict(kwargs)))
        return _completed(args)

    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/Owner/MyRepo.git", cache_root)

    path = ingestor.ensure_repo()

    assert path == ingestor.repo_path
    assert path.name == "owner-myrepo"
    assert len(calls) == 1
    args = calls[0][0]
    assert args[:3] == ["git", "clone", "--quiet"]
    assert args[3] == "https://github.com/Owner/MyRepo.git"
    assert args[4] == str(path)


def test_ensure_repo_fetches_and_resets_when_cache_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo_dir = tmp_path / "owner-repo"
    (repo_dir / ".git").mkdir(parents=True)
    calls: list[list[str]] = []

    def fake(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        if "symbolic-ref" in args:
            return _completed(args, stdout="origin/main\n")
        return _completed(args)

    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path)

    path = ingestor.ensure_repo()

    assert path == repo_dir.resolve()
    assert all("clone" not in args for args in calls)
    fetch = next(args for args in calls if "fetch" in args)
    assert fetch == [
        "git",
        "-C",
        str(repo_dir.resolve()),
        "fetch",
        "--prune",
        "--quiet",
        "origin",
    ]
    reset = next(args for args in calls if "reset" in args)
    assert reset == [
        "git",
        "-C",
        str(repo_dir.resolve()),
        "reset",
        "--hard",
        "--quiet",
        "origin/main",
    ]


def test_ensure_repo_passes_argument_list_and_never_shell_true(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    cache_root = tmp_path / "Repo Con Espacios"
    captured: list[tuple[list[str], dict[str, Any]]] = []

    def fake(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured.append((args, kwargs))
        return _completed(args)

    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", cache_root)

    ingestor.ensure_repo()

    raw_args, kwargs = captured[0]
    assert isinstance(raw_args, list)
    assert all(isinstance(item, str) for item in raw_args)
    assert kwargs.get("shell", False) is False
    assert kwargs["timeout"] == ingestor.timeout
    assert kwargs["encoding"] == "utf-8"
    assert kwargs["check"] is False


def test_ensure_repo_raises_git_command_error_with_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def fake(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return _completed(args, stderr="fatal: repository not found", returncode=128)

    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/missing.git", tmp_path)

    with pytest.raises(GitCommandError) as exc_info:
        ingestor.ensure_repo()

    assert exc_info.value.returncode == 128
    assert "repository not found" in str(exc_info.value)
    assert exc_info.value.stderr == "fatal: repository not found"


def test_ensure_repo_raises_git_timeout_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def fake(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path, timeout=4.5)

    with pytest.raises(GitTimeoutError) as exc_info:
        ingestor.ensure_repo()

    assert exc_info.value.timeout == 4.5


def test_list_commit_shas_parses_record_separators_and_skips_merges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo_dir = tmp_path / "owner-repo"
    (repo_dir / ".git").mkdir(parents=True)
    log_output = (
        _log_record("sha-new")
        + _log_record("sha-old")
        + _log_record("sha-new")
        + "\x1e"
    )
    calls: list[list[str]] = []

    def fake(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        if "log" in args:
            return _completed(args, stdout=log_output)
        return _completed(args)

    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path)

    shas = ingestor.list_commit_shas()

    assert shas == ["sha-new", "sha-old"]
    log_args = next(args for args in calls if "log" in args)
    assert "--no-merges" in log_args
    assert "--date=iso-strict" in log_args
    assert any("--format=%H%x1f%an%x1f%ae%x1f%aI%x1f%s%x1f%b%x1e" == item for item in log_args)


def test_extract_events_parses_author_date_and_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo_dir = tmp_path / "owner-repo"
    (repo_dir / ".git").mkdir(parents=True)
    calls: list[tuple[list[str], dict[str, Any]]] = []
    log_output = _log_record(
        "aaa111",
        name="Ana Pérez",
        email="ana@example.com",
        date="2026-03-01T10:00:00+02:00",
        subject="feat: añade login",
        body="Detalle del cambio",
    )
    fake = _fake_diff_runner(
        calls,
        name_status={"aaa111": "A\tsrc/app.py\n"},
        numstat={"aaa111": "10\t0\tsrc/app.py\n"},
        log_output=log_output,
    )
    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path)

    events = ingestor.extract_events()

    assert len(events) == 1
    event = events[0]
    assert event.source == EventSource.COMMIT
    assert event.identifier == "aaa111"
    assert event.author.name == "Ana Pérez"
    assert event.author.email == "ana@example.com"
    assert event.timestamp == "2026-03-01T08:00:00+00:00"
    assert "feat: añade login" in event.message
    assert "Detalle del cambio" in event.message
    assert event.counts_towards_totals is True
    assert event.is_ai_bot is False
    assert event.files == [
        FileChange(
            path="src/app.py",
            change_type=ChangeType.ADD,
            added_lines=10,
            removed_lines=0,
        )
    ]


def test_extract_events_maps_add_modify_delete_change_types(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo_dir = tmp_path / "owner-repo"
    (repo_dir / ".git").mkdir(parents=True)
    calls: list[tuple[list[str], dict[str, Any]]] = []
    name_status = "A\ta.py\nM\tb.py\nD\tc.py\nT\td.py\n"
    numstat = "5\t0\ta.py\n3\t2\tb.py\n0\t7\tc.py\n1\t1\td.py\n"
    fake = _fake_diff_runner(
        calls,
        name_status={"sha1": name_status},
        numstat={"sha1": numstat},
        log_output=_log_record("sha1"),
    )
    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path)

    events = ingestor.extract_events()

    files = events[0].files
    assert [f.change_type for f in files] == [
        ChangeType.ADD,
        ChangeType.MODIFY,
        ChangeType.DELETE,
        ChangeType.MODIFY,
    ]
    assert [(f.added_lines, f.removed_lines) for f in files] == [(5, 0), (3, 2), (0, 7), (1, 1)]


def test_extract_events_filters_lockfiles_binaries_and_node_modules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo_dir = tmp_path / "owner-repo"
    (repo_dir / ".git").mkdir(parents=True)
    calls: list[tuple[list[str], dict[str, Any]]] = []
    paths = [
        "package-lock.json",
        "uv.lock",
        "frontend/node_modules/x.js",
        ".venv/lib/x.py",
        "assets/logo.png",
        "bin/data.bin",
        "src/app.py",
    ]
    name_status = "".join(f"M\t{path}\n" for path in paths)
    numstat = (
        "1\t1\tpackage-lock.json\n"
        "1\t1\tuv.lock\n"
        "1\t1\tfrontend/node_modules/x.js\n"
        "1\t1\t.venv/lib/x.py\n"
        "0\t0\tassets/logo.png\n"
        "-\t-\tbin/data.bin\n"
        "8\t2\tsrc/app.py\n"
    )
    fake = _fake_diff_runner(
        calls,
        name_status={"sha1": name_status},
        numstat={"sha1": numstat},
        log_output=_log_record("sha1"),
    )
    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path)

    events = ingestor.extract_events()

    assert [f.path for f in events[0].files] == ["src/app.py"]
    assert events[0].files[0].added_lines == 8
    assert events[0].files[0].removed_lines == 2


def test_extract_events_detects_co_authored_by_trailers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo_dir = tmp_path / "owner-repo"
    (repo_dir / ".git").mkdir(parents=True)
    calls: list[tuple[list[str], dict[str, Any]]] = []
    body = (
        "Detalle del cambio\n\n"
        "Co-Authored-By: Claude <noreply@anthropic.com>\n"
        "co-authored-by: María López <maria@example.com>\n"
        "Co-Authored-By: <sin-nombre@ia.local>\n"
    )
    fake = _fake_diff_runner(
        calls,
        name_status={"sha1": "A\tsrc/app.py\n"},
        numstat={"sha1": "1\t0\tsrc/app.py\n"},
        log_output=_log_record("sha1", body=body),
    )
    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path)

    events = ingestor.extract_events()

    coauthors = events[0].co_authored_by
    assert [(c.name, c.email) for c in coauthors] == [
        ("Claude", "noreply@anthropic.com"),
        ("María López", "maria@example.com"),
        ("sin-nombre", "sin-nombre@ia.local"),
    ]
    assert events[0].author.email == "ana@example.com"


def test_extract_events_supports_initial_commit_with_root_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo_dir = tmp_path / "owner-repo"
    (repo_dir / ".git").mkdir(parents=True)
    calls: list[tuple[list[str], dict[str, Any]]] = []
    fake = _fake_diff_runner(
        calls,
        name_status={"root1": "A\tREADME.md\n"},
        numstat={"root1": "3\t0\tREADME.md\n"},
        log_output=_log_record("root1", subject="Initial commit", body=""),
    )
    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path)

    events = ingestor.extract_events()

    diff_calls = [args for args, _ in calls if "diff-tree" in args]
    assert len(diff_calls) == 2
    for args in diff_calls:
        assert "--root" in args
        assert "--no-commit-id" in args
        assert "-r" in args
        assert "--no-renames" in args
        assert args[-1] == "root1"
    assert events[0].files[0].path == "README.md"


def test_extract_events_respects_max_commits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo_dir = tmp_path / "owner-repo"
    (repo_dir / ".git").mkdir(parents=True)
    calls: list[list[str]] = []

    def fake(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        if "log" in args:
            return _completed(args, stdout=_log_record("sha1"))
        if "--name-status" in args:
            return _completed(args, stdout="A\ta.py\n")
        if "--numstat" in args:
            return _completed(args, stdout="1\t0\ta.py\n")
        return _completed(args)

    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path)

    ingestor.extract_events(max_commits=2)
    log_args = next(args for args in calls if "log" in args)
    assert "-n" in log_args
    assert log_args[log_args.index("-n") + 1] == "2"

    calls.clear()
    ingestor.list_commit_shas(max_commits=3)
    log_args = next(args for args in calls if "log" in args)
    assert log_args[log_args.index("-n") + 1] == "3"


def test_extract_events_orders_by_timestamp_and_identifier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    repo_dir = tmp_path / "owner-repo"
    (repo_dir / ".git").mkdir(parents=True)
    calls: list[tuple[list[str], dict[str, Any]]] = []
    log_output = _log_record("nuevo", date="2026-02-01T10:00:00Z") + _log_record(
        "viejo", date="2026-01-01T10:00:00Z"
    )
    fake = _fake_diff_runner(
        calls,
        name_status={"nuevo": "A\tb.py\n", "viejo": "A\ta.py\n"},
        numstat={"nuevo": "1\t0\tb.py\n", "viejo": "1\t0\ta.py\n"},
        log_output=log_output,
    )
    monkeypatch.setattr("subprocess.run", fake)
    ingestor = GitLocalIngestor("https://github.com/owner/repo.git", tmp_path)

    events = ingestor.extract_events()

    assert [event.identifier for event in events] == ["viejo", "nuevo"]
    assert events[0].timestamp < events[1].timestamp


def test_repo_ingest_result_converts_to_issue01_commit_records():
    human = AuthorIdentity(name="Ana", email="ana@example.com", username="ana-dev")
    bot = AuthorIdentity(name="dependabot[bot]", username="dependabot[bot]")
    commit = IngestedEvent(
        source=EventSource.COMMIT,
        identifier="sha1",
        author=human,
        timestamp="2026-01-01T00:00:00+00:00",
        message="feat: algo",
        files=[FileChange(path="src/app.py", change_type=ChangeType.ADD, added_lines=2)],
    )
    bot_commit = IngestedEvent(
        source=EventSource.COMMIT,
        identifier="sha2",
        author=bot,
        timestamp="2026-01-02T00:00:00+00:00",
        message="chore: deps",
        is_ai_bot=True,
    )
    result = RepoIngestResult(
        repo_slug="owner/repo",
        repo_path="/tmp/cache/owner-repo",
        events=[commit, bot_commit],
    )

    records = result.to_commit_records()

    assert records == [
        CommitRecord(
            sha="sha1",
            timestamp="2026-01-01T00:00:00+00:00",
            changed_files=["src/app.py"],
        ),
        CommitRecord(
            sha="sha2",
            timestamp="2026-01-02T00:00:00+00:00",
            changed_files=[],
        ),
    ]
    assert result.human_events == [commit]
    assert result.bot_events == [bot_commit]
    assert [author.username for author in result.authors] == ["ana-dev", "dependabot[bot]"]


def test_repo_ingest_result_converts_to_issue01_pull_request_records():
    author = AuthorIdentity(name="ana-dev", username="ana-dev")
    pr_event = IngestedEvent(
        source=EventSource.PULL_REQUEST,
        identifier="merge1",
        author=author,
        timestamp="2026-02-01T00:00:00+00:00",
        message="Añade login",
        files=[FileChange(path="src/login.py", change_type=ChangeType.MODIFY)],
        number=12,
        merged_at="2026-02-01T00:00:00+00:00",
        counts_towards_totals=False,
    )
    commit_event = IngestedEvent(
        source=EventSource.COMMIT,
        identifier="sha1",
        author=author,
        timestamp="2026-01-01T00:00:00+00:00",
        message="feat: base",
    )
    result = RepoIngestResult(
        repo_slug="owner/repo",
        repo_path="/tmp/cache/owner-repo",
        events=[commit_event, pr_event],
    )

    records = result.to_pull_request_records()

    assert records == [
        PullRequestRecord(
            sha="merge1",
            title="Añade login",
            merged_at="2026-02-01T00:00:00+00:00",
            changed_files=["src/login.py"],
        )
    ]


def test_to_utc_iso_normalizes_offsets_and_naive_values():
    assert to_utc_iso("2026-01-02T03:04:05Z") == "2026-01-02T03:04:05+00:00"
    assert to_utc_iso("2026-01-02T05:04:05+02:00") == "2026-01-02T03:04:05+00:00"
    assert to_utc_iso("2026-01-02T03:04:05") == "2026-01-02T03:04:05+00:00"


def test_ingested_event_validates_files_and_source_rules():
    author = AuthorIdentity(name="Ana")
    with pytest.raises(ValueError):
        IngestedEvent(
            source=EventSource.COMMIT,
            identifier="sha1",
            author=author,
            timestamp="2026-01-01T00:00:00+00:00",
            files=[
                FileChange(path="a.py", change_type=ChangeType.ADD),
                FileChange(path="a.py", change_type=ChangeType.MODIFY),
            ],
        )
    with pytest.raises(ValueError):
        IngestedEvent(
            source=EventSource.PULL_REQUEST,
            identifier="sha1",
            author=author,
            timestamp="2026-01-01T00:00:00+00:00",
        )
    with pytest.raises(ValueError):
        IngestedEvent(
            source=EventSource.COMMIT,
            identifier="sha1",
            author=author,
            timestamp="2026-01-01T00:00:00+00:00",
            number=3,
        )


def test_parse_co_authored_by_without_valid_trailers_returns_empty():
    assert parse_co_authored_by("feat: sin trailers") == []
    assert parse_co_authored_by("Co-Authored-By: sin email") == []
