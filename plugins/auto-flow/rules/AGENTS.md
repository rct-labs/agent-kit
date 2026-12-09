# Auto Flow Router Rule

- **Silent Skip (R0)**: For pure Q&A, discussion, code reading, explanations, or trivial 1–2 step / single-file edits, stay completely silent about `auto-flow`, do NOT load its skill, and act directly.
- **Activation Trigger**: Before starting any non-trivial implementation, architecture/design, multi-file refactor, cross-repo work, or long-horizon verified delivery—or when the user mentions `auto-flow`, `R1`–`R5`, `grill-me`, `plan-dispatch`, `swarm`, or `goal`—read and follow `~/.gemini/config/plugins/auto-flow/skills/auto-flow/SKILL.md`.
- **Transparent Startup (Option A)**: Factor in prior conversation context (skip `grill-me` if requirements are already clear). Print a 3-line routing banner, then immediately enter the read-only first stage (`grill-me` or `plan`) without a separate confirmation turn; never edit code before plan approval.
- **Subordination & Red Lines**: Always subordinate to host/machine model routing policy (if configured), active repository `AGENTS.md`, and safety gates (never `git push` or touch protected production ports/databases without explicit authorization).
