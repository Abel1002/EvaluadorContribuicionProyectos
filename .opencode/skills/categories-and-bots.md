---
name: categories-and-bots
description: Classify every detected event into the five technical categories and list the excluded bot/IA authors. Use this before any percentage is computed.
---
The project recognises exactly five technical categories, and every change event
belongs to exactly one of them:

  1. frontend
  2. backend
  3. conexiones_api_servidores
  4. limpieza_datos
  5. ml_ia_automatizaciones

Exclusion rule (strict): the category `ml_ia_automatizaciones` covers only human
automation work. Any change authored by a bot or an AI assistant is excluded from
the totals and reported separately as `bot_ia`. The excluded authors are the ones
that appear on the change as a bot name or as an AI assistant: Claude, Copilot,
Dependabot, GitHub Actions, Renovate, Dependabot[bot], bot, CI, CI[bot],
pre-commit-ci[bot], and any other automated identity.

Matching rule: a change is excluded when its author identity matches one of the
excluded bot/IA names, or when the commit/PR metadata itself marks the change as
automated (CI, bot label, `bot` suffix, `dependabot`, `claude`, `copilot`).

Assigned names rule: all narrative text and the PDF use the assigned real name
that the user gave in the interactive step. Usernames and emails from GitHub or
Git are never used in prose. When one assigned name has several aliases, all of
them are merged into that single entry.

The classifier only labels; it never computes percentages. Percentages are
deterministic Python work done by the developer agents.