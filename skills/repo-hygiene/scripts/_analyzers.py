#!/usr/bin/env python3
"""Read-only stack-aware analyzers for repo-hygiene deep audit and diff guards."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any

SOURCE_EXTENSIONS = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs"})
IGNORE_NON_SOURCE_DIRS = frozenset(
    {".git", ".venv", "venv", "node_modules", "dist", "build", "__pycache__", "data", "coverage"}
)
TEST_DIR_MARKERS = ("tests/", "test/", "__tests__/")
VULTURE_LINE_RE = re.compile(
    r"^(?P<path>.+?):(?P<line>\d+):\s*(?P<msg>.+?)\s*\((?P<conf>\d+)%\s+confidence\)\s*$"
)


@dataclass(frozen=True)
class AnalyzerResult:
    """Normalized outcome for a single read-only analyzer run."""

    tool: str
    status: str  # "ok" | "skipped" | "error"
    findings: list[dict[str, Any]]
    summary: dict[str, Any]
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "status": self.status,
            "findings": list(self.findings),
            "summary": dict(self.summary),
            "note": self.note,
        }


def resolve_tool_cmd(
    binary: str,
    uvx_pkg: str | None = None,
    npx_pkg: str | None = None,
    offline: bool = False,
) -> list[str] | None:
    """Resolve local binary or ephemeral uvx/npx runner command."""
    if local_bin := shutil.which(binary):
        return [local_bin]
    if offline:
        return None
    if uvx_pkg:
        if uvx_bin := shutil.which("uvx"):
            return [uvx_bin, "--from", uvx_pkg, binary]
        if uv_bin := shutil.which("uv"):
            return [uv_bin, "tool", "run", "--from", uvx_pkg, binary]
    if npx_pkg:
        if npx_bin := shutil.which("npx"):
            return [npx_bin, "--yes", npx_pkg]
    return None


def _rel_path(repo: Path, raw_path: str) -> str:
    p = Path(raw_path)
    if p.is_absolute():
        try:
            return p.resolve().relative_to(repo.resolve()).as_posix()
        except ValueError:
            return p.as_posix()
    return p.as_posix().lstrip("./")


def _run_cmd(cmd: list[str], *, cwd: Path, timeout_s: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout_s, check=False)


def parse_ruff_json(raw_stdout: str, repo: Path) -> list[dict[str, Any]]:
    """Parse `ruff check --output-format json` diagnostics."""
    if not raw_stdout.strip():
        return []
    data = json.loads(raw_stdout)
    if not isinstance(data, list):
        return []
    out: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        loc = item.get("location") or {}
        out.append({
            "path": _rel_path(repo, str(item.get("filename") or "")),
            "line": int(loc.get("row") or 0),
            "code": str(item.get("code") or ""),
            "message": str(item.get("message") or ""),
        })
    return out


def run_ruff_check(
    repo: Path,
    targets: list[str] | None = None,
    *,
    select: str = "F401,F841,B,ARG,C901,SIM,ERA",
    offline: bool = False,
    timeout_s: int = 60,
) -> AnalyzerResult:
    """Run read-only ruff check with --no-cache."""
    cmd_base = resolve_tool_cmd("ruff", uvx_pkg="ruff", offline=offline)
    if cmd_base is None:
        return AnalyzerResult("ruff", "skipped", [], {}, "ruff unavailable (offline or missing)")
    resolved = targets or (["src"] if (repo / "src").is_dir() else ["."])
    cmd = [*cmd_base, "check", "--select", select, "--output-format", "json", "--no-cache", *resolved]
    try:
        proc = _run_cmd(cmd, cwd=repo, timeout_s=timeout_s)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return AnalyzerResult("ruff", "error", [], {}, f"ruff execution failed: {exc}")
    if proc.returncode not in (0, 1):
        msg = (proc.stderr or proc.stdout).strip()[:300]
        return AnalyzerResult("ruff", "error", [], {}, msg or f"ruff exited {proc.returncode}")
    try:
        findings = parse_ruff_json(proc.stdout, repo)
    except json.JSONDecodeError as exc:
        return AnalyzerResult("ruff", "error", [], {}, f"invalid ruff JSON: {exc}")
    return AnalyzerResult("ruff", "ok", findings, {"count": len(findings)})


def parse_vulture_output(raw_stdout: str, repo: Path) -> list[dict[str, Any]]:
    """Parse vulture stdout lines into normalized dead-code findings."""
    findings: list[dict[str, Any]] = []
    for line in raw_stdout.splitlines():
        if m := VULTURE_LINE_RE.match(line.strip()):
            findings.append({
                "path": _rel_path(repo, m.group("path")),
                "line": int(m.group("line")),
                "confidence": int(m.group("conf")),
                "message": m.group("msg").strip(),
            })
    return findings


def run_vulture_scan(
    repo: Path, *, min_confidence: int = 80, offline: bool = False, timeout_s: int = 60
) -> AnalyzerResult:
    """Run read-only vulture dead-code scan excluding tests and vendor caches."""
    cmd_base = resolve_tool_cmd("vulture", uvx_pkg="vulture", offline=offline)
    if cmd_base is None:
        return AnalyzerResult("vulture", "skipped", [], {}, "vulture unavailable (offline or missing)")
    target = "src" if (repo / "src").is_dir() else "."
    excludes = ".venv,venv,tests,test,data,build,dist,node_modules,__pycache__,.git"
    cmd = [*cmd_base, target, "--min-confidence", str(min_confidence), "--exclude", excludes]
    try:
        proc = _run_cmd(cmd, cwd=repo, timeout_s=timeout_s)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return AnalyzerResult("vulture", "error", [], {}, f"vulture execution failed: {exc}")
    if proc.returncode not in (0, 1, 3):
        msg = (proc.stderr or proc.stdout).strip()[:300]
        return AnalyzerResult("vulture", "error", [], {}, msg or f"vulture exited {proc.returncode}")
    findings = parse_vulture_output(proc.stdout, repo)
    return AnalyzerResult("vulture", "ok", findings, {"count": len(findings), "min_confidence": min_confidence})


def parse_deptry_json(raw_json: str, repo: Path) -> list[dict[str, Any]]:
    """Parse deptry --json-output file contents into normalized dependency findings."""
    data = json.loads(raw_json)
    if not isinstance(data, list):
        return []
    findings: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        err, loc = item.get("error") or {}, item.get("location") or {}
        findings.append({
            "code": str(err.get("code") or item.get("code") or ""),
            "message": str(err.get("message") or item.get("message") or ""),
            "module": str(item.get("module") or ""),
            "path": _rel_path(repo, str(loc.get("file") or item.get("file") or "")),
            "line": int(loc.get("line") or item.get("line") or 0),
        })
    return findings


def run_deptry_scan(repo: Path, *, offline: bool = False, timeout_s: int = 90) -> AnalyzerResult:
    """Run read-only deptry dependency hygiene scan writing JSON only to a temp dir."""
    cmd_base = resolve_tool_cmd("deptry", uvx_pkg="deptry", offline=offline)
    if cmd_base is None:
        return AnalyzerResult("deptry", "skipped", [], {}, "deptry unavailable (offline or missing)")
    with tempfile.TemporaryDirectory(prefix="repo-hygiene-deptry-") as tmp:
        out_json = Path(tmp) / "deptry.json"
        cmd = [*cmd_base, ".", "--json-output", str(out_json)]
        try:
            proc = _run_cmd(cmd, cwd=repo, timeout_s=timeout_s)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return AnalyzerResult("deptry", "error", [], {}, f"deptry execution failed: {exc}")
        if out_json.is_file():
            try:
                findings = parse_deptry_json(out_json.read_text(encoding="utf-8"), repo)
                return AnalyzerResult("deptry", "ok", findings, {"count": len(findings)})
            except (OSError, json.JSONDecodeError) as exc:
                return AnalyzerResult("deptry", "error", [], {}, f"invalid deptry JSON: {exc}")
        if proc.returncode == 0:
            return AnalyzerResult("deptry", "ok", [], {"count": 0})
        text_out = (proc.stdout or proc.stderr).strip()
        if proc.returncode == 1 and text_out:
            lines = [ln.strip() for ln in text_out.splitlines() if ln.strip()][:50]
            findings = [{"code": "DEPTRY", "module": "", "path": "", "line": 0, "message": ln} for ln in lines]
            return AnalyzerResult("deptry", "ok", findings, {"count": len(findings)}, "parsed text fallback")
        return AnalyzerResult("deptry", "error", [], {}, text_out[:300] or f"deptry exited {proc.returncode}")


def parse_jscpd_report(report_data: dict[str, Any], repo: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Parse jscpd-report.json into sorted clone pairs and overall duplication stats."""
    dups = report_data.get("duplicates") or []
    stats = (report_data.get("statistics") or {}).get("total") or {}
    pairs: list[dict[str, Any]] = []
    for dup in dups:
        if not isinstance(dup, dict):
            continue
        first, second = dup.get("firstFile") or {}, dup.get("secondFile") or {}
        f_s, s_s = int(first.get("start") or 0), int(second.get("start") or 0)
        pairs.append({
            "first_file": _rel_path(repo, str(first.get("name") or "")),
            "first_lines": f"{f_s}-{int(first.get('end') or f_s)}",
            "second_file": _rel_path(repo, str(second.get("name") or "")),
            "second_lines": f"{s_s}-{int(second.get('end') or s_s)}",
            "lines": int(dup.get("lines") or 0),
            "tokens": int(dup.get("tokens") or 0),
            "format": str(dup.get("format") or ""),
        })
    pairs.sort(key=lambda item: (-item["lines"], -item["tokens"], item["first_file"], item["second_file"]))
    summary = {
        "clones": len(pairs),
        "percentage": float(stats.get("percentage") or 0.0),
        "duplicated_lines": int(stats.get("duplicatedLines") or 0),
        "total_lines": int(stats.get("lines") or 0),
    }
    return pairs, summary


