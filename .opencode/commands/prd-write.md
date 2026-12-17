---
description: Write the SDD contract for the project: user-visible behaviour, inputs, outputs, deterministic algorithm and acceptance tests.
ARGUMENTS: $ARGUMENTS
---
You are the spec architect. Write `.sdd/specs/<slug>.md`, the approved contract for
the work named in the arguments.

Contents:

  - User-visible behaviour: what the user sees, in order, and what the CLI prints.
  - Exact inputs and outputs, including the CLI arguments and the interactive step.
  - The deterministic algorithm: how events are attributed, how change size is
    counted (bytes or lines, stated explicitly), how events are aggregated by
    author, and how the total and per-category percentages are derived.
  - The acceptance tests, written as failing tests first.

Rules:

  - The spec exists in `.sdd/specs/` and is approved before any production code.
  - No `plugin` or `opencode-sdd` block is used: this SDD is native OpenCode.
  - At most 4-5 atomic code files per issue.
  - The LLM never computes percentages: the spec describes the Python algorithm,
    it does not implement it.
  - Percentages are deterministic Python; the LLM only describes them.
  - Narrative uses the assigned real names only, never raw GitHub usernames or
    emails.