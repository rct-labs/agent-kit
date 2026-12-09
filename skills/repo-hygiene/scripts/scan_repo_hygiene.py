#!/usr/bin/env python3
"""Read-only repository hygiene inventory scanner.

Detects tracked build/log/backup artifacts, competing or nested lockfiles,
stale status/plan/docs files, and legacy/one-off scripts, enriched with Git
recency and a fast literal-reference pre-screen. Never modifies target files.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Iterable

ARTIFACT_EXTENSIONS = frozenset(
    {
        ".log",
        ".tmp",
        ".bak",
        ".orig",
        ".rej",
        ".swp",
        ".swo",
        ".cpuprofile",
        ".heapprofile",
        ".heapsnapshot",
    }
)
ARTIFACT_FILENAMES = frozenset({".DS_Store", "Thumbs.db"})

LOCKFILE_ECOSYSTEMS: dict[str, str] = {
    "pnpm-lock.yaml": "node",
    "package-lock.json": "node",
    "yarn.lock": "node",
    "bun.lock": "node",
    "bun.lockb": "node",
    "poetry.lock": "python",
    "uv.lock": "python",
    "Pipfile.lock": "python",
    "Cargo.lock": "rust",
    "go.sum": "go",
    "Gemfile.lock": "ruby",
    "composer.lock": "php",
}

ROOT_STATUS_DOC_NAMES = frozenset(
    {
        "CURRENT_STATUS.md",
        "NEXT_TASK.md",
        "TASK_QUEUE.md",
        "PLAN.md",
        "CONTEXT.md",
        "TODO.md",
        "STATUS.md",
        "HANDOFF.md",
        "NOTES.md",
        "tasks.json",
        "CLAUDE.md",
    }
)

SCRIPT_ROOT_DIRS = ("scripts/", "bin/", "tools/")
LEGACY_SCRIPT_MARKERS = (
    "migrate",
    "cleanup",
    "legacy",
    "deprecated",
    "old",
    "v0.",
)
LEGACY_SCRIPT_EXTENSIONS = frozenset({".ps1", ".bat", ".cmd", ".xml"})

WALK_IGNORE_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "target",
        "dist",
        "build",
        "__pycache__",
    }
)

UNTRACKED_IGNORE_DIRS = WALK_IGNORE_DIRS | frozenset(
    {
        ".navo",
        ".gate",
        ".gitnexus",
        ".pytest_cache",
        ".next",
        ".turbo",
        "coverage",
    }
)

MAX_TEXT_SEARCH_BYTES = 1_500_000


@dataclass(frozen=True)
class Candidate:
    path: str
    category: str
    batch: int
    reason: str
    last_commit_date: str | None
    age_days: int | None
    stale: bool
    literal_ref_count: int
    literal_ref_samples: list[str]
    suggested_action: str


def _run_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None


def _is_git_repo(repo: Path) -> bool:
    proc = _run_git(repo, ["rev-parse", "--is-inside-work-tree"])
    return bool(proc and proc.returncode == 0 and proc.stdout.strip() == "true")


def _list_repo_files(repo: Path, is_git: bool) -> list[str]:
    if is_git:
        proc = _run_git(repo, ["ls-files", "-z"])
        if proc and proc.returncode == 0:
            raw_paths = [p for p in proc.stdout.split("\0") if p]
            return sorted(p for p in raw_paths if (repo / p).is_file())

    found: list[str] = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in WALK_IGNORE_DIRS)
        root_path = Path(root)
        for fname in sorted(files):
            fpath = root_path / fname
            if fpath.is_file() and not fpath.is_symlink():
                found.append(fpath.relative_to(repo).as_posix())
    return found


def _git_last_commit(
    repo: Path, rel_path: str, today: datetime
) -> tuple[str | None, int | None]:
    proc = _run_git(repo, ["log", "-1", "--format=%cs", "--", rel_path])
    if not proc or proc.returncode != 0:
        return None, None
    date_str = proc.stdout.strip()
    if not date_str:
        return None, None
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return date_str, None
    age = max(0, (today - dt).days)
    return date_str, age


def _is_tracked_artifact(rel_path: str) -> str | None:
    name = Path(rel_path).name
    if name in ARTIFACT_FILENAMES:
        return f"artifact filename ({name})"
    if ".bak-" in name.lower():
        return "timestamped backup artifact (.bak-*)"
    suffix = Path(rel_path).suffix.lower()
    if suffix in ARTIFACT_EXTENSIONS:
        return f"artifact extension ({suffix})"
    return None


def _list_untracked_artifact_files(
    repo: Path, tracked_files: set[str]
) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in UNTRACKED_IGNORE_DIRS)
        root_path = Path(root)
        for fname in sorted(files):
            fpath = root_path / fname
            if not fpath.is_file() or fpath.is_symlink():
                continue
            rel_path = fpath.relative_to(repo).as_posix()
            if rel_path in tracked_files:
                continue
            artifact_reason = _is_tracked_artifact(rel_path)
            if artifact_reason:
                found.append((rel_path, artifact_reason))
    return found


def _file_mtime(repo: Path, rel_path: str, today: datetime) -> tuple[str | None, int | None]:
    try:
        mtime = (repo / rel_path).stat().st_mtime
    except OSError:
        return None, None
    dt = datetime.fromtimestamp(mtime, tz=timezone.utc)
    age = max(0, (today - dt).days)
    return dt.strftime("%Y-%m-%d"), age


def _detect_lockfile_reasons(files: Iterable[str]) -> dict[str, tuple[str, str]]:
    """Return mapping rel_path -> (reason, suggested_action) for duplicate/nested lockfiles."""
    lockfiles: list[str] = [
        p for p in files if Path(p).name in LOCKFILE_ECOSYSTEMS
    ]
    by_ecosystem: dict[str, list[str]] = {}
    root_names_by_ecosystem: dict[str, set[str]] = {}
    for p in lockfiles:
        name = Path(p).name
        eco = LOCKFILE_ECOSYSTEMS[name]
        by_ecosystem.setdefault(eco, []).append(p)
        if "/" not in p:
            root_names_by_ecosystem.setdefault(eco, set()).add(name)

    findings: dict[str, tuple[str, str]] = {}
    for eco, eco_paths in by_ecosystem.items():
        root_locks = [p for p in eco_paths if "/" not in p]
        root_names = root_names_by_ecosystem.get(eco, set())
        if len(root_locks) > 1:
            for p in eco_paths:
                if "/" not in p:
                    findings[p] = (
                        f"competing root {eco} lockfiles ({', '.join(sorted(root_locks))})",
                        "Verify canonical package manager and delete redundant root lockfile",
                    )
        for p in eco_paths:
            if "/" not in p:
                continue
            name = Path(p).name
            if name in root_names:
                findings[p] = (
                    f"nested {name} alongside root {name}",
                    "Check if intentional standalone package; otherwise remove stray lockfile",
                )
            elif root_locks:
                findings[p] = (
                    f"nested {eco} lockfile ({name}) alongside root {', '.join(sorted(root_locks))}",
                    "Verify sub-package boundary or remove stale nested lockfile",
                )
    return findings


def _is_stale_doc_candidate(rel_path: str) -> str | None:
    if rel_path.startswith("docs/archive/") or "/archive/" in rel_path:
        return None
    if "/" not in rel_path and rel_path in ROOT_STATUS_DOC_NAMES:
        return "root status/plan/handoff document"
    if rel_path.startswith("docs/") and rel_path.lower().endswith(".md"):
        return "docs markdown file"
    return None


def _is_legacy_script_candidate(rel_path: str) -> tuple[bool, str | None]:
    if not rel_path.startswith(SCRIPT_ROOT_DIRS):
        return False, None
    name_lower = Path(rel_path).name.lower()
    suffix = Path(rel_path).suffix.lower()
    matched_markers = [m for m in LEGACY_SCRIPT_MARKERS if m in name_lower]
    if matched_markers:
        return True, f"legacy/one-off name marker ({', '.join(matched_markers)})"
    if suffix in LEGACY_SCRIPT_EXTENSIONS:
        return True, f"legacy/platform script extension ({suffix})"
    return False, None


def _load_searchable_texts(repo: Path, files: list[str]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for rel_path in files:
        fpath = repo / rel_path
        try:
            if fpath.stat().st_size > MAX_TEXT_SEARCH_BYTES:
                continue
            raw = fpath.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw:
            continue
        texts[rel_path] = raw.decode("utf-8", errors="ignore")
    return texts


def _count_literal_refs(
    rel_path: str, texts: dict[str, str]
) -> tuple[int, list[str]]:
    basename = Path(rel_path).name
    # Require boundary around short basenames to avoid substring noise like PLAN.md in RE_PLAN.md.
    base_pattern = re.compile(
        r"(?<![A-Za-z0-9_.-])" + re.escape(basename) + r"(?![A-Za-z0-9_.-])"
    )
    hits: list[str] = []
    for other_path, content in texts.items():
        if other_path == rel_path:
            continue
        if rel_path in content or base_pattern.search(content):
            hits.append(other_path)
    return len(hits), hits[:5]


def _detect_ecosystems(repo: Path, files: list[str]) -> tuple[list[str], list[str]]:
    file_set = set(files)
    ecosystems: list[str] = []
    analyzers: list[str] = []

    if "package.json" in file_set or any(
        p.endswith((".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")) for p in files
    ):
        ecosystems.append("node/ts")
        analyzers.append("knip --no-exit-code (or npx depcheck)")

    if any(
        p in file_set
        for p in ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt")
    ) or any(p.endswith(".py") for p in files):
        ecosystems.append("python")
        analyzers.append("vulture . && ruff check --select F401,F841 && deptry .")

    if "Cargo.toml" in file_set or any(p.endswith(".rs") for p in files):
        ecosystems.append("rust")
        analyzers.append("cargo machete && cargo clippy --all-targets -- -W dead_code")

    if "go.mod" in file_set or any(p.endswith(".go") for p in files):
        ecosystems.append("go")
        analyzers.append("go vet ./... && deadcode ./...")

    if (repo / ".gitnexus").exists():
        ecosystems.append("gitnexus")
        analyzers.append(
            "node .gitnexus/run.cjs impact <symbol> --direction upstream --repo ."
        )

    return ecosystems, analyzers


def scan_repository(
    repo: Path,
    stale_days: int = 60,
    max_items: int = 100,
    include_untracked: bool = False,
) -> dict[str, object]:
    repo = repo.resolve()
    is_git = _is_git_repo(repo)
    files = _list_repo_files(repo, is_git)
    tracked_set = set(files)
    today = datetime.now(timezone.utc)
    texts = _load_searchable_texts(repo, files)
    lock_findings = _detect_lockfile_reasons(files)

    raw_items: list[tuple[str, str, int, str, str, bool]] = []
    # Tuple fields: (rel_path, category, batch, reason, suggested_action, requires_stale_if_doc)

    for rel_path in files:
        artifact_reason = _is_tracked_artifact(rel_path)
        if artifact_reason:
            raw_items.append(
                (
                    rel_path,
                    "tracked_artifact",
                    1,
                    artifact_reason,
                    "Remove file or `git rm --cached` + add pattern to .gitignore",
                    False,
                )
            )
            continue

        if rel_path in lock_findings:
            reason, action = lock_findings[rel_path]
            raw_items.append((rel_path, "lockfile", 1, reason, action, False))
            continue

        doc_reason = _is_stale_doc_candidate(rel_path)
        if doc_reason:
            action = (
                "Delete if superseded, Archive to docs/archive/, or Refresh if active"
                if "/" not in rel_path
                else "Review staleness: Refresh if active or Archive to docs/archive/"
            )
            raw_items.append(
                (
                    rel_path,
                    "stale_doc",
                    2,
                    doc_reason,
                    action,
                    "/" in rel_path,
                )
            )
            continue

        is_marker_script, script_reason = _is_legacy_script_candidate(rel_path)
        if rel_path.startswith(SCRIPT_ROOT_DIRS):
            raw_items.append(
                (
                    rel_path,
                    "legacy_script",
                    3,
                    script_reason or f"script untouched > {stale_days}d",
                    "Verify 0 callers in manifests/CI/hooks/docs before deleting",
                    not is_marker_script,
                )
            )

    if is_git and include_untracked:
        for rel_path, artifact_reason in _list_untracked_artifact_files(repo, tracked_set):
            raw_items.append(
                (
                    rel_path,
                    "untracked_artifact",
                    1,
                    f"untracked/ignored local {artifact_reason}",
                    "Delete local artifact file if no longer needed",
                    False,
                )
            )

    candidates: list[Candidate] = []
    for rel_path, category, batch, reason, action, require_stale in raw_items:
        if category == "untracked_artifact":
            commit_date, age_days = _file_mtime(repo, rel_path, today)
        else:
            commit_date, age_days = (
                _git_last_commit(repo, rel_path, today) if is_git else (None, None)
            )
        is_stale = age_days is not None and age_days >= stale_days
        if require_stale and not is_stale:
            continue
        ref_count, ref_samples = _count_literal_refs(rel_path, texts)
        candidates.append(
            Candidate(
                path=rel_path,
                category=category,
                batch=batch,
                reason=reason,
                last_commit_date=commit_date,
                age_days=age_days,
                stale=is_stale,
                literal_ref_count=ref_count,
                literal_ref_samples=ref_samples,
                suggested_action=action,
            )
        )

    candidates.sort(
        key=lambda c: (
            c.batch,
            c.literal_ref_count,
            -(c.age_days if c.age_days is not None else -1),
            c.path,
        )
    )
    truncated = len(candidates) > max_items
    visible = candidates[:max_items]

    ecosystems, recommended_analyzers = _detect_ecosystems(repo, files)
    branch = None
    head_sha = None
    if is_git:
        b_proc = _run_git(repo, ["rev-parse", "--abbrev-ref", "HEAD"])
        h_proc = _run_git(repo, ["rev-parse", "--short", "HEAD"])
        branch = b_proc.stdout.strip() if b_proc and b_proc.returncode == 0 else None
        head_sha = h_proc.stdout.strip() if h_proc and h_proc.returncode == 0 else None

    counts_by_category: dict[str, int] = {}
    for c in candidates:
        counts_by_category[c.category] = counts_by_category.get(c.category, 0) + 1

    return {
        "repo": str(repo),
        "is_git": is_git,
        "branch": branch,
        "head": head_sha,
        "stale_days": stale_days,
        "include_untracked": include_untracked,
        "scanned_files": len(files),
        "total_candidates": len(candidates),
        "truncated": truncated,
        "counts_by_category": counts_by_category,
        "ecosystems": ecosystems,
        "recommended_analyzers": recommended_analyzers,
        "candidates": [asdict(c) for c in visible],
    }


def _format_age(c: dict[str, object]) -> str:
    date_str = c.get("last_commit_date")
    age = c.get("age_days")
    if date_str is None:
        return "n/a"
    if age is None:
        return str(date_str)
    flag = " (stale)" if c.get("stale") else ""
    return f"{date_str} ({age}d){flag}"


def render_markdown(report: dict[str, object]) -> str:
    lines: list[str] = [
        f"# Repo Hygiene Scan — `{Path(str(report['repo'])).name}`",
        "",
        f"- **Target**: `{report['repo']}`",
        f"- **Git Ref**: `{report.get('branch') or 'non-git'}` @ `{report.get('head') or 'n/a'}`",
        f"- **Scanned Files**: `{report['scanned_files']}`",
        f"- **Stale Threshold**: `{report['stale_days']} days`",
        f"- **Include Untracked Artifacts**: `{'yes' if report.get('include_untracked') else 'no'}`",
        f"- **Total Candidates**: `{report['total_candidates']}`"
        + (" *(output truncated by --max-items)*" if report.get("truncated") else ""),
        f"- **Detected Ecosystems**: {', '.join(f'`{e}`' for e in report['ecosystems']) or 'none'}",
        "",
        "> **Note**: `Literal Refs` is a fast literal pre-screen across text files, not proof of safety. Always check manifests, CI workflows, dynamic imports, and call graphs before removing any file.",
        "",
    ]

    analyzers = report.get("recommended_analyzers") or []
    if analyzers:
        lines.append("## Recommended Read-Only Stack Analyzers")
        for cmd in analyzers:
            lines.append(f"- `{cmd}`")
        lines.append("")

    batch_titles = {
        1: "## Batch 1 — Tracked Artifacts & Lockfiles",
        2: "## Batch 2 — Root Status/Plan Docs & Aged Docs",
        3: "## Batch 3 — Legacy & Aged Scripts",
    }
    candidates = report.get("candidates") or []
    for batch_num, title in batch_titles.items():
        group = [c for c in candidates if c["batch"] == batch_num]
        lines.append(title)
        if not group:
            lines.extend(["*No candidates found.*", ""])
            continue
        lines.extend(
            [
                "| Path | Category | Last Commit | Literal Refs | Sample Refs | Reason |",
                "| :--- | :--- | :--- | ---: | :--- | :--- |",
            ]
        )
        for c in group:
            samples = ", ".join(f"`{s}`" for s in c["literal_ref_samples"]) or "—"
            lines.append(
                f"| `{c['path']}` | `{c['category']}` | {_format_age(c)} | "
                f"{c['literal_ref_count']} | {samples} | {c['reason']} |"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only repository hygiene inventory scanner."
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="Path to target repository (default: current directory).",
    )
    parser.add_argument(
        "--stale-days",
        type=int,
        default=60,
        help="Age threshold in days to classify files as stale (default: 60).",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument(
        "--max-items",
        type=int,
        default=100,
        help="Maximum candidate rows to return (default: 100).",
    )
    parser.add_argument(
        "--include-untracked",
        action="store_true",
        help="Also scan untracked/ignored local log, backup, and temp artifacts outside build/vendor caches.",
    )
    args = parser.parse_args(argv)

    repo_path = Path(args.repo)
    if not repo_path.is_dir():
        print(f"Error: target path is not a directory: {repo_path}", file=sys.stderr)
        return 2
    if args.stale_days < 0 or args.max_items < 1:
        print("Error: --stale-days must be >= 0 and --max-items >= 1.", file=sys.stderr)
        return 2

    report = scan_repository(
        repo_path,
        stale_days=args.stale_days,
        max_items=args.max_items,
        include_untracked=args.include_untracked,
    )
    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_markdown(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
