# Auto Flow 路由判定参考案例与反例

## 1. 典型场景路由对照

| 用户输入 + 前文背景 | 四维开关判定 | 最终选择 | 判定理由 |
| :--- | :--- | :--- | :--- |
| “`goal_guard.py` 为什么超时了？帮我看看” | `grill=off`, `plan=off`, `direct`, `goal=off` | **R0 静默直通** | 纯代码排查/问答，不启用重流程、不刷屏。 |
| “把 `README.md` 里的错别字改一下” | `grill=off`, `plan=off`, `direct`, `goal=off` | **R0 静默直通** | 单文件 1 步明确修改，直接修改即可。 |
| “我想给后台加个数据导出功能，你看着做吧”（此前未讨论细节） | `grill=on`, `plan=on`, `direct` 或 `teamwork`, `goal=off` | **R1**（仅单模块）或 **R3**（前后端+导出测试） | 导出格式、权限、同步/异步未定，先用 `grill-me` 收敛，再出方案。 |
| 前文刚花 5 轮把导入导出接口、字段、异常码全部讨论定稿，用户说“可以，按刚才聊的开始做吧” | `grill=off`, `plan=on`, `teamwork`, `goal=off` | **R2** (`plan → plan-dispatch`) | **关键**：前文已聊透需求，自动跳过 `grill-me` 避免重复提问；直接进入 `plan` 切片并按 `teamwork` 联调。 |
| “把 `cms`、`api-gateway`、`worker` 三个独立仓库的认证协议统一切到 OAuth2，并互相做契约评审” | `grill=on/off`, `plan=on`, `swarm`, `goal=on/off` | **R4**（或 `R4+goal`） | 涉及 ≥3 个独立仓库且需要跨仓契约对齐与平级交叉评审，优先用 `swarm`。 |
| “把所有 40 个旧组件按同一模板迁移到新 Token 并汇总迁移报告” | `grill=off`, `plan=on`, `run_workflow`, `goal=off` | **R2 (`run_workflow`)** | 同构大批量扇出任务，使用 `run_workflow` Python 管道最省 token 且确定性最高。 |
| “今晚把整套重构做完，跑通全部 pytest、前端构建和 agent-browser 真实回归，不绿别停” | `grill=off/on`, `plan=on`, `teamwork`, `goal=on` | **R5** | 明确要求长程强门禁闭环，必须挂载 `goal_ctl.py arm` 让 `Stop` 钩子兜底。 |

---

## 2. 边界决断规则（Tie-Breakers）

1. **`direct` vs `teamwork`**：
   - 改动虽跨 3–4 个文件，但属于同一调用链且必须线性试错（改一步测一步），选 **`direct`**，不要硬拆子代理制造交接损耗。
   - 前后端分离、后端+测试、或涉及独立职责边界且可并行写代码的，选 **`teamwork`**。
2. **`teamwork` vs `swarm`**：
   - 单仓内 2–3 个模块协作 → **`teamwork`**（主控星型调度，上下文最干净）。
   - ≥3 个独立仓库、或需要多个平级角色在公告板公开互相质疑/评审 → **`swarm`**。
3. **何时开启 `goal`**：
   - 仅当存在**明确可检验的退出条件**（测试套件、构建命令、可验证 UAT 清单）且存在多轮修复风险时才开启 `goal`。
   - **禁止**对纯讨论、纯调研或无法验证的开放式写作开启 `goal`。

---

## 3. 常见反例（禁止这样做）

- **反例 1（过度流程化）**：用户只要求修一行 typo 或查一个函数，却打印 3 行路由卡片并建 `PLAN.md`。→ 必须走 **R0 静默直通**。
- **反例 2（无视前文重复盘问）**：用户刚才已经把需求边界全部确认完，进入执行时又用 `grill-me` 把同样的选择题再问一遍。→ 必须识别前文已对齐并跳过 `grill-me`。
- **反例 3（先改后计划）**：判定为 R2/R3/R5 后，还没让用户确认 `plan` 就直接改业务代码。→ 方案未批准前严禁写代码。
- **反例 4（空门禁开 `goal`）**：没有任何 `--check` 或 `--criterion` 就试图挂 `goal`（`goal_ctl.py` 也会拒绝）。
