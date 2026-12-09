#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> 1. Checking README.md catalog sync..."
python3 "$REPO_ROOT/scripts/sync_readme.py" --check

echo "==> 2. Validating plugin JSON manifests and hooks..."
shopt -s nullglob
for json_file in "$REPO_ROOT"/plugins/*/plugin.json "$REPO_ROOT"/plugins/*/hooks.json; do
  python3 -m json.tool "$json_file" > /dev/null
  echo "  ok: ${json_file#"$REPO_ROOT"/}"
done

echo "==> 3. Validating SKILL.md frontmatter..."
while IFS= read -r -d '' skill_md; do
  python3 - "$skill_md" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
lines = text.splitlines()
if not lines or lines[0].strip() != "---":
    raise SystemExit(f"Missing YAML frontmatter start in {path}")
try:
    end_idx = lines[1:].index("---") + 1
except ValueError:
    raise SystemExit(f"Missing YAML frontmatter end in {path}")
fm = "\n".join(lines[1:end_idx])
if "name:" not in fm or "description:" not in fm:
    raise SystemExit(f"Frontmatter missing name or description in {path}")
PY
  echo "  ok: ${skill_md#"$REPO_ROOT"/}"
done < <(find "$REPO_ROOT/plugins" "$REPO_ROOT/skills" -name "SKILL.md" -type f -print0 2>/dev/null)

echo "==> 4. Validating plugin rules budget (< 2500 bytes)..."
for rule_file in "$REPO_ROOT"/plugins/*/rules/AGENTS.md; do
  size=$(wc -c < "$rule_file")
  if [[ "$size" -ge 2500 ]]; then
    echo "  FAIL: $rule_file is $size bytes (>= 2500)" >&2
    exit 1
  fi
  echo "  ok: ${rule_file#"$REPO_ROOT"/} ($size bytes)"
done

echo "==> 5. Running unit tests..."
root_tests=("$REPO_ROOT"/scripts/test_*.py)
if [[ ${#root_tests[@]} -gt 0 ]]; then
  echo "  running tests in scripts..."
  python3 -m unittest discover -s "$REPO_ROOT/scripts" -p 'test_*.py' -v
fi

for scripts_dir in "$REPO_ROOT"/plugins/*/scripts "$REPO_ROOT"/skills/*/scripts; do
  [[ -d "$scripts_dir" ]] || continue
  test_files=("$scripts_dir"/test_*.py)
  if [[ ${#test_files[@]} -gt 0 ]]; then
    echo "  running tests in ${scripts_dir#"$REPO_ROOT"/}..."
    python3 -m unittest discover -s "$scripts_dir" -p 'test_*.py' -v
  fi
done

echo "==> 6. Running auto-flow Stop-hook smoke check..."
smoke_out="$(
  cd "$REPO_ROOT/plugins/auto-flow" && \
  echo '{"conversationId":"smoke-allow","terminationReason":"NO_TOOL_CALL","fullyIdle":true}' | \
  python3 ./scripts/goal_guard.py
)"
if [[ "$smoke_out" != '{"decision": "allow"}' ]]; then
  echo "  FAIL: unexpected smoke output: $smoke_out" >&2
  exit 1
fi
echo "  ok: goal_guard.py -> $smoke_out"

echo "All agent-kit checks passed."
