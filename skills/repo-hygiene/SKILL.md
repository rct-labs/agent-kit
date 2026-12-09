---
name: repo-hygiene
description: >-
  Cross-project repository hygiene audit and safe risk-tiered cleanup for
  stale files, tracked logs and backups, duplicate lockfiles, drifted docs,
  obsolete one-off scripts, dead code, and unused dependencies.
---

# Repository Hygiene

Cross-project workflow for auditing and safely cleaning accumulated clutter,
stale documentation, obsolete scripts, dead code, and unused dependencies
without breaking active entrypoints, tests, or historical provenance.

## Scope and Companion Boundary

- **What `repo-hygiene` owns**: Repository lifecycle hygiene across any stack
  (JS/TS, Python, Rust, Go, mixed repos) — tracked artifacts, duplicate
  lockfiles, stale plans/handoffs/docs, legacy one-off scripts, unreachable
  files/exports, unused dependencies, and `.gitignore` gaps.
- **What `code-reuse` owns**: Active duplicated business rules, competing
  sources of truth, and cross-module implementation consolidation. If installed,
  invoke or defer to `code-reuse` rather than duplicating its consolidation
  criteria here.

---

## Operating Modes

1. **`Audit` (default, strictly read-only)**
   - Run `scripts/scan_repo_hygiene.py`, stack-native analyzers, call-graph
     checks (when indexed), and non-import consumer verification.
   - Produce a risk-tiered report matching
     [report-template.md](./references/report-template.md).
   - Never delete, move, or modify repository files during `Audit`. Pause and
     ask the user which batches or items to approve.
2. **`Preparation` (read-only)**
   - Convert approved `Audit` findings into a concrete batch execution plan
     listing exact file removals, archive destinations (e.g., `docs/archive/`),
     verification commands, and rollback boundaries.
3. **`Remediation` (explicitly authorized only)**
   - Execute only approved batches in ascending risk order (`Batch 1` ->
     `Batch 4`).
   - Run project build, lint, and test gates after every batch before advancing.
   - Isolate each batch into its own clean commit so rollback via `git revert`
     stays trivial. Never run `git push` without explicit user authorization.

---

## Five Hygiene Dimensions

### 1. Tracked Artifacts, Lockfiles, and `.gitignore` Hygiene
- Detect tracked `.log`, `.tmp`, `.bak`, `.orig`, `.rej`, `.swp`, `.swo`,
  `.DS_Store`, `Thumbs.db`, heap/CPU profiles, and editor scratch files; pass
  `--include-untracked` to also surface untracked/ignored local artifacts (logs,
  temp files, timestamped `.bak-*` backups) outside build/vendor caches.
- Detect competing ecosystem lockfiles (e.g., both `pnpm-lock.yaml` and
  `package-lock.json`) and nested lockfiles (`depth > 0`) coexisting with a root
  lockfile for the same package manager (distinguishing intentional standalone
  sub-packages from accidental stray lockfiles).
- Recommend `.gitignore` updates alongside untracking (`git rm --cached` when
  a generated file should remain locally ignored rather than re-committed).

### 2. Documentation Drift & Lifecycle
- Inspect root status/plan/handoff clutter (`CURRENT_STATUS.md`,
  `NEXT_TASK.md`, `TASK_QUEUE.md`, `PLAN.md`, `CONTEXT.md`, `TODO.md`,
  `STATUS.md`, `HANDOFF.md`, `NOTES.md`, `tasks.json`, `CLAUDE.md`) and aged
  docs under `docs/` (excluding `docs/archive/`).
- Classify each doc with evidence (last commit age, inbound links, CI/script
  consumers) into exactly one disposition:
  - **`Delete`**: Completed ephemeral scratch/queue file superseded in Git
    history and unreferenced by tooling or active docs.
  - **`Archive`**: Move historical design/phase records to `docs/archive/` with
    an explicit status banner when institutional context still has value.
  - **`Refresh`**: Active architecture/guide/README entrypoints whose commands,
    paths, or flags drifted behind code changes.
  - **`Retain`**: Current, actively referenced documentation.

