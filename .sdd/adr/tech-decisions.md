# Technical Decisions (ADR)

## ADR-001: Deterministic Percentage Calculation in Python, Not LLM

**Status:** Approved  
**Date:** 2026-12-18  
**Context:** The spec requires calculating contribution percentages deterministically. Using an LLM for arithmetic is unreliable and violates reproducibility requirements.

**Decision:** All percentage calculations are done exclusively in Python with standard math. The LLM (Ollama) is used only for qualitative analysis (e.g., "Person X contributed heavily to frontend work on module Y").

**Consequences:**
- Percentages will always match between runs given the same input repos and events.
- PDF reports are fully deterministic except for AI-generated text length/wording.
- No need for external ML libraries or cloud APIs.

---

## ADR-002: Git Subprocess with Argument Lists, Never shell=True

**Status:** Approved  
**Date:** 2026-12-18  
**Context:** Running `git` commands on Windows requires avoiding `shell=True` due to path separators and security. The spec mandates safe subprocess usage.

**Decision:** All git operations use `subprocess.run([...])` with a Python list of arguments, never shell strings:

```python
result = subprocess.run(
    ["git", "clone", "--bare", url, target_dir],
    capture_output=True, text=True
)
```

**Consequences:**
- Paths with spaces are handled safely.
- Cross-platform compatibility (Windows/Linux/macOS).
- No shell injection vulnerabilities.

---

## ADR-003: Ollama Local Model Configuration via CLI Flag

**Status:** Approved  
**Date:** 2026-12-18  
**Context:** The app must run 100% locally without cloud API calls. We need a configurable LLM model for qualitative analysis.

**Decision:** Use `httpx` to call Ollama at `http://localhost:11434`. Default model is `qwen3.5:9b`, overridable via `--model` flag. Implement rate-limit handling and retries in httpx client configuration.

**Consequences:**
- No cloud API costs or data egress.
- Model choice documented per run (for reproducibility).
- Graceful degradation if Ollama is offline (skip qualitative analysis section).

---

## ADR-004: Category Classification Before LLM Invocation

**Status:** Approved  
**Date:** 2026-12-18  
**Context:** To enable accurate per-category contribution percentages, we must classify commits/PRs into categories before invoking the LLM for qualitative analysis.

**Decision:** Implement deterministic rule-based classification using filename patterns and commit message keywords (see `categories.py`). The LLM is never asked to categorize code; it only writes descriptive text after category labels are already assigned.

**Consequences:**
- Percentages per category are mathematically correct.
- Category assignments are reproducible.
- LLM call payload is reduced (only qualitative description, not classification).

---

## ADR-005: Alias Merging in Interactive Prompts

**Status:** Approved  
**Date:** 2026-12-18  
**Context:** One person may have multiple GitHub usernames across repos. We need to merge them under one real name before generating the PDF.

**Decision:** After cloning and extracting events, display a table of all detected usernames/emails per contributor with their assigned real names. Allow merging aliases via prompt: `batch` or individual entries. The first assigned name becomes canonical; subsequent mentions use same name if confirmed.

**Consequences:**
- Contributors are represented consistently in the PDF.
- No duplication of contribution rows.
- Clear user control over name aliasing.

---

## ADR-006: FPDF2 for UTF-8 PDF Generation

**Status:** Approved  
**Date:** 2026-12-18  
**Context:** The PDF must support Spanish text and emojis if needed. `fpdf` lacks native UTF-8; `fpdf2` handles it natively.

**Decision:** Use `fpdf2` for all PDF generation. Set font encoding to UTF-8 at creation time. Avoid external PDF libraries to minimize dependencies.

**Consequences:**
- Full Unicode support (Spanish accents, special chars).
- Simple dependency (single package).
- No native binaries needed on Windows.
