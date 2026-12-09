# Auto Flow 智能流程编排插件

`auto-flow` 根据前文已经对齐的上下文与当前任务特征，在动手前自动选择并无缝串联最佳工作流组合，覆盖需求澄清（`grill-me`）、方案切片（`plan`）、多引擎执行（`direct` / `teamwork` / `swarm` / `run_workflow`）与硬性验收闭环（`goal` Stop Hook）。

## 6 档标准组合（R0–R5）

| 档位 | 串联组合 | 典型触发条件 |
| :--- | :--- | :--- |
| **R0** | *静默直通* | 纯问答、代码阅读、单文件小修或 1–2 步明确操作（不输出流程卡片） |
| **R1** | `grill-me → plan → direct` | 需求未收敛，但改动集中在单个模块，单兵执行即可 |
| **R2** | `plan → plan-dispatch` | 需求已在前文聊透，工程量较大，适合拆出无冲突切片并行实施 |
| **R3** | `grill-me → plan → plan-dispatch` | 新功能或中大型改造，需求未完全收敛且适合多角色协同 |
| **R4** | `grill-me → plan → swarm` | 跨 ≥3 个独立仓库/模块、需要跨仓对齐契约或平级交叉评审 |
| **R5** | `grill-me → plan → plan-dispatch → goal` | 大重构、过夜攻坚或强门禁交付，必须全部测试与验收通过才收工 |

> 4 个维度开关相互正交，也可自然组合出 `plan → goal`、`plan → swarm` 等自定义路径。

## 常用口令覆盖

随时可用一句话直接指定或调整当前任务的流程：

- `按 R4 跑` / `直接走 R5`
- `跳过 grill-me`
- `加上 goal` / `取消 goal`
- `不用流程直接改`

## 插件开关管理

```bash
agy plugin list
agy plugin disable auto-flow
agy plugin enable auto-flow
```

## `goal_ctl.py` 验收守卫用法

当启用 `goal` 阶段时，编排器在写代码前挂载验收门槛；`Stop` 钩子会在尝试停工时自动执行检查并拦截未通过项：

```bash
# 挂载目标与检查项（--check 与 --criterion 至少提供一项）
python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py arm \
  --conversation-id "<cid>" \
  --goal "完成核心重构并通过全量测试与 UI 验收" \
  --cwd "/path/to/repo" \
  --check "pytest -q" \
  --criterion "uat:agent-browser 登录与主流程交互全绿"

# 人工/交互式检查通过后登记证据
python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py mark-pass \
  --conversation-id "<cid>" \
  --id "uat" \
  --evidence "agent-browser 实测登录/创建/删除流程无报错"

# 查看状态或手动取消拦截
python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py status --conversation-id "<cid>"
python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py cancel --conversation-id "<cid>"
```
