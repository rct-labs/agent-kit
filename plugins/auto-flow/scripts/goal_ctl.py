#!/usr/bin/env python3
"""CLI utility to arm, update, inspect, and cancel auto-flow goal Stop-hook guards."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from _state import (
    get_state_dir,
    load_state,
    prune_stale_states,
    resolve_state_path,
    save_state,
    utc_now_iso,
)


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _parse_criteria(raw_criteria: list[str]) -> list[dict[str, Any]]:
    """Parse 'id:description' or plain description strings into structured criteria."""
    parsed: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    auto_idx = 1

    for item in raw_criteria:
        text = item.strip()
        if not text:
            continue
        if ":" in text:
            head, tail = text.split(":", 1)
            cid = head.strip()
            desc = tail.strip()
            if cid and desc:
                if cid in used_ids:
                    raise ValueError(f"Duplicate criterion id: {cid}")
                used_ids.add(cid)
                parsed.append({"id": cid, "description": desc, "status": "pending"})
                continue

        while f"c{auto_idx}" in used_ids:
            auto_idx += 1
        cid = f"c{auto_idx}"
        auto_idx += 1
        used_ids.add(cid)
        parsed.append({"id": cid, "description": text, "status": "pending"})

    return parsed


def _require_target(args: argparse.Namespace) -> Path:
    if not args.conversation_id and not args.state_file:
        raise ValueError("Provide --conversation-id or --state-file.")
    return resolve_state_path(
        conversation_id=args.conversation_id,
        explicit_path=args.state_file,
    )


def _cmd_arm(args: argparse.Namespace) -> int:
    state_path = _require_target(args)
    checks = [c.strip() for c in (args.check or []) if c.strip()]
    criteria = _parse_criteria(args.criterion or [])
    if not checks and not criteria:
        print(
            "Error: at least one --check or --criterion is required to arm goal guard.",
            file=sys.stderr,
        )
        return 2

    prune_stale_states(get_state_dir())
    now = utc_now_iso()
    state: dict[str, Any] = {
        "version": 1,
        "conversation_id": args.conversation_id or "",
        "goal": args.goal.strip(),
        "cwd": str(Path(args.cwd).expanduser().resolve()),
        "status": "active",
        "checks": checks,
        "criteria": criteria,
        "max_continuations": _clamp(args.max_continuations, 1, 20),
        "check_timeout": _clamp(args.check_timeout, 1, 120),
        "continuations_used": 0,
        "created_at": now,
        "updated_at": now,
        "last_results": None,
    }
    save_state(state_path, state)
    print(
        json.dumps(
            {
                "status": "armed",
                "state_file": str(state_path),
                "checks": len(checks),
                "criteria": len(criteria),
                "max_continuations": state["max_continuations"],
            },
            ensure_ascii=False,
        )
    )
    return 0


def _cmd_mark_pass(args: argparse.Namespace) -> int:
    evidence = args.evidence.strip()
    if not evidence:
        print("Error: --evidence must be non-empty.", file=sys.stderr)
        return 2

    state_path = _require_target(args)
    state = load_state(state_path)
    if state is None:
        print(f"Error: goal state not found at {state_path}", file=sys.stderr)
        return 1

    now = utc_now_iso()
    matched = None
    for criterion in state.get("criteria", []):
        if criterion.get("id") == args.id:
            criterion["status"] = "passed"
            criterion["evidence"] = evidence
            criterion["passed_at"] = now
            matched = criterion
            break

    if matched is None:
        print(f"Error: criterion id '{args.id}' not found.", file=sys.stderr)
        return 1

    state["updated_at"] = now
    save_state(state_path, state)
    print(
        json.dumps(
            {
                "status": "updated",
                "id": args.id,
                "criterion_status": "passed",
                "state_file": str(state_path),
            },
            ensure_ascii=False,
        )
    )
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    state_path = _require_target(args)
    state = load_state(state_path)
    if state is None:
        print(json.dumps({"status": "not_armed", "state_file": str(state_path)}, ensure_ascii=False))
        return 0
    print(json.dumps({"state_file": str(state_path), **state}, ensure_ascii=False, indent=2))
    return 0


def _cmd_cancel(args: argparse.Namespace) -> int:
    state_path = _require_target(args)
    state = load_state(state_path)
    if state is None:
        print(json.dumps({"status": "not_found", "state_file": str(state_path)}, ensure_ascii=False))
        return 0
    now = utc_now_iso()
    state["status"] = "canceled"
    state["canceled_at"] = now
    state["updated_at"] = now
    save_state(state_path, state)
    print(json.dumps({"status": "canceled", "state_file": str(state_path)}, ensure_ascii=False))
    return 0


def _add_target_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--conversation-id", help="Conversation ID for state lookup.")
    parser.add_argument("--state-file", help="Explicit path to goal state JSON file.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage auto-flow goal verification guard.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    arm_p = subparsers.add_parser("arm", help="Arm goal Stop-hook verification.")
    _add_target_args(arm_p)
    arm_p.add_argument("--goal", required=True, help="Goal description.")
    arm_p.add_argument("--cwd", default=".", help="Working directory for check commands.")
    arm_p.add_argument("--check", action="append", default=[], help="Shell check command (repeatable).")
    arm_p.add_argument(
        "--criterion",
        action="append",
        default=[],
        help="Verification criterion as 'id:description' or plain text (repeatable).",
    )
    arm_p.add_argument("--max-continuations", type=int, default=6, help="Max Stop interceptions (1..20).")
    arm_p.add_argument("--check-timeout", type=int, default=45, help="Per-check timeout in seconds.")

    mark_p = subparsers.add_parser("mark-pass", help="Mark a criterion as passed with evidence.")
    _add_target_args(mark_p)
    mark_p.add_argument("--id", required=True, help="Criterion ID to mark as passed.")
    mark_p.add_argument("--evidence", required=True, help="Concrete verification evidence.")

    status_p = subparsers.add_parser("status", help="Inspect current goal state.")
    _add_target_args(status_p)

    cancel_p = subparsers.add_parser("cancel", help="Cancel active goal guard.")
    _add_target_args(cancel_p)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "arm":
            return _cmd_arm(args)
        if args.command == "mark-pass":
            return _cmd_mark_pass(args)
        if args.command == "status":
            return _cmd_status(args)
        if args.command == "cancel":
            return _cmd_cancel(args)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
