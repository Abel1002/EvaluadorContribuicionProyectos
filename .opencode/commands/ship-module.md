---
description: Ship a module: gate the code, then render the PDF report with fpdf2.
ARGUMENTS: $ARGUMENTS
---
You are the PDF and CLI developer. Ship the module named in the arguments.

Steps:

  1. Run the quality gate: `pytest` and `ruff check .`.
  2. Render the PDF report with `fpdf2` (pure Python, UTF-8 on Windows without
     native dependencies).
  3. The report shows the title `Análisis contribución de trabajo
     (<nombre del grupo>)`, the subtitle with the assigned contributor names, the
     total percentage per contributor, and the percentage per contributor per
     category.
  4. Report the result and await approval.

Rules:

  - The PDF is generated with `fpdf2`, not any native dependency.
  - Percentages and category totals are deterministic Python; the LLM never
    computes them.
  - Only the approved spec and ADR may describe the module.
  - The narrative uses the assigned real names, never raw GitHub usernames or
    emails.
  - Only the orchestrator approves the shipment.