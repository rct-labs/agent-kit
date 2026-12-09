#!/usr/bin/env python3
"""Three-layer repository hygiene CLI: Layer 1 diff guard, pre-commit installer, and Layer 3 deep audit."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import _analyzers as analyzers  # noqa: E402
import scan_repo_hygiene as base_scanner  # noqa: E402

HOOK_MARKER = "# repo-hygiene-managed"
PRE_COMMIT_TEMPLATE = f"""#!/usr/bin/env bash
{HOOK_MARKER}
set -euo pipefail
SCRIPT="$HOME/.agents/skills/repo-hygiene/scripts/run_deep_audit.py"
if [[ -f "$SCRIPT" ]]; then
  exec python3 "$SCRIPT" --mode diff --staged --offline
fi
"""

FORBIDDEN_SECRET_NAMES = frozenset({".env", ".env.local", ".env.production", ".env.development"})
ALLOWED_ENV_TEMPLATES = frozenset({".env.example", ".env.template", ".env.sample"})
HARD_RUFF_CODES = frozenset({"F401", "F841"})


def _run_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    except OSError:
        return None


def _collect_diff_files(repo: Path, *, staged: bool, base_ref: str | None) -> list[str]:
    found: set[str] = set()
    if staged:
        proc = _run_git(repo, ["diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"])
        if proc and proc.returncode == 0:
            found.update(p for p in proc.stdout.split("\0") if p)
        return sorted(found)

    if base_ref:
        proc = _run_git(repo, ["diff", f"{base_ref}...HEAD", "--name-only", "--diff-filter=ACMR", "-z"])
        if proc and proc.returncode == 0:
            found.update(p for p in proc.stdout.split("\0") if p)

    for git_args in (
        ["diff", "--name-only", "--diff-filter=ACMR", "-z"],
        ["diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
    ):
        proc = _run_git(repo, git_args)
        if proc and proc.returncode == 0:
            found.update(p for p in proc.stdout.split("\0") if p)
    return sorted(found)


def _check_diff_artifacts(repo: Path, changed_files: list[str]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    tracked = base_scanner._list_repo_files(repo, base_scanner._is_git_repo(repo))
    lock_reasons = base_scanner._detect_lockfile_reasons(sorted(set(tracked) | set(changed_files)))

    for rel in changed_files:
        name = Path(rel).name
        if name in FORBIDDEN_SECRET_NAMES or (name.startswith(".env.") and name not in ALLOWED_ENV_TEMPLATES):
            issues.append({
                "path": rel,
                "kind": "forbidden_secret",
                "severity": "error",
                "message": "Potential secret/env file in diff; keep out of Git or use .env.example",
            })
        elif artifact_reason := base_scanner._is_tracked_artifact(rel):
            issues.append({"path": rel, "kind": "forbidden_artifact", "severity": "error", "message": artifact_reason})
        elif rel in lock_reasons:
            issues.append({"path": rel, "kind": "competing_lockfile", "severity": "error", "message": lock_reasons[rel][0]})
    return issues


def run_diff_guard(
    repo: Path,
    *,
    staged: bool = False,
    base_ref: str | None = None,
    warn_lines: int = 420,
    max_lines: int = 500,
    offline: bool = False,
) -> tuple[dict[str, Any], int]:
    """Run Layer 1 fast incremental diff guard; return (report, exit_code)."""
    repo = repo.resolve()
    changed_files = _collect_diff_files(repo, staged=staged, base_ref=base_ref)
    if not changed_files:
        return {"mode": "diff", "repo": str(repo), "changed_files": [], "errors": [], "warnings": [], "analyzers": [], "status": "pass"}, 0

    errors: list[dict[str, Any]] = _check_diff_artifacts(repo, changed_files)
    warnings: list[dict[str, Any]] = []
    analyzer_summaries: list[dict[str, Any]] = []

    for h in analyzers.collect_source_line_hotspots(repo, changed_files, warn_lines=warn_lines, max_lines=max_lines):
        entry = {
            "path": h["path"],
            "kind": "line_cap",
            "severity": h["severity"],
            "message": f"{h['lines']} lines (warn>={warn_lines}, max={max_lines})",
        }
        (errors if h["severity"] == "error" else warnings).append(entry)

    py_targets = [f for f in changed_files if f.endswith(".py") and (repo / f).is_file()]
    if py_targets:
        ruff_res = analyzers.run_ruff_check(repo, py_targets, select="F401,F841,B,ARG,C901,ERA", offline=offline)
        analyzer_summaries.append({"tool": ruff_res.tool, "status": ruff_res.status, "note": ruff_res.note, "count": len(ruff_res.findings)})
        for diag in ruff_res.findings:
            sev = "error" if diag.get("code") in HARD_RUFF_CODES else "warn"
            item = {"path": diag["path"], "kind": f"ruff:{diag['code']}", "severity": sev, "message": f"L{diag['line']}: {diag['message']}"}
            (errors if sev == "error" else warnings).append(item)

    js_targets = [f for f in changed_files if Path(f).suffix.lower() in {".ts", ".tsx", ".js", ".jsx"} and (repo / f).is_file()]
    if js_targets:
        ox_res = analyzers.run_oxlint_scan(repo, js_targets, offline=offline)
        analyzer_summaries.append({"tool": ox_res.tool, "status": ox_res.status, "note": ox_res.note, "count": len(ox_res.findings)})
        for diag in ox_res.findings:
            warnings.append({"path": diag["path"], "kind": f"oxlint:{diag.get('code', '')}", "severity": "warn", "message": diag.get("message", "")})

    dag_res = analyzers.run_arch_guard_if_present(repo, changed_files)
    if dag_res.status != "skipped":
        analyzer_summaries.append({"tool": dag_res.tool, "status": dag_res.status, "note": dag_res.note, "count": len(dag_res.findings)})
        if dag_res.status == "error":
            errors.append({"path": "tests/test_architecture_dag.py", "kind": "arch_dag_guard", "severity": "error", "message": dag_res.note})

    exit_code = 1 if errors else 0
    return {
        "mode": "diff",
        "repo": str(repo),
        "changed_files": changed_files,
        "errors": errors,
        "warnings": warnings,
        "analyzers": analyzer_summaries,
        "status": "fail" if exit_code else "pass",
    }, exit_code


def run_deep_audit(
    repo: Path,
    *,
    stale_days: int = 60,
    max_items: int = 100,
    include_untracked: bool = False,
    warn_lines: int = 420,
    max_lines: int = 500,
    min_clone_lines: int = 10,
    min_clone_tokens: int = 50,
    include_tests: bool = False,
    offline: bool = False,
) -> dict[str, Any]:
    """Run Layer 3 strictly read-only deep repository audit across all 5 dimensions."""
    repo = repo.resolve()
    base_report = base_scanner.scan_repository(
        repo, stale_days=stale_days, max_items=max_items, include_untracked=include_untracked
    )
    ecosystems = list(base_report.get("ecosystems") or ())
    repo_files = base_scanner._list_repo_files(repo, bool(base_report.get("is_git")))

    analyzer_results: list[dict[str, Any]] = [
        analyzers.run_jscpd_scan(
            repo, min_lines=min_clone_lines, min_tokens=min_clone_tokens, include_tests=include_tests, offline=offline
        ).to_dict()
    ]
    if "python" in ecosystems:
        analyzer_results.extend([
            analyzers.run_ruff_check(repo, offline=offline).to_dict(),
            analyzers.run_vulture_scan(repo, offline=offline).to_dict(),
            analyzers.run_deptry_scan(repo, offline=offline).to_dict(),
        ])
    if "node" in ecosystems:
        analyzer_results.extend([
            analyzers.run_knip_scan(repo, offline=offline).to_dict(),
            analyzers.run_oxlint_scan(repo, offline=offline).to_dict(),
        ])

    return {
        "mode": "deep",
        "base": base_report,
        "analyzers": analyzer_results,
        "line_hotspots": analyzers.collect_source_line_hotspots(repo, repo_files, warn_lines=warn_lines, max_lines=max_lines),
        "data_telemetry": analyzers.collect_data_volume_telemetry(repo),
    }


def render_diff_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Repo Hygiene Diff Guard — `{Path(report['repo']).name}`",
        "",
        f"- **Status**: `{report['status'].upper()}`",
        f"- **Changed Files**: `{len(report['changed_files'])}`",
        f"- **Errors**: `{len(report['errors'])}` | **Warnings**: `{len(report['warnings'])}`",
        "",
    ]
    for title, items in (("## Errors (Blocking)", report["errors"]), ("## Warnings (Advisory)", report["warnings"])):
        if items:
            lines.extend([title, "| Path | Kind | Message |", "| :--- | :--- | :--- |"])
            lines.extend(f"| `{i['path']}` | `{i['kind']}` | {i['message']} |" for i in items)
            lines.append("")
    return "\n".join(lines)


def render_deep_markdown(report: dict[str, Any]) -> str:
    base = report["base"]
    lines = [
        f"# Repository Hygiene Deep Audit — `{Path(str(base['repo'])).name}`",
        "",
        f"- **Target Path**: `{base['repo']}`",
        f"- **Base Ref / Commit**: `{base.get('branch') or 'non-git'}` @ `{base.get('head') or 'n/a'}`",
        f"- **Scanned Files**: `{base['scanned_files']}` | **Stale Threshold**: `{base['stale_days']} days`",
        f"- **Detected Ecosystems**: {', '.join(f'`{e}`' for e in base['ecosystems']) or 'none'}",
        "- **Scope**: Read-only deep audit (zero repository files modified)",
        "",
        "## 1. Stack & Analyzer Summary",
        "| Analyzer | Status | Findings | Summary / Notes |",
        "| :--- | :--- | ---: | :--- |",
    ]
    by_tool = {a["tool"]: a for a in report["analyzers"]}
    for a in report["analyzers"]:
        summary_txt = a.get("note") or json.dumps(a.get("summary") or {}, ensure_ascii=False)
        lines.append(f"| `{a['tool']}` | `{a['status']}` | {len(a['findings'])} | {summary_txt} |")
    lines.append("")

    for batch_num, title in (
        (1, "## 2. Batch 1 — Zero-Risk Tracked/Untracked Artifacts & Lockfiles"),
        (2, "## 3. Batch 2 — Stale Docs, Status & Plan Files"),
        (3, "## 4. Batch 3 — Legacy & Aged Scripts"),
    ):
        group = [c for c in base["candidates"] if c["batch"] == batch_num]
        lines.append(title)
        if not group:
            lines.extend(["*No candidates found.*", ""])
            continue
        lines.extend(["| Path | Category | Last Commit | Literal Refs | Recommended Action | Reason |", "| :--- | :--- | :--- | ---: | :--- | :--- |"])
        for c in group:
            lines.append(
                f"| `{c['path']}` | `{c['category']}` | {base_scanner._format_age(c)} | "
                f"{c['literal_ref_count']} | {c['suggested_action']} | {c['reason']} |"
            )
        lines.append("")

    lines.append("## 5. Batch 4 — Dead Code, Complexity & Unused Dependencies")
    b4_rows: list[str] = []
    for tool_name in ("vulture", "ruff", "deptry", "knip", "oxlint"):
        res = by_tool.get(tool_name)
        if not res or res["status"] != "ok":
            continue
        for item in res["findings"][:60]:
            loc = f"{item.get('path', '')}:{item.get('line', '')}".rstrip(":")
            code = item.get("code") or item.get("kind") or tool_name
            msg = item.get("message") or item.get("detail") or item.get("module") or ""
            b4_rows.append(f"| `{tool_name}` | `{loc or '-'}` | `{code}` | {msg} |")
    lines.extend(["| Analyzer | Location | Code / Kind | Detail |", "| :--- | :--- | :--- | :--- |", *b4_rows, ""] if b4_rows else ["*No dead-code or unused-dependency findings reported by active analyzers.*", ""])

    lines.append("## 6. Batch 5 — Cross-File Duplication & Size Hotspots (-> `code-reuse` Review)")
    jscpd = by_tool.get("jscpd")
    if jscpd and jscpd["status"] == "ok" and jscpd["findings"]:
        st = jscpd["summary"]
        lines.append(
            f"- **jscpd Duplication**: `{st.get('clones', 0)}` clone pairs, "
            f"`{st.get('duplicated_lines', 0)}` / `{st.get('total_lines', 0)}` lines (`{st.get('percentage', 0.0):.2f}%`)"
        )
        lines.extend(["| First Location | Second Location | Lines | Tokens | Format |", "| :--- | :--- | ---: | ---: | :--- |"])
        lines.extend(
            f"| `{p['first_file']}:{p['first_lines']}` | `{p['second_file']}:{p['second_lines']}` | {p['lines']} | {p['tokens']} | `{p['format']}` |"
            for p in jscpd["findings"][:40]
        )
        lines.append("")
    else:
        lines.extend(["*No jscpd clone pairs detected (or jscpd skipped).*", ""])

    if hotspots := report["line_hotspots"]:
        lines.extend(["### Source Size Hotspots", "| Path | Lines | Severity |", "| :--- | ---: | :--- |"])
        lines.extend(f"| `{h['path']}` | {h['lines']} | `{h['severity']}` |" for h in hotspots[:40])
        lines.append("")

    lines.append("## 7. Data / Runtime Volume Telemetry (Protected — Review Only)")
    tel = report["data_telemetry"]
    if tel["top_directories"]:
        lines.extend(["| Directory | Size (MB) | Policy |", "| :--- | ---: | :--- |"])
        lines.extend(f"| `{d['dir']}` | {d['size_mb']:.2f} | Protected / Review Only |" for d in tel["top_directories"])
        lines.append("")
    if tel["large_files"]:
        lines.extend(["| Large Non-Code File | Size (MB) | Policy |", "| :--- | ---: | :--- |"])
        lines.extend(f"| `{f['path']}` | {f['size_mb']:.2f} | Protected / Review Only |" for f in tel["large_files"])
        lines.append("")
    if not tel["top_directories"] and not tel["large_files"]:
        lines.extend(["*No data/cache directories or non-code files >= 5.0 MB.*", ""])
    return "\n".join(lines).rstrip() + "\n"


def install_pre_commit_hook(repo: Path, *, force: bool = False) -> tuple[bool, str]:
    """Install a thin repo-hygiene pre-commit hook into a Git repository."""
    repo = repo.resolve()
    proc = _run_git(repo, ["rev-parse", "--git-path", "hooks/pre-commit"])
    if not proc or proc.returncode != 0:
        return False, f"Not a git repository: {repo}"
    raw_hook = Path(proc.stdout.strip())
    hook_path = raw_hook if raw_hook.is_absolute() else (repo / raw_hook)
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    if hook_path.exists():
        existing = hook_path.read_text(encoding="utf-8", errors="replace")
        if HOOK_MARKER not in existing and not force:
            return False, f"Existing unmanaged pre-commit hook at {hook_path}; pass --force to overwrite"
    hook_path.write_text(PRE_COMMIT_TEMPLATE, encoding="utf-8")
    hook_path.chmod(0o755)
    return True, f"Installed managed pre-commit hook at {hook_path}"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Three-layer repo-hygiene audit and diff guard.")
    p.add_argument("--repo", default=".", help="Target repository path (default: .)")
    p.add_argument("--mode", choices=("deep", "diff"), default="deep", help="Audit mode (default: deep)")
    p.add_argument("--staged", action="store_true", help="Inspect staged diff (diff mode)")
    p.add_argument("--base", default=None, help="Git base ref for diff mode (e.g. HEAD or main)")
    p.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format")
    p.add_argument("--include-untracked", action="store_true", help="Include untracked local artifacts (deep mode)")
    p.add_argument("--stale-days", type=int, default=60, help="Stale threshold days (default: 60)")
    p.add_argument("--max-items", type=int, default=100, help="Max base candidate items (default: 100)")
    p.add_argument("--warn-lines", type=int, default=420, help="Source line warning threshold (default: 420)")
    p.add_argument("--max-lines", type=int, default=500, help="Source line hard cap (default: 500)")
    p.add_argument("--min-clone-lines", type=int, default=10, help="Minimum jscpd clone lines (default: 10)")
    p.add_argument("--min-clone-tokens", type=int, default=50, help="Minimum jscpd clone tokens (default: 50)")
    p.add_argument("--include-tests", action="store_true", help="Include test directories in jscpd scan")
    p.add_argument("--offline", action="store_true", help="Do not invoke uvx/npx downloads; local bins only")
    p.add_argument("--install-pre-commit", action="store_true", help="Install managed git pre-commit hook")
    p.add_argument("--force", action="store_true", help="Overwrite unmanaged pre-commit hook")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo = Path(args.repo)
    if not repo.is_dir():
        print(f"Error: target path is not a directory: {repo}", file=sys.stderr)
        return 2
    if args.install_pre_commit:
        ok, msg = install_pre_commit_hook(repo, force=args.force)
        print(msg, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1
    if args.mode == "diff":
        report, code = run_diff_guard(
            repo, staged=args.staged, base_ref=args.base, warn_lines=args.warn_lines, max_lines=args.max_lines, offline=args.offline
        )
        print(json.dumps(report, indent=2, ensure_ascii=False) if args.format == "json" else render_diff_markdown(report), end="")
        return code
    report = run_deep_audit(
        repo,
        stale_days=args.stale_days,
        max_items=args.max_items,
        include_untracked=args.include_untracked,
        warn_lines=args.warn_lines,
        max_lines=args.max_lines,
        min_clone_lines=args.min_clone_lines,
        min_clone_tokens=args.min_clone_tokens,
        include_tests=args.include_tests,
        offline=args.offline,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.format == "json" else render_deep_markdown(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
