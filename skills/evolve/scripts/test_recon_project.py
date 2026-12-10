#!/usr/bin/env python3
"""Unit tests for recon_project.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parent / "recon_project.py"
sys.path.insert(0, str(SCRIPT_PATH.parent))

import recon_project  # noqa: E402


def _snapshot_tree(root: Path) -> set[str]:
    return {
        str(p.relative_to(root))
        for p in root.rglob("*")
        if ".git" not in p.parts
    }


class TestReconProject(unittest.TestCase):
    def test_non_git_directory_graceful(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# Sample App\n\nDetails.\n", encoding="utf-8")
            (root / "src").mkdir()
            (root / "src" / "main.py").write_text("# TODO: refine parser\n", encoding="utf-8")
            before = _snapshot_tree(root)

            snap = recon_project.build_snapshot(root)
            self.assertFalse(snap["git"]["is_git"])
            self.assertEqual(snap["layout"]["dirs"], ["src"])
            self.assertEqual(snap["docs"][0]["path"], "README.md")
            self.assertEqual(snap["docs"][0]["heading"], "Sample App")
            self.assertEqual(snap["maintenance_markers"]["total"], 1)
            self.assertEqual(_snapshot_tree(root), before)

    def test_git_repo_and_manifests_and_markers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-b", "main", str(root)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Test User"], check=True)

            (root / "README.md").write_text("# Polyglot Service\n\nBody.\n", encoding="utf-8")
            (root / "AGENTS.md").write_text("# Rules\n", encoding="utf-8")
            (root / "package.json").write_text(
                json.dumps({
                    "name": "poly-web",
                    "engines": {"node": ">=20"},
                    "scripts": {"build": "vite build", "test": "vitest"},
                    "dependencies": {"react": "^19.0.0"},
                    "devDependencies": {"vitest": "^2.0.0"},
                }),
                encoding="utf-8",
            )
            (root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n", encoding="utf-8")
            (root / "pyproject.toml").write_text(
                '[project]\nname = "poly-api"\nrequires-python = ">=3.11"\n'
                'dependencies = ["fastapi>=0.115", "pydantic>=2.0"]\n\n'
                '[tool.ruff]\nline-length = 100\n',
                encoding="utf-8",
            )
            (root / "requirements.txt").write_text(
                "# pinned deps\nuvicorn==0.30.0\nhttpx>=0.27 # client\n",
                encoding="utf-8",
            )
            (root / "Cargo.toml").write_text(
                '[package]\nname = "poly-core"\nedition = "2021"\nrust-version = "1.78"\n\n'
                '[dependencies]\nserde = "1.0"\n',
                encoding="utf-8",
            )
            (root / "go.mod").write_text(
                "module example.com/poly\n\ngo 1.22\n\nrequire (\n"
                "\tgithub.com/spf13/cobra v1.8.0\n"
                "\tgolang.org/x/sys v0.20.0 // indirect\n)\n",
                encoding="utf-8",
            )
            (root / "Dockerfile").write_text("FROM python:3.12-slim\n", encoding="utf-8")
            (root / "Makefile").write_text("test:\n\tpytest\n", encoding="utf-8")
            (root / ".python-version").write_text("3.12.2\n", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
            (root / ".github" / "workflows").mkdir(parents=True)
            (root / ".github" / "workflows" / "ci.yml").write_text("name: CI\n", encoding="utf-8")

            # Maintenance markers + ignored/binary cases
            (root / "app.py").write_text(
                "# TODO: cache token\n# FIXME: handle timeout\n# DEPRECATED: old api\n",
                encoding="utf-8",
            )
            (root / "blob.bin").write_bytes(b"\x00\x01TODO: binary ignored\n")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "pkg.js").write_text("// TODO: ignored dir\n", encoding="utf-8")

            subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-m", "feat: initial polyglot setup"], check=True, capture_output=True)

            before = _snapshot_tree(root)
            snap = recon_project.build_snapshot(root, max_todos=2)

            self.assertTrue(snap["git"]["is_git"])
            self.assertEqual(snap["git"]["branch"], "main")
            self.assertIsNotNone(snap["git"]["head_sha"])
            self.assertEqual(snap["git"]["commits_30d"], 1)
            self.assertEqual(snap["git"]["commits_90d"], 1)
            self.assertIn("feat: initial polyglot setup", snap["git"]["recent_commits"][0])

            self.assertNotIn("node_modules", snap["layout"]["dirs"])
            self.assertEqual(snap["manifests"]["node"]["lockfiles"], ["pnpm-lock.yaml"])
            self.assertEqual(snap["manifests"]["python"]["pyproject"]["requires_python"], ">=3.11")
            self.assertEqual(snap["manifests"]["python"]["pyproject"]["tools"], ["ruff"])
            self.assertEqual(snap["manifests"]["python"]["requirements"]["requirements.txt"]["packages"], ["uvicorn==0.30.0", "httpx>=0.27"])
            self.assertEqual(snap["manifests"]["rust"]["edition"], "2021")
            self.assertEqual(snap["manifests"]["rust"]["dependencies"]["serde"], "1.0")
            self.assertEqual(snap["manifests"]["go"]["go_version"], "1.22")
            self.assertEqual(snap["manifests"]["go"]["direct_dependencies"], ["github.com/spf13/cobra v1.8.0"])

            self.assertEqual(snap["tooling"]["github_workflows"], ["ci.yml"])
            self.assertEqual(snap["tooling"]["dockerfile_or_compose"], ["Dockerfile"])
            self.assertTrue(snap["tooling"]["makefile"])
            self.assertEqual(snap["tooling"]["test_dirs"], ["tests"])
            self.assertEqual(snap["tooling"]["version_pins"], {".python-version": "3.12.2"})

            self.assertEqual(snap["maintenance_markers"]["total"], 3)
            self.assertEqual(len(snap["maintenance_markers"]["samples"]), 2)
            self.assertEqual(_snapshot_tree(root), before)

    def test_cli_json_and_markdown_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# CLI Test\n", encoding="utf-8")

            res_json = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "--repo", str(root), "--format", "json"],
                check=True,
                capture_output=True,
                text=True,
            )
            parsed = json.loads(res_json.stdout)
            self.assertEqual(parsed["repo_name"], root.name)
            self.assertFalse(parsed["git"]["is_git"])

            res_md = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "--repo", str(root), "--format", "markdown"],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("# Project Recon:", res_md.stdout)
            self.assertIn("## Git Activity", res_md.stdout)
            self.assertIn("## Stacks & Dependencies", res_md.stdout)
            self.assertIn("## Maintenance Markers", res_md.stdout)


if __name__ == "__main__":
    unittest.main()
