# agent-kit

A unified **Plugins + Skills Monorepo** for Antigravity and multi-agent engineering workflows (designed to complement [`rct-labs/gated-flow`](https://github.com/rct-labs/gated-flow), which focuses on `.gate` unattended queue execution).

All new general-purpose plugins and standalone skills live in this single repository—one repo, one installer, one test suite, and zero per-plugin repo sprawl.

---

## Catalog

### Plugins (`plugins/`)

| Name | Version | Components | Description |
| :--- | :--- | :--- | :--- |
| [`auto-flow`](plugins/auto-flow/) | `1.0.0` | `1 skill, 1 rule, 1 hook` | Automatically selects and chains `grill-me`, `plan`, multi-engine dispatch (`direct` / `teamwork` / `swarm` / `run_workflow`), and `goal` Stop-hook verification closure based on prior conversation context and task complexity. |

### Skills (`skills/`)

*Reserved for future standalone cross-project skills.*

---

## Quick Install & Uninstall

```bash
git clone git@github.com:rct-labs/agent-kit.git ~/Projects/agent-kit
cd ~/Projects/agent-kit

# Symlink all plugins to ~/.gemini/config/plugins/ and skills to ~/.agents/skills/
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

## Verification & Tests

```bash
./scripts/test_all.sh
```

The test runner verifies:
1. Valid JSON syntax for every `plugins/*/plugin.json` and `plugins/*/hooks.json`.
2. Valid YAML frontmatter (`name` and `description`) in every `SKILL.md`.
3. Every `plugins/*/rules/AGENTS.md` stays strictly `< 2,500` bytes to protect the global rules context budget.
4. All plugin unit tests (`plugins/*/scripts/test_*.py`) pass.
5. `auto-flow` Stop hook (`goal_guard.py`) smoke test returns `{"decision": "allow"}`.

---

## Conventions for New Additions

- **New Plugin**: Place under `plugins/<plugin-name>/` with `plugin.json` (and `hooks.json` if needed) at the plugin root, a compact `rules/AGENTS.md` (`< 2,500` bytes), and detailed instructions under `skills/<skill-name>/SKILL.md`.
- **New Standalone Skill**: Place under `skills/<skill-name>/` with `SKILL.md` and optional `scripts/` or `references/`.
- **Runtime State Isolation**: Store runtime/session state under `~/.local/state/<plugin-name>/` or temporary directories—never inside the Git working tree.

---

## 中文说明

`agent-kit` 是面向 Antigravity 与多 Agent 研发工作流的统一 **Plugins + Skills Monorepo**（与专注 `.gate` 无人值守队列引擎的 `rct-labs/gated-flow` 职责互补）。后续新增的通用插件与独立技能统一沉淀在本仓，不再“一个插件建一个仓”。

- **当前收录**：[`plugins/auto-flow`](plugins/auto-flow/)（`v1.0.0`，包含 `1 skill, 1 rule, 1 hook`），可根据前文已对齐的讨论与任务复杂度，自动选择并串联 `grill-me`、`plan`、多引擎执行与 `goal` Stop-Hook 验收闭环。
- **一键安装与校验**：运行 `./install.sh` 创建软链（支持 `--dry-run` / `--uninstall` / `--backup` / `--force`），运行 `./scripts/test_all.sh` 跑通全部格式校验、规则体积检查与单元测试，运行 `agy plugin list` 确认插件加载状态。
