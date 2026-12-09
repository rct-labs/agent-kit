---
name: auto-flow
description: >-
  Automatically selects and chains the optimal engineering workflow combination
  (grill-me, plan, multi-engine dispatch via direct/teamwork/swarm/run_workflow,
  and goal Stop-hook closure) based on prior conversation context and task
  complexity. Use before non-trivial implementation, architecture/design,
  multi-file or cross-repo work, long-horizon verified delivery, or when the
  user invokes auto-flow, R1-R5, grill-me, plan-dispatch, swarm, or goal.
---

# Auto Flow — 自适应多阶段编排与自动分派协议

在任务动手前，综合**前文已经讨论过的上下文**、当前需求明确度与工程复杂度，自动判定最合适的流程组合并逐阶段无缝衔接执行（已完全吸收并替代原 `plan-dispatch` 技能）。

---

## 1. 四维正交路由开关（判定依据）

每次准备从“讨论”转入“实质工程任务”前，按以下 4 个正交开关独立判定：

| 开关 | 取值 | 开启（`on` / 特定引擎）条件 | 关闭（`off` / `direct`）条件 |
| :--- | :--- | :--- | :--- |
| **`grill`** | `on` \| `off` | 目标、使用场景、隔离边界、交互风格或“不做什么”仍有歧义；此前讨论未覆盖关键决策。 | **前文讨论已充分对齐**，或需求文档/接口契约/错误复现已完全明确。 |
| **`plan`** | `on` \| `off` | 涉及 ≥3 个文件、跨模块/契约/Schema 变更、架构与回滚风险，或需要并行无冲突切片。 | 单文件小修、1–2 步明确操作或纯问答/只读调研（若 `grill=off` 且 `plan=off` → **R0 静默直通**）。 |
| **`dispatch`** | `direct` \| `teamwork` \| `swarm` \| `run_workflow` | 按下方《编排引擎选型矩阵》从 4 种执行引擎中选择开销最小且吞吐最优的一项。 | — |
| **`goal`** | `on` \| `off` | 长程重构、多轮排错、过夜执行，或要求测试/构建/`agent-browser` UAT 全绿才可收工。 | 常规一次性交付，主控自检通过即可收口。 |

### 编排引擎选型矩阵（原 `plan-dispatch` 升级版）

| 适用场景特征 | 选用引擎 | 启动与协作模式 |
| :--- | :--- | :--- |
| **聚焦单模块、强串行耦合的中等任务** | **`direct`** | 单 Agent 直接执行并验证，避免多代理协调开销。 |
| **单仓多模块改造、前后端/测试紧耦合联调、或高风险切流发布** | **`teamwork`** | 使用 `invoke_subagent` 星型分工：主控协调 2–3 名专家子代理（架构/后端/前端/QA），严格锁定文件所有权，逐阶段合并并跑通门禁。 |
| **跨多仓独立并行（≥3 个仓库/独立工作区）、需跨仓对齐契约 / 平级交叉评审 / 看板追踪** | **`swarm`** | **显式授权条款**：当已批准的方案（或用户口令）指定 `swarm` 时，本技能正式授权调用 `swarm` 工具：为并发编辑 worker 分配 `workspace:"share"` 或 `"branch"`（只读调研与评审员保持默认 `inherit`），通过公告板对齐契约，并在 `kill` 前落地并验收全部成果。 |
| **同构大批量迁移、固定模板扇出、自动化巡检汇总** | **`run_workflow`** | 使用 `run_workflow`（`parallel` + `pipeline` + `phase`）代码化并发执行，通过结构化 JSON/表格聚合结果后再做主控抽检。 |

---

## 2. 六档标准组合（R0–R5）与自然组合

| 档位 | 流程链 | 典型适用场景 |
| :--- | :--- | :--- |
| **R0 直通** | *静默跳过（不启用流程）* | 纯聊天讨论、只读查代码、单文件小修、1–2 步明确操作。 |
| **R1 先聊再定** | `grill-me → plan → direct` | 需求模糊，但落点集中在单个模块，开多 Agent 反而浪费协调成本。 |
| **R2 方案+派发** | `plan → plan-dispatch` | 前文已把需求聊透，但工程量较大，需要拆出无冲突切片并行实施。 |
| **R3 标准全套** | `grill-me → plan → plan-dispatch` | 新功能或中大型改造，需求尚未收敛且适合多角色分工。 |
| **R4 群组协同** | `grill-me → plan → swarm` | 跨 ≥3 个仓库、需要多专家平级对话或交叉评审的复杂工程。 |
| **R5 死磕到底** | `grill-me → plan → plan-dispatch → goal` | 大重构、过夜攻坚、强门禁交付，必须全部确定性检查与验收通过才收工。 |

> 正交开关也允许自然组合（如 `plan → goal`、`plan → swarm`、`grill-me → plan → direct → goal`）。
> **用户覆盖优先级最高**：用户只要一句话即可随时覆写（例如“按 R4 跑”、“跳过 grill-me”、“加上 goal”、“取消 goal”、“不用流程直接改”），立即按用户指令调整并记录。

更多边界判定正反例见 [recipes.md](./references/recipes.md)。

---

## 3. 透明亮牌启动协议（方案 A）

当判定为 **R1–R5**（或自定义非 R0 组合）时：

