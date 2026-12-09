"""Unit tests for auto-flow goal_ctl.py and goal_guard.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
CTL_SCRIPT = SCRIPTS_DIR / "goal_ctl.py"
GUARD_SCRIPT = SCRIPTS_DIR / "goal_guard.py"


class GoalGuardTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.state_dir = Path(self.tmp_dir.name) / "state"
        self.work_dir = Path(self.tmp_dir.name) / "repo"
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.env = os.environ.copy()
        self.env["AUTO_FLOW_STATE_DIR"] = str(self.state_dir)

    def _run_ctl(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CTL_SCRIPT), *args],
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )

    def _run_guard(self, stdin_text: str) -> dict[str, object]:
        proc = subprocess.run(
            [sys.executable, str(GUARD_SCRIPT)],
            input=stdin_text,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertIsInstance(data, dict)
        self.assertTrue(set(data.keys()).issubset({"decision", "reason"}))
        return data

    def _status(self, cid: str) -> dict[str, object]:
        proc = self._run_ctl("status", "--conversation-id", cid)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_01_arm_requires_check_or_criterion(self) -> None:
        proc = self._run_ctl(
            "arm",
            "--conversation-id",
            "conv-empty",
            "--goal",
            "Empty gates should fail",
            "--cwd",
            str(self.work_dir),
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("at least one --check or --criterion", proc.stderr)

    def test_02_allow_when_no_state_or_malformed_stdin(self) -> None:
        no_state = self._run_guard(
            json.dumps(
                {
                    "conversationId": "unarmed-conv",
                    "terminationReason": "NO_TOOL_CALL",
                    "fullyIdle": True,
                }
            )
        )
        self.assertEqual(no_state, {"decision": "allow"})

        malformed = self._run_guard("{not-valid-json")
        self.assertEqual(malformed, {"decision": "allow"})

        empty = self._run_guard("")
        self.assertEqual(empty, {"decision": "allow"})

    def test_03_fully_idle_false_allows_without_increment(self) -> None:
        cid = "conv-idle-false"
        arm = self._run_ctl(
            "arm",
            "--conversation-id",
            cid,
            "--goal",
            "Background wait",
            "--cwd",
            str(self.work_dir),
            "--check",
            "exit 1",
        )
        self.assertEqual(arm.returncode, 0, arm.stderr)

        res = self._run_guard(
            json.dumps(
                {
                    "conversationId": cid,
                    "terminationReason": "NO_TOOL_CALL",
                    "fullyIdle": False,
                }
            )
        )
        self.assertEqual(res, {"decision": "allow"})
        status = self._status(cid)
        self.assertEqual(status["status"], "active")
        self.assertEqual(status["continuations_used"], 0)

    def test_04_non_no_tool_call_termination_allows_stop(self) -> None:
        for reason in ("USER_CANCELED", "ERROR", "MAX_INVOCATIONS"):
            cid = f"conv-{reason.lower()}"
            arm = self._run_ctl(
                "arm",
                "--conversation-id",
                cid,
                "--goal",
                "Stop reason test",
                "--cwd",
                str(self.work_dir),
                "--check",
                "exit 1",
            )
            self.assertEqual(arm.returncode, 0, arm.stderr)

            res = self._run_guard(
                json.dumps(
                    {
                        "conversationId": cid,
                        "terminationReason": reason,
                        "fullyIdle": True,
                    }
                )
            )
            self.assertEqual(res, {"decision": "allow"})
            status = self._status(cid)
            self.assertEqual(status["last_termination_reason"], reason)
            self.assertEqual(status["continuations_used"], 0)

    def test_05_failing_check_returns_continue_with_output(self) -> None:
        cid = "conv-fail-check"
        arm = self._run_ctl(
            "arm",
            "--conversation-id",
            cid,
            "--goal",
            "Fix failing check",
            "--cwd",
            str(self.work_dir),
            "--check",
            f"{sys.executable} -c \"import sys; print('boom-stderr', file=sys.stderr); sys.exit(3)\"",
        )
        self.assertEqual(arm.returncode, 0, arm.stderr)

        res = self._run_guard(
            json.dumps(
                {
                    "conversationId": cid,
                    "terminationReason": "NO_TOOL_CALL",
                    "fullyIdle": True,
                }
            )
        )
        self.assertEqual(res["decision"], "continue")
        self.assertIn("boom-stderr", str(res.get("reason", "")))
        self.assertIn("continuation 1/6", str(res.get("reason", "")))
        self.assertEqual(self._status(cid)["continuations_used"], 1)

    def test_06_passing_check_with_pending_criterion_continues(self) -> None:
        cid = "conv-pending-criterion"
        arm = self._run_ctl(
            "arm",
            "--conversation-id",
            cid,
            "--goal",
            "Verify browser UAT",
            "--cwd",
            str(self.work_dir),
            "--check",
            f"{sys.executable} -c \"print('ok')\"",
            "--criterion",
            "uat:Verify main UI flow in agent-browser",
        )
        self.assertEqual(arm.returncode, 0, arm.stderr)

        res = self._run_guard(
            json.dumps(
                {
                    "conversationId": cid,
                    "terminationReason": "NO_TOOL_CALL",
                    "fullyIdle": True,
                }
            )
        )
        self.assertEqual(res["decision"], "continue")
        self.assertIn("uat", str(res.get("reason", "")))
        self.assertIn("Verify main UI flow in agent-browser", str(res.get("reason", "")))

    def test_07_mark_pass_plus_passing_check_completes(self) -> None:
        cid = "conv-complete"
        arm = self._run_ctl(
            "arm",
            "--conversation-id",
            cid,
            "--goal",
            "Complete everything",
            "--cwd",
            str(self.work_dir),
            "--check",
            f"{sys.executable} -c \"print('green')\"",
            "--criterion",
            "uat:Browser UAT",
        )
        self.assertEqual(arm.returncode, 0, arm.stderr)

        mark = self._run_ctl(
            "mark-pass",
            "--conversation-id",
            cid,
            "--id",
            "uat",
            "--evidence",
            "agent-browser snapshot and errors clean",
        )
        self.assertEqual(mark.returncode, 0, mark.stderr)

        res = self._run_guard(
            json.dumps(
                {
                    "conversationId": cid,
                    "terminationReason": "NO_TOOL_CALL",
                    "fullyIdle": True,
                }
            )
        )
        self.assertEqual(res, {"decision": "allow"})
        status = self._status(cid)
        self.assertEqual(status["status"], "completed")

    def test_08_max_continuations_caps_and_allows(self) -> None:
        cid = "conv-max-cap"
        arm = self._run_ctl(
            "arm",
            "--conversation-id",
            cid,
            "--goal",
            "Cap test",
            "--cwd",
            str(self.work_dir),
            "--check",
            "exit 1",
            "--max-continuations",
            "2",
        )
        self.assertEqual(arm.returncode, 0, arm.stderr)

        payload = json.dumps(
            {
                "conversationId": cid,
                "terminationReason": "NO_TOOL_CALL",
                "fullyIdle": True,
            }
        )
        r1 = self._run_guard(payload)
        self.assertEqual(r1["decision"], "continue")
        r2 = self._run_guard(payload)
        self.assertEqual(r2["decision"], "continue")
        r3 = self._run_guard(payload)
        self.assertEqual(r3, {"decision": "allow"})

        status = self._status(cid)
        self.assertEqual(status["status"], "max_continuations_reached")
        self.assertEqual(status["continuations_used"], 2)

    def test_09_cancel_allows_stop(self) -> None:
        cid = "conv-cancel"
        arm = self._run_ctl(
            "arm",
            "--conversation-id",
            cid,
            "--goal",
            "Cancel test",
            "--cwd",
            str(self.work_dir),
            "--check",
            "exit 1",
        )
        self.assertEqual(arm.returncode, 0, arm.stderr)

        cancel = self._run_ctl("cancel", "--conversation-id", cid)
        self.assertEqual(cancel.returncode, 0, cancel.stderr)

        res = self._run_guard(
            json.dumps(
                {
                    "conversationId": cid,
                    "terminationReason": "NO_TOOL_CALL",
                    "fullyIdle": True,
                }
            )
        )
        self.assertEqual(res, {"decision": "allow"})
        self.assertEqual(self._status(cid)["status"], "canceled")


if __name__ == "__main__":
    unittest.main()
