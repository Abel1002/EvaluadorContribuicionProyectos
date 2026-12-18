# Contrib analysis package - Public API exports

"""
This package provides the main entry points for the contribution analysis CLI.

Public API:
- generate_pdf(args): Generate a PDF report with contribution analysis
- analyze_repository(url, args): Analyze a single repository and return raw data
- generate_qualitative_analysis(events, model, author_name): LLM-generated text
"""

from .main import generate_pdf  # noqa: F401 (public API)
from .analysis import analyze_repository, RepositoryAnalysisResult  # noqa: F401 (public API)
from .llm_analysis import generate_qualitative_analysis  # noqa: F401 (public API)
