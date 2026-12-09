"""Shared atomic state management for auto-flow goal Stop-hook guard."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_TERMINAL_STATUSES = {"completed", "canceled", "max_continuations_reached"}


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def get_state_dir() -> Path:
    """Return the configured state directory, honoring AUTO_FLOW_STATE_DIR."""
    override = os.environ.get("AUTO_FLOW_STATE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".local" / "state" / "auto-flow"


def sanitize_conversation_id(conversation_id: str) -> str:
    """Sanitize conversationId into a safe single filename stem."""
    cid = conversation_id.strip()
    if (
        cid
        and cid not in (".", "..")
        and ".." not in cid
        and _SAFE_ID_RE.fullmatch(cid)
    ):
        return cid
    digest = hashlib.sha256(conversation_id.encode("utf-8", errors="replace")).hexdigest()[:12]
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", cid).strip("._-") or "conv"
    return f"{cleaned[:40]}_{digest}"


def resolve_state_path(
    conversation_id: str | None = None,
    artifact_dir: str | None = None,
    explicit_path: str | None = None,
) -> Path:
    """Resolve the goal state file path with explicit, scratch, then state-dir priority."""
    if explicit_path:
        return Path(explicit_path).expanduser()
    if artifact_dir:
        scratch_candidate = Path(artifact_dir).expanduser() / "scratch" / "auto_flow_goal.json"
        if scratch_candidate.exists():
            return scratch_candidate
    if not conversation_id:
        raise ValueError("Either conversation_id or explicit_path must be provided.")
    return get_state_dir() / f"{sanitize_conversation_id(conversation_id)}.json"


def load_state(path: Path) -> dict[str, Any] | None:
    """Load and parse a JSON state file, returning None if missing or invalid."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save_state(path: Path, state: dict[str, Any]) -> None:
    """Atomically write state JSON with owner-restricted directory permissions."""
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(parent, 0o700)
    except OSError:
        pass

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def prune_stale_states(state_dir: Path | None = None, max_age_days: int = 7) -> int:
    """Remove finished state files older than max_age_days; return count removed."""
    target_dir = state_dir or get_state_dir()
    if not target_dir.is_dir():
        return 0

    cutoff = time.time() - max(1, max_age_days) * 86400
    removed = 0
    for entry in target_dir.iterdir():
        if not entry.is_file() or entry.suffix != ".json":
            continue
        try:
            if entry.stat().st_mtime >= cutoff:
                continue
            data = load_state(entry)
            if data and data.get("status") in _TERMINAL_STATUSES:
                entry.unlink()
                removed += 1
        except OSError:
            continue
    return removed
