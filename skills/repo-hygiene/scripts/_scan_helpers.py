"""Internal Git, filesystem, and text-indexing helpers for scan_repo_hygiene."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import subprocess
from typing import Iterable

ARTIFACT_EXTENSIONS = frozenset(
    {".log", ".tmp", ".bak", ".orig", ".rej", ".swp", ".swo", ".cpuprofile", ".heapprofile", ".heapsnapshot"}
)
ARTIFACT_FILENAMES = frozenset({".DS_Store", "Thumbs.db"})

LOCKFILE_ECOSYSTEMS: dict[str, str] = {
    "pnpm-lock.yaml": "node", "package-lock.json": "node", "yarn.lock": "node",
    "bun.lock": "node", "bun.lockb": "node", "poetry.lock": "python",
    "uv.lock": "python", "Pipfile.lock": "python", "Cargo.lock": "rust",
    "go.sum": "go", "Gemfile.lock": "ruby", "composer.lock": "php",
}

ROOT_STATUS_DOC_NAMES = frozenset(
    {
        "CURRENT_STATUS.md", "NEXT_TASK.md", "TASK_QUEUE.md", "PLAN.md",
        "CONTEXT.md", "TODO.md", "STATUS.md", "HANDOFF.md", "NOTES.md",
        "tasks.json", "CLAUDE.md",
    }
)

SCRIPT_ROOT_DIRS = ("scripts/", "bin/", "tools/")
LEGACY_SCRIPT_MARKERS = ("migrate", "cleanup", "legacy", "deprecated", "old", "v0.")
LEGACY_SCRIPT_EXTENSIONS = frozenset({".ps1", ".bat", ".cmd", ".xml"})
WALK_IGNORE_DIRS = frozenset({".git", "node_modules", ".venv", "venv", "target", "dist", "build", "__pycache__"})
UNTRACKED_IGNORE_DIRS = WALK_IGNORE_DIRS | frozenset({".navo", ".gate", ".gitnexus", ".pytest_cache", ".next", ".turbo", "coverage"})
MAX_TEXT_SEARCH_BYTES = 1_500_000
_ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9_.-]+")


def run_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    except OSError:
        return None


def is_git_repo(repo: Path) -> bool:
    proc = run_git(repo, ["rev-parse", "--is-inside-work-tree"])
    return bool(proc and proc.returncode == 0 and proc.stdout.strip() == "true")


def list_repo_files(repo: Path, is_git: bool) -> list[str]:
    if is_git:
        proc = run_git(repo, ["ls-files", "-z"])
        if proc and proc.returncode == 0:
            return sorted(p for p in proc.stdout.split("\0") if p and (repo / p).is_file())
    found: list[str] = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in WALK_IGNORE_DIRS)
        root_path = Path(root)
        for fname in sorted(files):
            fpath = root_path / fname
            if fpath.is_file() and not fpath.is_symlink():
                found.append(fpath.relative_to(repo).as_posix())
    return found


def _consume_commit_parts(
    parts: list[bytes], remaining: set[str], parsed_dates: dict[str, str], cur_date: str | None
) -> str | None:
    for raw in parts:
        tok = raw.lstrip(b"\n")
        if not tok:
            continue
        if tok.startswith(b"__COMMIT__"):
            cur_date = tok[10:].decode("ascii", errors="ignore").strip()
        elif cur_date:
            rel_path = tok.decode("utf-8", errors="ignore")
            if rel_path in remaining:
                parsed_dates[rel_path] = cur_date
                remaining.discard(rel_path)
    return cur_date


def git_last_commits_batch(
    repo: Path, target_paths: Iterable[str], today: datetime
) -> dict[str, tuple[str | None, int | None]]:
    """Resolve most recent commit date and age in days for target paths in one streaming pass."""
    remaining = {p for p in target_paths if p}
    if not remaining:
        return {}
    try:
        proc = subprocess.Popen(
            ["git", "-C", str(repo), "log", "--format=__COMMIT__%cs", "--name-only", "-z"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return {}

    parsed_dates: dict[str, str] = {}
    try:
        assert proc.stdout is not None
        buf, cur_date = b"", None
        while remaining:
            chunk = proc.stdout.read(65536)
            if not chunk:
                break
            buf += chunk
            split_at = buf.rfind(b"\x00")
            if split_at < 0:
                continue
            head, buf = buf[:split_at], buf[split_at + 1 :]
            cur_date = _consume_commit_parts(head.split(b"\x00"), remaining, parsed_dates, cur_date)
        if remaining and buf and cur_date:
            tail = buf.lstrip(b"\n").decode("utf-8", errors="ignore")
            if tail in remaining:
                parsed_dates[tail] = cur_date
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

    results: dict[str, tuple[str | None, int | None]] = {}
    for rel_path, date_str in parsed_dates.items():
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            results[rel_path] = (date_str, max(0, (today - dt).days))
        except ValueError:
            results[rel_path] = (date_str, None)
    return results


def file_mtime(repo: Path, rel_path: str, today: datetime) -> tuple[str | None, int | None]:
    try:
        mtime = (repo / rel_path).stat().st_mtime
    except OSError:
        return None, None
    dt = datetime.fromtimestamp(mtime, tz=timezone.utc)
    return dt.strftime("%Y-%m-%d"), max(0, (today - dt).days)


def load_searchable_texts(repo: Path, files: list[str]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for rel_path in files:
        fpath = repo / rel_path
        try:
            if fpath.stat().st_size > MAX_TEXT_SEARCH_BYTES:
                continue
            raw = fpath.read_bytes()
        except OSError:
            continue
        if b"\x00" not in raw:
            texts[rel_path] = raw.decode("utf-8", errors="ignore")
    return texts


def build_literal_ref_index(texts: dict[str, str]) -> dict[str, list[str]]:
    """Build single-pass inverted index mapping boundary-delimited tokens to sorted file paths."""
    index: dict[str, list[str]] = {}
    for rel_path in sorted(texts):
        for tok in set(_ASCII_TOKEN_RE.findall(texts[rel_path])):
            index.setdefault(tok, []).append(rel_path)
    return index


def count_literal_refs(
    rel_path: str,
    texts: dict[str, str],
    token_index: dict[str, list[str]] | None = None,
) -> tuple[int, list[str]]:
    basename = Path(rel_path).name
    if token_index is not None and _ASCII_TOKEN_RE.fullmatch(basename):
        hits = [p for p in token_index.get(basename, ()) if p != rel_path]
        return len(hits), hits[:5]

    base_pattern = re.compile(r"(?<![A-Za-z0-9_.-])" + re.escape(basename) + r"(?![A-Za-z0-9_.-])")
    hits_fb = [
        other for other, content in texts.items()
        if other != rel_path and (rel_path in content or base_pattern.search(content))
    ]
    return len(hits_fb), hits_fb[:5]


def detect_ecosystems(repo: Path, files: list[str]) -> tuple[list[str], list[str]]:
    file_set = set(files)
    ecosystems: list[str] = []
    analyzers: list[str] = []

    if "package.json" in file_set or any(p.endswith((".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")) for p in files):
        ecosystems.append("node/ts")
        analyzers.append("knip --no-exit-code (or npx depcheck)")
    if any(p in file_set for p in ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt")) or any(p.endswith(".py") for p in files):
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
        analyzers.append("node .gitnexus/run.cjs impact <symbol> --direction upstream --repo .")
    return ecosystems, analyzers
