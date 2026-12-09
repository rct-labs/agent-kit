---
name: repo-hygiene
description: >-
  Three-layer cross-project repository hygiene guard and deep audit: fast diff
  pre-commit checks, Day-1 starter baselines, and one-command read-only scans for
  stale files, tracked artifacts, dead code, unused deps, and cross-file clones.
---

# Repository Hygiene (Three-Layer System)

Cross-project workflow for preventing and cleaning accumulated clutter, stale
docs, obsolete scripts, dead code, unused dependencies, and duplicated helpers
without breaking active entrypoints, tests, or historical provenance.

## Scope and Companion Boundary

- **What `repo-hygiene` owns**:
  1. **Layer 1 — Incremental Diff Guard** (`run_deep_audit.py --mode diff`): `< 1s` pre-commit / pre-delivery check on changed files only (artifacts/secrets, `420`/`500` line caps, diff-only `ruff`/`oxlint`, and `tests/test_architecture_dag.py` if present).
  2. **Layer 2 — Day-1 Starter Baselines** ([starter-guards.md](./references/starter-guards.md)): minimal `.gitignore`, `pyproject.toml`, `knip.json`, thin `AGENTS.md`, and `--install-pre-commit`.
  3. **Layer 3 — Deep Read-Only Audit** (`run_deep_audit.py --mode deep`): one-command stack-aware full scan (`scan_repo_hygiene.py` + `jscpd` + Python `ruff`/`vulture`/`deptry` + JS/TS `knip`/`oxlint` + line hotspots + data volume telemetry).
- **What `code-reuse` owns**: Semantic consolidation of **Batch 5** duplication candidates and competing sources of truth. `jscpd` clone pairs are **never auto-merged**; hand Batch 5 candidates to `code-reuse` (and use `ast-grep` only during authorized caller migration).

---

## Operating Modes

1. **`Audit` (default, strictly read-only)**
   - Run `run_deep_audit.py --repo <target> --mode deep --include-untracked --format markdown`.
   - Present the tiered [report-template.md](./references/report-template.md) report and stop for user approval. Zero target files or caches (`.ruff_cache`, `report/`) may be written inside `<target>`.
2. **`Preparation` (read-only)**
   - Convert approved `Audit` findings into a concrete batch execution plan listing exact removals, archives (`docs/archive/`), `code-reuse` consolidations, verification commands, and rollback commits.
3. **`Remediation` (explicitly authorized only)**
   - Execute approved batches sequentially (`Batch 1` -> `Batch 5`), running project build/lint/test gates after every batch with one clean commit per batch. Never run `git push` without explicit user authorization.

---

## Five Hygiene Dimensions & Golden Analyzers

1. **Artifacts, Secrets, Lockfiles & `.gitignore`**: Tracked/untracked `.log`, `.tmp`, `.bak`, `.orig`, `.rej`, `.swp`, `.DS_Store`, stray `.env*` secrets, and competing/nested lockfiles.
2. **Documentation Drift & Lifecycle**: Root status/plan clutter and aged `docs/` classified into `Delete`, `Archive` (`docs/archive/`), `Refresh`, or `Retain`.
3. **Obsolete One-Off Scripts & Legacy Glue**: Migration/legacy scripts verified against `pyproject.toml`, `package.json`, CI workflows, hooks, systemd/cron manifests, and docs.
4. **Dead Code, Complexity & Unused Dependencies (Stack-Routed)**:
   - **Python**: `ruff` (`F401,F841,B,ARG,C901,SIM,ERA --no-cache`), `vulture` (`--min-confidence 80`), `deptry` (`--json-output <tmp>`).
   - **JS / TS**: `knip --no-exit-code --reporter json`, `oxlint --format json`.
   - Prefer locally installed binaries; fall back to `uv tool run` / `uvx` / `npx` unless `--offline` is set (gracefully reports `skipped`).
5. **Cross-File Duplication, Size Hotspots & Data Telemetry**:
   - **Cross-Language**: `jscpd` (writes JSON only to a temporary dir; excludes `data/`, `.venv/`, `node_modules/`, and `tests/` by default) + source line hotspots (`420` warn / `500` error).
   - **Protected Data / Runtime Telemetry**: Surfaces large directories/files (`>= 5 MB`) strictly as **Protected — Review Only**; never auto-deletes databases, ledgers, feature snapshots, or audit receipts.

---

## Protected Path Guardrails

Never remove or modify without explicit per-item approval:
- Database schemas, migrations, seed history, ledgers, and feature snapshots
- Frozen benchmark / evaluation / regression datasets and golden snapshots
- Historical receipts, audit trails, `CHANGELOG.md`, `LICENSE`, `SECURITY.md`
- Environment templates (`.env.example`, `.env.template`) and active infra/systemd manifests

---

## Quick Commands

```bash
# Layer 1: Install thin git pre-commit guard in a repository
python3 ~/.agents/skills/repo-hygiene/scripts/run_deep_audit.py --repo <target-repo> --install-pre-commit

# Layer 1: Run incremental diff check manually
python3 ~/.agents/skills/repo-hygiene/scripts/run_deep_audit.py --repo <target-repo> --mode diff --base HEAD

# Layer 3: Run full read-only deep audit (all 5 dimensions + data telemetry)
python3 ~/.agents/skills/repo-hygiene/scripts/run_deep_audit.py --repo <target-repo> --mode deep --include-untracked --format markdown
```
