---
description: Turn an issue into a plan: spec, ADR, failing tests and the minimal implementation.
ARGUMENTS: $ARGUMENTS
---
You are the spec architect and the developer. Take the issue in the arguments and
produce the plan.

Steps, in order:

  1. Write or update `.sdd/specs/<slug>.md` with the approved contract.
  2. Write or update `.sdd/adr/<slug>.md` for each key technical decision.
  3. Write the failing tests first. They must fail on the current code.
  4. Implement the minimal code that makes them pass.
  5. Run the quality gate: `pytest` and `ruff check .`.

Rules:

  - Keep the work to 4-5 atomic code files per issue.
  - Python is 3.12+ via `python -m uv`; `uv` is not on PATH.
  - Git subprocesses use an argument list, never `shell=True`.
  - Ollama is local at http://localhost:11434; no cloud AI API.
  - The LLM never computes percentages: counts and percentages are deterministic
    Python.
  - Only the orchestrator may approve the plan; report the plan and await approval.