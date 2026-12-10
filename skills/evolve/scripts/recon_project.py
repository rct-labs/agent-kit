#!/usr/bin/env python3
"""Read-only project reconnaissance snapshot for the `evolve` skill."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

IGNORED_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    "dist", "build", "target", ".next", ".cache", "coverage",
})
LOCKFILE_NAMES = frozenset({
    "pnpm-lock.yaml", "package-lock.json", "yarn.lock", "bun.lock",
    "bun.lockb", "poetry.lock", "uv.lock", "Pipfile.lock", "Cargo.lock", "go.sum",
})
NODE_LOCKFILES = ("pnpm-lock.yaml", "package-lock.json", "yarn.lock", "bun.lock", "bun.lockb")
KEY_DOC_EXACT = frozenset({
    "AGENTS.md", "CLAUDE.md", "CONTEXT.md", "CHANGELOG.md", "ARCHITECTURE.md", "DESIGN.md",
})
TEST_DIR_NAMES = ("tests", "test", "__tests__", "spec")
MAX_SCAN_BYTES = 256 * 1024
MAX_LIST_CAP = 30
TODO_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX|DEPRECATED)\b")


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _run_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[bytes] | None:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None


def _git_text(repo: Path, args: list[str]) -> str:
    res = _run_git(repo, args)
    return res.stdout.decode("utf-8", "replace").strip() if res and res.returncode == 0 else ""


def collect_git_info(repo: Path) -> dict[str, Any]:
    """Collect read-only git metadata or return is_git=False."""
    if _git_text(repo, ["rev-parse", "--is-inside-work-tree"]) != "true":
        return {"is_git": False}

    branch = _git_text(repo, ["rev-parse", "--abbrev-ref", "HEAD"])
    head_sha = _git_text(repo, ["rev-parse", "--short", "HEAD"])
    last_iso = _git_text(repo, ["log", "-1", "--format=%cI"])

    age_days: int | None = None
    if last_iso:
        try:
            dt = datetime.fromisoformat(last_iso)
            dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
            age_days = max(0, (datetime.now(timezone.utc) - dt).days)
        except ValueError:
            age_days = None

    def _count_since(spec: str) -> int | None:
        out = _git_text(repo, ["rev-list", "--count", f"--since={spec}", "HEAD"])
        if not out:
            return 0 if head_sha else None
        return int(out) if out.isdigit() else None

    recent_raw = _git_text(repo, ["log", "-n", "8", "--date=short", "--format=%h %ad %s"])
    return {
        "is_git": True,
        "branch": branch or None,
        "head_sha": head_sha or None,
        "last_commit_date": last_iso or None,
        "last_commit_age_days": age_days,
        "commits_30d": _count_since("30 days ago"),
        "commits_90d": _count_since("90 days ago"),
        "recent_commits": [line for line in recent_raw.splitlines() if line.strip()],
    }


def collect_layout(repo: Path) -> dict[str, list[str]]:
    """Collect top-level directories and files excluding build/cache noise."""
    dirs, files = [], []
    try:
        entries = sorted(repo.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return {"dirs": [], "files": []}
    for entry in entries:
        if entry.name in IGNORED_DIRS:
            continue
        (dirs if entry.is_dir() else files).append(entry.name) if (entry.is_dir() or entry.is_file()) else None
    return {"dirs": dirs, "files": files}


def collect_key_docs(repo: Path) -> list[dict[str, Any]]:
    """Detect common project documentation files with line count and first heading."""
    docs: list[dict[str, Any]] = []
    try:
        entries = sorted(repo.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return docs
    for entry in entries:
        if not entry.is_file():
            continue
        if not (entry.name.upper().startswith("README") or entry.name in KEY_DOC_EXACT):
            continue
        text = _read_text(entry)
        if text is None:
            continue
        lines = text.splitlines()
        heading = next((ln.strip()[2:].strip() for ln in lines[:40] if ln.strip().startswith("# ")), None)
        docs.append({"path": entry.name, "lines": len(lines), "heading": heading})
    return docs


def _cap_dict(d: dict[str, str]) -> tuple[dict[str, str], int]:
    return (dict(list(d.items())[:MAX_LIST_CAP]), len(d))


def _cap_list(items: list[str]) -> tuple[list[str], int]:
    return (items[:MAX_LIST_CAP], len(items))


def _parse_package_json(path: Path, repo: Path) -> dict[str, Any] | None:
    raw = _read_text(path)
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    deps_raw = data.get("dependencies") if isinstance(data.get("dependencies"), dict) else {}
    dev_raw = data.get("devDependencies") if isinstance(data.get("devDependencies"), dict) else {}
    scripts_raw = data.get("scripts") if isinstance(data.get("scripts"), dict) else {}
    engines = data.get("engines") if isinstance(data.get("engines"), dict) else {}

    deps, deps_total = _cap_dict({str(k): str(v) for k, v in deps_raw.items()})
    dev_deps, dev_total = _cap_dict({str(k): str(v) for k, v in dev_raw.items()})
    scripts, scripts_total = _cap_list([str(k) for k in scripts_raw.keys()])
    return {
        "name": data.get("name"),
        "engines": {str(k): str(v) for k, v in engines.items()},
        "scripts": scripts,
        "scripts_total": scripts_total,
        "dependencies": deps,
        "dependencies_total": deps_total,
        "dev_dependencies": dev_deps,
        "dev_dependencies_total": dev_total,
        "lockfiles": [lf for lf in NODE_LOCKFILES if (repo / lf).is_file()],
    }


def _load_toml(text: str) -> dict[str, Any] | None:
    if tomllib is None:  # pragma: no cover
        return None
    try:
        data = tomllib.loads(text)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _parse_pyproject(path: Path) -> dict[str, Any] | None:
    text = _read_text(path)
    if text is None:
        return None
    data = _load_toml(text)
    if data is not None:
        proj = data.get("project", {}) if isinstance(data.get("project"), dict) else {}
        name = proj.get("name")
        requires_python = proj.get("requires-python")
        raw_deps = proj.get("dependencies", [])
        deps_list = [str(d) for d in raw_deps] if isinstance(raw_deps, list) else []
        tool_sec = data.get("tool", {})
        tools = sorted(str(k) for k in tool_sec.keys()) if isinstance(tool_sec, dict) else []
    else:
        m_py = re.search(r'^\s*requires-python\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
        m_deps = re.search(r"^\s*dependencies\s*=\s*\[(.*?)\]", text, re.MULTILINE | re.DOTALL)
        name = None
        requires_python = m_py.group(1) if m_py else None
        deps_list = re.findall(r'["\']([^"\']+)["\']', m_deps.group(1)) if m_deps else []
        tools = sorted(set(re.findall(r"^\[tool\.([A-Za-z0-9_-]+)", text, re.MULTILINE)))

    deps_capped, deps_total = _cap_list(deps_list)
    return {
        "name": name,
        "requires_python": requires_python,
        "dependencies": deps_capped,
        "dependencies_total": deps_total,
        "tools": tools,
    }


def _parse_requirements_files(repo: Path) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for req_file in sorted(repo.glob("requirements*.txt")):
        text = _read_text(req_file) if req_file.is_file() else None
        if text is None:
            continue
        pkgs = [
            ln for raw in text.splitlines()
            if (ln := raw.split("#", 1)[0].strip())
            and not ln.startswith(("-r ", "--requirement", "-c ", "--constraint", "-e ", "--"))
        ]
        capped, total = _cap_list(pkgs)
        results[req_file.name] = {"packages": capped, "total": total}
    return results


def _parse_cargo_toml(path: Path) -> dict[str, Any] | None:
    text = _read_text(path)
    if text is None:
        return None
    name, edition, rust_version = None, None, None
    deps: dict[str, str] = {}
    data = _load_toml(text)
    if data is not None:
        pkg = data.get("package", {}) if isinstance(data.get("package"), dict) else {}
        name = pkg.get("name")
        edition = str(pkg["edition"]) if "edition" in pkg else None
        rust_version = str(pkg["rust-version"]) if "rust-version" in pkg else None
        raw_deps = data.get("dependencies", {})
        if isinstance(raw_deps, dict):
            for k, v in raw_deps.items():
                deps[str(k)] = str(v.get("version") or v.get("path") or v.get("git") or "table") if isinstance(v, dict) else str(v)
    else:
        m_ed = re.search(r'^\s*edition\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
        m_rv = re.search(r'^\s*rust-version\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
        edition, rust_version = (m_ed.group(1) if m_ed else None), (m_rv.group(1) if m_rv else None)
        in_deps = False
        for ln in (s.strip() for s in text.splitlines()):
            if ln.startswith("["):
                in_deps = ln == "[dependencies]"
            elif in_deps and ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                deps[k.strip()] = v.strip().strip('"\'')

    capped, total = _cap_dict(deps)
    return {"name": name, "edition": edition, "rust_version": rust_version, "dependencies": capped, "dependencies_total": total}


def _parse_go_mod(path: Path) -> dict[str, Any] | None:
    text = _read_text(path)
    if text is None:
        return None
    module_name, go_version, in_req = None, None, False
    direct: list[str] = []
    for line in (raw.strip() for raw in text.splitlines()):
        if not line or line.startswith("//"):
            continue
        if line.startswith("module "):
            module_name = line[7:].strip()
        elif line.startswith("go "):
            go_version = line[3:].strip()
        elif line.startswith("require ("):
            in_req = True
        elif in_req and line == ")":
            in_req = False
        elif (in_req or line.startswith("require ")) and "// indirect" not in line:
            code = (line if in_req else line[8:]).split("//", 1)[0].strip()
            if code:
                direct.append(code)
    capped, total = _cap_list(direct)
    return {"module": module_name, "go_version": go_version, "direct_dependencies": capped, "direct_dependencies_total": total}


def collect_stacks_and_tooling(repo: Path) -> dict[str, Any]:
    """Detect package manifests, runtimes, CI/infra markers, and test directories."""
    manifests: dict[str, Any] = {}
    if (pkg := repo / "package.json").is_file() and (parsed := _parse_package_json(pkg, repo)):
        manifests["node"] = parsed

    req_files = _parse_requirements_files(repo)
    py_info: dict[str, Any] = {}
    if (pp := repo / "pyproject.toml").is_file() and (parsed_py := _parse_pyproject(pp)):
        py_info["pyproject"] = parsed_py
    if req_files:
        py_info["requirements"] = req_files
    if py_info:
        manifests["python"] = py_info

    if (cargo := repo / "Cargo.toml").is_file() and (parsed_cargo := _parse_cargo_toml(cargo)):
        manifests["rust"] = parsed_cargo
    if (gomod := repo / "go.mod").is_file() and (parsed_go := _parse_go_mod(gomod)):
        manifests["go"] = parsed_go

    wf_dir = repo / ".github" / "workflows"
    workflows = sorted(p.name for p in wf_dir.iterdir() if p.is_file() and p.suffix in (".yml", ".yaml")) if wf_dir.is_dir() else []
    docker_files = sorted(p.name for p in repo.iterdir() if p.is_file() and (p.name == "Dockerfile" or p.name.startswith("docker-compose")))

    version_pins: dict[str, str] = {}
    for pin_name in (".nvmrc", ".node-version", ".python-version", ".tool-versions"):
        if (pin_path := repo / pin_name).is_file() and (txt := _read_text(pin_path)):
            if txt.strip():
                version_pins[pin_name] = txt.strip().splitlines()[0]

    return {
        "manifests": manifests,
        "tooling": {
            "dockerfile_or_compose": docker_files,
            "github_workflows": workflows,
            "makefile": (repo / "Makefile").is_file(),
            "version_pins": version_pins,
            "test_dirs": [d for d in TEST_DIR_NAMES if (repo / d).is_dir()],
        },
    }


def _iter_candidate_files(repo: Path, is_git: bool) -> list[Path]:
    if is_git:
        res = _run_git(repo, ["ls-files", "-z"])
        if res and res.returncode == 0:
            files: list[Path] = []
            for raw in res.stdout.split(b"\x00"):
                if not raw:
                    continue
                rel = raw.decode("utf-8", "surrogateescape")
                if not any(part in IGNORED_DIRS for part in Path(rel).parts) and (p := repo / rel).is_file():
                    files.append(p)
            return files
    found: list[Path] = []
    for root, dirnames, filenames in os.walk(repo, topdown=True):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        found.extend(Path(root) / fname for fname in sorted(filenames))
    return found


def collect_maintenance_markers(repo: Path, is_git: bool, max_todos: int) -> dict[str, Any]:
    """Scan non-binary source files for TODO/FIXME/HACK/XXX/DEPRECATED markers."""
    total, samples = 0, []
    for fpath in _iter_candidate_files(repo, is_git):
        if fpath.name in LOCKFILE_NAMES or ".min." in fpath.name:
            continue
        try:
            if fpath.stat().st_size > MAX_SCAN_BYTES:
                continue
            raw = fpath.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw[:8192]:
            continue
        rel = str(fpath.relative_to(repo))
        for lineno, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), start=1):
            if TODO_RE.search(line):
                total += 1
                if len(samples) < max_todos:
                    snippet = " ".join(line.strip().split())
                    samples.append({"path": rel, "line": lineno, "text": snippet[:137] + "..." if len(snippet) > 140 else snippet})
    return {"total": total, "samples": samples}


def build_snapshot(repo: Path, max_todos: int = 15) -> dict[str, Any]:
    """Build the complete read-only reconnaissance snapshot."""
    resolved = repo.resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"Repository directory not found: {resolved}")
    git_info = collect_git_info(resolved)
    stacks = collect_stacks_and_tooling(resolved)
    return {
        "repo_name": resolved.name,
        "repo_path": str(resolved),
        "git": git_info,
        "layout": collect_layout(resolved),
        "docs": collect_key_docs(resolved),
        "manifests": stacks["manifests"],
        "tooling": stacks["tooling"],
        "maintenance_markers": collect_maintenance_markers(resolved, git_info["is_git"], max_todos=max_todos),
    }


def render_markdown(snapshot: dict[str, Any]) -> str:
    """Render a compact Markdown report from a reconnaissance snapshot."""
    lines: list[str] = [f"# Project Recon: `{snapshot['repo_name']}`", "", "## Git Activity"]
    git = snapshot["git"]
    if not git.get("is_git"):
        lines.append("- Not a git repository.")
    else:
        age = f" ({git['last_commit_age_days']}d ago)" if git.get("last_commit_age_days") is not None else ""
        lines.append(f"- Branch: `{git.get('branch') or '-'}` | HEAD: `{git.get('head_sha') or '-'}`")
        lines.append(f"- Last commit: `{git.get('last_commit_date') or '-'}`{age} | Commits: {git.get('commits_30d')} (30d) / {git.get('commits_90d')} (90d)")
        if git.get("recent_commits"):
            lines.append("- Recent commits:")
            lines.extend(f"  - `{c}`" for c in git["recent_commits"])

    layout = snapshot["layout"]
    lines.extend(["", "## Top-Level Layout"])
    lines.append(f"- Dirs ({len(layout['dirs'])}): {', '.join(f'`{d}/`' for d in layout['dirs']) or 'none'}")
    lines.append(f"- Files ({len(layout['files'])}): {', '.join(f'`{f}`' for f in layout['files'][:20]) or 'none'}")
    if len(layout["files"]) > 20:
        lines.append(f"  - ... and {len(layout['files']) - 20} more top-level files")

    lines.extend(["", "## Key Docs"])
    if not snapshot["docs"]:
        lines.append("- None detected.")
    else:
        for d in snapshot["docs"]:
            lines.append(f"- `{d['path']}` ({d['lines']} lines)" + (f" — \"{d['heading']}\"" if d.get("heading") else ""))

    manifests = snapshot["manifests"]
    lines.extend(["", "## Stacks & Dependencies"])
    if not manifests:
        lines.append("- No standard manifest (`package.json`, `pyproject.toml`, `requirements*.txt`, `Cargo.toml`, `go.mod`) detected.")
    if "node" in manifests:
        n = manifests["node"]
        lines.append(f"- **Node / JS** (`{n.get('name') or 'unnamed'}`): engines={n['engines'] or 'unspecified'}, lockfiles={n['lockfiles'] or ['none']}, scripts={n['scripts_total']}, deps={n['dependencies_total']}, devDeps={n['dev_dependencies_total']}")
        if n["dependencies"]:
            lines.append(f"  - Key deps: {', '.join(f'{k}@{v}' for k, v in list(n['dependencies'].items())[:12])}")
        if n["scripts"]:
            lines.append(f"  - Scripts: {', '.join(n['scripts'][:15])}")
    if "python" in manifests:
        py = manifests["python"]
        if "pyproject" in py:
            pp = py["pyproject"]
            lines.append(f"- **Python (`pyproject.toml`)**: requires-python=`{pp.get('requires_python') or 'unspecified'}`, deps={pp['dependencies_total']}, tools={pp['tools'] or ['none']}")
            if pp["dependencies"]:
                lines.append(f"  - Deps: {', '.join(pp['dependencies'][:12])}")
        for rname, rinfo in py.get("requirements", {}).items():
            lines.append(f"- **Python (`{rname}`)**: {rinfo['total']} packages")
            if rinfo["packages"]:
                lines.append(f"  - Sample: {', '.join(rinfo['packages'][:12])}")
    if "rust" in manifests:
        rs = manifests["rust"]
        lines.append(f"- **Rust (`Cargo.toml`)**: edition=`{rs.get('edition') or 'unspecified'}`, rust-version=`{rs.get('rust_version') or 'unspecified'}`, deps={rs['dependencies_total']}")
        if rs["dependencies"]:
            lines.append(f"  - Deps: {', '.join(f'{k}={v}' for k, v in list(rs['dependencies'].items())[:12])}")
    if "go" in manifests:
        go = manifests["go"]
        lines.append(f"- **Go (`go.mod`)**: module=`{go.get('module') or 'unnamed'}`, go=`{go.get('go_version') or 'unspecified'}`, direct deps={go['direct_dependencies_total']}")
        if go["direct_dependencies"]:
            lines.append(f"  - Direct: {', '.join(go['direct_dependencies'][:12])}")

    tooling = snapshot["tooling"]
    lines.extend(["", "## Tooling & Infra"])
    lines.append(f"- Test dirs: {', '.join(f'`{t}/`' for t in tooling['test_dirs']) or 'none'}")
    lines.append(f"- GitHub workflows: {', '.join(f'`{w}`' for w in tooling['github_workflows']) or 'none'}")
    lines.append(f"- Docker: {', '.join(f'`{d}`' for d in tooling['dockerfile_or_compose']) or 'none'} | Makefile: {'yes' if tooling['makefile'] else 'no'}")
    if tooling["version_pins"]:
        lines.append(f"- Runtime pins: {', '.join(f'`{k}`={v}' for k, v in tooling['version_pins'].items())}")

    markers = snapshot["maintenance_markers"]
    lines.extend(["", f"## Maintenance Markers (total: {markers['total']})"])
    lines.extend([f"- `{item['path']}:{item['line']}`: {item['text']}" for item in markers["samples"]] or ["- None found."])
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect a read-only project snapshot for evolution advice.")
    parser.add_argument("--repo", default=".", help="Path to target repository (default: .)")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format (default: markdown)")
    parser.add_argument("--max-todos", type=int, default=15, help="Maximum TODO/FIXME sample lines to include (default: 15)")
    args = parser.parse_args(argv)
    try:
        snapshot = build_snapshot(Path(args.repo), max_todos=max(0, args.max_todos))
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(snapshot, indent=2, ensure_ascii=False) if args.format == "json" else render_markdown(snapshot))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