def run_jscpd_scan(
    repo: Path,
    *,
    min_lines: int = 10,
    min_tokens: int = 50,
    include_tests: bool = False,
    offline: bool = False,
    timeout_s: int = 120,
) -> AnalyzerResult:
    """Run read-only jscpd duplication scan into a temporary directory."""
    cmd_base = resolve_tool_cmd("jscpd", npx_pkg="jscpd", offline=offline)
    if cmd_base is None:
        return AnalyzerResult("jscpd", "skipped", [], {}, "jscpd unavailable (offline or missing)")
    ignores = [
        "**/node_modules/**", "**/.venv/**", "**/venv/**", "**/dist/**",
        "**/build/**", "**/data/**", "**/__pycache__/**", "**/.git/**", "**/coverage/**",
    ]
    if not include_tests:
        ignores.extend(["**/tests/**", "**/test/**", "**/__tests__/**", "**/*.test.*", "**/*.spec.*"])
    with tempfile.TemporaryDirectory(prefix="repo-hygiene-jscpd-") as tmp:
        cmd = [
            *cmd_base, "--silent", "--reporters", "json", "--output", tmp,
            "--min-lines", str(min_lines), "--min-tokens", str(min_tokens),
            "--ignore", ",".join(ignores), ".",
        ]
        try:
            proc = _run_cmd(cmd, cwd=repo, timeout_s=timeout_s)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return AnalyzerResult("jscpd", "error", [], {}, f"jscpd execution failed: {exc}")
        report_file = Path(tmp) / "jscpd-report.json"
        if not report_file.is_file():
            msg = (proc.stderr or proc.stdout).strip()[:300]
            return AnalyzerResult("jscpd", "error", [], {}, msg or "jscpd-report.json not generated")
        try:
            data = json.loads(report_file.read_text(encoding="utf-8"))
            pairs, summary = parse_jscpd_report(data, repo)
        except (OSError, json.JSONDecodeError) as exc:
            return AnalyzerResult("jscpd", "error", [], {}, f"invalid jscpd JSON: {exc}")
        return AnalyzerResult("jscpd", "ok", pairs, summary)