1. 在回复最上方输出**精简 3 行路由卡片**（不要长篇大论解释协议）：
   ```text
   [Auto-Flow] 匹配组合：<档位与流程链，如 R2: plan → plan-dispatch (teamwork)>
   [判定依据] <结合前文讨论的一句话理由，说明为何保留或跳过 grill-me / goal>
   [调整口令] 如需改档，直接说“跳过 grill-me / 加上 goal / 按 R4 跑 / 直接改”即可
   ```
2. **立即进入第一个只读阶段**（`grill-me` 或 `plan`），不额外浪费一轮“确认要不要启动流程”的往返；在方案未获用户批准前**绝不修改任何业务代码**。
3. 当激活阶段数 `>= 3` 时，同步使用 `update_steps` 展示各阶段实时进度。

---

## 4. 分阶段无缝衔接协议

### Stage 1: `grill-me`（需求对齐，按需开启）
- **先读最小事实**：先快速查看目标仓 `AGENTS.md` / `CONTEXT.md` 及相关入口，避免问出代码里已有答案的问题。
- **高效收敛**：优先用 `ask_question` 一次提出 2–4 个关键选择题（推荐项放首位并标 `(Recommended)`），聚焦核心目标、使用边界、非目标与风险容忍度；通常 1–2 轮内收敛。
- **自动衔接**：需求一旦收敛，不再重复请示，直接自动转入 Stage 2 (`plan`)。

### Stage 2: `plan`（只读方案与切片）
- **必读约束**：读取目标仓 `AGENTS.md`、`CONTEXT.md` 以及宿主机已配置的模型路由策略（如有）；涉及前端/UI 时必读宿主机 UI 规范（如有）及根仓 `DESIGN.md`。
- **产出物**：给出清晰分期方案（中大型/多 Agent 任务落盘 `PLAN.md`），明确：
  - 选用的执行引擎（`direct` / `teamwork` / `swarm` / `run_workflow`）及理由；
  - 严格的**无冲突文件所有权切片**（共享契约/Schema 先行落盘）；
  - **确定性验收门禁**（单测 / 构建 / `agent-browser` UAT / 设计检查）；
  - 若开启 `goal`，提前写明 `goal_ctl.py arm` 的检查命令与人工证据项。
- **审批刹车**：在向用户呈报方案后暂停，待用户回复批准（或在 `enter_plan_mode` / 方案确认后）才进入执行阶段。

### Stage 3: `dispatch`（多引擎执行）
- **模型路由合规**：严格遵守宿主机与项目的模型路由分工策略（如有：设计座位不直接写生产/测试代码；编码委托给核准的编码座位或子代理/worker；跨模型数据包用英文，向用户汇报用中文）。
- **契约先行，碰撞为零**：并发 worker 严禁编辑同一文件；若共享文件必须改动，由主控串联或拆为前后阶段。
- **增量卫生自检（推荐）**：若已安装 `repo-hygiene`，收尾前可运行 `python3 ~/.agents/skills/repo-hygiene/scripts/run_deep_audit.py --repo <cwd> --mode diff --base HEAD --offline` 拦截死导入、超行文件与杂项残留。
- **如果启用 `goal`，动手前先挂钩子**：在开始写入任何代码前，先运行下方 `goal_ctl.py arm`（见 Stage 4）。

### Stage 4: `goal`（硬性验收闭环，Stop Hook 驱动）
1. **挂钩（Arm）**：
   ```bash
   python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py arm \
     --conversation-id "<当前 conversationId>" \
     --goal "<一句话目标>" \
     --cwd "<工作区路径>" \
     --check "<确定性命令，可重复>" \
     --criterion "<id>:<需实测证据的验收项，可重复>" \
     --max-continuations 6
   ```
   *(注：`--check` 与 `--criterion` 至少提供一项；`--check` 每次 `Stop` 时由钩子自动复跑，确保无回归。)*
2. **登记非命令行验收证据（Mark-Pass）**：
   对于 `agent-browser` 真实浏览器 UAT、视觉检查等不能用单条短命令自动跑完的 `--criterion`，完成实测并拿到真实输出后登记：
   ```bash
   python3 ~/.gemini/config/plugins/auto-flow/scripts/goal_ctl.py mark-pass \
     --conversation-id "<当前 conversationId>" \
     --id "<criterion id>" \
     --evidence "<实测命令/页面/网络与控制台无错摘要>"
   ```
3. **自动拦截与安全熔断**：
   - 未通过所有 `--check` 和 `--criterion` 前，若模型尝试停工，`Stop` 钩子 (`goal_guard.py`) 会自动拦截并给出具体失败原因与剩余次数，强制继续修复。
   - 若有后台子代理/后台命令仍在运行（`fullyIdle: false`），或遇到用户取消/错误/超预算/达到 `max_continuations` 上限，钩子会自动放行，避免死循环或阻塞唤醒。
4. **查看或主动取消**：用户叫停或不再需要闭环时执行 `status` / `cancel`。

---

## 5. 强制护栏（所有组合通用）

1. **先读上下文**：动手前读 `AGENTS.md`、`CONTEXT.md` 及宿主机模型路由策略；UI 改动遵守宿主机前端 UI 规范与根仓 `DESIGN.md`。
2. **门禁不过不收口**：汇报“已完成”前必须有真实跑过的命令与结果摘要（禁造假、禁跳过断言）。
3. **安全红线**：未经用户显式授权，绝不运行 `git push`，绝不触动受保护运行端口与生产数据库；绝不篡改或绕过门禁检查。
