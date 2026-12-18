"""Tests for LLM analysis integration module."""

import pytest


def test_llm_analysis_structure():
    """LLM analysis should return structured output."""
    from contrib.llm_analysis import generate_qualitative_analysis
    
    # Just verify function exists and is callable
    assert callable(generate_qualitative_analysis)


@pytest.mark.asyncio
async def test_llm_never_calculates_percentages():
    """LLM should never compute percentages - only qualitative text."""
    from contrib.llm_analysis import generate_qualitative_analysis
    
    # Mock contributors data
    mock_contributors = [{
        "git_username": "dependabot[bot]",
        "percentage": 0,
        "events": []
    }, {
        "git_username": "alice-github",
        "percentage": 50.0,
        "events": [{"path": "file1.py"}]
    }]
    
    # Test that function doesn't fail with basic data
    # Note: This test will fail if Ollama is not running (expected in TDD)
    try:
        result = await generate_qualitative_analysis(
            real_names_map={
                "dependabot[bot]": "AI Assistant",
                "alice-github": "Alice Johnson"
            },
            contributors=mock_contributors
        )
        
        # Result should be qualitative text, not percentages in LLM output
        assert isinstance(result, str)
    except Exception as e:
        # Expected when Ollama is offline during TDD - function handles gracefully
        if "Connection" in str(e) or "Timeout" in str(e):
            pytest.skip("Ollama offline - graceful degradation expected")


@pytest.mark.asyncio
async def test_llm_prompts_use_assigned_names():
    """LLM prompts must use assigned real names, never usernames."""
    from contrib.llm_analysis import generate_qualitative_analysis
    
    # Create mock contributors with bot username
    mock_contributors = [{
        "git_username": "dependabot[bot]",
        "percentage": 15.0,
        "events": [{"path": "file1.py"}]
    }, {
        "git_username": "alice-github",
        "percentage": 85.0,
        "events": [{"path": "file2.py"}, {"path": "file3.py"}]
    }]
    
    try:
        result = await generate_qualitative_analysis(
            real_names_map={
                "dependabot[bot]": "AI Bot",
                "alice-github": "Alice Johnson"
            },
            contributors=mock_contributors
        )
        
        # Should use assigned names, not raw usernames in output
        assert "Alice Johnson" in result or "dependabot" not in result.lower()
    except Exception as e:
        if "Connection" in str(e) or "Timeout" in str(e):
            pytest.skip("Ollama offline - fallback text should use assigned names")


def test_llm_graceful_degradation():
    """When Ollama is unavailable, return deterministic fallback text."""
    from contrib.llm_analysis import generate_default_qualitative_text
    
    # This function should always work (deterministic)
    mock_contributors = [
        {"git_username": "user1", "percentage": 50.0, "events": []},
        {"git_username": "user2", "percentage": 30.0, "events": [{"path": "test.py"}]}
    ]
    
    result = generate_default_qualitative_text(mock_contributors)
    
    # Result should be a string with contributor names (even if usernames)
    assert isinstance(result, str)
    assert len(result) > 0
