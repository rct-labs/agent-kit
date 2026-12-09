# Auto Flow Plugin

`auto-flow` evaluates prior conversation context and task characteristics before code execution, automatically selecting and chaining the optimal engineering workflow across requirements alignment (`grill-me`), architecture slicing (`plan`), multi-engine orchestration (`direct` / `teamwork` / `swarm` / `run_workflow`), and hard verification closure (`goal` Stop Hook).

## Standard Recipes (R0–R5)

| Recipe | Flow Chain | Typical Trigger |
| :--- | :--- | :--- |
| **R0** | *Silent skip* | Pure Q&A, code reading, single-file typo fix, or 1–2 clear steps (no banner emitted) |
| **R1** | `grill-me → plan → direct` | Ambiguous scope concentrated in a single module where multi-agent overhead hurts |
| **R2** | `plan → plan-dispatch` | Requirements already settled in prior discussion, needing conflict-free parallel slicing |
| **R3** | `grill-me → plan → plan-dispatch` | New feature or medium/large change with unsettled scope and multi-role execution |
| **R4** | `grill-me → plan → swarm` | ≥3 independent repos/workstreams, cross-repo contract alignment, or peer cross-review |
| **R5** | `grill-me → plan → plan-dispatch → goal` | Large refactor, overnight delivery, or strict test/build/UAT gate closure |

> The 4 routing dimensions (`grill`, `plan`, `dispatch`, `goal`) are orthogonal, so custom combinations like `plan → goal` or `plan → swarm` are also supported naturally.

## Manual Override Phrases

You can override the router at any time in plain English or Chinese:

- `"Use R4"` / `"按 R4 跑"` / `"直接走 R5"`
- `"Skip grill-me"` / `"跳过 grill-me"`
- `"Add goal"` / `"加上 goal"` / `"Cancel goal"` / `"取消 goal"`
- `"No workflow, edit directly"` / `"不用流程直接改"`

## Plugin Toggle

```bash
agy plugin list
agy plugin disable auto-flow
agy plugin enable auto-flow
```

## `goal_ctl.py` Usage

When `goal` is active, arm verification gates before writing code; `goal_guard.py` (`Stop` hook) re-runs deterministic checks and blocks premature stops until all checks and criteria pass (or safety caps / explicit cancel apply):

```bash
# Arm goal verification (--check and/or --criterion required)
python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py arm \
  --conversation-id "<cid>" \
  --goal "Complete refactor and pass unit tests + browser UAT" \
  --cwd "/path/to/repo" \
  --check "pytest -q" \
  --criterion "uat:Verify login and core CRUD flows in agent-browser"

# Record evidence for interactive/browser criteria
python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py mark-pass \
  --conversation-id "<cid>" \
  --id "uat" \
  --evidence "Verified login/create/delete flows with zero console/network errors"

# Inspect status or cancel the guard
python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py status --conversation-id "<cid>"
python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py cancel --conversation-id "<cid>"
```

---

## 中文说明

`auto-flow` 根据前文已经对齐的上下文与当前任务特征，在动手前自动选择并无缝串联最佳工作流组合（已吸收合并原 `plan-dispatch` 选型矩阵）：

- **四维正交判定**：`grill`（需求是否已聊透）× `plan`（是否涉及 ≥3 文件/契约/风险）× `dispatch`（`direct` / `teamwork` / `swarm` / `run_workflow`）× `goal`（是否启用 Stop-Hook 不绿不停闭环）。
- **透明启动（方案 A）**：纯问答与小修自动 **R0 静默直通**；进入 R1–R5 时在开头输出 3 行路由卡片并直接进入只读首阶段，方案未获批准前不改任何业务代码。
- **随时口令覆盖**：支持“按 R4 跑”、“跳过 grill-me”、“加上 goal”、“取消 goal”、“不用流程直接改”，也支持用 `agy plugin enable/disable auto-flow` 随时开关。
