"""Unit tests for the read-only repo-hygiene inventory scanner."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scan_repo_hygiene  # noqa: E402


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        env=merged_env,
        check=True,
    )
    return proc.stdout.strip()


def _commit_at(repo: Path, days_ago: int, message: str) -> None:
    dt = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime(
        "%Y-%m-%dT12:00:00Z"
    )
    _git(repo, "add", "-A")
    _git(
        repo,
        "commit",
        "-m",
        message,
        env={"GIT_AUTHOR_DATE": dt, "GIT_COMMITTER_DATE": dt},
    )


def _init_sample_git_repo(repo: Path) -> None:
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")

    # Old files (120 days ago)
    (repo / "scripts").mkdir(parents=True)
    (repo / "docs" / "archive").mkdir(parents=True)
    (repo / "runtime").mkdir(parents=True)

    (repo / ".verify-cycle.log").write_text("old log\n", encoding="utf-8")
    (repo / "CURRENT_STATUS.md").write_text("# Old Status\n", encoding="utf-8")
    (repo / "docs" / "old-design.md").write_text("# Old Design\n", encoding="utf-8")
    (repo / "docs" / "archive" / "frozen-rfc.md").write_text(
        "# Frozen\n", encoding="utf-8"
    )
    (repo / "scripts" / "migrate-v0.1.ts").write_text(
        "console.log('migrate');\n", encoding="utf-8"
    )
    (repo / "scripts" / "active-check.sh").write_text(
        "#!/bin/sh\necho ok\n", encoding="utf-8"
    )
    (repo / "runtime" / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
    (repo / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
    (repo / "package-lock.json").write_text("{}\n", encoding="utf-8")
    _commit_at(repo, days_ago=120, message="chore: historical baseline")

    # Recent files (5 days ago)
    (repo / "package.json").write_text(
        json.dumps({"name": "sample", "scripts": {"check": "bash scripts/active-check.sh"}}),
        encoding="utf-8",
    )
    (repo / "docs" / "fresh-guide.md").write_text("# Fresh Guide\n", encoding="utf-8")
    (repo / "scripts" / "helper.py").write_text("print('fresh')\n", encoding="utf-8")
    _commit_at(repo, days_ago=5, message="feat: recent files")


class ScanRepoHygieneTestCase(unittest.TestCase):
    def test_git_repo_detection_and_literal_refs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "sample"
            repo.mkdir()
            _init_sample_git_repo(repo)

            status_before = _git(repo, "status", "--porcelain")
            self.assertEqual(status_before, "")

            report = scan_repo_hygiene.scan_repository(repo, stale_days=60)
            self.assertTrue(report["is_git"])
            self.assertIn("node/ts", report["ecosystems"])

            by_path = {c["path"]: c for c in report["candidates"]}

            # Tracked log artifact
            self.assertIn(".verify-cycle.log", by_path)
            self.assertEqual(by_path[".verify-cycle.log"]["batch"], 1)
            self.assertEqual(by_path[".verify-cycle.log"]["category"], "tracked_artifact")

            # Competing root lockfiles & nested lockfile
            self.assertIn("pnpm-lock.yaml", by_path)
            self.assertIn("package-lock.json", by_path)
            self.assertIn("runtime/pnpm-lock.yaml", by_path)
            self.assertEqual(by_path["runtime/pnpm-lock.yaml"]["batch"], 1)

            # Root status doc & aged doc, while archive and fresh docs are excluded
            self.assertIn("CURRENT_STATUS.md", by_path)
            self.assertEqual(by_path["CURRENT_STATUS.md"]["batch"], 2)
            self.assertTrue(by_path["CURRENT_STATUS.md"]["stale"])
            self.assertIn("docs/old-design.md", by_path)
            self.assertNotIn("docs/fresh-guide.md", by_path)
            self.assertNotIn("docs/archive/frozen-rfc.md", by_path)

            # Legacy scripts vs referenced aged script vs fresh helper
            self.assertIn("scripts/migrate-v0.1.ts", by_path)
            self.assertEqual(by_path["scripts/migrate-v0.1.ts"]["literal_ref_count"], 0)
            self.assertIn("scripts/active-check.sh", by_path)
            self.assertEqual(by_path["scripts/active-check.sh"]["literal_ref_count"], 1)
            self.assertEqual(
                by_path["scripts/active-check.sh"]["literal_ref_samples"],
                ["package.json"],
            )
            self.assertNotIn("scripts/helper.py", by_path)

            # Strictly read-only
            self.assertEqual(_git(repo, "status", "--porcelain"), "")

    def test_cli_markdown_and_json_formats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "cli-repo"
            repo.mkdir()
            _init_sample_git_repo(repo)

            md_proc = subprocess.run(
                [
                    sys.executable,
                    str(Path(scan_repo_hygiene.__file__).resolve()),
                    "--repo",
                    str(repo),
                    "--format",
                    "markdown",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("# Repo Hygiene Scan", md_proc.stdout)
            self.assertIn("## Batch 1", md_proc.stdout)
            self.assertIn("CURRENT_STATUS.md", md_proc.stdout)

            json_proc = subprocess.run(
                [
                    sys.executable,
                    str(Path(scan_repo_hygiene.__file__).resolve()),
                    "--repo",
                    str(repo),
                    "--format",
                    "json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            parsed = json.loads(json_proc.stdout)
            self.assertEqual(parsed["counts_by_category"]["tracked_artifact"], 1)
            self.assertGreaterEqual(parsed["counts_by_category"]["lockfile"], 3)

    def test_non_git_directory_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "plain-dir"
            (folder / "scripts").mkdir(parents=True)
            (folder / "debug.tmp").write_text("temp\n", encoding="utf-8")
            (folder / "scripts" / "cleanup-old.sh").write_text("rm -f x\n", encoding="utf-8")
            (folder / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")

            report = scan_repo_hygiene.scan_repository(folder, stale_days=60)
            self.assertFalse(report["is_git"])
            self.assertIn("python", report["ecosystems"])
            paths = {c["path"] for c in report["candidates"]}
            self.assertIn("debug.tmp", paths)
            self.assertIn("scripts/cleanup-old.sh", paths)

    def test_include_untracked_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "untracked-repo"
            repo.mkdir()
            _init_sample_git_repo(repo)
            (repo / ".gitignore").write_text("*.log\nnode_modules/\n", encoding="utf-8")
            _commit_at(repo, days_ago=2, message="chore: add gitignore")

            (repo / "local-debug.log").write_text("untracked log\n", encoding="utf-8")
            (repo / "node_modules" / "pkg").mkdir(parents=True)
            (repo / "node_modules" / "pkg" / "debug.log").write_text(
                "vendor log\n", encoding="utf-8"
            )

            default_report = scan_repo_hygiene.scan_repository(
                repo, stale_days=60, include_untracked=False
            )
            default_paths = {c["path"] for c in default_report["candidates"]}
            self.assertNotIn("local-debug.log", default_paths)

            untracked_report = scan_repo_hygiene.scan_repository(
                repo, stale_days=60, include_untracked=True
            )
            self.assertTrue(untracked_report["include_untracked"])
            by_path = {c["path"]: c for c in untracked_report["candidates"]}
            self.assertIn("local-debug.log", by_path)
            self.assertEqual(by_path["local-debug.log"]["category"], "untracked_artifact")
            self.assertEqual(by_path["local-debug.log"]["batch"], 1)
            self.assertNotIn("node_modules/pkg/debug.log", by_path)
            self.assertEqual(_git(repo, "status", "--porcelain"), "")

    def test_inverted_index_equivalence_and_boundary_safety(self) -> None:
        texts = {
            "a.md": "references docs/old-design.md and active-check.sh here",
            "b.md": "RE_PLAN.md should not match PLAN.md, nor my_active-check.sh",
            "c.md": "plain PLAN.md reference and spacing file name.md",
            "spacing file name.md": "",
        }
        idx = scan_repo_hygiene._build_literal_ref_index(texts)
        for target in ("docs/old-design.md", "PLAN.md", "scripts/active-check.sh", "spacing file name.md"):
            fast_cnt, fast_samples = scan_repo_hygiene._count_literal_refs(target, texts, token_index=idx)
            slow_cnt, slow_samples = scan_repo_hygiene._count_literal_refs(target, texts, token_index=None)
            self.assertEqual(fast_cnt, slow_cnt, msg=f"mismatch for {target}")
            self.assertEqual(fast_samples, slow_samples, msg=f"samples mismatch for {target}")


if __name__ == "__main__":
    unittest.main()