def run_knip_scan(repo: Path, *, offline: bool = False, timeout_s: int = 120) -> AnalyzerResult:
    """Run read-only knip scan on JS/TS repositories."""
    cmd_base = resolve_tool_cmd("knip", npx_pkg="knip", offline=offline)
    if cmd_base is None:
        return AnalyzerResult("knip", "skipped", [], {}, "knip unavailable (offline or missing)")
    try:
        proc = _run_cmd([*cmd_base, "--no-exit-code", "--reporter", "json"], cwd=repo, timeout_s=timeout_s)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return AnalyzerResult("knip", "error", [], {}, f"knip execution failed: {exc}")
    if not proc.stdout.strip():
        return AnalyzerResult("knip", "ok" if proc.returncode == 0 else "error", [], {"count": 0}, proc.stderr.strip()[:300])
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()][:50]
        findings = [{"kind": "knip", "path": "", "detail": ln} for ln in lines]
        return AnalyzerResult("knip", "ok", findings, {"count": len(findings)})
    findings: list[dict[str, Any]] = []
    if isinstance(data, dict):
        for fp in data.get("files") or ():
            findings.append({"kind": "unused_file", "path": _rel_path(repo, str(fp)), "detail": "unreachable file"})
        for issue in data.get("issues") or ():
            if not isinstance(issue, dict):
                continue
            p = _rel_path(repo, str(issue.get("file") or ""))
            for key in ("dependencies", "devDependencies", "exports", "types"):
                for entry in issue.get(key) or ():
                    name = entry.get("name") if isinstance(entry, dict) else str(entry)
                    findings.append({"kind": key, "path": p, "detail": str(name)})
    return AnalyzerResult("knip", "ok", findings, {"count": len(findings)})


