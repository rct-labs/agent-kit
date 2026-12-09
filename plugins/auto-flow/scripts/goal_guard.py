#!/usr/bin/env python3
"""Antigravity Stop lifecycle hook enforcing auto-flow goal verification."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from _state import load_state, resolve_state_path, save_state, utc_now_iso

_TOTAL_WALL_BUDGET_SECS = 90.0
_OUTPUT_TAIL_CHARS = 600


def _emit(decision: str, reason: str | None = None) -> int:
    """Emit strictly protojson-compatible Stop hook payload."""
    payload: dict[str, str] = {"decision": decision}
    if reason is not None and decision == "continue":
        payload["reason"] = reason
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _tail(text: str, limit: int = _OUTPUT_TAIL_CHARS) -> str:
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    return "...\n" + cleaned[-limit:]


def _run_checks(
    checks: list[str],
    cwd: str,
    per_check_timeout: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Run deterministic check commands within the total wall-clock budget."""
    results: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    deadline = time.monotonic() + _TOTAL_WALL_BUDGET_SECS
    work_dir = cwd if Path(cwd).is_dir() else None

    for cmd in checks:
        remaining = deadline - time.monotonic()
        if remaining <= 1.0:
            entry = {
                "command": cmd,
                "passed": False,
                "exit_code": None,
                "output_tail": "Skipped: total verification wall-clock budget (90s) exhausted.",
            }
            results.append(entry)
            failures.append(entry)
            continue

        timeout = max(1.0, min(float(per_check_timeout), remaining))
        try:
            proc = subprocess.run(
                cmd,
                shell=True,
                cwd=work_dir,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
            passed = proc.returncode == 0
            entry = {
                "command": cmd,
                "passed": passed,
                "exit_code": proc.returncode,
                "output_tail": "" if passed else _tail(combined),
            }
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            combined = "\n".join(part for part in (stdout, stderr) if part)
            entry = {
                "command": cmd,
                "passed": False,
                "exit_code": None,
                "output_tail": _tail(f"Timed out after {int(timeout)}s.\n{combined}"),
            }
        except OSError as exc:
            entry = {
                "command": cmd,
                "passed": False,
                "exit_code": None,
                "output_tail": f"Execution error: {exc}",
            }

        results.append(entry)
        if not entry["passed"]:
            failures.append(entry)

    return results, failures


def _format_continue_reason(
    state: dict[str, Any],
    failures: list[dict[str, Any]],
    pending_criteria: list[dict[str, Any]],
    attempt: int,
    max_attempts: int,
) -> str:
    lines = [
        f"[Auto-Flow Goal Guard] Verification incomplete (continuation {attempt}/{max_attempts}).",
        f"Goal: {state.get('goal', '')}",
    ]
    if failures:
        lines.append("Failed deterministic checks:")
        for item in failures:
            code = item.get("exit_code")
            code_label = f"exit={code}" if code is not None else "error/timeout"
            lines.append(f"- `{item['command']}` ({code_label})")
            if item.get("output_tail"):
                lines.append(f"  Output tail: {item['output_tail']}")
    if pending_criteria:
        lines.append("Unverified criteria (run real verification, then mark-pass with evidence):")
        for crit in pending_criteria:
            lines.append(f"- `{crit.get('id')}`: {crit.get('description')}")
        cid = state.get("conversation_id", "<cid>")
        ctl_path = Path(__file__).resolve().parent / "goal_ctl.py"
        lines.append(
            f"Run `python3 {ctl_path} mark-pass --conversation-id \"{cid}\" --id <id> --evidence \"...\"` "
            f"(or `cancel` if the user explicitly aborted)."
        )
    return "\n".join(lines)


def handle_stop(payload: dict[str, Any]) -> tuple[str, str | None]:
    """Evaluate a Stop hook payload and return (decision, optional_reason)."""
    conversation_id = str(payload.get("conversationId") or "").strip()
    artifact_dir = payload.get("artifactDirectoryPath")
    if not conversation_id:
        return "allow", None

    try:
        state_path = resolve_state_path(
            conversation_id=conversation_id,
            artifact_dir=str(artifact_dir) if artifact_dir else None,
        )
    except ValueError:
        return "allow", None

    state = load_state(state_path)
    if state is None or state.get("status") != "active":
        return "allow", None

    termination_reason = str(payload.get("terminationReason") or "").strip()
    if termination_reason and termination_reason != "NO_TOOL_CALL":
        state["last_termination_reason"] = termination_reason
        state["updated_at"] = utc_now_iso()
        save_state(state_path, state)
        return "allow", None

    if payload.get("fullyIdle") is False:
        return "allow", None

    used = int(state.get("continuations_used", 0))
    limit = int(state.get("max_continuations", 6))
    if used >= limit:
        state["status"] = "max_continuations_reached"
        state["updated_at"] = utc_now_iso()
        save_state(state_path, state)
        return "allow", None

    checks = [str(c) for c in state.get("checks", []) if str(c).strip()]
    per_timeout = int(state.get("check_timeout", 45))
    check_results, failures = _run_checks(checks, str(state.get("cwd") or "."), per_timeout)
    pending_criteria = [
        c for c in state.get("criteria", []) if isinstance(c, dict) and c.get("status") != "passed"
    ]

    now = utc_now_iso()
    state["last_results"] = {
        "checked_at": now,
        "checks": check_results,
        "pending_criteria": [c.get("id") for c in pending_criteria],
    }

    if not failures and not pending_criteria:
        state["status"] = "completed"
        state["completed_at"] = now
        state["updated_at"] = now
        save_state(state_path, state)
        return "allow", None

    used += 1
    state["continuations_used"] = used
    state["updated_at"] = now
    save_state(state_path, state)
    reason = _format_continue_reason(state, failures, pending_criteria, used, limit)
    return "continue", reason


def main() -> int:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return _emit("allow")
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            return _emit("allow")
        decision, reason = handle_stop(payload)
        return _emit(decision, reason)
    except Exception:
        # User/plugin Stop hooks must fail open on unexpected errors.
        return _emit("allow")


if __name__ == "__main__":
    raise SystemExit(main())