### 3. Obsolete One-Off Scripts & Legacy Glue
- Flag tracked scripts matching migration/cleanup/legacy markers (`migrate`,
  `cleanup`, `legacy`, `deprecated`, `old`, `v0.*`, `.ps1`, `.bat`, `.cmd`,
  `.xml`) or untouched past `--stale-days`.
- Before recommending removal, verify **zero active consumers** across:
  - `package.json`, `pyproject.toml`, `Cargo.toml`, `Makefile`, `justfile`
  - `.github/workflows/`, `.gitlab-ci.yml`, `.circleci/`
  - `.husky/`, `.githooks/`, `.agents/`, `.claude/`, `.gemini/`
  - Dockerfiles, compose files, systemd/cron/Task Scheduler templates, READMEs

### 4. Dead Code, Unused Exports, and Unused Dependencies
Run read-only stack-native analyzers (do not guess from grep alone):
- **JS/TS**: `knip --no-exit-code` / `npx depcheck` (respect workspace configs)
- **Python**: `vulture`, `ruff check --select F401,F841`, `deptry .`
- **Rust**: `cargo machete`, `cargo clippy --all-targets -- -W dead_code`
- **Go**: `go vet ./...`, `deadcode ./...`
- **Call Graph (when indexed, e.g. GitNexus)**: Run symbol `context` / `impact`
  (`--direction upstream`). Treat `risk: UNKNOWN` or empty graph callers as
  **unresolved, never safe** — confirm via text/manifest search before acting.

### 5. Risk-Tiered Batched Execution
Order cleanup from lowest to highest blast radius:
- **Batch 1 — Zero-Risk Artifacts**: Tracked logs/temp/backups, orphan nested
  lockfiles (after verifying workspace resolution), and `.gitignore` fixes.
- **Batch 2 — Stale Docs & Plans**: Delete superseded scratch docs, move
  historical records to `docs/archive/`, refresh drifted canonical docs.
- **Batch 3 — Obsolete Scripts & Unreachable Files**: Retire unreferenced
  migrations, old OS glue, and isolated dead modules.
- **Batch 4 — Dead Code & Dependency Pruning**: Remove unused exports, dead
  functions/types, and unused manifest dependencies, running full test + build
  + typecheck gates immediately after.

---

## Anti-False-Positive & Protected Path Guardrails

- **Never delete on 0 static imports alone.** Check dynamic imports, string
  registrations, CLI bins, test fixtures, plugin loaders, CI steps, hooks, and
  reflection tables.
- **Protected paths (never remove without explicit per-item approval)**:
  - Database schema migrations and seed history
  - Frozen benchmark / evaluation / regression datasets and golden snapshots
  - Historical receipts, audit trails, `CHANGELOG.md`, `LICENSE`, `SECURITY.md`
  - Environment templates (`.env.example`) and active infra/deployment manifests
  - Existing symlink targets managed by external dotfiles/skill installers

---

## Workflow Execution Checklist

1. Run the bundled read-only scanner from the installed skill directory (or repo
   root; add `--include-untracked` to include ignored local logs/backups):
   ```bash
   python3 ~/.agents/skills/repo-hygiene/scripts/scan_repo_hygiene.py --repo <target-repo> --include-untracked --format markdown
   ```
2. Run available stack-native dead-code/dependency analyzers read-only.
3. Verify literal reference counts and non-import consumers (manifests, CI,
   hooks, dynamic entrypoints) for every candidate before assigning an action.
4. Present the tiered [report-template.md](./references/report-template.md)
   audit table and stop for user approval.
5. On explicit approval, execute approved batches sequentially, verifying
   build + tests after each batch and keeping commits cleanly scoped.