def run_oxlint_scan(
    repo: Path, targets: list[str] | None = None, *, offline: bool = False, timeout_s: int = 60
) -> AnalyzerResult:
    """Run read-only oxlint scan on JS/TS targets."""
    cmd_base = resolve_tool_cmd("oxlint", npx_pkg="oxlint", offline=offline)
    if cmd_base is None:
        return AnalyzerResult("oxlint", "skipped", [], {}, "oxlint unavailable (offline or missing)")
    try:
        proc = _run_cmd([*cmd_base, "--format", "json", *(targets or ["."])], cwd=repo, timeout_s=timeout_s)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return AnalyzerResult("oxlint", "error", [], {}, f"oxlint execution failed: {exc}")
    if not proc.stdout.strip():
        return AnalyzerResult("oxlint", "ok" if proc.returncode == 0 else "error", [], {"count": 0}, proc.stderr.strip()[:300])
    try:
        data = json.loads(proc.stdout)
        diags = data.get("diagnostics", data) if isinstance(data, dict) else data
        findings = [
            {
                "path": _rel_path(repo, str(item.get("filename") or item.get("path") or "")),
                "code": str(item.get("code") or ""),
                "message": str(item.get("message") or ""),
            }
            for item in (diags if isinstance(diags, list) else [])
            if isinstance(item, dict)
        ]
        return AnalyzerResult("oxlint", "ok", findings, {"count": len(findings)})
    except json.JSONDecodeError as exc:
        return AnalyzerResult("oxlint", "error", [], {}, f"invalid oxlint JSON: {exc}")


def is_source_file(rel_path: str, *, include_tests: bool = False) -> bool:
    """Return True for non-vendor source files subject to line-count and lint checks."""
    p = Path(rel_path)
    if p.suffix.lower() not in SOURCE_EXTENSIONS or (set(p.parts[:-1]) & IGNORE_NON_SOURCE_DIRS):
        return False
    if not include_tests:
        norm = p.as_posix()
        if norm.startswith(TEST_DIR_MARKERS) or "/tests/" in norm or p.name.startswith("test_"):
            return False
    return True


