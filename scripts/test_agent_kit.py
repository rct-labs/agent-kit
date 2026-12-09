"""Tests for agent-kit README catalog sync and dual-target installer."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SYNC_SCRIPT = REPO_ROOT / "scripts" / "sync_readme.py"
INSTALL_SCRIPT = REPO_ROOT / "install.sh"


class AgentKitAutomationTestCase(unittest.TestCase):
    def _create_mock_repo(self, base: Path) -> Path:
        repo = base / "mock-repo"
        (repo / "plugins" / "demo-plugin" / "skills" / "demo-plugin").mkdir(parents=True)
        (repo / "plugins" / "demo-plugin" / "rules").mkdir(parents=True)
        (repo / "skills" / "cleanup-repo").mkdir(parents=True)

        (repo / "plugins" / "demo-plugin" / "plugin.json").write_text(
            json.dumps(
                {
                    "name": "demo-plugin",
                    "version": "0.2.0",
                    "description": "Demo | plugin description",
                }
            ),
            encoding="utf-8",
        )
        (repo / "plugins" / "demo-plugin" / "hooks.json").write_text(
            json.dumps({"guard": {"Stop": []}}),
            encoding="utf-8",
        )
        (repo / "plugins" / "demo-plugin" / "rules" / "AGENTS.md").write_text(
            "# Demo rule\n",
            encoding="utf-8",
        )
        (repo / "plugins" / "demo-plugin" / "skills" / "demo-plugin" / "SKILL.md").write_text(
            "---\nname: demo-plugin\ndescription: Demo skill\n---\n\n# Demo\n",
            encoding="utf-8",
        )

        (repo / "skills" / "cleanup-repo" / "SKILL.md").write_text(
            "---\n"
            "name: cleanup-repo\n"
            "description: >-\n"
            "  Clean stale build caches | artifacts\n"
            "  safely across repositories.\n"
            "---\n\n# Cleanup Repo\n",
            encoding="utf-8",
        )

        (repo / "README.md").write_text(
            "# Mock Repo\n\n<!-- catalog:start -->\nold\n<!-- catalog:end -->\n",
            encoding="utf-8",
        )
        shutil.copy2(INSTALL_SCRIPT, repo / "install.sh")
        (repo / "install.sh").chmod(0o755)
        return repo

    def test_sync_readme_check_and_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._create_mock_repo(Path(tmp))

            check_before = subprocess.run(
                [sys.executable, str(SYNC_SCRIPT), "--repo-root", str(repo), "--check"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(check_before.returncode, 0)
            self.assertIn("out of sync", check_before.stderr)

            sync = subprocess.run(
                [sys.executable, str(SYNC_SCRIPT), "--repo-root", str(repo)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("updated:", sync.stdout)

            readme = (repo / "README.md").read_text(encoding="utf-8")
            self.assertIn(
                "| [`demo-plugin`](plugins/demo-plugin/) | `0.2.0` | `1 skill, 1 rule, 1 hook` | Demo \\| plugin description |",
                readme,
            )
            self.assertIn(
                "| [`cleanup-repo`](skills/cleanup-repo/) | Clean stale build caches \\| artifacts safely across repositories. |",
                readme,
            )

            check_after = subprocess.run(
                [sys.executable, str(SYNC_SCRIPT), "--repo-root", str(repo), "--check"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("up to date", check_after.stdout)

    def test_install_dual_skill_links_and_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = self._create_mock_repo(base)
            plugins_dir = base / "plugins-dst"
            skills_dir = base / "agents-skills-dst"
            agy_skills_dir = base / "agy-skills-dst"
            unrelated_target = base / "unrelated-skill"
            unrelated_target.mkdir()
            agy_skills_dir.mkdir(parents=True)
            (agy_skills_dir / "keep-me").symlink_to(unrelated_target)

            install_args = [
                str(repo / "install.sh"),
                "--plugins-dir",
                str(plugins_dir),
                "--skills-dir",
                str(skills_dir),
                "--agy-skills-dir",
                str(agy_skills_dir),
            ]
            first = subprocess.run(install_args, capture_output=True, text=True, check=True)
            self.assertIn("linking ->", first.stdout)

            self.assertEqual(
                (plugins_dir / "demo-plugin").resolve(),
                (repo / "plugins" / "demo-plugin").resolve(),
            )
            self.assertEqual(
                (skills_dir / "cleanup-repo").resolve(),
                (repo / "skills" / "cleanup-repo").resolve(),
            )
            self.assertEqual(
                (agy_skills_dir / "cleanup-repo").resolve(),
                (repo / "skills" / "cleanup-repo").resolve(),
            )

            second = subprocess.run(install_args, capture_output=True, text=True, check=True)
            self.assertEqual(second.stdout.count("ok (already linked)"), 3)

            subprocess.run([*install_args, "--uninstall"], capture_output=True, text=True, check=True)
            self.assertFalse((plugins_dir / "demo-plugin").exists())
            self.assertFalse((skills_dir / "cleanup-repo").exists())
            self.assertFalse((agy_skills_dir / "cleanup-repo").exists())
            self.assertTrue((agy_skills_dir / "keep-me").is_symlink())


if __name__ == "__main__":
    unittest.main()
