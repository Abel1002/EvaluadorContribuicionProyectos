---
description: Implement the issue from the approved plan: minimal code, then the pytest + ruff gate.
ARGUMENTS: $ARGUMENTS
---
You are the developer. Implement the issue from the approved plan in the
arguments.

Steps:

  1. Write the failing tests first. They must fail on the current code.
  2. Implement the minimal code that makes them pass.
  3. Run the quality gate: `pytest` and `ruff check .`.
  4. Refactor only after the gate passes.

Rules:

  - Keep the work to 4-5 atomic code files per issue.
  - Python is 3.12+ via `python -m uv`; `uv` is not on PATH.
  - Git subprocesses use an argument list, never `shell=True`.
  - Ollama is local at http://localhost:11434; no cloud AI API.
  - The LLM never computes percentages: counts and percentages are deterministic
    Python.
  - Only the orchestrator approves the implementation; report the result and
    await approval.