def collect_source_line_hotspots(
    repo: Path, files: list[str], *, warn_lines: int = 420, max_lines: int = 500
) -> list[dict[str, Any]]:
    """Return source files meeting or exceeding warn_lines sorted descending by size."""
    hotspots: list[dict[str, Any]] = []
    for rel_path in files:
        if not is_source_file(rel_path):
            continue
        target = repo / rel_path
        if not target.is_file():
            continue
        try:
            line_count = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            continue
        if line_count >= warn_lines:
            hotspots.append({
                "path": rel_path,
                "lines": line_count,
                "severity": "error" if line_count > max_lines else "warn",
            })
    hotspots.sort(key=lambda item: (-item["lines"], item["path"]))
    return hotspots


def collect_data_volume_telemetry(repo: Path, *, min_mb: float = 5.0, top_n: int = 15) -> dict[str, Any]:
    """Read-only walk of largest data/cache directories and large non-code files."""
    dir_bytes: dict[str, int] = {}
    large_files: list[dict[str, Any]] = []
    min_bytes = int(min_mb * 1024 * 1024)
    skip_dirs = {".git", ".venv", "venv", "node_modules", "__pycache__"}

    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs)
        root_path = Path(root)
        for fname in files:
            fpath = root_path / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            try:
                sz = fpath.stat().st_size
            except OSError:
                continue
            rel = fpath.relative_to(repo).as_posix()
            top_dir = rel.split("/", 1)[0] if "/" in rel else "."
            dir_bytes[top_dir] = dir_bytes.get(top_dir, 0) + sz
            if sz >= min_bytes and Path(fname).suffix.lower() not in SOURCE_EXTENSIONS:
                large_files.append({"path": rel, "size_mb": round(sz / (1024 * 1024), 2), "protected_review_only": True})

    top_dirs = [
        {"dir": d, "size_mb": round(b / (1024 * 1024), 2), "protected_review_only": True}
        for d, b in sorted(dir_bytes.items(), key=lambda kv: -kv[1])[:top_n]
        if b >= min_bytes
    ]
    large_files.sort(key=lambda item: (-item["size_mb"], item["path"]))
    return {"top_directories": top_dirs, "large_files": large_files[:top_n]}


def run_arch_guard_if_present(repo: Path, changed_files: list[str]) -> AnalyzerResult:
    """Run tests/test_architecture_dag.py when present and relevant source/test files changed."""
    guard_rel = "tests/test_architecture_dag.py"
    if not (repo / guard_rel).is_file():
        return AnalyzerResult("arch_dag_guard", "skipped", [], {}, "no tests/test_architecture_dag.py")
    if not any(f.startswith("src/") or f == guard_rel for f in changed_files):
        return AnalyzerResult("arch_dag_guard", "skipped", [], {}, "no src/ or DAG test changes")

    venv_pytest = repo / ".venv" / "bin" / "pytest"
    if venv_pytest.is_file():
        cmd = [str(venv_pytest), "-q", "-p", "no:cacheprovider", guard_rel]
    elif pytest_bin := shutil.which("pytest"):
        cmd = [pytest_bin, "-q", "-p", "no:cacheprovider", guard_rel]
    else:
        cmd = ["python3", "-m", "pytest", "-q", "-p", "no:cacheprovider", guard_rel]
    try:
        proc = _run_cmd(cmd, cwd=repo, timeout_s=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return AnalyzerResult("arch_dag_guard", "error", [], {}, f"arch guard failed: {exc}")
    if proc.returncode == 0:
        return AnalyzerResult("arch_dag_guard", "ok", [], {"passed": True}, proc.stdout.strip())
    detail = (proc.stdout + "\n" + proc.stderr).strip()[:500]
    return AnalyzerResult("arch_dag_guard", "error", [{"path": guard_rel, "message": detail}], {"passed": False}, detail)
