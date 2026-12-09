# Repository Hygiene Audit Report Template

Use this structure when reporting a read-only `Audit` (`run_deep_audit.py --mode deep`) before touching any files.

```markdown
# Repository Hygiene Deep Audit — `<repo-name>`

- **Target Path**: `<repo-path>`
- **Base Ref / Commit**: `<branch> @ <short-sha>`
- **Scanned Files**: `<N>` | **Stale Threshold**: `<N> days`
- **Detected Ecosystems**: `<e.g., python, node>`
- **Scope**: Read-only deep audit (zero repository files modified)

## 1. Stack & Analyzer Summary
| Analyzer | Status | Findings | Summary / Notes |
| :--- | :--- | ---: | :--- |
| `jscpd` | `ok` \| `skipped` \| `error` | `N` | `<clones, duplication %>` |
| `ruff` / `vulture` / `deptry` / `knip` / `oxlint` | `ok` \| `skipped` \| `error` | `N` | `<summary>` |

## 2. Batch 1 — Zero-Risk Tracked/Untracked Artifacts & Lockfiles
| Path | Category | Last Commit | Literal Refs | Recommended Action | Reason |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `...` | `tracked_artifact` / `lockfile` | `YYYY-MM-DD (Nd)` | `N` | `Delete` / `Untrack + .gitignore` | `<reason>` |

## 3. Batch 2 — Stale Docs, Status & Plan Files
| Path | Category | Last Commit | Literal Refs | Recommended Action | Reason |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `...` | `stale_doc` | `YYYY-MM-DD (Nd)` | `N` | `Delete` / `Archive -> docs/archive/` / `Refresh` | `<reason>` |

## 4. Batch 3 — Legacy & Aged Scripts
| Path | Category | Last Commit | Literal Refs | Recommended Action | Reason |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `...` | `legacy_script` | `YYYY-MM-DD (Nd)` | `N` | `Delete` / `Retain` | `<manifest/CI check>` |

## 5. Batch 4 — Dead Code, Complexity & Unused Dependencies
| Analyzer | Location | Code / Kind | Detail |
| :--- | :--- | :--- | :--- |
| `vulture` / `ruff` / `deptry` / `knip` / `oxlint` | `path:line` | `F401` / `C901` / `unused` | `<detail>` |

## 6. Batch 5 — Cross-File Duplication & Size Hotspots (-> `code-reuse` Review)
| First Location | Second Location | Lines | Tokens | Format |
| :--- | :--- | ---: | ---: | :--- |
| `path:start-end` | `path:start-end` | `N` | `N` | `python` / `typescript` |

- **Source Size Hotspots**: Files `>= 420` lines (`warn`) or `> 500` lines (`error`).
- **Handoff Boundary**: Batch 5 candidates MUST pass semantic review under `code-reuse` before consolidation (never merge solely on clone similarity).

## 7. Data / Runtime Volume Telemetry (Protected — Review Only)
| Directory / File | Size (MB) | Policy |
| :--- | ---: | :--- |
| `data/...` | `N.NN` | Protected / Review Only (never auto-deleted) |
```

---

## Golden Read-Only Analyzer Matrix

| Ecosystem | Dead Code / Complexity | Unused Dependencies | Cross-File Clones | Refactoring Scalpel (Remediation Only) |
| :--- | :--- | :--- | :--- | :--- |
| **Cross-Language** | Line-count hotspots (`420`/`500`) | — | `jscpd --silent --reporters json --output <tmp>` | `ast-grep` (`sg`) when migrating many callers |
| **Python** | `vulture src --min-confidence 80`, `ruff check --select F401,F841,B,ARG,C901,SIM,ERA --no-cache` | `deptry . --json-output <tmp>/deptry.json` | `jscpd` | `ast-grep` / `ruff` |
| **JS / TS** | `knip --no-exit-code --reporter json`, `oxlint --format json` | `knip` | `jscpd` | `ast-grep` (`sg`) |

> **Note**: Literal reference counts from `scan_repo_hygiene.py` and clone pairs from `jscpd` are fast candidate screens, never automatic deletion or merge verdicts. Always verify dynamic imports, CLI/hook entrypoints, and domain invariants before acting.
