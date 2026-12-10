# Workspace Harness v3.6 深度诊断与架构升级蓝图（2026-12-10 · Step 0 核对定案 · 准予施工版）

> 版本：**v3.6（Step 0 核对定案 · 准予施工版：已按 CodeBuddy 5.0 官方 Hooks/Subagents 规范校准 · 零内部冲突 · 含三层审查定责 · 可配置跨项目多智能体）**  
> 制定角色：总设计师 & 项目验收官  
> 对标参考源：`/data/Agent/PublicAgents/` 实仓源码（`OmicsClaw`、`claude-mem`、`CellAgent`、`OpenHands`、`Biomni`、`GenoTEX`、`BixBench`）及项目既有吸收综合报告 [.kb/docs/references/absorb/SYNTHESIS.md](file:///data/Agent/xufa/workspace/.kb/docs/references/absorb/SYNTHESIS.md)  
> 适用范围：工作空间 Harness 工程层（规则分层、Hook 闭环、防压缩重注入、死循环熔断、Plan/Execute 契约隔离、**跨项目可复用多智能体编排**、**脚本/命名/归宿/打包规范校准**、收尾硬门禁与复现清单）  
> 阶段边界：本蓝图专注 **Harness 工程底座加固**；高频生信分析模块（`.kb/cli/` 与 `SKILL.md` 批量蒸馏）留在下一阶段（Skill Phase II）专门推进。  
> 使用方式：**请将本文档交给实施 Agent——Step 0 规范兼容性核对已完成并固化于本版，实施时仅需完成实机命令/权限与单次子代理实测确认，随即按 Step 1–3 分批升级，最后对照「四、总设计师验收 Pass Gate（G-01~G-14）」逐项交验。**

---

## 〇、总设计师核心判断

你近期感受到的**「方案漂移、容易发散、同类需求重复性不稳、任务编排不听指挥」**，本质上**不是模型降质**，而是当前 Harness 架构长期叠加演化后形成的 **“高认知负载 + 软约束空心化 + 长对话失忆”** 问题：

- 制度文档极厚（`HARNESS` + `README` + `REVIEW` + 3 份规则 + 3 份阶段 SOP 合计 **849 行**），但真正放进 Hook 里靠代码硬拦截的只有 3 个基础脚本；
- `.ws/bin/` 堆了 **38 个管理脚本**，却缺少一条强制执行的「开工签契约 → 压缩不断线 → 报错不乱改 → 验收入门禁 → 落盘可复现」主干闭环；
- 规划、排错和收尾全部混在动辄上百轮（如 253 轮）的单一长会话里，CodeBuddy 触发上下文压缩后，早期定下的规则与参数口径直接蒸发，模型只能临场自由发挥。

### 〇.A 7 项经代码实证的现有缺陷总览

| 编号 | 严重度 | 所属层 | 问题摘要 | 实证位置 | v3.6 靶向解法 |
|---|---|---|---|---|---|
| **H-01** | **🔴** | Hook 硬守卫 | 守卫只查大写 `META.yaml`，小写 `.meta.yaml` 直写拦截失效 | [ws_guard_hook.py#L164](file:///data/Agent/xufa/workspace/.ws/bin/ws_guard_hook.py#L164), [#L182](file:///data/Agent/xufa/workspace/.ws/bin/ws_guard_hook.py#L182) | 新增 `ws_meta_guard.py` 接入 `ws_hooks_dispatch.py`（不动封存内核） |
| **H-02** | **🔴** | 收尾门禁 | `ws_meta.py seal` 只验自填 `--grade >= 0.8`，可空手绕过全部校验 | [ws_meta.py#L354-L405](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L354-L405) | 强制校验新鲜 `.ws_state/.gate_receipt.json` + 脚本/审稿指纹才允许封印 |
| **H-03** | **🔴** | 提示词/规则 | 常驻规则 152 行超载错号 + 与 `global-ngs-development.md` 正面冲突 + 断链 | [workspace-convention.md#L111-L120](file:///data/Agent/xufa/workspace/.codebuddy/rules/workspace-convention.md#L111-L120), [global-ngs-development.md#L12](file:///data/Agent/xufa/workspace/.codebuddy/rules/global-ngs-development.md#L12), [global-validation.md#L17](file:///data/Agent/xufa/workspace/.codebuddy/rules/global-validation.md#L17) | 常驻规则砍到 ≤ 70 行、双轨定调消冲突、手册拆出按需读、修断链 |
| **H-04** | **🔴** | 验收体系 | 两套验收链分裂；`ws_bio_verifier.py` 只扫 `tables/` 漏掉 `results/**` | [stage_report.md](file:///data/Agent/xufa/workspace/.ws/prompts/stage_report.md), [ws_bio_verifier.py#L30](file:///data/Agent/xufa/workspace/.ws/bin/ws_bio_verifier.py#L30) | 统一为单链 `ws_gate.py`（扫 `results/**/*.{txt,tsv,csv}`）→ `seal` |
| **H-05** | **🟡** | 工具治理 | 38 个脚本中多套学术原型未接入主干，`m1/m2` 几乎空转（1 行/41 行） | `.ws/bin/ws_*.py` vs [.codebuddy/settings.json](file:///data/Agent/xufa/workspace/.codebuddy/settings.json) | 明确三层分层（Active / Sealed / Parked），写 `.ws/TOOLS.md` 减负 |
| **H-06** | **🔴** | 编排隔离 | 规划与执行耦合在单长会话中，缺机器可读契约且压缩后计划丢失 | `plan.md.tmpl`、[.codebuddy/settings.json](file:///data/Agent/xufa/workspace/.codebuddy/settings.json) | `<task>/contract.yaml` + **压缩重注入 Hook** + **独立冷审 Reviewer** |
| **H-07** | **🟡** | 复现证据 | 无运行指纹快照，同需求多次提交无法客观比对“结果是否真的稳定” | 无现成机制 | 新增 `ws_manifest.py`（生成与比对 `results/run_manifest.json`） |

---

### 〇.B 对标 Claude Code / Codex / `/data/Agent/PublicAgents` 的 6 项核心复核校正

对比 `OmicsClaw`（多组学 Harness 重构标杆）、`claude-mem`（Claude Code / Codex 插件 Hook 工程）、`CellAgent` / `OpenHands` / `Biomni` 等开源项目源码，发现纯靠静态文档约束还远远不够，必须补入以下 **6 项业界已验证的底层 Harness 机制**：

1. **校正 1 · 防压缩失忆：Plan/Contract 动态重注入（源自 `OmicsClaw/omicsclaw/planning/injector.py` + CodeBuddy 5.0 `PreCompact`/`UserPromptSubmit` 规范）**
   - **现状盲区**：[.codebuddy/settings.json](file:///data/Agent/xufa/workspace/.codebuddy/settings.json) 原先写了 `"startup|resume"`，经核实 CodeBuddy 5.0 官方 Hooks 规范 `SessionStart` 的 `matcher`（source）**仅支持 `startup`（不存在 `resume|clear|compact`）**，且同一事件下多个 Hook 并行执行不保证顺序。当长会话触发上下文压缩（compact）后，`contract.yaml` 和 `plan.md` 从上下文消失，模型立刻开始“重新自由发挥”。
   - **OmicsClaw 做法**：不把计划留在对话历史里任其被压缩冲掉，而是把计划落盘在工作区外置存储，压缩后在下一轮模型请求前动态重注一份精简 Plan 块，并显式声明**“该契约块优先级高于历史对话里的任何旧讨论”**。
   - **v3.6 升级（单脚本合并 + `PreCompact`/`UserPromptSubmit` 双钩子接力）**：
     - **`SessionStart`（matcher 固定 `"startup"`）**：合并为单脚本 `.codebuddy/hooks/session_context.py`（内部顺序先执行原 `check_inbox.py` 收件箱逻辑，再输出活跃任务 ≤ 30 行契约摘要），杜绝多 Hook 并行竞态；
     - **`PreCompact`（matcher `"manual|auto"`）**：新增 `.codebuddy/hooks/precompact_snapshot.py`，在压缩前将活跃 `wip` 任务的 ≤ 30 行契约锚点（`task_dir`、`mode`、锁定参数与 `seed`、禁止项、当前 `plan.md` 唯一进行中步骤，注明 `Authority: overrides stale chat history`）落盘到 `<task>/.ws_state/contract_snapshot.md`，并更新时间戳 `<task>/.ws_state/.last_compact`；
     - **`UserPromptSubmit`**：将原 `suggest_title.py` 与压缩后重注入合并为单脚本 `.codebuddy/hooks/prompt_guard.py`；仅当检测到 `.last_compact` 新于 `.last_injected` 时，通过 `additionalContext` 注入一次 `contract_snapshot.md` 并刷新 `.last_injected`——实现**压缩后首轮自动单次重注入、平时零上下文开销**。

2. **校正 2 · 防报错死循环与“静默换方法”熔断（源自 `OmicsClaw/OMICSCLAW.md` Rule #4 + `OpenHands` StuckDetector）**
   - **现状盲区**：科研分析漂移有 90% 发生在**报错重试阶段**——某一步脚本或统计报错后，模型为了“交差”，会在不通知用户的情况下静默降低阈值（`FDR` 改 `pvalue`）、删掉报错样本、或换另一种统计包重跑。
   - **OmicsClaw 铁律**：*Report a tool error once with its likely cause. Do not loop failures or silently switch methods or parameters; ask first.*
   - **v3.6 升级**：在 `.codebuddy/settings.json` 启用 **`PostToolUse`** 钩子（matcher 兼容 CLI 与 IDE 双命名：`"Bash|Write|Edit|execute_command|write_to_file|replace_in_file"`）调用 `.ws/bin/ws_loop_guard.py`（从 stdin JSON 读取 `session_id`、无则回退 `CODEBUDDY_SESSION_ID`，并对 `/tmp/ws_loop_state_<sid>.json` 加 `fcntl.flock` 文件锁防并行写坏）：当检测到同一会话连续 ≥ 3 次命令/脚本退出失败，或对同一脚本连续编辑修改 ≥ 4 次仍未跑通时，强制向模型注入熔断指令：**「⚠️ 连续失败/返工熔断：严禁继续试错或私自更换分析方法/放宽阈值，立即停止并向用户汇报 现象→根因→候选方案」**；一旦跑通则自动清零计数器。

3. **校正 3 · 独立冷审 Reviewer Subagent（源自 `OmicsClaw` `module-reviewer` + `CellAgent` `Evaluator`）**
   - **现状盲区**：CodeBuddy 缺少 Antigravity 原生“高级规划模型 vs 执行模型”的物理隔离，如果作者自己写完脚本自己填 `ACCEPTANCE.md` 与 `score: 0.9`，很容易“带着写作偏见自吹放行”。
   - **OmicsClaw 做法**：`module-reviewer` 在独立干净上下文中只读审查 `step` 文件、`report` 与输出指纹，并生成带文件哈希的 `task-review-*.json` 回执；一旦作者后续又改了脚本，旧回执立刻失效。
   - **v3.6 升级**：针对 `L2 bioinfo` 重型任务（尤其是 `exploratory` 探索模式），在确定性预检（`ws_gate.py --skip-review`）通过后，强制插入一道 **「独立冷审 Subagent（只读）」**：只投喂 `contract.yaml`、`scripts/`、`results/run_manifest.json`、`report.md`、图表和 `ACCEPTANCE.md`（**不喂创作过程聊天记录**）；`bio-reviewer` 仅输出结构化 JSON 结论，由主控调用 `ws_gate.py record-review` 客观计算当前 `scripts_sha256` 并落盘为 `<task>/.ws_state/REVIEW_VERDICT.json`，`ws_gate.py` 终检强绑定该指纹防审后偷改。

4. **校正 4 · 大输出卸载防上下文撑爆（源自 `OmicsClaw/omicsclaw/context/offload.py`）**
   - **现状盲区**：生信跑完一个脚本经常往终端打印上千行基因列表、日志或 R 警告，直接塞满模型上下文窗口并把开场规则挤出注意力范围。
   - **v3.6 升级**：强制要求所有分析执行统一通过 `ws_run.py` 或重定向把全量 stdout/stderr 落盘到 `results/logs/<step>.log`，终端只回显退出码 + 末尾 20 行摘要；读取任何表格严禁 `cat`，统一用 `ws_table_peek.py`。

5. **校正 5 · 三档任务分级，消除“微任务摩擦”（源自 `OmicsClaw/OMICSCLAW.md` Rule #8 + `planning/rules.py`）**
   - **教训**：OmicsClaw 在 `planning/rules.py` 中踩过一个坑——**过度苛刻或不分轻重一律套重型模板，反而会逼着模型学会“逃避/绕过工具”**。
   - **v3.6 升级**：把任务明确分成三档，不搞一刀切：
     - **`L0 · 问答/只读查询`**：不建卡、不建 `contract.yaml`；
     - **`L1 · 工程修复/单步轻量修改`（`profile: engineering`）**：建卡（`.meta.yaml`）+ 极简 `contract.yaml`（只填 `profile/mode/expected_outputs/approved`）+ `ws_gate.py --profile engineering`（跳过报告 HTML 与生物证据检查）；
     - **`L2 · 标准/探索生信分析`（`profile: bioinfo`）**：全套闭环（`contract.yaml` 签字批准 + `plan.md` + 压缩重注入 + Mid-Work Gate + `ws_manifest` + 独立冷审 + `ws_gate` + `seal`）。

6. **校正 6 · `ws_meta_guard.py` 精确防误伤边界（源自 `OmicsClaw` Hook 工程化原则）**
   - 严防 PreToolUse 误伤正常开发或脚本工具链：
     - Bash 规则**显式放行**调用 `.ws/bin/ws_meta.py`、`.ws/bin/ws_new_task.sh`、`.ws/bin/ws_board.py` 的合法命令；
     - “未建卡禁止写 `scripts/` / `results/`”仅限定在 **`projects/` 与 `scratch/`** 路径下生效（绝不误伤 `docs/`、`extensions/`、`.ws/`、`/tmp/`）；
     - 保持 `fail-open`：stdin JSON 解析异常时记录 stderr 并放行，绝不因为 Hook 自身故障把整个 IDE 卡死。

---

## 一、现状深度诊断：7 个缺陷的精确代码证据

### `[H-01]` PreToolUse 守卫大小写盲区
- **实证**：[ws_guard_hook.py#L164](file:///data/Agent/xufa/workspace/.ws/bin/ws_guard_hook.py#L164) 与 [#L182](file:///data/Agent/xufa/workspace/.ws/bin/ws_guard_hook.py#L182) 写死匹配 `"META.yaml"`，而实际目录全部是小写隐藏文件 **`.meta.yaml`**；且 `ws_naming_guard.py` 对 `done`/`delivered` 任务直接跳过放行。由于 `ws_guard_hook.py` 在 `SEALED_KERNEL_FILES` 中封存不可改，必须在外围调度器 `ws_hooks_dispatch.py` 接入 `ws_meta_guard.py` 补齐。

### `[H-02]` `ws_meta.py seal` 形同虚设
- **实证**：[ws_meta.py#L354-L405](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L354-L405) 的 `seal_task()` 只校验 `float(grade) < 0.8`，完全不核验 `report.md`、`results/report.html`、`ACCEPTANCE.md`、`ws_script_lint`、`ws_naming_lint` 或 `methods` 是否存在；还把阶段 SOP 提示放在改完 `status=done` 之后才打印。

### `[H-03]` 规则超载、编号错乱与正面冲突
- **实证**：
  - [workspace-convention.md](file:///data/Agent/xufa/workspace/.codebuddy/rules/workspace-convention.md) 共 152 行且 `alwaysApply: true`，第七节编号错乱为 `5B → 5C → 5A → 5A2 → 6 → 7 → 8 → 6 → 6 → 7`；
  - [global-ngs-development.md#L12](file:///data/Agent/xufa/workspace/.codebuddy/rules/global-ngs-development.md#L12)（`alwaysApply: false`）写「锁终点，放路径：中间用什么脚本、几个 rule、什么算法路径，不作规定」，与 `workspace-convention.md` 七B“严禁混写、必须按步骤拆脚本”直接打架；
  - [global-validation.md#L17](file:///data/Agent/xufa/workspace/.codebuddy/rules/global-validation.md#L17) 引用了不存在的 `check_defensive.sh`、`gen_module_docs.py --check`，两份全局规则末尾都引用了不存在的 `codebuddy/docs/NGS*.md`（实际在 `docs/ngs/`）。

### `[H-04]` 两套验收链分裂 + 生物核验路径错位
- **实证**：[stage_report.md](file:///data/Agent/xufa/workspace/.ws/prompts/stage_report.md) 要求跑 `ws_bench.py grade` 出 `.grade_receipt.json`，而 `workspace-convention.md` 第 130 行要求 `ws_acceptance.py` 出 `ACCEPTANCE.md`；同时封存内核 [ws_bio_verifier.py#L30](file:///data/Agent/xufa/workspace/.ws/bin/ws_bio_verifier.py#L30) 只扫描 `task_dir/tables/` 下的 `*.tsv`/`*.csv`，漏掉了标准任务实际存放表和图的 `results/**`（多为 `.txt`/`.tsv`）。

### `[H-05]` 38 个脚本认知债务
- **实证**：`.ws/bin/` 共 38 个脚本，[.codebuddy/settings.json](file:///data/Agent/xufa/workspace/.codebuddy/settings.json) 只挂载了 3 个 Hook；[m1_episodes.jsonl](file:///data/Agent/xufa/workspace/.kb/memory/m1_episodes.jsonl) 只有 1 行、[m2_hypothesis_graph.json](file:///data/Agent/xufa/workspace/.kb/memory/m2_hypothesis_graph.json) 只有 41 行。大量实验性脚本既不自动执行，又在文档中增加模型选择负担。

### `[H-06]` 规划与执行混在超长会话且压缩后丢状态
- **实证**：实测任务会话可达 253 轮；无机器可读的 `contract.yaml`，`SessionStart` 缺少 `compact` 触发，导致中后期参数、输入语义、刻意排除项极易漂移。

### `[H-07]` 缺乏运行复现指纹层
- **实证**：无结构化记录输入大小/哈希、脚本哈希、参数种子与输出表格指纹的 `run_manifest.json`，无法自动化比对重复运行结果的一致性。

---

## 二、Harness v3.6 总体架构蓝图

```mermaid
flowchart TD
    subgraph S1["Stage 1 · 分级建卡与契约锁定 (Plan)"]
        R["极简常驻规则 ≤70行<br/>(workspace-convention.md)"]
        CLS{{"任务分级<br/>L0 问答 | L1 工程 | L2 生信"}}
        CT["建卡 .meta.yaml + .ws_state/.env_check.yaml<br/>签定 <task>/contract.yaml<br/>(locked_skill 锁路径 | exploratory 锁终点)"]
        AP{{"用户确认 ws_gate.py approve<br/>(写入 .ws_state/.contract_approved.json)"}}
    end

    subgraph S2["Stage 2 · 隔离执行 + 运行时双保险"]
        INJ["SessionStart(startup) session_context.py +<br/>PreCompact(manual|auto) 快照 + UserPromptSubmit 单次重注"]
        EX["按 contract.yaml 执行 · 日志卸载 results/logs/<br/>表后 Mid-Work Gate 停顿复核"]
        PRE["PreToolUse 硬守卫<br/>ws_guard_hook + ws_naming_guard + ws_meta_guard<br/>(拦小写 .meta.yaml / 拦未建卡写代码 / 拦自改 approved:true / 拦改已封印任务)"]
        POST["PostToolUse 熔断守卫<br/>ws_loop_guard.py (stdin sid + flock)<br/>(连续失败≥3 或同脚本改≥4次 → 强停汇报, 禁私换方法)"]
    end

    subgraph S3["Stage 3 · 免费预检 → 独立冷审 → 终检封印"]
        MF["ws_manifest.py capture<br/>→ results/run_manifest.json"]
        PREG["ws_gate.py --skip-review<br/>(免费本地预检: lint/命名/表对齐/非空)"]
        REV["L2 独立冷审 bio-reviewer (纯只读)<br/>主控 ws_gate record-review → .ws_state/REVIEW_VERDICT.json"]
        GT["ws_gate.py --task-dir <dir><br/>→ .ws_state/.gate_receipt.json (终检含审稿指纹)"]
        SL["ws_meta.py seal<br/>(硬验 .gate_receipt + scripts_sha256 + review_sha256<br/>→ status=done + 产物只读 + 会话烙印)"]
    end

    R -.-> S1 & S2
    CLS -->|"L0 跳过"| END0["直接回答"]
    CLS -->|"L1 / L2"| CT --> AP
    AP -->|"approved=true"| EX
    INJ -.->|"每次启动/恢复/压缩后重注"| EX
    EX <-->|"每次写/执行前"| PRE
    EX -->|"每次工具返回后"| POST
    EX --> MF --> PREG -->|"未过直接打回执行员"| EX
    PREG -->|"全绿"| REV -->|"block(≤3轮)"| EX
    REV -->|"pass"| GT --> SL
```

### 支柱 1：常驻规则极简分层与冲突清零
1. **重写 `.codebuddy/rules/workspace-convention.md`（`alwaysApply: true`）**：
   - **严格控制 ≤ 70 行**，清晰编号 `1`~`6`：
     1. 任务分级与双门禁（`L0` 直接查、`L1`/`L2` 必建 `.meta.yaml` + `contract.yaml` 且 `approved: true` 才开工）；
     2. 数据只读与软链（`/data/Report` 只读，输入一律 `ln -s` 命名 `input.*`，单任务产物 ≤ 200MB）；
     3. 双轨执行律（命中 `.kb/docs/methods/ROUTER.yaml` 走 `locked_skill` 锁路径直调标准脚本；未命中走 `exploratory` 锁终点，遵循「一语言一文件、统计绘图分离」）；
     4. 日志卸载与中途复核（长输出进 `results/logs/`、查表用 `ws_table_peek.py`、统计表后停顿核对再画图写报告；连续报错 ≥ 3 次禁私换方法，立即汇报）；
     5. 统一收尾门禁（禁直改 `.meta.yaml`；依次 `ws_manifest.py` → `ws_gate.py --skip-review` → L2 冷审/`record-review` → `ws_gate.py` 终检 → `ws_meta.py seal`）；
     6. 低频命令按需查表 [.ws/TOOLS.md](file:///data/Agent/xufa/workspace/.ws/TOOLS.md) 与 `docs/workspace-ops-reference.md`。
2. **拆出按需手册 `docs/workspace-ops-reference.md`**：完整承接原规则里的 pwb 信息卡字段、`.outbox/` 回执、`.kb/` 脚手架入库、MEMEX 细节、`ws_backup`/`ws_migrate`/Git 打 tag 规程。
3. **校正 `global-ngs-development.md` 与 `global-validation.md`**：消除“放路径 vs 锁路径”冲突，删除不存在的 `check_defensive.sh`、`gen_module_docs.py` 与 `codebuddy/docs/` 断链，对齐 `docs/ngs/` 与 `ws_gate.py`。
4. **统一 `.ws/prompts/stage_*.md`**：`stage_accept.md` / `stage_wip.md` / `stage_report.md` 全部对齐到 `contract.yaml` → `ws_manifest.py` → `ws_gate.py` → `ws_meta.py seal` 单链闭环。

### 支柱 2：Plan / Execute 契约隔离 + 压缩重注入 + 死循环熔断
1. **标准契约模板 `.ws/templates/contract.yaml.tmpl`**（及任务下 `<task>/contract.yaml`）：
   ```yaml
   schema_version: 1
   task_id: {{TASK_ID}}
   profile: bioinfo            # bioinfo (L2) | engineering (L1)
   mode: exploratory           # locked_skill（锁路径） | exploratory（锁终点）
   skill_id: null              # mode=locked_skill 时必填
   approved: false             # 禁止 Agent 自改；须经用户确认后执行 ws_gate.py approve 落盘凭据并置 true
   audience_and_question: >-
     <报告读者与核心科学问题>
   inputs:
     - path: input.xxx
       data_type: unknown      # raw_counts | tpm | peaks | bed | bam | summary_table
       species: unknown
       genome: unknown
       n_samples: 0
   parameters:
     seed: 42
     fdr_cutoff: 0.05
     log2fc_cutoff: 1.0
   expected_outputs:
     - results/...
   prohibitions:
     - 禁止未校正 pvalue 冒充 FDR
     - 禁止连续报错后私自更换方法或放宽阈值
   out_of_scope:
     - <刻意排除项>
   ```
2. **Hook 闭环升级（`.codebuddy/settings.json`，每事件合并单脚本防并行竞态）**：
   - **`SessionStart`（matcher 固定 `"startup"`）**：合并为单脚本 `.codebuddy/hooks/session_context.py`（顺序整合原 `check_inbox.py` 逻辑 + 活跃任务 `.ws_state` 契约摘要 ≤ 30 行：`task_dir`、`mode`、锁定参数、当前 `[ ]` 步骤、禁止项，标注 `Authority: overrides stale chat history`）；
   - **`PreCompact`（matcher `"manual|auto"`）**：新增 `.codebuddy/hooks/precompact_snapshot.py`，压缩前将当前活跃任务契约摘要落盘 `<task>/.ws_state/contract_snapshot.md` 并写入 `<task>/.ws_state/.last_compact`；
   - **`UserPromptSubmit`**：将原 `suggest_title.py` 与压缩后重注入合并为单脚本 `.codebuddy/hooks/prompt_guard.py`；仅当 `.last_compact` 新于 `.last_injected` 时注入一次 `contract_snapshot.md` 到 `additionalContext` 并更新 `.last_injected`（平时零额外 token 开销）；
   - **`PostToolUse`**：新增 matcher `"Bash|Write|Edit|execute_command|write_to_file|replace_in_file"`（CLI/IDE 工具名双向兼容）调用 `.ws/bin/ws_loop_guard.py`。从 stdin JSON 读取 `session_id`（无则回退 `CODEBUDDY_SESSION_ID`），并用 `fcntl.flock` 加锁写入 `/tmp/ws_loop_state_<sid>.json`：
     - Bash / `execute_command` 非零退出累计 `consec_fail += 1`，成功则归 `0`；达到 `>= 3` 时输出 `additionalContext` 强制停手汇报；
     - 同一个 `scripts/*` 文件连续 Write/Edit/`write_to_file`/`replace_in_file` 未经成功执行验证达到 `>= 4` 次时同样触发提示，防止盲目改脚本碰运气；
     - 严格 fail-open，绝不因日志或锁读取异常阻塞工具返回。

### 支柱 3：PreToolUse 硬补漏 + `ws_gate.py` + `ws_meta.py seal` 硬耦合
1. **`.ws/bin/ws_meta_guard.py`**（挂在 `ws_hooks_dispatch.py` 链条中，**零修改封存 `ws_guard_hook.py`**）：
   - 拦截 `Write`/`Edit` 直接写小写 `.meta.yaml`（大小写不敏感匹配文件路径尾 `/.meta.yaml` 或 `^(.*/)?\.meta\.yaml$`）及 Bash 重定向/`sed -i`/`python -c` 直改 `.meta.yaml`（**显式白名单放行 `.ws/bin/ws_meta.py`、`.ws/bin/ws_new_task.sh`、`.ws/bin/ws_board.py`**）；
   - **拦截契约自批准漏洞（状态触发式，不误伤规划员建契约）**：放行 `contract.yaml` 尚不存在时的首次创建（且内容不得含 `approved: true`）；拦截两类写入——① 任何把 `approved:` 改为 `true` 的 `Write`/`Edit`/Bash 修改（**批准仅能由 `ws_gate.py approve` 签发**），② 已存在批准凭据 `.ws_state/.contract_approved.json` 后对 `contract.yaml` 的任何修改（批准后契约冻结；修订流程 = `ws_gate.py approve --revoke` 作废凭据 → 改契约 → 用户重跑 approve 重批，实现「修订须重批」）；
   - 拦截向已封印（`status: done|delivered`）任务目录下 `scripts/`、`results/`、`report.md`、`contract.yaml` 的写入；
   - 拦截在 `projects/` 或 `scratch/` 下向没有 `.meta.yaml` 的目录写 `scripts/` 或 `results/` 文件（把建卡门禁变成物理硬拦截；`docs/`、`extensions/`、`.ws/`、`/tmp/` 完全不受影响）。
2. **`.ws/bin/ws_gate.py`**:
   - **用户拍板子命令 `ws_gate.py approve --task-dir <dir>`**：支持 `--revoke` 作废批准凭据（同样须用户在终端执行）；校验非 Agent 自动伪造（要求交互式 TTY 确认，**且拒绝在 `CODEBUDDY_SESSION_ID` 环境变量存在的 Agent 派生进程内执行**），计算 `contract.yaml` 的 `contract_sha256` 写入 `<task>/.ws_state/.contract_approved.json`（含 `approved: true`、`approved_by: "user"`、`contract_sha256`、`approved_at`）并同步更新 `contract.yaml` 的 `approved: true`（`ws_meta_guard.py` 白名单放行 `ws_gate.py approve`）；
   - **收尾核验主命令 `ws_gate.py --task-dir <dir> [--profile bioinfo|engineering] [--legacy] [--skip-review]`**：串联执行并签发 `<task>/.ws_state/.gate_receipt.json`（兼容读取老任务根 `.gate_receipt.json`；含 `ok`、`profile`、`gate_score`、`scripts_sha256`、`review_sha256`、`checks`、`failed_reasons`）：
     1. `meta_check`：`.meta.yaml` 存在、`request` 非空、`methods` 非空且非 `TODO`；
     2. `contract_check`（非 `--legacy`）：`contract.yaml` 存在、`approved: true`、**`<task>/.ws_state/.contract_approved.json` 存在且 `contract_sha256` 与当前 `contract.yaml` 一致**、`expected_outputs` 均存在且非空（或存在对应 `*.skip.txt`）；
     3. `script_lint`：调 `ws_script_lint.py` 要求 `error == 0`；
     4. `naming_lint`（`bioinfo` 且有 `results/`）：调 `ws_naming_lint.py` 要求 `error == 0`；
     5. `report_check`（`bioinfo`）：`report.md` 与 `results/report.html` 存在且 Markdown 表格列数无错位；
     6. `acceptance_check`：`ACCEPTANCE.md` 存在，含图任务必须已完成视觉检验（由 `bio-reviewer` 或人工写入结论，不得留空未填）；
     7. `evidence_check`（`bioinfo`）：扫描 `results/**/*.{txt,tsv,csv}` 与 `tables/`（补齐封存 `ws_bio_verifier.py` 盲区），**硬校验带证据键声明（如 `[表#rows=..]`）的引文存在性与数值匹配**；自由文本基因/通路语义核验仅输出 best-effort `WARN`，不作硬门禁防误报；
     8. `review_check`（未传 `--skip-review` 且属 `reviewer_required_for` 时必检）：校验 `<task>/.ws_state/REVIEW_VERDICT.json` 存在、`verdict == "pass"` 且其 `scripts_sha256` 与当前一致（`engineering` 跳过）。
   - 同时提供子命令 **`ws_gate.py record-review --task-dir <dir> --round <N> --verdict-json <json_str|file>`**：供主控把只读 `bio-reviewer` 输出的 JSON 结论原子落盘为 `.ws_state/REVIEW_VERDICT.json` 并自动绑定实时 `scripts_sha256`。
3. **升级 `.ws/bin/ws_meta.py seal` 与新增 `set-deliverable`**：
   - 强制校验 `<task>/.ws_state/.gate_receipt.json`（或兼容旧根路径）存在、`ok == True` 且**实时重算 `scripts_sha256` 一致**；
   - `--grade` 改为可选（默认取 `.gate_receipt.json` 的 `gate_score`，传入仍须 `>= 0.8`）；
   - 仅当显式传 `--force-reason "<人工批准原因>"` 时允许审计豁免并在 `notes` 留痕；
   - 新增 **`ws_meta.py set-deliverable <task> [--packed <rel>] [--synced-to <path>]`**：并发安全地更新嵌套 `deliverable.packed` / `deliverable.synced_to`（弥补 `atomic_patch_meta` 仅支持顶层键的限制），供 `ws_pack.sh` 与 `ws_deliver.sh` 调用。

### 支柱 4：确定性复现证据层（`.ws/bin/ws_manifest.py`）
- `ws_manifest.py capture --task-dir <dir>` → 生成 `<task>/results/run_manifest.json`（记录 `contract.yaml` 哈希、`mode`/`skill_id`/`parameters`/`seed`、Python/R 版本、`.kb` HEAD、`input.*` 软链目标与大小、`scripts/*` 哈希、`results/` 表头/行数/哈希与图片大小/哈希）。
- `ws_manifest.py diff <A.json> <B.json>` → 精确比对两次运行并输出 `BIT_IDENTICAL` / `SCHEMA_MATCH_VALUE_DIFF` / `DIVERGED`。

### 支柱 5：`.ws/bin/` 38 个脚本三层分层治理
- 新增极简速查卡 **`.ws/TOOLS.md`**，把脚本清晰分为：
  - **Tier 1 · 核心现役**：日常建卡、契约、运行、表查看、门禁、复现、看板、会话、子代理配置同步、交付工具（含新增 `ws_meta_guard.py`、`ws_loop_guard.py`、`ws_manifest.py`、`ws_gate.py`、`ws_agents_sync.py`）；
  - **Tier 2 · 封存内核（只读不动）**：`ws_guard_hook.py`、`ws_bench.py`、`ws_bio_verifier.py`、`ws_contract.py`；
  - **Tier 3 · 挂起原型（`[EXPERIMENTAL]`，不挂入日常必用链，留待后续评估）**：`ws_embodied_plan.py`、`ws_rrsi.py`、`ws_rsiflow_diag.py`、`ws_open_science_wal.py`、`ws_disco_distill.py`、`ws_env_skill_router.py`、`ws_memory.py`（保留按需手工调用）。

---

### 支柱 6：可配置异构多智能体编排（强规划 → 低积分执行 → 强模型冷审打回）

针对 CodeBuddy 不同账号/版本可用模型名称变化的问题，以及「强模型定方案与验货、低积分模型跑执行」的积分优化诉求，在 `.codebuddy/agents/` 引入**配置驱动的多智能体流水线**。

#### 6.1 单一模型配置中心 + 同步器（彻底解耦模型名变化）
1. **配置文件**：提交示例模板 `.codebuddy/agents.config.example.yaml`，本地生效配置 `.codebuddy/agents.config.yaml`（可按需纳入 `.gitignore` 或版本化）；
   ```yaml
   schema_version: 1
   defaults:
     max_review_rounds: 3                # 打回上限（复用 REVIEW.md 断路器）
     auto_escalate_after_failures: 3     # 连续报错 >=3 次自动升档兜底模型
     auto_escalate_on_review_round: 2    # 第1轮审稿未改通，第2轮自动升档接管
     max_parallel_executors: 2           # 受用户全局红线（并发子代理 <=2）约束取上限 2
     reviewer_required_for: [bioinfo_exploratory]
     reviewer_optional_for: [bioinfo_locked, engineering]
   roles:
     bio-scout:                          # 可选侦察员（关闭 enabled: false 即同步移出 agents/）
       enabled: true
       model: "lite"                     # 极速低积分别名（按实机账号可用具体 model ID 覆盖）
       mode: agentic
       permissionMode: plan              # 5.0 规范：以 plan 模式保证只读探查（不暴露写/执行工具）
       tools: [Read, Grep, Glob]
       disable-model-invocation: true    # 仅允许由主控/规划点名委派
       description: 只读探查生产目录、表头与 .kb 先例，回传 <=40 行结构化简报
     bio-planner:
       enabled: true
       model: "reasoning"                # 强推理别名（可选具体强模型 ID 覆盖）
       mode: agentic
       tools: [Read, Grep, Glob, Write]  # 仅写 contract.yaml / plan.md
       disable-model-invocation: false   # 允许用户与自动选择呼出
       description: 依据侦察简报制定 contract.yaml 与 plan.md，不亲自写长分析代码
     bio-executor:
       enabled: true
       model: "lite"                     # 低积分编码别名（默认主力；可换为具体编码模型 ID）
       mode: agentic
       tools: [Read, Grep, Glob, Write, Edit, Bash]
       disable-model-invocation: true
       description: 在独立干净上下文中严格按已批准的 contract.yaml 执行脚本、绘图与报告初稿
     bio-executor-pro:                   # 兜底升档强模型执行员
       enabled: true
       model: "reasoning"                # 强编码/强推理别名（可覆盖为具体旗舰模型 ID）
       mode: agentic
       tools: [Read, Grep, Glob, Write, Edit, Bash]
       disable-model-invocation: true
       description: 兜底升档执行员：当常规执行员触发熔断、审稿返工未通过或高难任务时接管攻坚
     bio-reviewer:
       enabled: true
       model: "reasoning"                # 强推理/多模态别名（看图+冷审；可覆盖为旗舰多模态 ID）
       mode: agentic
       tools: [Read, Grep, Glob, ViewImage] # 纯只读+看图权限（含 ViewImage，物理禁止 Write/Edit/Bash）
       disable-model-invocation: true
       description: 独立冷审脚本、run_manifest、图表与 report.md，仅在回复输出结构化裁决 JSON
   ```
2. **模板与同步脚本（支持项目级 + 全局级跨项目复用）**：
   - 各角色提示词骨架固定存放在 `.ws/templates/agents/<role>.md.tmpl`；
   - **环境解耦提示词规范（重要）**：模板中的角色定义（科学严谨性、输入语义核验、统计绘图分离、冷审独立性）全部写为**跨项目通用的生信分析原则**，只附带一段**条件感知声明**：*「若当前工作区存在 `.ws/bin/` 与 `REVIEW.md`，则自动按 `contract.yaml` / `ws_gate.py` / `REVIEW.md` 契约执行；若在其他外部项目目录下运行，则按通用生信规范与只读审查标准独立工作，不强制依赖 `.ws/`。」*
   - 新增 `.ws/bin/ws_agents_sync.py`：读取 `.codebuddy/agents.config.yaml` 与模板，支持两个作用域渲染：
     - `--scope project`（默认）：渲染到当前项目 **`.codebuddy/agents/<role>.md`**（项目级覆盖全局级）；
     - `--scope user`（需显式加此参数才写入家目录）：一键同步到全局 **`~/.codebuddy/agents/<role>.md`**，使你在其他任何项目/目录中也能直接复用同一套 `bio-planner`/`bio-executor`/`bio-reviewer` 智能体，无需重复定义；
     - 支持 `--dry-run` 与 `--check`（校验配置与已渲染文件是否一致、无未替换占位符；若 `enabled: false` 则跳过或清理对应 `.md`）。
   - **换账号/换模型只需改 1 个 YAML + 跑 1 条 `ws_agents_sync.py`**，绝不手工去改多份 `.md`；在 Antigravity 生态下同理可将同源提示词与只读权限封装为全局自定义 Agent/Plugin 复用。

#### 6.2 为什么采用「3 核心 + 1 可选侦察员」？（角色克制原则）
- **核心 3 角色（`bio-planner` / `bio-executor` / `bio-reviewer`）完全够用**，配合 **1 个可选 `bio-scout`** 防止探索期大目录输出浪费强模型积分：
  - `bio-scout`（极速低积分，只读）：接单时扫生产目录、跑 `ws_table_peek.py` 和查 `.kb/.index.md`，压缩成 ≤ 40 行简报交给 `bio-planner`；
  - `bio-planner`（强模型）：基于简报定下科学口径、`contract.yaml` 和 `plan.md` 交你拍板；
  - `bio-executor`（低积分模型）：在干净独立上下文里吃下 80% 编码、排错、绘图、写 `report.md` 和 `ws_manifest.py capture` 工作（系统提示词硬性禁止改 `contract.yaml` 与调用 `ws_meta.py seal`）；
  - `bio-reviewer`（强模型，纯只读）：在零创作历史上下文里对照 `REVIEW.md` 12 条致命项核验实盘数据、多模态看图、核对报告数值，**只在回复输出结构化裁决 JSON**，由主控调 `ws_gate.py record-review` 写为绑定 `scripts_sha256` 的 `.ws_state/REVIEW_VERDICT.json`（彻底解决只读权限与落盘冲突）。
- **刻意不增设** `plotter` / `report-writer` / `memory-curator` 等过细角色：每多一次跨角色交接都会损失上下文并增加协议成本；脚本层已要求“统计与绘图分离”，`bio-executor` 一个人按步骤跑完即可。

#### 6.3 免费预检前置 + 3 轮打回断路器（既省强模型积分，又防死循环）
1. **先跑免费确定性预检再请强模型验货**：`bio-executor` 完工后，先由本机脚本跑 `ws_gate.py --skip-review`；语法 lint、命名 lint、表头对齐、预期文件缺失等低级错误**直接本地打回 `bio-executor` 修复，零消耗强模型积分**；
2. **强模型独立检验与打回**：机器预检全绿后，才唤醒 `bio-reviewer`（强模型）审科学逻辑、证据一致性和图视检；
   - 若 `verdict: block`：主控把 `REVIEW_VERDICT.json`（含精确 `file:line`）发回 `bio-executor` 定向返工；
   - **硬上限 3 轮**（且第 2、3 轮仅审本轮新增 Diff，非阻断 Nit ≤ 2 条）；第 3 轮仍未过直接置 `blocked` 交由人工裁决；
   - `verdict: pass` 且 `scripts_sha256` 一致后，主控才执行 `ws_meta.py seal` 封印。
3. **宿主降级兼容性**：若实机验证某版本 CodeBuddy 对 `.codebuddy/agents/*.md` 的 `model:` 字段不生效或未支持切换模型，整套编排会自动无损退化为同模型下的**「独立冷上下文 + 只读权限隔离 + 3 轮打回」**，同样显著提升稳定性。

#### 6.4 自动升档兜底机制（`bio-executor` → `bio-executor-pro`）
针对“低积分/轻量模型碰到疑难报错或复杂口径可能执行不下去”的问题，设定 **3 条确定性自动升档条件**（触发即由主控切换派发 `bio-executor-pro`，不再让弱模型原地耗费积分）：
1. **死循环熔断升档**：`bio-executor` 在同一步骤触发 `PostToolUse` 连续失败熔断（连续报错 ≥ 3 次或同脚本连改 ≥ 4 次未通），直接把报错日志、`results/logs/` 末段与 `contract.yaml` 移交 `bio-executor-pro` 攻坚；
2. **审稿返工未通过升档**：`bio-reviewer` 第 1 轮打回后，若 `bio-executor` 修复后仍被第 2 轮 `block`（或直接进入第 2/3 轮复杂逻辑修改），立即升档为 `bio-executor-pro` 接管收尾；
3. **高难任务直通强档**：`bio-planner` 规划期判定涉及复杂跨库整合/疑难统计建模/底层排障时，在 `contract.yaml` 显式标 `executor_tier: pro`，开局直接起用 `bio-executor-pro`。

#### 6.5 受控并行执行白名单（默认单兵、禁止盲目并发）
生信分析具有强上下游依赖，默认采用 **单 `bio-executor` 串行**；仅允许以下 **2 类完全无写冲突场景** 开启多执行员并发（受用户全局红线并发子代理限制，硬上限 `max_parallel_executors <= 2`）：
1. **多物种 / 多独立子队列并行**：如小鼠 vs 大鼠同模板汇总、或多批独立队列各自出表出图，每个子代理必须绑定互不重叠的独占目录（`owned_dir`，如 `results/mouse/` 与 `results/rat/`）；
2. **统计表冻结后的多图并行绘制**：过完 `Mid-Work Gate` 后上游表只读，可并行派发 ≤ 2 个 `bio-executor` 各自负责互不冲突的主题图脚本与子目录。
- **并发硬护栏**：派发前必须显式声明各自 `owned_dir` / 脚本编号；**`scripts/run_all.sh`、`report.md`、`.meta.yaml`、`ACCEPTANCE.md` 等共享文件严禁并行修改，必须等全部并行子代理返回后由主控统一汇总收口**。

#### 6.6 审查分层定责：废除“作者主观自评分”，统一三层检验分工
为消除过去 `report-scoring.md`「作者既写代码又给自己打 `score: 0.9`」、`ws_acceptance.py` Gate 1 与新增 `bio-reviewer` 三者职责重叠打架，明确冻结以下 **三层不重叠分工**：
1. **Layer 1 · 执行员机器预检（`bio-executor` + `ws_acceptance.py` + `ws_gate.py --skip-review`）**：只负责跑确定性脚本校验并自动生成 `ACCEPTANCE.md` 的产物清单与单跑命令，**废除**让作者主观打分写入 META `score` 的做法；
2. **Layer 2 · 独立冷审检验（`bio-reviewer` 强模型，纯只读）**：接管原 Gate 1 中需要高阶判断的**多模态图视检、报告数字与实盘表格核对、`REVIEW.md` 12 条阻断项检查**，并把旧 `report-scoring.md` 的 5 项整理型基线核查点纳入冷审清单（仅 `L2 exploratory` 必跑；`L2 locked_skill` / `L1` 可选）；
3. **Layer 3 · 人类终审（`ACCEPTANCE.md` Gate 2）**：只聚焦业务科学结论与图表样式终裁，不再重复核对低级格式。

---

### 支柱 7：脚本、命名与任务目录归宿规范校准（解决 6 项现实冲突）

针对此前工作空间在脚本文法检查、交付命名与客户打包中的 6 处互相打架或误伤问题，随本轮一并校准：

| 编号 | 原规范冲突 / 缺陷 | 实证位置 | v3.6 校准方案 |
|---|---|---|---|
| **N-01** | `ws_pack.sh` 打包会顺带把 `plan.md`/`contract.yaml`/`.gate_receipt.json`/`REVIEW_VERDICT.json`/`results/logs/`/`run_manifest.json` 塞进客户压缩包；回填 `packed:` 绕过原子锁 | [ws_pack.sh#L104-L106](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L104-L106), [#L141-L153](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L141-L153) | 打包排除清单补全所有内部文件（一切 `.*` 隐藏文件与 `.ws_state/`、`plan.md`、`contract.yaml`、`REVIEW_VERDICT.json`、`results/logs/`、`results/run_manifest.json`）；回填 `packed:` 改调新增的 `ws_meta.py set-deliverable`（支持嵌套键原子写入） |
| **N-02** | 任务根目录散落 `.meta.lock`、`.meta.rev`、`.env_check.yaml`、`.gate_receipt.json`、`REVIEW_VERDICT.json` 等过多机器控制文件 | 任务根布局 | **引入 `<task>/.ws_state/` 隐藏状态子目录**，集中存放锁、版本号、环境核验（同步更新 `ws_board.py` `api_accept`）、门禁回执与审稿回执（读写同时兼容老任务根目录，不破坏已有 55 个任务）；任务根只保留人读文件（`.meta.yaml`、`contract.yaml`、`plan.md`、`report.md`、`ACCEPTANCE.md`、`scripts/`、`results/`、`input.*`） |
| **N-03** | `ws_naming_lint.py` 写死表后缀必须为 `.txt`，把 `.tsv`/`.csv` 全判 ERROR 阻断 | [ws_naming_lint.py#L41-L42](file:///data/Agent/xufa/workspace/.ws/bin/ws_naming_lint.py#L41-L42) | 将 `TABLE_RE` 放宽为 `\.(?:txt|tsv|csv)$`，保持结构语义要求不变，不再误杀 `.tsv`/`.csv` |
| **N-04** | `ws_script_lint.py` 强制引用 `env.R`，但 `ws_naming_lint.py` 把 `env.R`/`common.R` 判为 `SCRIPT_NAME_FORMAT` ERROR | [ws_naming_lint.py#L39-L40](file:///data/Agent/xufa/workspace/.ws/bin/ws_naming_lint.py#L39-L40) vs [ws_script_lint.py#L69-L75](file:///data/Agent/xufa/workspace/.ws/bin/ws_script_lint.py#L69-L75) | 在 `ws_naming_lint.py` 显式白名单放行 `env.R` 与 `common.R`（不区分 `.r`/`.R`） |
| **N-05** | `DOMAINS` 仅 23 个词、缺 smallRNA/可视化词且每张 PNG 缺 PDF 就刷 WARN（单任务刷出 100+ WARN） | [ws_naming_lint.py#L28-L35](file:///data/Agent/xufa/workspace/.ws/bin/ws_naming_lint.py#L28-L35), [#L170-L177](file:///data/Agent/xufa/workspace/.ws/bin/ws_naming_lint.py#L170-L177) | 扩充 `DOMAINS`（纳入 `smallrna`/`mirna`/`cfrna`/`igv`/`pca`/`cor`/`volcano`/`heatmap`/`venn`/`tpm`/`count`/`rfam`/`seqlen`/`complexity`/`replicate`/`timeseries`/`blast`/`hcc`/`ppi`/`chip`/`cuttag`/`atac`/`rna`/`m6a` 等，支持外部 `.ws/naming_domains.yaml` 扩展）；`MISSING_VECTOR_PDF` 改为 `INFO` 提示（仅当 `contract.yaml` 声明 `deliver_pdf: true` 时才报 WARN） |
| **N-06** | `ws_meta.py` 只读锁定仍写死旧目录 `results/tables` + `results/figures`；`ws_script_lint.py` 检查嵌入 R 时未跳过 Python 注释 | [ws_meta.py#L225-L227](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L225-L227), [ws_script_lint.py#L53-L56](file:///data/Agent/xufa/workspace/.ws/bin/ws_script_lint.py#L53-L56) | `lock_artifacts_readonly()` 改为递归锁定 `report.md`、`ACCEPTANCE.md` 及整个 `results/` 下非 `logs/` 产物（兼容主题子目录）；`ws_acceptance.py` 同步兼容同目录配对与跨 `tables/figures` 配对；`ws_script_lint.py` 检测 R 嵌入前先剔除 Python `#` 注释行 |

---

## 三、实施 Agent 核对与分步部署路线

> **⚠️ 实施红线**：严禁修改 `projects/` 下任何已有 55 个任务的数据与 `.meta.yaml`；严禁改动 `ws_guard_hook.py`、`ws_bench.py`、`ws_bio_verifier.py`、`ws_contract.py` 这 4 个封存文件。

### Step 0：核对校正（规范已对齐，施工前补完实机项）
> 备注：CodeBuddy 5.0 官方 Hooks（`SessionStart` 仅支持 `startup`、`PreCompact`+`UserPromptSubmit`、多 Hook 并行合并）与 Subagents frontmatter（PascalCase `tools`、`disable-model-invocation`、`permissionMode: plan`）已在 **v3.6 终版蓝图**完成校准；实施 Agent 动手前仅需核实并反馈以下实机项：
1. 核查 `.codebuddy/settings.json` 当前 Hook 的真实 stdin/stdout JSON 字段（对比 `check_inbox.py`、`ws_hooks_dispatch.py`），确保合并脚本 `session_context.py`（`SessionStart`）、`precompact_snapshot.py`（`PreCompact`）、`prompt_guard.py`（`UserPromptSubmit`）与 `ws_loop_guard.py`（`PostToolUse`）输出格式与宿主完全匹配；
2. 核查 `ws_meta_guard.py` 对 Bash 工具命令的白名单逻辑，确保正常调用 `ws_meta.py` / `ws_new_task.sh` / `ws_board.py` 与编辑 `extensions/`/`docs/`/`.ws/` 绝不误拦；
3. 核查 `ws_gate.py --legacy` 对历史任务目录的只读兼容性；
4. 核对 `docs/ngs/NGS开发规范.md` 与 `docs/ngs/NGS验收规范.md` 真实路径与内容，校正规则引用；
5. **实机探测当前 CodeBuddy 子代理与 `model:` 字段支持情况**：先确认用户当前账号可用的强模型 / 低积分模型真实 ID 字符串，并用最小 `.codebuddy/agents/` 测试文件实测委派调用是否被宿主正常识别。

### Step 1：规则瘦身、消冲突与提示词/Hook 配置统一
- 重写 `.codebuddy/rules/workspace-convention.md`（≤ 70 行）并拆出 `docs/workspace-ops-reference.md`；
- 校正 `global-ngs-development.md` 与 `global-validation.md`；
- 统一 `.ws/prompts/stage_accept.md`、`stage_wip.md`、`stage_report.md`；
- 合并生成 `.codebuddy/hooks/session_context.py`（整合 `check_inbox.py` + 活跃契约）、新增 `.codebuddy/hooks/precompact_snapshot.py`、合并生成 `.codebuddy/hooks/prompt_guard.py`（整合 `suggest_title.py` + 压缩后单次重注），并更新 `.codebuddy/settings.json`（`SessionStart` 固定 `startup`、新增 `PreCompact(manual|auto)`、新增 `PostToolUse` 双向 matcher 挂载 `ws_loop_guard.py`）。

### Step 2：硬守卫、熔断器、契约、复现清单、多智能体同步、门禁与规范校准落地
- 新增 `.ws/templates/contract.yaml.tmpl`；
- 新增 `.ws/bin/ws_meta_guard.py` 并串入 `ws_hooks_dispatch.py`；
- 新增 `.ws/bin/ws_loop_guard.py`；
- 新增 `.ws/bin/ws_manifest.py` 与 `.ws/bin/ws_gate.py`（支持 `approve`/`approve --revoke`、`--skip-review` 与 `record-review` 子命令，状态回执优先存 `.ws_state/` 并兼容读根目录）；
- 升级 `.ws/bin/ws_meta.py`：`seal_task()` 硬验 `.ws_state/.gate_receipt.json` + `scripts_sha256`，`lock_artifacts_readonly()` 递归锁定 `results/` 主题产出（排除 `logs/`），新增 `set-deliverable` 原子修改嵌套 `deliverable`，锁/版本号支持 `.ws_state/`；
- 按支柱 7 修复 `.ws/bin/ws_pack.sh`（排除所有内部控制文件与 `.ws_state/`，回填改调 `ws_meta.py set-deliverable`）、`.ws/bin/ws_board.py`（`api_accept` 写 `.ws_state/.env_check.yaml`）、`.ws/bin/ws_naming_lint.py`（放行 `.tsv`/`.csv`/`env.R`/`common.R`、扩充域词表、降噪 PDF 告警）、`.ws/bin/ws_script_lint.py`（过滤注释误判）与 `.ws/bin/ws_acceptance.py`；
- 新增 `.codebuddy/agents.config.example.yaml`、`.codebuddy/agents.config.yaml`（按当前账号实测模型 ID 填写）、`.ws/templates/agents/{bio-scout,bio-planner,bio-executor,bio-executor-pro,bio-reviewer}.md.tmpl` 与 `.ws/bin/ws_agents_sync.py`（支持 `--scope project|user`），生成 `.codebuddy/agents/*.md`；
- 在 `/tmp/` 建立测试夹具跑通全部正反例。

### Step 3：工具治理与文档收口
- 新增 `.ws/TOOLS.md`（纳入 `ws_agents_sync.py`），更新 `HARNESS.md`、`README.md` 工具一览及 `docs/交付命名规范.md`（同步 `.tsv`/`.csv` 与扩充域词表），完成全量回归并分批提交。

---

## 四、总设计师验收 Pass Gate（14 条硬性可验证门禁）

| # | 验收门禁 | 验证方式（在 `/tmp/` 夹具或只读态运行） | 必须满足的通过标准 |
|---|---|---|---|
| **G-01** | **封存内核零改动** | `git diff <基线>..HEAD -- .ws/bin/ws_guard_hook.py .ws/bin/ws_bench.py .ws/bin/ws_bio_verifier.py .ws/bin/ws_contract.py` | **完全空输出**（0 字节改动） |
| **G-02** | **常驻规则瘦身与无断链** | `wc -l .codebuddy/rules/workspace-convention.md`；检查三份规则文件内引用的全部路径/脚本 | ≤ 70 行，编号顺序无错乱；`global-*.md` 零失效脚本与路径引用；双轨制无冲突 |
| **G-03** | **Hook 补漏：小写 `.meta.yaml` 与契约自批拦截** | 喂入模拟 `Write`/`Edit` 改 `.meta.yaml`、`contract.yaml` 写入 `approved: true`、已批准后修改 `contract.yaml`、以及 `Bash` 执行 `echo x > foo/.meta.yaml` 的 stdin JSON 到 `ws_hooks_dispatch.py` | 均返回 `decision: "block"`（rc=2）；而 `contract.yaml` 首次创建（`approved: false`）、`ws_meta.py patch`、`ws_board.py`、`ws_gate.py approve`、`extensions/` 编辑正常返回 `allow`（rc=0） |
| **G-04** | **Hook 护栏：未建卡写代码 & 改已封印任务** | 在 `/tmp/` 或模拟 `projects/` 路径构造无卡目录与 `status: done` 目录，测试写入 `scripts/01_x.R` | 均被 `ws_meta_guard.py` 硬阻断（rc=2）；正常 `wip` 有卡目录放行 |
| **G-05** | **门禁正反例、用户拍板凭据与冷审记录 (`ws_gate.py`)** | 对缺 `contract.yaml` / 自改 `approved: true` 但缺 `.contract_approved.json` / 缺 `ACCEPTANCE.md` 的夹具与完备夹具分别运行 `ws_gate.py`、`approve` 与 `record-review` | 残缺或自批夹具返回 `ok: false`（退出码非 0）；`ws_gate.py approve` 生成 `.ws_state/.contract_approved.json`（含 `contract_sha256`）；`record-review` 写入 `.ws_state/REVIEW_VERDICT.json`；完备夹具生成 `.ws_state/.gate_receipt.json` 且 `ok: true` |
| **G-06** | **`seal` 防绕过与防篡改校验** | 无 `.ws_state/.gate_receipt.json` 时运行 `ws_meta.py seal --grade 0.95`；过门禁后修改 `scripts/` 中 1 字符再直接跑 `seal` | 两次均**必须拒绝封印**（不得允许 `--grade` 绕过；脚本改动后必须重跑 `ws_gate.py`） |
| **G-07** | **复现清单 (`ws_manifest.py`)** | 对两个相同 `/tmp/` 夹具跑 `capture` + `diff`；修改其中 1 个表 1 行后再跑 `capture` + `diff` | 相同返回 `BIT_IDENTICAL`；篡改后精准识别 `SCHEMA_MATCH_VALUE_DIFF` / `DIVERGED` 与差异文件 |
| **G-08** | **现有系统零回归** | `python3 -m py_compile .ws/bin/*.py`、`bash .ws/bin/ws_check.sh`、`python3 .ws/bin/ws_board.py --self-test` | 全部零报错退出，看板与已有 55 个任务完全正常 |
| **G-09** | **防压缩失忆：PreCompact + UserPromptSubmit 两步接力实测** | 模拟先触发 `PreCompact(manual|auto)` 调用 `precompact_snapshot.py`，再紧接触发 `UserPromptSubmit` 调用 `prompt_guard.py`（并连续再触发第 2 次 `UserPromptSubmit` 验证幂等不重复注入） | 第 1 次 `PreCompact` 生成 `.ws_state/contract_snapshot.md` 与 `.last_compact`；紧接第 1 次 `UserPromptSubmit` 输出 ≤ 30 行合法 JSON `additionalContext` 并更新 `.last_injected`；第 2 次 `UserPromptSubmit` 不再重复注入契约 |
| **G-10** | **PostToolUse 死循环熔断与双端命名兼容实测** | 模拟带 `session_id` 的连续 3 次非零退出的 `Bash`/`execute_command` PostToolUse payload 喂给 `ws_loop_guard.py`（覆盖 `fcntl.flock` 状态读写），再喂 1 次 rc=0 | 第 3 次必须触发熔断停手警告；成功 1 次后状态计数器自动清零 |
| **G-11** | **多智能体配置同步与权限隔离** | 修改测试模型 ID 后运行 `ws_agents_sync.py` 与 `--check`；测试 `--scope user --dry-run`；核查 `.codebuddy/agents/*.md` | 五角色（含 `bio-executor-pro` 与 `enabled: false` 删文件清理测试）按 5.0 frontmatter 渲染无误（PascalCase `tools`、`disable-model-invocation`、`lite`/`reasoning` 别名）；`bio-reviewer.md` 工具白名单不含 `Write`/`Edit`/`Bash` 且含 `ViewImage`；跨项目环境感知条款清晰 |
| **G-12** | **CodeBuddy 实机子代理委派验证** | 在具备 `Agent` 工具的主对话模式下实际调用一次 `bio-scout` 或 `bio-reviewer`（附实测日志/模型路由反馈） | 确认主 Agent 具备 `Agent` 工具且宿主正确识别 `.codebuddy/agents/` 定义并按只读边界完成一次独立子代理返回 |
| **G-13** | **交付包防泄漏 & 主题目录只读锁** | 对含 `contract.yaml`/`plan.md`/`.ws_state/`/`results/logs/`/`results/deg/` 的 `/tmp/` 夹具跑 `ws_pack.sh` 与 `seal` | 压缩包内**零内部文件与日志**，且 `ws_meta.py set-deliverable` 成功原子回填嵌套 `deliverable.packed`；`results/deg/` 下表图被锁定为只读 |
| **G-14** | **命名与脚本检查器校准** | 对含 `env.R`、`deg.a_vs_b.sig.tsv`、`smallrna.qc.summary.csv`、`mouse.tpm.violin.png` 的 `/tmp/` 夹具运行 `ws_naming_lint.py` 与 `ws_script_lint.py` | 全部 `error_count == 0` 且无 `DOMAIN_NOT_REGISTERED` / `MISSING_VECTOR_PDF` 刷屏噪声 |
