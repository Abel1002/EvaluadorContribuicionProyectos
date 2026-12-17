---
name: tdd-gate
description: Enforce strict TDD before any code is produced or merged. Write the failing test first, then the minimal implementation, then run the gate.
---
Strict TDD order, never reversed:

  1. Write the test first. It must fail on the current code.
  2. Implement the minimal code that makes the test pass.
  3. Run the quality gate: `pytest` and `ruff check .`.
  4. Refactor only after the gate passes.

Rules:

  - The test is written before the implementation, and the implementation is the
    smallest change that satisfies it. No speculative code, no extra features.
  - The quality gate is `pytest` followed by `ruff check .`. If either fails,
    the work is blocked until it passes.
  - Issue granularity: a maximum of 4-5 atomic code files per issue.
  - Python is 3.12+ managed with `uv`; `uv` is not on PATH, so it is invoked as
    `python -m uv`. The Python executable is 3.12+, not the system 3.11.
  - Git subprocesses use a list of arguments and never `shell=True`.
  - Ollama runs locally at http://localhost:11434; no cloud AI API is ever used.
  - The LLM never computes percentages: counts and percentages are deterministic
    Python. The LLM only drafts prose.