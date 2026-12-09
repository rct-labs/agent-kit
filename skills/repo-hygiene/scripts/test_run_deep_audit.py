"""Unit tests for three-layer repo-hygiene analyzers, diff guard, and deep audit."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import _analyzers as analyzers  # noqa: E402
import run_deep_audit as deep_audit  # noqa: E402


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)


def _init_git_repo(repo: Path) -> None:
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "init")


class RunDeepAuditTestCase(unittest.TestCase):
    def test_diff_mode_artifacts_line_caps_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _init_git_repo(repo)
            (repo / "src").mkdir()

            # 1) Warn-only file (430 lines) + allowed .env.example => exit 0
            (repo / "src" / "mid.py").write_text("\n".join("x = 1" for _ in range(430)) + "\n", encoding="utf-8")
            (repo / ".env.example").write_text("TOKEN=\n", encoding="utf-8")
            _git(repo, "add", "src/mid.py", ".env.example")

            rep_warn, code_warn = deep_audit.run_diff_guard(repo, staged=True, offline=True)
            self.assertEqual(code_warn, 0)
            self.assertEqual(rep_warn["status"], "pass")
            self.assertEqual(len(rep_warn["warnings"]), 1)
            self.assertEqual(rep_warn["errors"], [])

            # 2) Exceed max_lines (501) + forbidden .log + .env => exit 1
            (repo / "src" / "huge.py").write_text("\n".join("y = 2" for _ in range(501)) + "\n", encoding="utf-8")
            (repo / "debug.log").write_text("log\n", encoding="utf-8")
            (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
            _git(repo, "add", "-f", "src/huge.py", "debug.log", ".env")

            rep_err, code_err = deep_audit.run_diff_guard(repo, staged=True, offline=True)
            self.assertEqual(code_err, 1)
            self.assertEqual(rep_err["status"], "fail")
            kinds = {e["kind"] for e in rep_err["errors"]}
            self.assertIn("line_cap", kinds)
            self.assertIn("forbidden_artifact", kinds)
            self.assertIn("forbidden_secret", kinds)

    def test_parsers_and_offline_degradation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            ruff_raw = json.dumps([
                {"filename": str(repo / "src" / "a.py"), "location": {"row": 12}, "code": "F401", "message": "unused"}
            ])
            self.assertEqual(
                analyzers.parse_ruff_json(ruff_raw, repo),
                [{"path": "src/a.py", "line": 12, "code": "F401", "message": "unused"}],
            )

            vulture_raw = f"{repo}/src/b.py:9: unused function 'foo' (90% confidence)\n"
            self.assertEqual(
                analyzers.parse_vulture_output(vulture_raw, repo),
                [{"path": "src/b.py", "line": 9, "confidence": 90, "message": "unused function 'foo'"}],
            )

            jscpd_raw = {
                "duplicates": [{
                    "format": "python",
                    "lines": 14,
                    "tokens": 88,
                    "firstFile": {"name": str(repo / "src" / "x.py"), "start": 10, "end": 23},
                    "secondFile": {"name": str(repo / "src" / "y.py"), "start": 30, "end": 43},
                }],
                "statistics": {"total": {"percentage": 3.5, "duplicatedLines": 14, "lines": 400}},
            }
            pairs, stats = analyzers.parse_jscpd_report(jscpd_raw, repo)
            self.assertEqual(len(pairs), 1)
            self.assertEqual(pairs[0]["first_file"], "src/x.py")
            self.assertEqual(pairs[0]["second_lines"], "30-43")
            self.assertEqual(stats["percentage"], 3.5)

            with mock.patch("shutil.which", return_value=None):
                res = analyzers.run_jscpd_scan(repo, offline=True)
                self.assertEqual(res.status, "skipped")
                self.assertEqual(analyzers.run_ruff_check(repo, offline=True).status, "skipped")
                self.assertEqual(analyzers.run_vulture_scan(repo, offline=True).status, "skipped")
                self.assertFalse((repo / "report").exists())

    def test_deep_mode_orchestration_and_markdown_rendering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _init_git_repo(repo)
            (repo / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
            (repo / "src").mkdir()
            (repo / "src" / "mod.py").write_text("\n".join("z = 1" for _ in range(430)) + "\n", encoding="utf-8")
            (repo / "data").mkdir()
            (repo / "data" / "big.bin").write_bytes(b"0" * (6 * 1024 * 1024))
            _git(repo, "add", "pyproject.toml", "src/mod.py")
            _git(repo, "commit", "-m", "add src")

            ok_jscpd = analyzers.AnalyzerResult(
                "jscpd", "ok",
                [{"first_file": "src/mod.py", "first_lines": "1-12", "second_file": "src/other.py", "second_lines": "5-16", "lines": 12, "tokens": 60, "format": "python"}],
                {"clones": 1, "percentage": 2.5, "duplicated_lines": 12, "total_lines": 430},
            )
            ok_ruff = analyzers.AnalyzerResult("ruff", "ok", [{"path": "src/mod.py", "line": 3, "code": "F401", "message": "unused import"}], {"count": 1})
            ok_vulture = analyzers.AnalyzerResult("vulture", "ok", [], {"count": 0})
            ok_deptry = analyzers.AnalyzerResult("deptry", "ok", [{"code": "DEP002", "module": "requests", "path": "pyproject.toml", "line": 1, "message": "unused"}], {"count": 1})

            with (
                mock.patch.object(analyzers, "run_jscpd_scan", return_value=ok_jscpd),
                mock.patch.object(analyzers, "run_ruff_check", return_value=ok_ruff),
                mock.patch.object(analyzers, "run_vulture_scan", return_value=ok_vulture),
                mock.patch.object(analyzers, "run_deptry_scan", return_value=ok_deptry),
            ):
                rep = deep_audit.run_deep_audit(repo, include_untracked=True, warn_lines=420, max_lines=500)
                md = deep_audit.render_deep_markdown(rep)

            self.assertEqual(rep["mode"], "deep")
            self.assertEqual(rep["line_hotspots"][0]["path"], "src/mod.py")
            self.assertEqual(rep["data_telemetry"]["top_directories"][0]["dir"], "data")
            self.assertIn("Batch 4 — Dead Code", md)
            self.assertIn("Batch 5 — Cross-File Duplication", md)
            self.assertIn("Data / Runtime Volume Telemetry", md)
            self.assertIn("DEP002", md)
            self.assertIn("src/other.py:5-16", md)

    def test_install_pre_commit_respects_existing_unmanaged_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _init_git_repo(repo)
            hook_path = repo / ".git" / "hooks" / "pre-commit"
            hook_path.write_text("#!/usr/bin/env bash\necho custom\n", encoding="utf-8")

            ok_no_force, msg = deep_audit.install_pre_commit_hook(repo, force=False)
            self.assertFalse(ok_no_force)
            self.assertIn("--force", msg)
            self.assertIn("custom", hook_path.read_text(encoding="utf-8"))

            ok_force, _ = deep_audit.install_pre_commit_hook(repo, force=True)
            self.assertTrue(ok_force)
            content = hook_path.read_text(encoding="utf-8")
            self.assertIn(deep_audit.HOOK_MARKER, content)
            self.assertIn("--mode diff --staged --offline", content)

            # Subsequent update on managed hook succeeds without --force
            ok_repeat, _ = deep_audit.install_pre_commit_hook(repo, force=False)
            self.assertTrue(ok_repeat)


if __name__ == "__main__":
    unittest.main()
