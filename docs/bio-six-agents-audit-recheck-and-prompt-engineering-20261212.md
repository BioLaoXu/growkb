# 六角色智能体：验收复核勘误、编排状态机与提示词工程化整改总规范（v2.1 权威定稿 · 2026-12-12）

> **文档定位（全系统施工唯一导航 · v2.1）**：本 v2.1 文档已**正式取代并整合** [bio-six-agents-acceptance-audit-20261212.md](file:///data/Agent/xufa/workspace/docs/bio-six-agents-acceptance-audit-20261212.md)（v1 验收初稿），并已**并入熔断器 Fuse v3 底层升级规范**（详述见 [harness-fuse-mechanism-20261211.md](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md) §6）及与 EAL v2 路线（[eal-v2-audit-remediation-and-upgrade-plan-20261212.md](file:///data/Agent/xufa/workspace/docs/eal-v2-audit-remediation-and-upgrade-plan-20261212.md)）联合排定的 **Stage 0 → Stage 5 总修复路线图（Part VI）**。审核与施工 Agent 照本文档 Part VI 分阶段施工与复验即可。
> **角色与基准**：总设计师 & 项目验收官基于权威蓝图 [bio-six-agents-master-blueprint-20261211.md](file:///data/Agent/xufa/workspace/docs/bio-six-agents-master-blueprint-20261211.md)（v1.1）、仓库 `HEAD 9025b67`（含工作树未提交手改）、[/data/InHousePackages/reporter](file:///data/InHousePackages/reporter/README.md) 与沙箱实测输出，合并用户四项最终拍板决议撰写。

---

## 用户四项拍板决议（Locked Decisions · 2026-12-12）

1. **多组学口径与模板源头锁定（`bio-planner` / `_partials`）**：确认 [bio-planner.md](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-planner.md) 中“NGS多组学通用科学不变量”属于误改，立即**回滚恢复为通用多组学定位**，并将核心不变量收拢至单一事实源 `.ws/templates/agents/_partials/invariants.md`（原 6 条 + 新增 4 条生信同行评审不变量），同时在 [ws_agents_sync.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_agents_sync.py) 启用手改保护（检测到成品 `.md` 被手改且未加 `--force` 时拒绝静默覆盖）。
2. **`SYS-G13` 大纲人审门禁双轨机制（默认选项 B + 可选严格选项 A）**：用户明确常规任务走终端 TTY 命令过于繁琐，拍板确定：
   - **默认模式（Option B · 主控对话确认代记）**：`bio-reporter` 输出 `delivery_outline.yaml`（`approved: false`）后结束本次子代理并返回 `status: needs_user`；主控在对话中向用户展示大纲摘要，待用户明确拍板后，主控执行 `python3 .ws/bin/ws_flow.py approve-outline --task-dir <dir> --by user_chat --note "<用户确认摘录>"`，写入 `approved: true` 并将 SHA-256、时间与确认摘录追加入 `.ws_state/flow_audit.jsonl`。`wip` 期 [ws_meta_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py) **不拦截** `delivery_outline.yaml`（仅在 `status: done|delivered` 后锁定只读）。
   - **严格模式（Option A · 按需启用）**：当任务契约 [contract.yaml](file:///data/Agent/xufa/workspace/.ws/templates/contract.yaml.tmpl) 显式声明 `strict_outline_approval: true`（例如重点正式对外客户交付）时，`ws_flow.py approve-outline --by user_chat` 拒绝放行，要求必须经 ControlTower 看板点击 `POST /api/approve-outline`（`--by board`）或用户在终端执行 `ws_gate.py approve-outline --task-dir <dir>`（交互式 TTY 且拒绝 `CODEBUDDY_SESSION_ID`，`--by user_tty`）。
3. **引入确定性编排状态机 `ws_flow.py`**：批准新增 `.ws/bin/ws_flow.py` + `.ws/flow/bio_pipeline.yaml` + `.ws/schemas/*.schema.json` 与常驻规则 3 行入口，彻底消除主控 Agent 靠猜测 `description` 调度六角色的断点（`NEW-01`）。
4. **熔断计数器底层升级为 Fuse v3（三类失控分治）**：废止“会话终身累计 50/120 次直接物理硬锁”的旧模型，升级为 **Fuse v3**（详述见 [harness-fuse-mechanism-20261211.md](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md) §6）：① **预算失控**改用单轮滑动预算（`turn_max_tool_calls: 40`，预警 `30` 走 `additionalContext`），达标仅触发 **Turn Pause**（不写硬锁，用户下轮回复由 `prompt_guard.py` 自动恢复，配合 `session_warn_tool_calls: 200` `/compact` 软提示）；② **不收敛失控**保留 Level 1 → Level 2 Hard Halt，引入 **Progress-Aware 进展衰减**（真实脚本成功 / 状态机推进 / 换轮时将未硬锁 `trip_count` 归零）与幂等 `loop_events.jsonl`；③ **环境致命失控**维持 Fast-Fail 首次即硬锁；④ 四表合一收编为 `$WS_TMP_ROOT/ws_fuse_<sid>.json`（`fcntl.flock` 加锁）并输出标准 `reason_type` 供 `ws_meta.py seal`（EAL 归因）与看板精准消费。

---

## Part I · 验收复核与勘误总表（已合并定稿）

### 1.1 总体验收裁决

**维持 `CONDITIONAL REJECT`（有条件退回整改）**。主干架构（六角色工具白名单、`bio-reporter` 无 `Bash` 隔离、[ws_delivery_build.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py) 的 `results/` SHA-256 不变校对、[ws_report.sh](file:///data/Agent/xufa/workspace/.ws/bin/ws_report.sh) 单入口转发、[/data/InHousePackages/reporter/R/spec.R](file:///data/InHousePackages/reporter/R/spec.R#L371-L469) 7 项原语、P2 [ws_script_snapshot.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_script_snapshot.py) 与看板红标解锁框架）已成形，但必须依次完成 **Batch 0（实机探针）→ Batch 1（P0 阻断与编排骨架）→ Batch 2（P1 免疫、交付闭环与提示词重构）→ Batch 3（P2 看板与评测回归）** 后复验。

### 1.2 原 v1 验收报告的 4 项关键勘误（施工务必以本表为准）

| 原条目 | 原报告表述 | 复核实证与修正决定 |
|---|---|---|
| **`ACC-P0-03` 定级过度** | 声称无法阻止套词/绝对路径泄漏进客户包 | [ws_pack.sh#L103-L108](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L103-L108) 在打包前会对已生成的 `delivery/report.html` 重跑 [ws_report_lint.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_report_lint.py)（含 C1 绝对路径、C3 Emoji、C4 套词），因此不良措辞最晚会在打包阶段被拦截，不会直接漏入压缩包。<br>→ **拆分**：仅「二次装配不清理已删旧文件」保留为 **P0**（`FIX-P0-03`，否则旧文件会直接打入客户包且 lint 不查）；渲染后复检、扫描 `report_spec.yaml`、幻觉相对路径闭包、`explain_inline` 默认告警统一归入 **P1**（`FIX-P1-01`）。 |
| **`ACC-P0-04` 中 `R-04` 根因写错** | 归因于“前序测试残留污染 `anonymous`” | 实查 [test_harness_v36.py#L118-L135](file:///data/Agent/xufa/workspace/.ws/tests/test_harness_v36.py#L118-L135)：`cases_block` 连续发送 5 个应拦截请求且全未传 `session_id`，全部落入 `anonymous`——第 1~3 次由 `ws_meta_guard` 拦下并触发 `pretool_max_consecutive_blocks=3` 写入会话熔断锁；**第 4、5 次（`R-04a`、`R-04b`）是被熔断锁拦而非被 `meta_guard` 拦（2 个假阳性 PASS！）**；随后的 `R-04d`/`R-04e` 放行用例也被同一把锁误杀（`rc=2` FAIL）。<br>→ **修正**（`FIX-P0-04`）：每个用例传独立 `session_id` + 隔离 `WS_TMP_ROOT`，且在断言中检查 JSON `reason` 避免假阳性。 |
| **`ACC-P1-02` 冗余建议撤回** | 建议步数仅统计写类工具，过滤 `Read/Grep` | 实查 [.codebuddy/settings.json#L41](file:///data/Agent/xufa/workspace/.codebuddy/settings.json#L41) 与 [#L53](file:///data/Agent/xufa/workspace/.codebuddy/settings.json#L53)：`PreToolUse` 与 `PostToolUse` 的 `matcher` 均为 `Write\|Edit\|Bash\|execute_command\|write_to_file\|replace_in_file`，`Read/Grep` 本身不触发钩子！该多余建议撤回；同时需修正 [harness-fuse-mechanism-20261211.md#L53](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md#L53) 中“Read/Grep 也消耗额度”的过时备注（并保留「合并 `ws_toolcalls_` 与 `ws_loop_state.tool_calls` 双重计数」）。 |
| **`ACC-P1-03` R 依赖解析降级** | `DESCRIPTION` 带版本约束会导致 R 崩溃 | 实查 [ws_delivery_build.py#L173-L174](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L173-L174)：该循环包裹在 `try(..., silent=TRUE)` 内，遇到 `pkg (>= x.y)` 只会静默跳过预加载而非崩溃 → 降为 **P2**（`FIX-P2-04`）。同时核实 [/data/InHousePackages/reporter/README.md#L79](file:///data/InHousePackages/reporter/README.md#L79) 确有 `R CMD INSTALL --library=/data/InHousePackages/reporter/library` 官方私有库路径，因此补全 `.libPaths()` 仍保留在 **P1**（`FIX-P1-04`）。 |

*(注：原 `ACC-P1-07` `ws_pack.sh` dotfiles 预防项亦合理调降为 **P2** `FIX-P2-03`。)*

### 1.3 原 v1 验收漏掉的 3 项新增关键问题

| 编号 | 级别 | 问题与实证 | 归口处置 |
|---|---|---|---|
| **`NEW-01`** | **P0** | **主控常驻规则缺失六角色编排链路**：全局检索 [.codebuddy/rules/](file:///data/Agent/xufa/workspace/.codebuddy/rules/workspace-convention.md) 4 份规则文件，没有任何一处提及 `bio-scout`/`bio-planner`/`bio-executor`/`bio-executor-pro`/`bio-reporter`；[workspace-ops-reference.md#L54](file:///data/Agent/xufa/workspace/docs/workspace-ops-reference.md#L54) 也仅在收尾提到 `bio-reviewer`。六角色依赖主控从 6 条 `description` 盲猜顺序，Mid-Work Gate 转模式 B 与报告 Critique 均无确定性触发链。 | **Part II + `FIX-P0-05`** |
| **`NEW-02`** | **P1（需 Batch 0 先验）** | **会话级熔断锁可能连坐主控与 `bio-executor-pro`**：`ws_executor_halted_<sid>.json` 以 `session_id` 为键；若实机上 CodeBuddy 子代理 Hook 的 `stdin` 复用父会话 `session_id`，则 `bio-executor` 熔断后主控与 `bio-executor-pro` 在同会话的 `Write/Edit/Bash` 将一并被第 0 道拦死（[熔断备忘 §2](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md#L47) 已记录“连 `reset` 都被拦”），使蓝图 3.2“主控自动升档派 `pro`”不可达。 | **Batch 0 实机探测** |
| **`NEW-03`** | **P2（并入 `ws_flow`）** | **空转 `checkpoint.json` 指令**：`bio-executor` / `bio-executor-pro` 模板要求维护 `.ws_state/checkpoint.json`，全仓检索除模板本身外零脚本写入或读取该文件。 | **由 `ws_flow.py checkpoint` 接管生成** |

---

## Part II · 新增核心架构：确定性编排状态机 `ws_flow.py`

> **设计原则**：流程状态机写在 YAML 与确定性脚本里，科学判断留给模型；纯标准库 + PyYAML 实现，零外部框架依赖，100% 适配现有 CodeBuddy 5.0 子代理与 Hook 体制。  
> **适用边界**：`L0` 问答/只读继续免建卡跳过；`L1 engineering` 默认走轻流程（`engineering_lite` 或沿用既有 `ws_gate.py --skip-review`）；**`L2 bioinfo`（探索/复杂多组学/报告交付）强制接入 `bio_pipeline` 状态机**。

### 2.1 状态表定义：`.ws/flow/bio_pipeline.yaml`

```yaml
schema_version: 1
flow: bio_pipeline
max_rework_rounds: 1        # bio-executor 冷审打回自修上限，超限自动升档 pro
max_pro_rounds: 1           # bio-executor-pro 接管上限，超限交人决策
max_critic_rounds: 2        # SYS-G13 模式 B Critic 硬上限

states:
  init:
    next: scout

  scout:
    type: agent
    agent: bio-scout
    pre_hook: "python3 .ws/bin/ws_probe.py --task-dir {task_dir}"
    output: ".ws_state/out/bio-scout.json"
    schema: ".ws/schemas/bio-scout.schema.json"
    next: plan_a

  plan_a:
    type: agent
    agent: bio-planner
    mode: A
    inputs: [".ws_state/out/bio-scout.json", ".ws_state/eal_advice.md"]
    output: ".ws_state/out/bio-planner.json"
    schema: ".ws/schemas/bio-planner.schema.json"
    next: await_contract_approve

  await_contract_approve:
    type: human_or_preapprove
    check: "ws_gate.py check_contract"
    next: execute_stats

  execute_stats:
    type: agent
    agent: bio-executor
    mode: stats
    output: ".ws_state/out/bio-executor.json"
    schema: ".ws/schemas/bio-executor.schema.json"
    on:
      done: midwork_check
      needs_planner: diagnose_b
      blocked: escalate_pro
      needs_user: await_user_decision

  midwork_check:
    type: script
    cmd: "python3 .ws/bin/ws_flow.py check-health --task-dir {task_dir}"
    on:
      ok: execute_plots
      anomaly: diagnose_b

  diagnose_b:
    type: agent
    agent: bio-planner
    mode: B
    inputs: [".ws_state/out/bio-executor.json", "results/data_health.json"]
    output: ".ws_state/out/bio-planner.json"
    schema: ".ws/schemas/bio-planner.schema.json"
    next: await_user_decision

  execute_plots:
    type: agent
    agent: bio-executor
    mode: plots
    output: ".ws_state/out/bio-executor.json"
    schema: ".ws/schemas/bio-executor.schema.json"
    on:
      done: review_a          # mode=locked_skill 且无异常时可按 contract 路由跳过至 report_outline
      needs_planner: diagnose_b
      blocked: escalate_pro
      needs_user: await_user_decision

  review_a:
    type: agent
    agent: bio-reviewer
    mode: A
    pre_hook: "python3 .ws/bin/ws_contact_sheet.py --task-dir {task_dir}"
    output: ".ws_state/out/bio-reviewer.json"
    schema: ".ws/schemas/bio-reviewer.schema.json"
    post_hook: "python3 .ws/bin/ws_gate.py record-review --task-dir {task_dir} --verdict-json @{output}"
    on:
      pass: report_outline    # 若 scientific_critique 提示严重混杂/弱结论，可可选走 debrief_b
      block: rework

  debrief_b:                  # 触点 B · 结题科学复盘（按需进入）
    type: agent
    agent: bio-planner
    mode: B
    inputs: [".ws_state/REVIEW_VERDICT.json", "results/data_health.json"]
    output: ".ws_state/out/bio-planner.json"
    schema: ".ws/schemas/bio-planner.schema.json"
    next: report_outline

  rework:
    type: agent
    agent: bio-executor
    mode: rework
    max_rounds_key: max_rework_rounds
    output: ".ws_state/out/bio-executor.json"
    schema: ".ws/schemas/bio-executor.schema.json"
    on:
      done: review_a
      blocked: escalate_pro
      needs_planner: diagnose_b
    on_max_rounds: escalate_pro

  escalate_pro:
    type: agent
    agent: bio-executor-pro
    mode: rescue
    max_rounds_key: max_pro_rounds
    output: ".ws_state/out/bio-executor.json"
    schema: ".ws/schemas/bio-executor.schema.json"
    on:
      done: review_a
      needs_planner: diagnose_b
      blocked: await_user_decision
    on_max_rounds: await_user_decision

  report_outline:             # >=3 板块或正式交付先出大纲；单板块微报告可直接跳 report_draft
    type: agent
    agent: bio-reporter
    mode: outline
    output: ".ws_state/out/bio-reporter.json"
    schema: ".ws/schemas/bio-reporter.schema.json"
    on:
      needs_user: await_outline_approve
      done: report_draft

  await_outline_approve:      # SYS-G13：Option B 默认由主控对话确认 + approve-outline；strict=true 走 Option A
    type: outline_gate
    next: report_draft

  report_draft:
    type: agent
    agent: bio-reporter
    mode: draft
    output: ".ws_state/out/bio-reporter.json"
    schema: ".ws/schemas/bio-reporter.schema.json"
    next: delivery_build

  delivery_build:
    type: script
    cmd: "python3 .ws/bin/ws_delivery_build.py --task-dir {task_dir}"
    on:
      ok: critic_b            # 正式客户交付触发 critic_b；内部轻量报告可直接 final_gate
      fail: report_draft

  critic_b:
    type: agent
    agent: bio-reviewer
    mode: B
    max_rounds_key: max_critic_rounds
    output: ".ws_state/out/bio-reviewer-critic.json"
    schema: ".ws/schemas/bio-reviewer.schema.json"
    on:
      approved: final_gate
      revise: report_draft
    on_max_rounds: await_user_decision

  final_gate:
    type: script
    cmd: "python3 .ws/bin/ws_gate.py --task-dir {task_dir}"
    next: pack_and_seal

  pack_and_seal:
    type: script
    cmd: "bash .ws/bin/ws_pack.sh -T {task_rel} && python3 .ws/bin/ws_meta.py seal {task_dir}"
    next: done

  await_user_decision:
    type: human
```

*(同时提供精简 `.ws/flow/engineering_lite.yaml` 仅含 `plan_a → await_contract_approve → execute_stats → final_gate → done`，供 `L1` 工程卡可选复用。)*

### 2.2 `.ws/bin/ws_flow.py` CLI 契约

1. **`init --task-dir <d> [--flow bio_pipeline|engineering_lite]`**：初始化 `.ws_state/flow.json`（含 `flow`、`state`、`round_counts`、`history`）与 `.ws_state/checkpoint.json` 骨架；幂等不覆写进行中状态（加 `--reset` 除外）。
2. **`next --task-dir <d>`**：读取 `flow.json` 与 `contract.yaml`（自动判断 `mode: locked_skill` / `strict_outline_approval`），输出确定性 JSON 指令给主控，包含：`state`、`action`（`delegate|run_script|ask_user|wait_tty|done`）、`agent`、`mode`、`round`、`brief_header`（如 `"TASK_DIR=... MODE=A ROUND=1"`）、`pre_hook`（如自动运行 `ws_probe.py` / `ws_contact_sheet.py`）、`expected_output_path`、`schema_path` 与 `human_action`。
3. **`advance --task-dir <d> [--out <path>] [--outcome <key>]`**：
   - 若当前态属于 `agent`，加载 `out`（缺省读态配置的 `output` 路径），用内置**零外部依赖 JSON Schema 校验器**校验必填键、枚举与类型；校验失败返回 `rc=1` 与字段缺失清单，拒绝推进（迫使补齐格式再交账）；
   - 按 `mode` / `status` / `verdict` 自动映射状态转移，递增 `round_counts[state]`，超限则自动路由至 `on_max_rounds`（如 `rework -> escalate_pro`、`critic_b -> await_user_decision`）；
   - 若当前态为 `critic_b`，同步更新 `.ws_state/report_critic_rounds.json`（含 `round`、`max_rounds: 2`、`circuit_open`、`history`），彻底消除纯 prompt 计数的不可控风险（`SYS-G13`）；
   - 同步写入 `.ws_state/checkpoint.json`（`step`、`status`、`updated_at`、`artifacts_sha256`、`next_state`）与 `.ws_state/flow_audit.jsonl`。
4. **`approve-outline --task-dir <d> --by <user_chat|user_tty|board> [--note "<摘录>"]`**：
   - 检查 `delivery_outline.yaml` 存在，读取 `contract.yaml` 的 `strict_outline_approval`（默认 `false`）；
   - 当 `strict_outline_approval: true` 时，**禁止 `--by user_chat`**（必须走 `--by board` 或通过 `ws_gate.py approve-outline` 在交互式非 Agent 终端写 `--by user_tty`）；
   - 通过后将 `delivery_outline.yaml` 头部写为 `approved: true`（如无 `approved:` 行则插入首行），记录 `outline_sha256`、`approved_by`、`note`、`at` 进 `.ws_state/flow_audit.jsonl`；若 `flow.json` 处于 `await_outline_approve`，自动推入 `report_draft`。
5. **`checkpoint --task-dir <d> --step <name> --status <ok|failed> [--artifacts a,b] [--note "..."]`**：给主控/执行脚本落盘增量断点（解决 `NEW-03`），供 `bio-executor-pro` 接管时读取。
6. **`check-health --task-dir <d>`**：读取 `results/data_health.json`（由统计步产出），核验交集保留率/样本覆盖/异常标志字段存在且无严重告警（存在 `anomaly: true` 返回 `outcome: anomaly` 触发 `diagnose_b`）。
7. **`status --task-dir <d>`**：打印当前阶段、已完成链、各步轮次与最近一次 `checkpoint`。

### 2.3 常驻规则微增（仅 3 行，满足 ≤70 行上限）

当前 [.codebuddy/rules/workspace-convention.md](file:///data/Agent/xufa/workspace/.codebuddy/rules/workspace-convention.md) 共 **19 行**（[test_harness_v36.py#L103](file:///data/Agent/xufa/workspace/.ws/tests/test_harness_v36.py#L103) 硬上限 `≤70` 行）。在末尾新增 3 行（总计 ~22 行）：

```markdown
7. **L2 六角色编排律**：`L2 bioinfo` 任务开工先执行 `ws_flow.py init --task-dir <任务>`；每步结束后必须执行 `ws_flow.py advance` 与 `ws_flow.py next` 并严格按返回状态派发对应子代理/脚本，严禁凭经验跳步或擅自越权合并角色职责。
8. **交接首行契约**：派发六角色子代理时，任务首行固定写 `TASK_DIR=<相对或绝对路径>  MODE=<角色模式>  ROUND=<n>`，并要求其结束前按对应 Schema 落盘 `.ws_state/out/<role>.json`。
9. **状态机等待人工指令**：当 `ws_flow.py next` 返回 `ask_user` / `wait_tty`（如契约审批、大纲确认、Mid-Work 异常复盘或超过重做上限）时，立即停下来向用户展示证据与候选方案，严禁私自代签或硬推下一步。
```

---

## Part III · 结构化交接契约、6 段式提示词工程化与辅助探针

### 3.1 五份标准化输出 Schema（`.ws/schemas/`）

> 所有 Agent 输出落盘路径为 `<task>/.ws_state/out/<role>.json`（`bio-executor-pro` 共用 `bio-executor.json`；`bio-reviewer` 模式 B 落 `bio-reviewer-critic.json`；**外部独立目录（`SYS-G12`）允许无 `.ws_state/` 时直接在回复末尾输出等价 JSON 块**）。

1. **`.ws/schemas/bio-scout.schema.json`**：
   `required: [status, modalities, files, pairing, scales, bridges, precedents, unverified]`  
   - `status`: `"done" | "blocked"`
   - `modalities`: array of strings；`pairing`: `{"type": "paired|partial|unpaired|single", "groups": {...}, "batch_clues": [...]}`
   - `unverified`: array of `{"path": "...", "reason": "..."}`（禁止脑补二进制/压缩内容）
2. **`.ws/schemas/bio-planner.schema.json`**：
   `required: [status, mode, deliverables_mode]` + 条件字段：
   - `mode == "A"`：必填 `contract_path`, `plan_path`, `based_on_recipe`（string or null）, `applied_memories`（array）, `midwork_gates`（array of `{metric, threshold, action}` >= 1 项）, `client_deliverables`（array）, `open_questions`（array）
   - `mode == "B"`：必填 `alignment_tier`（`aligned|partial_or_conflict|negative_or_anomalous`）, `three_layer_attribution`（`{technical_sample, stats_integration, biological_mechanism}`）, `next_step_cards`（2–3 项，每项 `{target_critique, concrete_change, pass_falsify_criteria, cost_and_stat_risk}`）
3. **`.ws/schemas/bio-executor.schema.json`**（`bio-executor` & `bio-executor-pro` 共用）：
   `required: [status, mode, scripts_run, artifacts, data_health_path, figures_reviewed, lineage_summary, escape_report]`
   - `status`: `"done" | "blocked" | "needs_planner" | "needs_user"`
   - `figures_reviewed`: array of `{"path": "results/...", "conclusion": "...", "issues_fixed": "..."}`（由 `ws_flow.py` / `ws_gate.py` 核对覆盖 `results/` 图集）
   - `escape_report`: `{reason, evidence, root_cause, options}`（仅非 `"done"` 时必填内容）
4. **`.ws/schemas/bio-reviewer.schema.json`**（涵盖 Mode A 与 Mode B）：
   - `mode == "A"`：与蓝图 4.5 权威 JSON **完全同字段**（`verdict`, `block_category` 枚举 7 值, `blocking`, `nits`, `lineage_check`, `scientific_sanity_check`, `visual_assets_checked`, `visual_check`, `code_norm_check`, `scientific_critique` 四子键, `uncertainties`, `summary`）。
   - `mode == "B"`：`{mode: "B", approved: bool, issues: [{type, severity, location, fix}], priority_fixes: [...]}`。
5. **`.ws/schemas/bio-reporter.schema.json`**：
   `required: [status, mode, files_written, figures_inspected, notes]`
   - `status`: `"done" | "needs_user" | "blocked"`
   - `mode`: `"outline" | "draft"`
   - `files_written`: 必含声明式文件列表（`delivery_outline.yaml` 或 `delivery_manifest.yaml` + `report_spec.yaml` + `report.md`）

### 3.2 共享片段目录 `.ws/templates/agents/_partials/`

1. **`_partials/invariants.md`**（单一事实源，6 条原不变量 + 4 条生信同行评审核心不变量）：
   - 1~6：沿用蓝图 1.3 的 6 大多组学通用科学不变量（分布与重复匹配、跨模态对齐防多对多膨胀、守恒与损耗打印、方向量纲一致、全链路血缘与版本记录、阴性诚实与正交审视）；
   - 7（**阳性对照与已知生物学校验**）：下结论前必须核查至少 1 项已知生物学锚点（如性别标记基因与样本元信息一致、阳性处理组已知靶通路方向、特征性已知 Marker 定位），防止样本标签错位导致整套假结论；
   - 8（**严防伪重复**）：多细胞/多区域/技术重复数据在差异统计前必须在独立生物学样本层级聚合（如单细胞 `pseudobulk`），严禁把细胞数当样本量；
   - 9（**效应量与统计功效并重**）：所有核心比较除报告校正后显著性（FDR/padj）外必须同步附带效应量（log2FC/相关系数/FoldChange），并依据真实生物学重复 `n` 声明检验功效限制；
   - 10（**版本与环境全记录**）：显式固定随机种子并记录参考基因组/注释版本（如 GRCh38/GENCODE）、关键 R/Python 包版本及参数，落盘供复现核验。
2. **`_partials/handoff.md`**：统一首行契约读取方式（`TASK_DIR` / `MODE` / `ROUND`）与收尾落盘 `.ws_state/out/<role>.json` 要求（无 `.ws_state/` 独立目录则结尾输出等价 JSON 块）。
3. **`_partials/escape.md`**：统一安全退出协议——遇到无法自主解决的资源、权限、契约假设矛盾、连错或大纲待确认时，**立即停止操作，把证据与候选方案填入 `out.json` 并返回 `status: blocked | needs_planner | needs_user`**，禁止尝试绕过护栏，也**不出现“子代理原地停顿等用户”的不可执行描述**。

### 3.3 `ws_agents_sync.py` 升级与 6 段式提示词规范

1. **模板结构统一为 6 段式（含 `prompt_version: 2.0.0`）**：
   - `## 1. 身份与目标`（≤3 行）
   - `## 2. 输入契约`（引用 `{{> handoff}}` 规则）
   - `## 3. 输出契约`（指向 `.ws/schemas/<role>.schema.json`）
   - `## 4. 专业判断框架`（注入 `{{> invariants}}` + 本角色 4~6 条核心判断准则，严格“**一条一事**”）
   - `## 5. 职责边界`（≤5 条明确“不做什么”）
   - `## 6. 安全退出协议`（`{{> escape}}`）
   - **角色专项减负与加固**：
     - **`bio-executor`**：将所有可由 `ws_script_lint.py` / `ws_naming_lint.py` / `ws_meta_guard.py` 确定的底层写法细节从提示词中卸载，提示词专注科学自检、`data_health.json` 生成、`ViewImage` 自审与交接格式，显著提升轻量模型遵循率；
     - **`bio-reporter`**：报告固定章节骨架强制包含 **「分析方法（软件、版本号、核心参数与参考基因组版本）」** 与 **「结果局限性与适用边界」**；移除“原地停顿”，改为出 `delivery_outline.yaml` 后交回 `status: needs_user`。
2. **[ws_agents_sync.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_agents_sync.py) 三项升级**：
   - 在 `load_body(role)` 解析 `{{> partial_name}}` 并从 `_partials/<partial_name>.md` 展开（配合已有 `check_status` 的 `{{` 未替换检查防止断链）；
   - 在 `agents.model_state.json` 维护 `rendered_sha256[role]`：渲染写盘前若目标 `.md` 已存在、其哈希**既不等于**上次 `rendered_sha256[role]`（说明有人手改了渲染产物）**也不等于**本次拟写入哈希，且未传 `--force` 时，**拒绝覆盖并报错提示将修改合并回 `.tmpl`**（正常修改 `.tmpl`/`agents.config.yaml` 或 `--model-failed` 切换时磁盘哈希与上次 `rendered_sha256[role]` 一致，无需 `--force` 直接更新）；
   - 同步更新 [.codebuddy/agents.config.yaml](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L29) 中 `bio-scout` 与 `bio-planner` 的 `description`，准确体现多组学及 Mode B 职责。

### 3.4 两大确定性辅助工具（解放 Scout 与 Reviewer 上下文）

1. **`.ws/bin/ws_probe.py --task-dir <dir>`（供 `bio-scout` 使用）**：纯只读检查 `input.*` 与 `.raw`/`.gz`/`.bam`/`.h5ad`/`.rds`/表文件：输出文件字节大小、SHA 前缀、gzip 文本前 5 行及列数分隔符、`.bam`（若环境有 `samtools`）`@HD/@SQ/@RG` 摘要、`.h5ad`（若 `anndata/h5py` 可用）`n_obs x n_vars` 与 `obs.columns`，生成 `.ws_state/probe_summary.json`（上限 ≤120 行）。`bio-scout` 无需 Bash 即可看清二进制/压缩真值。
2. **`.ws/bin/ws_contact_sheet.py --task-dir <dir>`（供 `bio-reviewer` 使用）**：当 `results/` 下交图数量 `> 8` 张时，用 Pillow 按 3×3（或 4×4）自动拼接生成带**清晰相对路径文件名标题框**的联系图保存至 `.ws_state/contact_sheets/sheet_N.png`（不落 `results/`，零污染计算资产与 SHA）。`bio-reviewer` 可逐张细看核心主图 + 经联系图全量检查大批量附图排版/空图/越界问题，并在 `visual_assets_checked` 按联系图对应子图精确逐一登记（由 `ws_gate.py` 校验全覆盖）。

---

## Part IV · 完整施工任务书（按 Batch 0 → 1 → 2 → 3 顺序执行）

### Batch 0 · 开工前实机验证（必须最先做）

- **`PRE-01`（验证 `NEW-02` 子代理会话隔离机制）**：
  - 在 CodeBuddy 实机触发一次子代理只读测试或检查现有 `~/.codebuddy/projects/` 中某次委派 Hook 日志，确认子代理触发 `PreToolUse` / `PostToolUse` 时 `stdin JSON` 里的 `session_id` / `conversation_id`：
    - **分支 A（子代理拥有独立 `session_id`）**：天然与主控隔离！[ws_hooks_dispatch.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py) 与 [ws_loop_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py) 保持按 `session_id` 建锁即可（主控仍需保留权限或人工解锁任务级 `.executor_halted.json`）；
    - **分支 B（子代理共享父会话 `session_id`）**：检查 `stdin` 是否提供 `agent_name`/`subagent` 等区分键——有则将锁文件名升级为 `ws_executor_halted_<sid>_<agent>.json`；**若宿主完全无法区分且全会话共用 ID**，则必须在蓝图 3.2 防线 5 明确修正为「Level 2 熔断 = 经看板 `/api/unhalt` 或人类终端解锁后主控再派 `bio-executor-pro`」，撤除“全自动无人工解锁”的矛盾假设。

---

### Batch 1 · P0 阻断修复与编排骨架上线（`FIX-P0-01` ~ `FIX-P0-05`）

| 编号 | 改动目标与行号 | 精确改造规范 |
|---|---|---|
| **`FIX-P0-01`** | [ws_gate.py#L490-L540](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L490-L540), [#L807-L814](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L807-L814) | 1. `check_review` 解包 `data = verdict.get("raw") if isinstance(verdict.get("raw"), dict) else verdict`，从 `data` 读取 `scientific_critique`、`block_category`、`visual_assets_checked`（顶层保留读取 `verdict`/`round`/`scripts_sha256`）；<br>2. 校验 `block_category` 属于 `{"none","recipe_premise_mismatch","method_failed","coding_bug","visual_issue","env_oom","other"}`；<br>3. `len(imgs) == 0` 时允许 `visual_assets_checked == []`；有图时规范化 POSIX 相对路径并收紧匹配为 `c == rel`（仅当 `c` 不含 `/` 且全 `imgs` 中该 `basename` 唯一时允许按 `basename` 匹配），杜绝多物种同名图绕过。 |
| **`FIX-P0-02`** | [ws_gate.py#L375-L388](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L375-L388) | `check_report` 兼容双视图：① 若存在 `report_spec.yaml`，强制校验 `delivery/report.html` 存在且非空；② 否则按 `delivery/report.html` 优先、`results/report.html` 回退的顺序校验，严禁回写镜像进 `results/`。 |
| **`FIX-P0-03`** | [ws_delivery_build.py#L117-L129](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L117-L129) | Step 4 复制前收集目标 `delivery/` 内既有文件（排除稍后现算生成的 `report.html`、`README_交付说明.txt`、`.delivery_sha256.json` 等托管产物），将**已不在 `delivery_manifest.yaml` `target` 集合内的陈旧文件与由此变空的子目录一律清理**。 |
| **`FIX-P0-04`** | [ws_config.py#L63-L73](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py#L63-L73), [config.example.yaml#L9-L18](file:///data/Agent/xufa/workspace/.ws/config.example.yaml#L9-L18), [ws_hooks_dispatch.py#L66-L70](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L66-L70), [ws_loop_guard.py#L318-L321](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L318-L321), [test_harness_v36.py#L118-L135](file:///data/Agent/xufa/workspace/.ws/tests/test_harness_v36.py#L118-L135), [#L305-L308](file:///data/Agent/xufa/workspace/.ws/tests/test_harness_v36.py#L305-L308) | 使 `test_harness_v36.py` **80/80 真通过（消除 6 FAIL + 2 假阳性）**：<br>1. 对齐 `ws_config.py` `DEFAULTS['harness']` 与 `config.example.yaml`（补 `executor_max_tool_calls: 50`、`executor_warn_tool_calls: 40`、`pretool_max_consecutive_blocks: 3`），并双向注册 `paths.reporter_pkg_dir: "/data/InHousePackages/reporter"` 与 `WS_REPORTER_PKG` env；<br>2. 把 `.codebuddy/agents/` 中合理文字微调合并回 `.tmpl` 并**明确回滚** `bio-planner` 的“NGS多组学”误改，跑 `ws_agents_sync.py` 至 `--check` `rc=0`；<br>3. 未传 `session_id` 时使用 `pid_%d % os.getppid()` 隔离键取代共享 `"anonymous"`；<br>4. 修复 `test_harness_v36.py`：`R-04` 每个用例隔离 `WS_TMP_ROOT` + 独立 `session_id` 并检查 `reason` 非 `"executor_halted"`（消除假阳性）；`G-10a2` 更新为验证 v2 语义（第 3 次失败后 `consec_fail==3` 且 `trip_count==1` 保留计数，第 4 次触达 Level 2 锁）。 |
| **`FIX-P0-05`** | 新增 `.ws/bin/ws_flow.py`, `.ws/flow/{bio_pipeline,engineering_lite}.yaml`, `.ws/schemas/*.schema.json`; 更新 [.codebuddy/rules/workspace-convention.md](file:///data/Agent/xufa/workspace/.codebuddy/rules/workspace-convention.md) | 落地 Part II 与 3.1 完整规范；`workspace-convention.md` 末尾补齐第 7~9 条（总行数 ~22 行，≤70）；实现 `init / next / advance / approve-outline / checkpoint / check-health / status`。 |

---

### Batch 2 · P1 核心免疫、交付闭环与提示词工程化（`FIX-P1-01` ~ `FIX-P1-09`）

| 编号 | 改动目标与行号 | 精确改造规范 |
|---|---|---|
| **`FIX-P1-01`** | [ws_report_lint.py#L133-L223](file:///data/Agent/xufa/workspace/.ws/bin/ws_report_lint.py#L133-L223), [ws_delivery_build.py#L146-L204](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L146-L204) | 1. `ws_delivery_build.py` 在 Step 6 渲染 `delivery/report.html` **之后**再执行一次 `ws_report_lint.py` 终检（非 `--skip-lint`）；<br>2. `ws_report_lint.py` C3/C4/C5 补扫 `report_spec.yaml` 字符串值；<br>3. 结构化解析 `report_spec.yaml` 中所有 `figure.file`、`table.file`、`table.join`、`kpi.table`（结合 `section.dir`）强制存在 `delivery/`（缺即 `ERROR DELIVERY_CLOSURE_MISSING`）；`ref_token_re` 补充 `.txt` 且对两端皆不存在的幻觉文件引用报错 `DELIVERY_REF_NOT_FOUND`；<br>4. 修复 `L217` `if missing and explain_keys:` 失效：去掉 `and explain_keys`，结合内置已知标准列名集 + `explain_inline` 对所有未覆盖列准确告警（空 `explain_inline` 同样告警）。 |
| **`FIX-P1-02`** | [ws_loop_guard.py#L255-L381](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L255-L381), [#L281-L305](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L281-L305), 新增 `.ws/bin/ws_fuse.py` | **接入 Fuse v3（见 [harness-fuse-mechanism-20261211.md](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md) §6）**：<br>1. 共享状态后端收编入 `ws_fuse.py`（`$WS_TMP_ROOT/ws_fuse_<sid>.json` + `.lock`，`fcntl.flock` 加锁，`pid_<ppid>` 替换 `anonymous`）；<br>2. `_precise_clear` 先拒绝只读命令（`ls/head/tail/cat/less/more/wc/grep/rg/stat/file/md5sum/sha256sum/sed -n/ws_table_peek.py`），仅真实执行（`Rscript/python3/bash/sh/source/./` 等）`rc==0` 才清计数，并触发 **Progress-Aware Decay**（`not hard_halted` 时清 `trip_count=0`）；<br>3. 修通 EX-3：`rc==0` 含明确报错词仍抽指纹累加 `err_fp_repeat`，独立 `if` 判断不藏在 `elif consec_fail>=3` 下；`rc is None` 亦扫 `FATAL_PATTERNS`；<br>4. 硬锁落盘结构化 `reason_type`（`non_converging`/`env_fatal`），`loop_events.jsonl` 同态幂等去重禁刷屏；`reset` 读取 `.executor_halted.json` `session` 精准清理（`--all-sessions` 才全清）。 |
| **`FIX-P1-03`** | [ws_hooks_dispatch.py#L105-L178](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L105-L178), [#L248-L285](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L248-L285), [prompt_guard.py](file:///data/Agent/xufa/workspace/.codebuddy/hooks/prompt_guard.py), [ws_meta_guard.py#L197-L260](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L197-L260), [harness-fuse-mechanism-20261211.md#L53](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md#L53) | **Fuse v3 PreToolUse 联动 + Turn Pause + 方案 D 误拦修复**：<br>1. `ws_hooks_dispatch.py` 切入 `ws_fuse.py` 单文件加锁计数器（彻底消灭 `ws_toolcalls_` 与 `ws_loop_state` 双计数）：单轮 `turn_calls >= turn_warn_tool_calls(30)` 走 `additionalContext` 注入温和预警；`>= turn_max_tool_calls(40)` 置 `turn_paused=True` 并 `exit 2` 软暂停（**不写 `.executor_halted.json`**）；跨轮总步数 `session_calls >= session_warn_tool_calls(200)` 软提醒 `/compact`，永不硬锁；<br>2. [prompt_guard.py](file:///data/Agent/xufa/workspace/.codebuddy/hooks/prompt_guard.py) 在 `UserPromptSubmit` 调 `ws_fuse.py on-user-prompt`：重置 `turn_calls=0`、`turn_paused=False`，并在 `not hard_halted` 时衰减 `trip_count=0`（用户说“继续”即自恢复）；<br>3. `PreToolUse` `_consec_block_bump >= 3` 触发 Level 2 Hard Halt 时，同步写任务级 `<task>/.ws_state/.executor_halted.json`（`reason_type="pretool_wall"`）+ 幂等 `loop_events.jsonl`，全覆盖看板解锁；<br>4. 实施 **方案 D**：`ws_meta_guard.py check_bash()` 剥除引号文本与尾注后仅拦截写动词支配的 `.meta.yaml`/`contract.yaml` token，消除备注词面量误拦。 |
| **`FIX-P1-04`** | [ws_delivery_build.py#L83-L204](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L83-L204) | 1. 生成 `delivery/README_交付说明.txt`（按章节分组列出交付物及说明，纯相对路径）；<br>2. 增加 `--standalone`（或当无 `.meta.yaml` 时自动降级跳过 `.ws_state/` 回执落盘，满足 `SYS-G12` 外部独立目录）；<br>3. 读取 `ws_config.get("tools.rscript", "Rscript")`，并在 R 脚本预置 `file.path(pkg, "library")` 进 `.libPaths()`；<br>4. 限制 `manifest.src` 的 `realpath` 必须处于 `task_dir` 之下（除非显式 `--allow-external-src`）。 |
| **`FIX-P1-05`** | [ws_gate.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py) | 增加 `_check_images_sanity(task_dir)`：检查 `results/` 与 `delivery/` 下所有 PNG/JPG：① 体积 > 0；② 安装了 Pillow 时校验 `Image.verify()`、尺寸 `w, h >= 10` 及 `convert("RGB").getextrema()` 非纯单色空白图；无 Pillow 环境则 fail-open 校验魔数头（`\x89PNG`/`\xff\xd8\xff`）与最小字节门槛。 |
| **`FIX-P1-06`** | [ws_delivery_build.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py), [ws_gate.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py), [ws_flow.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_flow.py) | 落地 `SYS-G13` 双轨大纲门禁与 2 轮 Critic 断路器：<br>1. `ws_delivery_build.py` 若存在 `delivery_outline.yaml` 强制校验顶层 `approved: true`（允许 `--allow-unapproved-outline` 仅作预览，禁止进正式交付）；<br>2. 默认走 Option B（`ws_flow.py approve-outline --by user_chat`）；若 `contract.yaml` 设 `strict_outline_approval: true`，则强制走 Option A（`ws_gate.py approve-outline` TTY 非 Agent 确认或看板 `/api/approve-outline`）；<br>3. `ws_flow.py advance` 与 `ws_gate.py record-critic` 确定性写入 `.ws_state/report_critic_rounds.json`，第 2 轮仍未 `approved: true` 即置 `circuit_open: true` 并停止交付流程转交人工定夺。 |
| **`FIX-P1-07`** | [ws_script_snapshot.py#L156-L157](file:///data/Agent/xufa/workspace/.ws/bin/ws_script_snapshot.py#L156-L157), [#L170](file:///data/Agent/xufa/workspace/.ws/bin/ws_script_snapshot.py#L170) | 1. 移除 `if not os.path.isdir(state_dir): continue`，只要卡有 `.meta.yaml` 且文件在 `scripts/` 内即可按需 `makedirs(.ws_state/backups)` 落快照；<br>2. 把 `L170` `return 0` 移至 `for` 循环外，并对 `_candidate_paths` 与 `realpath` 去重，保证单条 Bash 涉及多脚本时全量备份。 |
| **`FIX-P1-08`** | `.ws/templates/agents/_partials/{invariants,escape,handoff}.md`, `.ws/templates/agents/bio-*.md.tmpl`, [ws_agents_sync.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_agents_sync.py), [agents.config.yaml#L29](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L29), [#L36](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L36) | 实施 Part III 3.2~3.3：抽离 3 份共享 `_partials/`、将 6 份模板升级为 `prompt_version: 2.0.0` 六段式（精简 `bio-executor` 规则密度、为 `bio-reporter` 增加方法版本与局限性章节、回滚误改并补入 4 条同行评审不变量）、升级 `ws_agents_sync.py` 展开 `{{> partial}}` 与 `rendered_sha256` 防手改保护（含 `--force` 选项）、更新 `bio-scout`/`bio-planner` 的 `description`。 |
| **`FIX-P1-09`** | 新增 `.ws/bin/ws_probe.py`, `.ws/bin/ws_contact_sheet.py` | 实现 Part III 3.4：面向 `bio-scout` 的只读探针 `.ws_state/probe_summary.json` 与面向 `bio-reviewer` 大图集的 3×3/4×4 联系图 `.ws_state/contact_sheets/sheet_N.png`。 |

---

### Batch 3 · P2 收尾体验、卫生清理与黄金评测（`FIX-P2-01` ~ `FIX-P2-06`）

| 编号 | 改动目标 | 精确改造规范 |
|---|---|---|
| **`FIX-P2-01`** | [ws_board.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py), [app.js](file:///data/Agent/xufa/workspace/.ws/board/app.js) | 看板报告预览路由优先返回 `delivery/report.html`（回落 `results/report.html`）；新增 `POST /api/approve-outline` 支持界面直览与批准 `delivery_outline.yaml`（以 `--by board` 记入审计流）。 |
| **`FIX-P2-02`** | [.ws/templates/contract.yaml.tmpl#L24-L30](file:///data/Agent/xufa/workspace/.ws/templates/contract.yaml.tmpl#L24-L30) | 增加 `client_deliverables: []`、`midwork_gates: []`、`strict_outline_approval: false` 标准字段注释。 |
| **`FIX-P2-03`** | [ws_pack.sh#L26-L37](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L26-L37), [#L126-L139](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L126-L139) | `delivery/` 分支 `find` 补充 `! -name '.*'` 排除隐藏文件，仅在 `include_scripts -eq 1` 时追加扫 `$t/scripts`，并支持 `--include-scripts` 长参数（等效 `-S`）。 |
| **`FIX-P2-04`** | [ws_delivery_build.py#L171-L174](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L171-L174), [ws_loop_guard.py#L257](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L257), [ws_report_lint.py#L46](file:///data/Agent/xufa/workspace/.ws/bin/ws_report_lint.py#L46), [#L189-L190](file:///data/Agent/xufa/workspace/.ws/bin/ws_report_lint.py#L189-L190) | R 预载正则剥离 `DESCRIPTION` `Imports` 版本括号 `\\s*\\(.*$`；清理 `words`、`REF_EXTS`、空 `_iter_strings` 循环等死代码。 |
| **`FIX-P2-05`** | 新增 `.ws/tests/test_six_agents_v11.py` | 固化 `SYS-G1`~`SYS-G13` 与 `ws_flow.py` 状态转移、Schema 校验、Option A/B 大纲门禁、联系图/PIL 检查、陈旧文件清理、独立目录运行、真实 `Rscript render_spec` 接线测试（沙箱隔离 `WS_TMP_ROOT`）。 |
| **`FIX-P2-06`** | 新增 `.ws/evals/agents/` + `run_evals.py` | 构建 4~6 个迷你黄金评测夹具（含故意制造的样本错标、阴性结果、OOM、多图报告），记分输出 `.ws/evals/history.jsonl` 供换模型实测对比。 |

---

## Part V · 硬复验命令与跨项无冲突自检

### 5.1 施工完成硬复验清单（验收官复审必检）

```bash
# 0. 查看规则行数硬限（须 <= 70 行）
wc -l .codebuddy/rules/workspace-convention.md

# 1. 既有回归全绿（0 FAIL，且 R-04 无假阳性）
python3 .ws/tests/test_harness_v36.py

# 2. 六角色配置、_partials 展开、防手改与零漂移校验
python3 .ws/bin/ws_agents_sync.py --check

# 3. 辅助脚本自检
python3 .ws/bin/ws_script_snapshot.py selftest
python3 .ws/bin/ws_config.py self-test
bash .ws/bin/ws_check.sh

# 4. 六角色 v1.1 + ws_flow + R 渲染全链路专项回归（SYS-G1 ~ SYS-G13 全绿）
python3 .ws/tests/test_six_agents_v11.py
```

### 5.2 跨项无冲突自检（全部消解）

1. **`FIX-P0-01`（`raw` 解包） vs EAL 负反馈记账**：[ws_gate.py#L816-L830](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L816-L830) 在 `cmd_record_review` 中已直接取传入 JSON 的 `block_category` 写 EAL usage；`check_review` 解包 `raw` 与 `ws_flow.py advance` 校同一组 7 值枚举，完全对齐无冲突。
2. **`FIX-P0-02`（`check_report` 认 `delivery/report.html`） vs `SYS-G9`**：无需向 `results/` 写入任何镜像，彻底守护 `results/` SHA-256 100% 不变断言。
3. **`FIX-P1-03`（`PreToolUse` 落任务锁） vs P2 看板 `/api/unhalt`**：补齐任务级 `.executor_halted.json` 后，看板红标与人工解锁终于能覆盖全部 5 条熔断路径。
4. **`FIX-P1-06`（Option B 默认大纲确认） vs [ws_meta_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L178-L185)**：`wip` 期允许 `ws_flow.py approve-outline` 更新 `delivery_outline.yaml`；仅在 `strict_outline_approval: true` 时强制走 `--by board` / TTY `ws_gate.py approve-outline`；一旦任务 `seal` 进入 `done|delivered`，三份声明式文件统一进入只读锁定。
5. **`workspace-convention.md` 扩充 vs `test_harness_v36.py G-02`**：新增第 7~9 条仅占 3 行，从 19 行增至约 22 行，距 `G-02` ≤70 行上限仍有 48 行安全余量。

---

## Part VI · 全系统统一修复先后顺序与分阶段复验总路线图（Stage 0 → Stage 5）

> **解决多线施工冲突**：工作区当前同步推进 **① 熔断器 Fuse v3**、**② 六角色编排与交付闭环（本文档）**、**③ EAL v2 自学习闭环（[eal-v2-audit-remediation-and-upgrade-plan-20261212.md](file:///data/Agent/xufa/workspace/docs/eal-v2-audit-remediation-and-upgrade-plan-20261212.md)）** 三条战线，它们在 [ws_gate.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py)、[ws_meta.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py)、[ws_config.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py)、[ws_loop_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py) 上有明确交叉。以下路线图按“**先稳护栏与配置 → 再合共用底座 → 再上新能力与收尾**”锁定唯一施工先后顺序；每个 Stage 均有明确的文件所有权隔离和硬通过 Checkpoint，前一道通过再动下一道。

### 6.1 分阶段施工与文件边界总表

| 阶段 | 聚焦目标与来源映射 | 本阶段锁定改动文件（防跨组碰撞） | 本阶段 Checkpoint 复验标准（全部实测 PASS 方可进下一阶段） |
|---|---|---|---|
| **Stage 0**<br>开工探针 & 共享配置止血 | 1. 执行 `PRE-01` 实机验证子代理 Hook `stdin` 的 `session_id` 是否与父会话独立；<br>2. 修复本机 [`.ws/config.yaml`](file:///data/Agent/xufa/workspace/.ws/config.yaml#L9) 失效的 `tools.python`（导致 EAL 实盘静默失活的 `EAL-NEW-01` 前置因素）；<br>3. 对齐 [ws_config.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py) `DEFAULTS`/`ENV_MAP` 与 [config.example.yaml](file:///data/Agent/xufa/workspace/.ws/config.example.yaml)（注册 `turn_max_tool_calls: 40`、`turn_warn_tool_calls: 30`、`session_warn_tool_calls: 200`、`paths.reporter_pkg_dir` 及既有 `harness` 键）。 | `.ws/bin/ws_config.py`<br>`.ws/config.example.yaml`<br>`.ws/config.yaml`（仅本机差量） | 1. `PRE-01` 有明确文字/日志实测结论（明确 Fuse 锁采用分支 A 还是分支 B）；<br>2. `python3 .ws/bin/ws_config.py self-test` PASS；<br>3. `test_harness_v36.py` 中 `Step02i` 由 FAIL 转 PASS。 |
| **Stage 1**<br>熔断器 Fuse v3 底层升级 & 守卫误拦修复<br>*（最先施工代码，为后续 Agent 施工护航）* | 1. 落地 **Fuse v3**（`FIX-P1-02` + `FIX-P1-03` + `FIX-P1-07` + [harness-fuse-mechanism-20261211.md](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md) §6）：`ws_fuse.py`、Turn Pause vs Hard Halt、Progress-Aware Decay、`prompt_guard.py` 跨轮重置、`PreToolUse` 任务锁+事件幂等、`reason_type` 枚举、`ws_meta_guard.py` 方案 D 误拦收紧、`ws_script_snapshot.py` 边界修复；<br>2. 修通 `test_harness_v36.py` `R-04`（隔离 `WS_TMP_ROOT` + `session_id` + 查 `reason` 消假阳性）与 `G-10a2`（对齐 v2/v3 保留计数语义）+ 同步模板回滚 `NGS多组学` 先让 `G-11a`/`R-07a3` 变绿。 | `.ws/bin/ws_fuse.py` *(新)*<br>`.ws/bin/ws_hooks_dispatch.py`<br>`.ws/bin/ws_loop_guard.py`<br>`.codebuddy/hooks/prompt_guard.py`<br>`.ws/bin/ws_meta_guard.py`<br>`.ws/bin/ws_script_snapshot.py`<br>`.ws/tests/test_harness_v36.py`<br>临时同步 `.ws/templates/agents/bio-planner.md.tmpl` 等 | 1. `python3 .ws/tests/test_harness_v36.py` **`80/80` PASS（0 FAIL）**；<br>2. 实跑 **Fuse v3 专项用例 `FUSE-T1` ~ `FUSE-T7` 7/7 全绿**（40 步 Turn Pause 回“继续”即恢复、Progress Decay 生效、`head` 不误清、`rc=0` 同错拦截、`PreToolUse` 写任务锁、跨会话 `reset` 不误删）；<br>3. `python3 .ws/bin/ws_script_snapshot.py selftest` PASS。 |
| **Stage 2**<br>共享底座 `ws_gate.py` + `ws_meta.py` 合并修复<br>*（消除六角色与 EAL 的双线修改冲突）* | **合并六角色（`FIX-P0-01/02`, `FIX-P1-05`）+ EAL v2（`EAL-FIX-02/03/04`, `EAL-NEW-01/03`）对这两文件的全部改动**：<br>1. `ws_gate.py`：`check_review` 解包 `raw` + 0 图支持 + 规范 relpath + 7 值枚举；`check_report` 认 `delivery/report.html`；轻量 PIL 图检 `_check_images_sanity`；`_check_preapprove` 哈希/ref 防篡改与 `expected_outputs` 校验；`ws_meta_guard.py` 顺手加 `.ws/preapprove.yaml` 写保护；<br>2. `ws_meta.py`：`seal` 改 `sys.executable` 解决失效 Python 路径并输出 `eal_status`/`eal_error`；消费 Fuse v3 `reason_type` 仅在 `non_converging` 时计 EAL `method_failed`（`env_fatal`/`pretool_wall`/`budget_pause` 绝不误伤配方）。 | `.ws/bin/ws_gate.py`<br>`.ws/bin/ws_meta.py`<br>`.ws/bin/ws_meta_guard.py`（补 `.ws/preapprove.yaml` 拦截）<br>`.gitignore`（纳入 `.ws/preapprove_usage.jsonl` 等运行态） | 1. 构造含 `scientific_critique`、`visual_assets_checked`、`block_category` 的 `record-review` → `check_review` 实测 `PASS`（且 0 图纯表任务通过、同名图跨目录碰撞失败、空白 1x1 纯色 PNG 被 PIL 图检拦截）；<br>2. 仅含 `delivery/report.html`（无 `results/report.html`）时 `check_report` 返回 `True`；<br>3. 在临时任务卡跑 `ws_meta.py seal` 时能看到真实 `eal_status: "ok"`，且 `env_fatal` 熔断不扣 EAL 配方分。 |
| **Stage 3**<br>六角色交付引擎、`ws_flow.py` 编排与 6 段式提示词工程化<br>*（拆为 3A / 3B / 3C 可依次或同批合流）* | **3A · 交付与 Lint 闭环（`FIX-P0-03`, `FIX-P1-01/04`）**：`ws_delivery_build.py` 清理陈旧交付物 + 渲染后复检 Lint + 生成 `README_交付说明.txt` + `--standalone` + R `tools.rscript`/`.libPaths(library)` + `src` 越界校验；`ws_report_lint.py` 扫描 `report_spec.yaml` + 结构化闭包 + 幻觉路径报错 + 修复空 `explain_inline` 告警。<br>**3B · 状态机与主控规则（`FIX-P0-05`, `FIX-P1-06`）**：新增 `.ws/bin/ws_flow.py`、`.ws/flow/{bio_pipeline,engineering_lite}.yaml`、`.ws/schemas/*.schema.json`；落地 `SYS-G13` 双轨大纲审批（Option B `user_chat` 默认 + `strict_outline_approval: true` Option A）与 `.ws_state/report_critic_rounds.json` 2 轮断路器；更新 `.codebuddy/rules/workspace-convention.md` 第 7~9 行。<br>**3C · 6 段式提示词与辅助探针（`FIX-P1-08/09`）**：`.ws/templates/agents/_partials/`、6 份 `prompt_version: 2.0.0` 模板（回滚误改并补入 4 条评审不变量）、`ws_agents_sync.py` 展开与防手改、`agents.config.yaml` 描述更新、`ws_probe.py`、`ws_contact_sheet.py`。 | `.ws/bin/ws_delivery_build.py`<br>`.ws/bin/ws_report_lint.py`<br>`.ws/bin/ws_flow.py` *(新)*<br>`.ws/flow/*.yaml` *(新)*<br>`.ws/schemas/*.schema.json` *(新)*<br>`.codebuddy/rules/workspace-convention.md`<br>`.ws/templates/agents/_partials/*.md` *(新)*<br>`.ws/templates/agents/bio-*.md.tmpl`<br>`.ws/bin/ws_agents_sync.py`<br>`.codebuddy/agents.config.yaml` + 渲染 `.md`<br>`.ws/bin/ws_probe.py` *(新)*<br>`.ws/bin/ws_contact_sheet.py` *(新)* | 1. `wc -l .codebuddy/rules/workspace-convention.md` `<= 70`；<br>2. `python3 .ws/bin/ws_agents_sync.py --check` `rc=0`（且手改 `.md` 后无 `--force` sync 报错拒覆）；<br>3. 实测含 `综上所述`/幻觉 `ghost_fig.png` 的 `report_spec.yaml` 被阻断；二次构建自动删除已移除的陈旧文件；无 `.meta.yaml` 独立目录构建 `rc=0`；`Rscript render_spec` 真实渲染 `delivery/report.html` 命中 `rp-style-sci_v1`+`rp-engine-lite` 且通过渲染后 Lint；<br>4. 端到端跑通一遍 `ws_flow.py init → next → advance → approve-outline (Option B 与 strict Option A) → report_critic_rounds 2 轮断路`；`ws_probe.py` 与 `ws_contact_sheet.py` 实测出产物且不改变 `results/` SHA。 |
| **Stage 4**<br>EAL v2 自学习闭环修复 | 按 [eal-v2-audit-remediation-and-upgrade-plan-20261212.md](file:///data/Agent/xufa/workspace/docs/eal-v2-audit-remediation-and-upgrade-plan-20261212.md) 完成剩余 EAL 缺陷：`ws_learn.py` Novel/Reuse/Fork 三态不碎片爆炸、工程/生信分域隔离、草稿源/发布流、`ws_memory.py` 日期与 `/volume1/` 脱敏修复与 `audit` 子命令、`ws_env_skill_router.py` `scope_match()` 接入、`ws_new_task.sh` 等。 | `.ws/bin/ws_learn.py`<br>`.ws/bin/ws_memory.py`<br>`.ws/bin/ws_env_skill_router.py`<br>`.ws/bin/ws_new_task.sh`<br>`.codebuddy/hooks/session_context.py` | 1. 跑完一份含真实 `seal` 的 EAL 闭环测试：Novel 首次生成配方 → Reuse 二次复用不重复生成且 `record-usage` 计数递增；<br>2. `ws_learn.py audit` 与 `ws_memory.py audit` 零误报；<br>3. `ws_memory.py` 对 `20261211_hck-five` 与 `/volume1/...` 准确脱敏且不损坏 YAML `created_at`。 |
| **Stage 5**<br>P2 看板收尾、打包卫生与长效评测 | 实施 `FIX-P2-01` ~ `FIX-P2-06`：看板 `delivery/report.html` 预览与 `/api/approve-outline`、`contract.yaml.tmpl` 字段补齐、`ws_pack.sh` dotfiles 与 `--include-scripts`、R 依赖正则与死代码清理、新增持久化回归 `.ws/tests/test_six_agents_v11.py` 与黄金评测 `.ws/evals/agents/`。 | `.ws/bin/ws_board.py`<br>`.ws/board/app.js`<br>`.ws/templates/contract.yaml.tmpl`<br>`.ws/bin/ws_pack.sh`<br>`.ws/tests/test_six_agents_v11.py` *(新)*<br>`.ws/evals/agents/*` *(新)* | **全量终验复审清单全部一次全绿**：<br>`test_harness_v36.py`（`80/80`）、`test_six_agents_v11.py`（`SYS-G1`~`SYS-G13` + `FUSE-T1`~`T7`）、`ws_agents_sync.py --check`、`ws_check.sh`、`ws_board.py --self-test`、`evals` 基线首轮归档。 |

### 6.2 给施工与验收 Agent 的调度建议

- **切勿让两个 Agent 同时改 Stage 2（`ws_gate.py`/`ws_meta.py`）**，本表已将六角色与 EAL 对这两文件的所有修改合并进唯一 Stage 2，交由**同一个 Agent** 一次性改完并过 Checkpoint 验收 2。
- **Stage 1（Fuse v3）必须先于 Stage 2~5 完成**，因为 Stage 2~5 的施工过程本身也会运行在 Workspace Hook 保护之下——先升级为 Turn Pause + 方案 D + Progress Decay，后面施工 Agent 才不会再被旧版 50/120 终身硬锁和注释字面量误拦卡死。
