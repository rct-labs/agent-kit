# Day-1 Starter Guards (Layer 2 Baseline)

Minimal zero-bloat defaults to embed when bootstrapping a new repository so
dead code, stray artifacts, cyclic imports, and bloated files are prevented from
Day 1.

---

## 1. Universal `.gitignore` Baseline

```gitignore
# Logs, scratch & local backups
*.log
*.tmp
*.bak
*.orig
*.rej
*.swp
*.swo
.DS_Store
Thumbs.db

# Secrets (keep templates)
.env
.env.*
!.env.example
!.env.template

# Runtime caches & virtualenvs
__pycache__/
.pytest_cache/
.ruff_cache/
.venv/
venv/
node_modules/
dist/
build/
coverage/
```

---

## 2. One-Command Pre-Commit Hook (Layer 1 Diff Guard)

Install the thin managed `git pre-commit` hook in any repository (blocks
secrets/artifacts, warns at `420` lines / blocks at `500` lines, runs fast
diff-only `ruff` or `oxlint`, and runs `tests/test_architecture_dag.py` if
present):

```bash
python3 ~/.agents/skills/repo-hygiene/scripts/run_deep_audit.py --repo . --install-pre-commit
```

---

## 3. Python Baseline (`pyproject.toml` + AST Guard)

Add a minimal `[tool.ruff]` section to `pyproject.toml`:

```toml
[tool.ruff]
line-length = 110
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "B", "ARG", "C90", "SIM", "ERA"]
ignore = ["E501"]

[tool.ruff.lint.mccabe]
max-complexity = 15
```

Recommended AST test (`tests/test_architecture_dag.py`) invariants:
- Assign an integer rank per top-level package (`contracts = 0`, `domain/data = 1`, `services/engine = 2`, `ops/cli = 3`).
- Fail CI on any cycle, upward import (`dst_rank > src_rank`), or non-test source file exceeding `500` lines.

---

## 4. JS / TS Baseline (`knip.json` + `package.json`)

Minimal `knip.json`:

```json
{
  "$schema": "https://unpkg.com/knip@latest/schema.json",
  "entry": ["src/index.{ts,tsx}", "src/main.{ts,tsx}"],
  "project": ["src/**/*.{ts,tsx}"],
  "ignoreDependencies": []
}
```

Minimal `package.json` scripts:

```json
{
  "scripts": {
    "lint:fast": "oxlint src",
    "hygiene:dead": "knip --no-exit-code"
  }
}
```

---

## 5. Thin `AGENTS.md` Template (No Rule Duplication)

```markdown
# <Project Name> — Agent Guide

- **North Star**: <One sentence defining the single product/engineering objective.>
- **Shared Standards**: Follow global `code-reuse` (`~/.agents/skills/code-reuse/references/standard.md`),
  `repo-hygiene` (`~/.agents/skills/repo-hygiene/SKILL.md`), and host model-routing policy.
- **Boundaries & Red Lines**:
  - <Protected paths / production DB / ports / deployment rules.>
- **Verification Gate**: `<exact test & build commands>`
```
