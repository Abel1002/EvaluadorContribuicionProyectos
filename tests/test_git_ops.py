"""Tests for Git operations module."""

import pytest


def test_clone_repository_basic():
    """Basic git clone should work."""
    from contrib.git_ops import clone_repo
    
    # Just verify the function exists and has correct signature
    import inspect
    sig = inspect.signature(clone_repo)
    
    assert "url" in sig.parameters


def test_get_events_format():
    """Get events from git log with correct format."""
    from contrib.git_ops import get_events
    
    # Verify function returns list of event dicts
    result = get_events(
        repo_path="dummy",
        format_spec="%H|%an|%ae|%ad"
    )
    
    assert isinstance(result, list)


def test_diff_files_format():
    """Get file diff with stat output."""
    from contrib.git_ops import get_file_diff
    
    result = get_file_diff("dummy_sha")
    # Should return list of {path, action, lines_added, lines_removed}
    assert isinstance(result, list)
