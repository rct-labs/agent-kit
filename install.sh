#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGINS_DIR="${AGY_PLUGINS_DIR:-$HOME/.gemini/config/plugins}"
SKILLS_DIR="${AGENTS_SKILLS_DIR:-$HOME/.agents/skills}"
AGY_SKILLS_DIR="${AGY_SKILLS_DIR:-$HOME/.gemini/config/skills}"

DRY_RUN=0
UNINSTALL=0
FORCE=0
BACKUP=0

usage() {
  cat <<'EOF'
Usage: ./install.sh [OPTIONS]

Install or uninstall symlinks for plugins and skills from agent-kit.

Options:
  --dry-run               Show planned actions without modifying the filesystem
  --uninstall             Remove symlinks pointing into this repository
  --force                 Replace existing non-symlink target directories/files
  --backup                Back up existing non-symlink target to <target>.bak.<ts> before linking
  --plugins-dir <dir>     Override target plugins directory (default: ~/.gemini/config/plugins)
  --skills-dir <dir>      Override target shared skills directory (default: ~/.agents/skills)
  --agy-skills-dir <dir>  Override target Antigravity skills directory (default: ~/.gemini/config/skills)
  -h, --help              Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    --force) FORCE=1; shift ;;
    --backup) BACKUP=1; shift ;;
    --plugins-dir) PLUGINS_DIR="$2"; shift 2 ;;
    --skills-dir) SKILLS_DIR="$2"; shift 2 ;;
    --agy-skills-dir) AGY_SKILLS_DIR="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

run_cmd() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

link_item() {
  local src="$1"
  local dst="$2"
  local kind="$3"
  local name
  name="$(basename "$src")"

  local abs_src
  abs_src="$(readlink -f "$src")"

  if [[ -L "$dst" ]]; then
    local cur_target
    cur_target="$(readlink -f "$dst" || true)"
    if [[ "$cur_target" == "$abs_src" ]]; then
      echo "[$kind] $name: ok (already linked)"
      return 0
    fi
    echo "[$kind] $name: updating symlink -> $abs_src"
    run_cmd ln -sfn "$abs_src" "$dst"
    return 0
  fi

  if [[ -e "$dst" ]]; then
    if [[ "$BACKUP" -eq 1 ]]; then
      local ts
      ts="$(date +%Y%m%d%H%M%S)"
      local bak="${dst}.bak.${ts}"
      echo "[$kind] $name: backing up existing target to $bak"
      run_cmd mv "$dst" "$bak"
      run_cmd ln -s "$abs_src" "$dst"
      return 0
    elif [[ "$FORCE" -eq 1 ]]; then
      echo "[$kind] $name: removing existing target (--force) and linking -> $abs_src"
      run_cmd rm -rf "$dst"
      run_cmd ln -s "$abs_src" "$dst"
      return 0
    else
      echo "[$kind] $name: ERROR: $dst exists and is not a symlink (use --backup or --force)" >&2
      return 1
    fi
  fi

  echo "[$kind] $name: linking -> $abs_src"
  run_cmd ln -s "$abs_src" "$dst"
}

unlink_item() {
  local src_base="$1"
  local dst="$2"
  local kind="$3"
  local name
  name="$(basename "$dst")"

  if [[ ! -L "$dst" ]]; then
    return 0
  fi

  local cur_target abs_base
  cur_target="$(readlink -f "$dst" || true)"
  abs_base="$(readlink -f "$src_base")"

  if [[ "$cur_target" == "$abs_base/"* ]]; then
    echo "[$kind] $name: removing symlink ($dst)"
    run_cmd rm "$dst"
  else
    echo "[$kind] $name: skipping symlink pointing elsewhere ($cur_target)"
  fi
}

shopt -s nullglob

if [[ "$UNINSTALL" -eq 1 ]]; then
  if [[ -d "$PLUGINS_DIR" ]]; then
    for dst in "$PLUGINS_DIR"/*; do
      unlink_item "$REPO_ROOT/plugins" "$dst" "plugin"
    done
  fi
  if [[ -d "$SKILLS_DIR" ]]; then
    for dst in "$SKILLS_DIR"/*; do
      unlink_item "$REPO_ROOT/skills" "$dst" "skill:agents"
    done
  fi
  if [[ -d "$AGY_SKILLS_DIR" ]]; then
    for dst in "$AGY_SKILLS_DIR"/*; do
      unlink_item "$REPO_ROOT/skills" "$dst" "skill:agy"
    done
  fi
  exit 0
fi

run_cmd mkdir -p "$PLUGINS_DIR" "$SKILLS_DIR" "$AGY_SKILLS_DIR"

status=0
for plugin_dir in "$REPO_ROOT"/plugins/*; do
  [[ -d "$plugin_dir" && -f "$plugin_dir/plugin.json" ]] || continue
  if ! link_item "$plugin_dir" "$PLUGINS_DIR/$(basename "$plugin_dir")" "plugin"; then
    status=1
  fi
done

for skill_dir in "$REPO_ROOT"/skills/*; do
  [[ -d "$skill_dir" && -f "$skill_dir/SKILL.md" ]] || continue
  skill_name="$(basename "$skill_dir")"
  if ! link_item "$skill_dir" "$SKILLS_DIR/$skill_name" "skill:agents"; then
    status=1
  fi
  if ! link_item "$skill_dir" "$AGY_SKILLS_DIR/$skill_name" "skill:agy"; then
    status=1
  fi
done

exit "$status"
