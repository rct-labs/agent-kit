# agent-kit

A unified **Plugins + Skills Monorepo** for Antigravity and multi-agent engineering workflows (designed to complement [`rct-labs/gated-flow`](https://github.com/rct-labs/gated-flow), which focuses on `.gate` unattended queue execution).

All new general-purpose plugins and standalone skills live in this single repository—one repo, one installer, one test suite, and zero per-plugin repo sprawl.

---

## Catalog

<!-- catalog:start -->

### Plugins (`plugins/`)

| Name | Version | Components | Description |
| :--- | :--- | :--- | :--- |
| [`auto-flow`](plugins/auto-flow/) | `1.0.0` | `1 skill, 1 rule, 1 hook` | Automatically selects and chains grill-me, plan, multi-engine dispatch (direct/teamwork/swarm/run_workflow), and goal Stop-hook verification closure based on prior context and task complexity. |

### Skills (`skills/`)

| Name | Description |
| :--- | :--- |
| [`evolve`](skills/evolve/) | Zero-argument on-demand advisor for mature, stable projects: runs fast read-only internal project recon, checks relevant external tech and ecosystem advances online, and proposes 3-5 pragmatic, high-ROI evolution suggestions. Optional trailing words narrow the focus (e.g., performance, security, UX, dependencies, AI). |
| [`repo-hygiene`](skills/repo-hygiene/) | Three-layer cross-project repository hygiene guard and deep audit: fast diff pre-commit checks, Day-1 starter baselines, and one-command read-only scans for stale files, tracked artifacts, dead code, unused deps, and cross-file clones. |

<!-- catalog:end -->

---

## Quick Install & Uninstall

```bash
git clone git@github.com:rct-labs/agent-kit.git ~/Projects/agent-kit
cd ~/Projects/agent-kit

# Symlink all plugins to ~/.gemini/config/plugins/,
# and symlink all standalone skills to both ~/.agents/skills/ and ~/.gemini/config/skills/
./install.sh

# Preview actions without modifying the filesystem
./install.sh --dry-run

# Back up or replace existing non-symlink directories if needed
./install.sh --backup
./install.sh --force

# Remove symlinks managed by this repository
./install.sh --uninstall
```

Verify plugin discovery in Antigravity CLI:

```bash
agy plugin list
```

---

## Verification & Catalog Sync

```bash
# Auto-update the Catalog section above from plugin.json & SKILL.md metadata
python3 ./scripts/sync_readme.py

# Run all checks and unit tests (also checks README catalog sync)
./scripts/test_all.sh
```

The test runner verifies:
1. `README.md` catalog is synchronized (`sync_readme.py --check`).
2. Valid JSON syntax for every `plugins/*/plugin.json` and `plugins/*/hooks.json`.
3. Valid YAML frontmatter (`name` and `description`) in every `SKILL.md`.
4. Every `plugins/*/rules/AGENTS.md` stays strictly `< 2,500` bytes to protect the global rules context budget.
5. All root, plugin, and standalone skill unit tests (`scripts/test_*.py`, `plugins/*/scripts/test_*.py`, `skills/*/scripts/test_*.py`) pass.
6. `auto-flow` Stop hook (`goal_guard.py`) smoke test returns `{"decision": "allow"}`.

---

## Conventions for New Additions

See [AGENTS.md](AGENTS.md) for the short contributor checklist:

- **New Plugin**: Place under `plugins/<plugin-name>/` with `plugin.json` (and `hooks.json` if needed) at the plugin root, a compact `rules/AGENTS.md` (`< 2,500` bytes), and detailed instructions under `skills/<skill-name>/SKILL.md`.
- **New Standalone Skill**: Place under `skills/<skill-name>/` with `SKILL.md` and optional `scripts/` or `references/`.
- **Runtime State Isolation**: Store runtime/session state under `~/.local/state/<plugin-name>/` or temporary directories—never inside the Git working tree.
- **Sync & Verify**: Run `python3 ./scripts/sync_readme.py`, `./scripts/test_all.sh`, and `./install.sh` before committing.

---

## 中文说明

`agent-kit` 是面向 Antigravity 与多 Agent 研发工作流的统一 **Plugins + Skills Monorepo**（与专注 `.gate` 无人值守队列引擎的 `rct-labs/gated-flow` 职责互补）。后续新增的通用插件与独立技能统一沉淀在本仓，不再“一个插件建一个仓”。

- **自动目录同步**：新增 `plugins/<name>/` 或 `skills/<name>/` 后，无需手改本文件，直接运行 `python3 ./scripts/sync_readme.py` 即可根据 `plugin.json` 与 `SKILL.md` 自动刷新上方目录表（`./scripts/test_all.sh` 也会自动检查是否同步）。
- **多端一步安装**：运行 `./install.sh` 会将插件软链至 `~/.gemini/config/plugins/`，并将独立技能同时软链至 `~/.agents/skills/` 与 `~/.gemini/config/skills/`（同时覆盖 Antigravity CLI、Claude Code、Codex）。
- **新会话规范**：根目录已内置 [AGENTS.md](AGENTS.md)，任何新会话往本仓追加技能或插件时会自动遵循目录规范与校验流程。
