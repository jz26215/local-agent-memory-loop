# 00 · Pitfalls & Landmines (`00-pitfalls.md`)

> Read before modifying code. Every entry must include **preconditions** to prevent overfitting.
> Lifecycle states: `[OPEN]` · `[BARRED]` (enforced by code/test) · `[ABSORBED]` (promoted to global Skill) · `[ARCHIVED]` (obsolete)

---

## [P-001] Example Pitfall Title
- **Status**: `[OPEN]` | **Recurrence**: `1`
- **Precondition**: Applies when running on Windows with local subprocess calls.
- **Symptom**: What broke or behaved unexpectedly.
- **Root Cause**: Why it actually happened.
- **Guardrail**: What to do (or not do) to avoid it, and when this constraint can be safely lifted.
