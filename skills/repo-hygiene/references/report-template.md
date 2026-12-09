# Repository Hygiene Audit Report Template

Use this structure when reporting a read-only `Audit` before touching any files.

```markdown
# Repository Hygiene Audit — `<repo-name>`

- **Target Path**: `<repo-path>`
- **Base Ref / Commit**: `<branch> @ <short-sha>`
- **Stale Threshold**: `<N> days`
- **Scope**: Read-only audit (no repository files modified)

## 1. Stack & Analyzer Summary
- **Detected Ecosystems**: `<e.g., node/ts, python, gitnexus>`
- **Read-Only Checks Run**: `<commands and exit summaries>`

## 2. Batch 1 — Zero-Risk Tracked Artifacts & Lockfiles
| Path | Category | Last Commit | Literal Refs | Recommended Action | Evidence / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `...` | `tracked_artifact` / `lockfile` | `YYYY-MM-DD (Nd)` | `N` | `Delete` / `Untrack + .gitignore` | `<manifest/CI check summary>` |

## 3. Batch 2 — Stale Docs, Status & Plan Files
| Path | Category | Last Commit | Literal Refs | Recommended Action | Evidence / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `...` | `stale_doc` | `YYYY-MM-DD (Nd)` | `N` | `Delete` / `Archive -> docs/archive/` / `Refresh` / `Retain` | `<why active or superseded>` |

## 4. Batch 3 — Legacy & One-Off Scripts
| Path | Category | Last Commit | Literal Refs | Recommended Action | Evidence / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `...` | `legacy_script` | `YYYY-MM-DD (Nd)` | `N` | `Delete` / `Retain` | `<package.json / CI / hook refs>` |

## 5. Batch 4 — Dead Code & Unused Dependencies
| Symbol / File / Package | Analyzer | Upstream Callers | Recommended Action | Evidence / Notes |
| :--- | :--- | :--- | :--- | :--- |
| `...` | `knip` / `vulture` / `gitnexus` | `N` | `Remove` / `Needs Manual Check` | `<non-import consumer check>` |

## 6. Protected Items Retained / Skipped
- `<path>` — `<reason protected: frozen benchmark / DB migration / license / active contract>`

## 7. Proposed Execution & Verification Plan
- **Batch 1 Verification**: `git status`, lockfile integrity check, `<fast smoke check>`
- **Batch 2 Verification**: doc link check (`git grep` / script)
- **Batch 3–4 Verification**: `<project typecheck + lint + test command>`
- **Rollback**: One isolated commit per batch (`git revert <sha>`)
```

---

## Stack-Native Read-Only Analyzer Reference

Run only the checks applicable to the detected repository ecosystem (do not run
with `--fix` or `--write` flags during `Audit`):

| Ecosystem | Unused Code / Exports | Unused Dependencies | Package / Workspace Manifests |
| :--- | :--- | :--- | :--- |
| **JS / TS** | `pnpm dlx knip --reporter compact` or local `./node_modules/.bin/knip` | `knip` (`--dependencies`) or `npx depcheck` | `package.json`, `pnpm-workspace.yaml`, `tsconfig*.json` |
| **Python** | `vulture . --min-confidence 80` or `ruff check --select F401,F841` | `deptry .` | `pyproject.toml`, `requirements*.txt`, `setup.cfg` |
| **Rust** | `cargo clippy --all-targets -- -W dead_code` | `cargo machete` | `Cargo.toml`, `Cargo.lock` |
| **Go** | `deadcode ./...` and `go vet ./...` | `go mod tidy -diff` (Go 1.24+) or dry compare | `go.mod`, `go.sum` |

> **Note**: Literal reference counts from `scan_repo_hygiene.py` are a fast
> pre-screen heuristic, not proof that a file is safe to remove. Always inspect
> dynamic imports, string dispatch tables, CI workflows, hooks, and runtime
> entrypoints before confirming `Batch 3` or `Batch 4` deletions.
