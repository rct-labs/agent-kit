# agent-kit

面向 Antigravity 与多 Agent 研发工作流的统一 **Plugins + Skills Monorepo**（与专注 `.gate` 无人值守队列引擎的 `rct-labs/gated-flow` 职责互补）。

所有新开发的通用插件与独立技能集中维护在同一个仓库，不再“一个插件建一个仓”，支持一条命令安装、跨机同步与统一测试。

---

## 目录清单

### Plugins（`plugins/`）

| 名称 | 版本 | 组件 | 说明 |
| :--- | :--- | :--- | :--- |
| [`auto-flow`](plugins/auto-flow/) | `1.0.0` | `1 skill, 1 rule, 1 hook` | 根据前文讨论与任务特征，自动选择并串联 `grill-me`、`plan`、多引擎编排（`direct` / `teamwork` / `swarm` / `run_workflow`）与 `goal` Stop-Hook 验收闭环。 |

### Skills（`skills/`）

*预留给后续新增的通用独立 Skills。*

---

## 快速安装与卸载

```bash
git clone git@github-rctlabs:rct-labs/agent-kit.git ~/Projects/agent-kit
cd ~/Projects/agent-kit

# 安装全部插件到 ~/.gemini/config/plugins/ 及技能到 ~/.agents/skills/（软链方式）
./install.sh

# 仅预览变更不实际写入
./install.sh --dry-run

# 若目标位置已有非软链实体目录，可选备份后替换或强制替换
./install.sh --backup
./install.sh --force

# 卸载本仓创建的软链
./install.sh --uninstall
```

安装后可通过 Antigravity CLI 确认插件加载：

```bash
agy plugin list
```

---

## 统一测试与校验

```bash
./scripts/test_all.sh
```

脚本会自动校验：
1. 所有 `plugins/*/plugin.json` 与 `plugins/*/hooks.json` 语法合法；
2. 所有 `SKILL.md` 具备有效的 YAML frontmatter（`name` / `description`）；
3. 所有 `plugins/*/rules/AGENTS.md` 严格小于 `2,500` 字节（保护全局 rules 上下文预算）；
4. 所有插件 `scripts/test_*.py` 单元测试全部通过；
5. `auto-flow` Stop Hook (`goal_guard.py`) 冒烟返回合法的 `{"decision": "allow"}`。

---

## 新增插件或技能约定

- **新增插件**：放到 `plugins/<plugin-name>/`，根目录必须包含 `plugin.json`（如有生命周期钩子，`hooks.json` 也必须放在插件根目录）；常驻规则合并到 `rules/AGENTS.md`（建议 `< 2,500` 字节），详细步骤放在 `skills/<skill-name>/SKILL.md`。
- **新增独立技能**：放到 `skills/<skill-name>/`，包含 `SKILL.md` 与可选的 `scripts/`、`references/`。
- **运行态隔离**：插件运行产生的临时状态请写入 `~/.local/state/<plugin-name>/` 或临时目录，不要写入仓库目录。
