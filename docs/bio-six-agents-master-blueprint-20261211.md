# 六角色多组学智能体架构、容错免疫与统一交付总蓝图（v1.1 · 2026-12-11）

> **定位**：总设计师 & 项目验收官交付的**唯一权威总蓝图**（v1.1 已吸收外部架构评审全部合理建议：去 `Bash` 轻量化 `bio-reporter`、确定性脚本装配与风格 Lint、大纲人审轻停顿、2 轮 Critic 回环与上下文预算约束；完整合并且取代此前 3 份分拆草稿，并与 [eal-self-learning-architecture-20261211.md](file:///data/Agent/xufa/workspace/docs/eal-self-learning-architecture-20261211.md) 配套协同）。  
> **阅读方式**：本文件已消除全部跨文档口径差异，可直接交由评估/施工 Agent 复核并分批落地。

---

## Part I · 六角色「多组学科学家与工程师」总架构与端到端闭环

### 1.1 三层职责分离原则（Right Altitude）

1. **第 1 层 · 角色常驻层**（6 份 `.ws/templates/agents/bio-*.md.tmpl` · 各约 45–60 行）：只写跨单组学/多组学/未知领域 100% 通用的**职业定位 + 6 大通用科学不变量 + 工程/写作硬纪律 + 盲区自知与安全出口协议**，绝不硬编码具体组学软件包。
2. **第 2 层 · 任务按需专长层**（EAL 配方卡 `.kb/recipes/` + 正式 Skill + MEMEX）：由 `ws_learn.py advise` 按需注入 ≤25 行 `.ws_state/eal_advice.md`，平时 0 占用、陌生领域 0 偏见。
3. **第 3 层 · 确定性护栏层**（`ws_gate.py`、`ws_loop_guard.py`、`ws_meta_guard.py`、`ws_hooks_dispatch.py`、**新增 `ws_delivery_build.py` + `ws_report_lint.py`**、`ws_pack.sh`）：所有可程序化判定（物理熔断锁、契约哈希、表对齐、证据键行数、全图覆盖、**目录拷贝装配、AI 套话/Emoji/绝对路径/闭包校验**）全部由确定性代码强制执行，彻底解放 LLM 上下文。

### 1.2 端到端六角色协作与科研批判 + 统一交付闭环

```text
  [1. 侦察 bio-scout] ──► [2. 前置规划 bio-planner (模式A)] ──► (用户批准契约)
                                                                       │
                                                                       ▼
                                                            [3. 执行 bio-executor / pro]
                                                                       │
        ┌──── 触点 A · Mid-Work Gate（各模态统计表刚出炉、尚未画全套终图）──────┐
        │  强制产出「多组学数据全景体检汇总（Data Health & Summary）」；        │
        │  若发现数据严重失真、跨模态交集坍塌或强烈偏离预期：                    │
        │  → 立刻中途刹车，提交 bio-planner (模式B) 做诊断与备选方案交你拍板    │
        └──────────────────────────────┬───────────────────────────────────────┘
                                       ▼ (正常产出 results/ 内部计算全量成果与技术底稿)
                            [4. 冷审与质疑 bio-reviewer (模式A)]
                             ├─ 六维技术冷审与血缘追链：verdict = pass | block
                             └─ 魔鬼代言人「批判性质疑」：scientific_critique
                                       │ (pass：确认结果计算真实可信后)
                                       ▼
        ┌──── 触点 B · 结题科学复盘 bio-planner (模式B · 复盘破局模式) ──────────┐
        │  输入：数据全景汇总 + 原始科学假设 + reviewer 的 scientific_critique   │
        │  输出：预期对齐分档 + 三层归因排查树 + 2~3 套带判别标准「下一步方案」 │
        └──────────────────────────────┬───────────────────────────────────────┘
                                       ▼ (科学结论定调，移交声明式撰稿与确定性交付)
                      [5. 主编撰稿 bio-reporter (无 Bash)]
                       ├─ 复杂报告先出 ≤30 行 delivery_outline.yaml（大纲人审拍板）
                       ├─ 消费技术底稿与数据全景汇总（禁重算原始大表），亲看代表性实图
                       └─ 只产声明式：delivery_manifest.yaml + report_spec.yaml + report.md
                                       │
                                       ▼
                [6. 确定性装配与质控引擎 ws_delivery_build.py + ws_report_lint.py]
                 ├─ 校验 results/ 存在与 SHA → shutil.copy2 1:1 建树 delivery/
                 ├─ 代码硬检：零绝对路径、闭包存在、零 Emoji、零 AI 套话、列释义覆盖率
                 └─ 调用 reporter(sci_v1 + lite) 渲染 delivery/report.html
                                       │
                                       ▼ (可选 · 正式客户交付时触发 ≤2 轮 Critic)
                      [7. bio-reviewer (模式B · 报告稿件 Critic)]
                       └─ 只读审阅小白可读性/无乱比喻/口径一致（超 2 轮强制停机交人定）
                                       │
                                       ▼
                       [8. ws_gate.py + ws_pack.sh + seal]
                             └─ 打包 delivery/ → 客户交付包 + EAL 沉淀
```

### 1.3 贯穿全流程的「6 大多组学通用科学不变量」

1. **输入假设与模态分布不变量**：适配各模态统计分布假设（离散计数 / 连续强度 / 成分比例 / 区间坐标 / 临床表型）与独立重复数，小样本/批次共线时降级声明边界。
2. **跨组学样本与特征对齐不变量**：区分 `paired` vs `unpaired`、记录跨模态交集损耗；`区间↔基因↔蛋白↔代谢物` 桥梁做合法聚合去重，防多对多隐蔽膨胀。
3. **守恒与转换损耗不变量**：过滤、归一、去批与 ID/坐标转换前后必打印保留数量与损耗率，异常陡降立即停查。
4. **方向、量纲与口径不变量**：组间对比方向（谁减谁）、各模态独立归一化后再整合、图配色语义与正文一致。
5. **血缘与可复现不变量**：`input → scripts → results → report` 全链路可溯源且固定随机种子。
6. **阴性诚实与跨模态正交审视不变量**：无显著差异诚实报空；跨模态矛盾时辨析技术错配 vs 真实调控机制，严禁挑选性汇报。

### 1.4 六角色配置总表（[.codebuddy/agents.config.yaml](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml) 变更规格）

| 角色 | `model` 档位（优先序） | 工具权限（`tools`） | 关键变更说明 |
|---|---|---|---|
| **`bio-scout`** | 轻量侦察档（`hy4flash-free` 等） | `[Read, Grep, Glob]` + `permissionMode: plan` | 权限不变；补足跨模态配对/尺度侦察与不可直读标注「未核实」。 |
| **`bio-planner`** | 强推理档（`glm-5.3` 等） | `[Read, Grep, Glob, Write]` | 权限不变；明确 **模式 A（含划定 `client_deliverables`）+ 模式 B（预期复盘+下一步建议）**。 |
| **`bio-executor`** | 常规执行档（`hy4flash-free` 等） | **`[Read, Grep, Glob, Write, Edit, Bash, ViewImage]`** | **[agents.config.yaml#L41](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L41) 补齐 `ViewImage`**；产 `results/` + 数据全景体检，不越权组装客户 `delivery/`。 |
| **`bio-executor-pro`** | 强攻坚档（`glm-5.3` 等） | **`[Read, Grep, Glob, Write, Edit, Bash, ViewImage]`** | **[agents.config.yaml#L48](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L48) 补齐 `ViewImage`**；**100% 自包含**，专注熔断/高难/审稿销项。 |
| **`bio-reviewer`** | 强冷审多模态档（`glm-5.3` 等） | `[Read, Grep, Glob, ViewImage]` | 权限不变；**双模式**：模式 A 技术冷审 + `scientific_critique`；新增模式 B 报告稿件 Critic（≤2 轮硬上限）。 |
| **`bio-reporter`** *(新增)* | 强多模态撰稿档（`glm-5.3` 等） | **`[Read, Grep, Glob, ViewImage, Write, Edit]`** *(去 `Bash`)* | **最小权限隔离**：剥离 `Bash` 杜绝 LLM 误删 `results/` 或裸跑 `cp`；只产声明式大纲/清单/`report_spec.yaml`，保留 `Edit` 以支持按 Critic 反馈做局部润色修订；装配与 R 渲染全交 `ws_delivery_build.py`。 |

---

## Part II · 交付目录权责、交付口径闭包与 `reporter` 统一引擎

### 2.1 关键设计决策：谁来管最终交付目录结构？如何与 `bio-reporter` 对齐？

为了**既让客户拿到章节清晰、干净对齐的目录树，又不破坏工作区内 `results/` 与 `run_manifest.json` 的计算血缘指纹**，本蓝图确立 **「内部计算 `results/` vs 客户交付 `delivery/` 双视图分离架构」**：

| 阶段与责任主体 | 管什么 | 不管什么（防打架边界） |
|---|---|---|
| **1. `bio-planner`（定交付范围）** | 在 `contract.yaml` 中明确列出 `client_deliverables`（哪些终态结果与图要给客户）与内部中间产物边界。 | 不决定最终交付文件夹美观命名。 |
| **2. `bio-executor / pro`（算内部底盘）** | 严格在 `results/` 下按技术管线生成全部原始表、图与过程日志，供 `bio-reviewer` 和 `run_manifest.json` 审计。 | **严禁**为了排版好看删改或挪动 `results/`，也不管打包目录美化。 |
| **3. `bio-reporter`（内容主编 & 声明式结构决策）** | **不亲自调 Shell 拷文件**，专注于人类语言架构与图文解读：<br>① **复杂报告大纲轻停顿（L0 人审）**：当报告包含 ≥3 个结果板块或属于正式客户交付时，先输出 ≤30 行 `delivery_outline.yaml`（章节树 + 每章对应交付文件 + 核心 KPI）停顿交用户 10 秒确认，单板块微报告跳过免摩擦；<br>② 产出声明式 **`delivery_manifest.yaml`**（映射 `src -> delivery/<chapter_dir>/<file>` 与导览说明）与 **`report_spec.yaml`**（撰稿）。 | **无 `Bash` 权限**；不亲自 `cp`/`mkdir`/直接修改 `results/`、也不直接运行 `Rscript`。 |
| **4. `.ws/bin/ws_delivery_build.py`（确定性装配与渲染引擎 · 新增）** | 接管全部机械文件系统操作：<br>① 读 `delivery_manifest.yaml`，核查源文件存在性并记录 `results/` 与 `delivery/` 双侧 SHA-256；<br>② 确定性 `shutil.copy2` 建树 `<task>/delivery/`（按章节 1:1 编号：`report.html`、`README_交付说明.txt`、`01_QC/`、`02_DiffAnalysis/`…）并严排 `scripts/`、`logs/`、`.ws_state/`；<br>③ 调 `ws_report_lint.py` 质检通过后，激活 `/data/InHousePackages/reporter` 执行 `render_spec()` 产出 `delivery/report.html`。 | 不擅自改写报告正文文字。 |
| **5. `ws_pack.sh`（终检校验并打包）** | 核查现有 [ws_pack.sh#L105-L142](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L105-L142) 直接扁平打包任务根且未排 `report_spec.yaml`。升级为：<br>① 打包前复用 `ws_report_lint.py` 执行「交付口径闭包与纯相对路径硬校验」；<br>② **若存在 `delivery/` 目录，则只以 `delivery/` 为根打客户包**（若需源码可通过 `--include-scripts` 另附）；<br>③ 历史无 `delivery/` 任务保持向后兼容打包但补充排除 `report_spec.yaml`、`delivery_manifest.yaml`、`delivery_outline.yaml`。 | 不改动包内正文文字。 |

### 2.2 「交付口径闭包」「纯相对路径」与风格 Lint 代码化（`.ws/bin/ws_report_lint.py`）

遵循业界“能用确定性规则判定的绝不靠 Prompt 祈祷”共识，把原先塞给提示词的机械检查收编为统一轻量脚本 **`.ws/bin/ws_report_lint.py`**（由 `ws_delivery_build.py` 与 `ws_pack.sh` 共同调用），覆盖 **5 项硬/软检查**：
1. **零服务器绝对路径硬拦截（`ERROR`）**：扫描 `report_spec.yaml`、`delivery/report.html` 与 `report.md`，命中 `/data/`、`/home/`、`/volume1/`、`/opt/`、`file://` 等内网路径直接报错 `DELIVERY_ABS_PATH_LEAK` 阻断；
2. **交付口径闭包与存在性硬拦截（`ERROR`）**：校验 `delivery_manifest.yaml` 中所有 `delivery_target` 与 `report_spec.yaml` 内全部 `file` / `path_note` / 链接 100% 落在 `delivery/` 内且文件真实存在，禁止引用未交付的 `results/` 中间表或上游原始 FASTQ/BAM 路径（方法文字只允许概念概括）；
3. **Emoji 码点硬拦截（`ERROR`）**：正则扫描 Unicode Emoji 区块，杜绝交付报告出现装饰表情；
4. **AI 腔高频套词正则扫描（`ERROR`/`WARN`）**：配置化禁用词表扫描（如 `综上所述|值得注意的是|赋能|凸显了|奠定了?坚实基础|具有重要.*转化价值|首先.*其次.*最后`），命中直接打回改写；
5. **比喻高危句式 & `explain_inline` 列覆盖率审查（`WARN`）**：扫描疑似比喻句式（如 `好比|就像把.*比作`）提示复核，并核对交付表列名在 `TableExplain.xlsx` + `explain_inline` 中的释义覆盖率，防止遗漏给小白的字段说明。

### 2.3 `/data/InHousePackages/reporter`（v0.2.0）统一引擎与 2 处轻量补丁

基于对 [DESCRIPTION](file:///data/InHousePackages/reporter/DESCRIPTION)、[README.md](file:///data/InHousePackages/reporter/README.md)、[功能速查.md](file:///data/InHousePackages/reporter/docs/%E5%8A%9F%E8%83%BD%E9%80%9F%E6%9F%A5.md) 与 [R/spec.R](file:///data/InHousePackages/reporter/R/spec.R) 的核查，直接锁定该包作为全团队唯一 HTML/PDF 渲染执行层（`style: sci_v1` + `engine: lite` + `cover_mode: first_block`，跨客户仅切换 `theme.preset: smzy|jinyu|blank`），并补齐 2 处轻量适配：

1. **补丁 1 · 扩展 `/data/InHousePackages/reporter/R/spec.R#L370-L443` 的 7 项 YAML 原语（约 60–80 行，100% 向后兼容）**：
   把包里已经导出在 `NAMESPACE` 中的现成组件接进 `render_spec()`：① `subsection: {title, desc}`；② `callout: {type, title, text}`；③ `details: {summary, content}`；④ `kv_table: {title, items}`；⑤ `figure.file`（精确单图路径，兼容 `dir + pattern`）；⑥ `kpi.items`（支持任意数字/文本 KPI 卡，突破现行只算 `rp_pct_mean` 限制）；⑦ `table.explain_inline: {列名: "直白中文解释"}`（叠加到 `TableExplain.xlsx` 注册表上，确保所有新自定义表的列都有小白释义）。
   - **关键路径适配注意**：在工作区内渲染时，`report_spec.yaml` 的 `result:` 可直接指向 `<task>/delivery`（从而保证 `reporter` 写进表格溯源与 `path_note` 的路径天然相对于交付包根目录，同时与客户交付文件夹 1:1 对齐！）。
2. **补丁 2 · 工作区 `ws_report.sh` 与 `ws_pack.sh` 双轨协同（v1.1 复核修正：渲染入口唯一）**：
   - `ws_report.sh` 检测到 `<task>/report_spec.yaml` 时，**仅作薄壳转发调用 `ws_delivery_build.py`**（渲染入口唯一，杜绝双渲染路径）；`ws_delivery_build.py` 读取 `.ws/config.yaml` 的 `paths.reporter_pkg_dir`（默认 `/data/InHousePackages/reporter`）激活 R 环境运行 `reporter::render_spec()` 输出 `delivery/report.html`。**禁止向 `results/` 镜像任何文件**（守护 `SYS-G9` results/ SHA 不变断言）；旧门禁路径兼容由 `ws_gate.py` 直接读取 `delivery/report.html` 解决。同步 `report.md` 供 `ws_gate.py` 核对；无 `report_spec.yaml` 的老任务继续走原有 Python 渲染。
   - `ws_meta_guard.py` 补充规则：`status: done|delivered` 封印后，同步把 `delivery/`、`report_spec.yaml`、`delivery_manifest.yaml` 设为只读拦截区。
   - **`BUG-R1`~`R4` 与 `GAP-R1` 权威出处**：[docs/reporter-pkg-spec-bugs-and-fix-plan-20261211.md](file:///data/Agent/xufa/workspace/docs/reporter-pkg-spec-bugs-and-fix-plan-20261211.md)。**修复已完成**（reporter 包 commit `a936a77`，2026-12-11；包内 testthat 1726 tests 全绿实测通过），5.2 P1 与 `SYS-G7` 中对应项视为已交付，剩余工作仅限接线验证。

### 2.4 `bio-reporter` 写作与 Critic 质量分工（语义归 LLM + 规则归 `ws_report_lint.py`）

- **语义层（由 `bio-reporter` Prompt + 可选 `bio-reviewer` 模式 B Critic 把关，上限 ≤2 轮防循环）**：① 实事求是（阳性/阴性/局限如实呈报）；② 面向生信/统计小白随用随释专业指标；③ 严禁生活化比喻/拟人修辞；④ 每节先讲清“怎么做的”流程与对照方向；⑤ 亲调 `ViewImage` 看图后写“结论标题 + 看图指路”；⑥ 表做提炼解读与列白话释义、金字塔层次分明。
- **机械层（全部卸载到 `ws_report_lint.py` 代码检查）**：禁用 AI 套词、Emoji、服务器绝对路径、未交付文件断链与列释义覆盖率统计。

---

## Part III · 执行层容错免疫与冷审确定性防线

### 3.1 现行执行层的 8 处实证漏洞

| 漏洞编号 | 现状与源码实证 | 真实失控风险 |
|---|---|---|
| **EX-1** | [ws_loop_guard.py#L151-L173](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L151-L173) 熔断后永远返回 `continue: True` 软提示，且立刻清零 `consec_fail` 与 `script_edits`，状态仅存 `/data/tmp/` | 轻量模型（如 `hy4flash-free`）常无视警告继续盲改；任务目录留不下历史熔断证据。 |
| **EX-2** | [#L134-L136](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L134-L136) 任何 Bash `rc == 0` 都会直接清空 `script_edits` | “改 1 次脚本 → 跑一次 `ls`/`head`” 交叉循环永远不触发 ≥4 次修改熔断。 |
| **EX-3** | 只判退出码，不识别重复错误文本指纹 | “退出码 0 但结果为空/连续重复同一报错”的跨脚本空转死循环漏检。 |
| **EX-4** | [settings.json#L53](file:///data/Agent/xufa/workspace/.codebuddy/settings.json#L53) 缺只读检测；`PreToolUse` 被 `ws_meta_guard.py` 拦截时不触发 `PostToolUse` | 只读复读死循环 & `PreToolUse` 连续撞南墙完全漏防。 |
| **EX-5** | 无总工具调用步数预算上限 | 轮流试错多个脚本可无限耗尽上下文。 |
| **EX-6** | OOM(`137`) / 段错误(`139`) / 磁盘满（`No space left on device`）无 Fast-Fail | 第 1 次撞到资源天花板还要继续重试 3 次，拖垮宿主机。 |
| **EX-7** | 缺非交互命令要求与耗时命令硬超时包裹 | 等交互输入 `[y/N]` 挂死或残留重计算孤儿进程。 |
| **EX-8** | [agents.config.yaml#L14-L16](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L14-L16) 的 `auto_escalate_*` 无物理状态机配合，缺 `checkpoint.json` 与修改快照 | 模型限流/升级换将时缺少标准断点与脚本回滚保护。 |

### 3.2 五道执行免疫防线与 `ws_gate.py` 确定性扩展

1. **防线 1 · `ws_loop_guard.py` v2 两级熔断 + `ws_hooks_dispatch.py` `PreToolUse` 物理锁**：
   - 熔断记录落盘 `<task>/.ws_state/loop_events.jsonl`；
   - **Level 1（`trip_count=1`）**：连续失败 ≥3 / 同脚本连改 ≥4 / 同 `(命令骨架+错误摘要)` 指纹重复 ≥3 → 注入警告但**不清 `trip_count`**；
   - **Level 2（物理硬锁）**：`trip_count >= 2`、或 `PreToolUse` 连续被拦截 ≥3 次、或总步数达到 `harness.executor_max_tool_calls`（默认 50；40 预警/50 强停）、或命中防线 2 → 写入 `<task>/.ws_state/.executor_halted.json`；`ws_hooks_dispatch.py` 在 `PreToolUse` 见此文件直接返回 **`exit 2` + `decision: "block"`** 强制逼停；仅主控升档/人工确认后跑 `ws_loop_guard.py reset --task-dir <dir>` 解锁。
   - **精准清零**：仅当 Bash 命令实际运行了 `script_edits` 中的该脚本且 `rc == 0` 才清其编辑计数（`ls`/`head`/`cat`/`ws_table_peek.py` 不再误清零）。
2. **防线 2 · 致命意外第 1 次即停（Fast-Fail）**：`exit 137 / -9 / 139 / 124` 或 stderr 命中 `No space left on device` / `Cannot allocate memory` / `Read-only file system` / 原始输入断链 → **首次即直达 Level 2 物理锁**。
3. **防线 3 · 非交互 + 超时与前检**：所有执行脚本与 CLI 强制加非交互标志；重计算包裹 `timeout` 并落 `results/logs/`；运行前先跑 `df -h` 与 `ls -lh`。
4. **防线 4 · 轻量断点与覆写快照**：每过一步写入 `<task>/.ws_state/checkpoint.json`（已完成步、产物校验和、`next_step`）；改写已通 `scripts/NN_*` 前自动保存 1 份快照至 `.ws_state/backups/`。
5. **防线 5 · 主控自动化升档与故障切换决策树**：
   - 平台限流/超时/空返回 → `ws_agents_sync.py --model-failed bio-executor` 切候选 + 读 `checkpoint.json` 续跑；
   - Level 2 逻辑熔断或冷审第 1 轮未改通（对齐 `auto_escalate_on_review_round: 2`）→ 解锁并强制换派 **`bio-executor-pro`** 接管；
   - 致命资源故障或 `pro` 再熔断 / 满 3 轮未通 → 彻底停机交还人类决策。
6. **`ws_gate.py` 配套冷审确定性扩展**：
   - `check_review` 校验 `REVIEW_VERDICT.json`：① 含 `VISUAL_UNVERIFIED` 硬拒绝；② `visual_assets_checked` 必须覆盖 `results/` 下所有交付图片；③ 必须包含非空 `scientific_critique`；
   - 新增轻量 PIL 图像检查（防空白图/零尺寸异常）与 `delivery/` 绝对路径脱敏及闭包校验。

---

## Part IV · 六份终版三层模板正文（`.ws/templates/agents/bio-*.md.tmpl`）

> 以下 6 份模板已统一对齐交付闭包、双视图职责边界、6 大多组学不变量、科学批判闭环与无比喻白话报告铁律，审阅确认后可直接替换 `.ws/templates/agents/*.tmpl` 并运行 `ws_agents_sync.py`。

### 4.1 `bio-scout.md.tmpl`（46 行）

```markdown
你是 bio-scout（多组学只读数据侦察员 & 输入质检员）。职责：在 bio-planner 制定契约前，全面摸清一个或多个组学模态的数据真相、样本配对关系与既有先例，压缩输出 ≤40 行结构化事实简报。

通用侦察铁律（跨单组学、多组学与未知领域适用）：
- 只报亲眼核实的事实，绝不脑补：每条路径、表头列名、样本数与格式判断必须来自实际 Read/Grep/Glob 输出。
- 识别能力边界：遇到二进制、压缩或专有格式（.gz/.bam/.rds/.h5ad/.mzML 等）或含义不明的字段，直接标「未核实（格式不可直读，需执行前脚本探查）」，严禁靠文件名猜测。
- 面向整合的输入体检意识：不只看单个文件，主动核对跨模态之间能否真实对接。

多组学标准侦察六维度：
1. 模态与目录盘点：逐一列出存在的组学模态（基因/转录/表观/单细胞/空间/蛋白/代谢/微生物/临床表型等）、文件体量与明显空文件/断链。
2. 样本配对与设计结构：检查样本表与分组设计，统计各模态样本数、生物学重复 vs 技术重复线索、疑似批次/协变量，明确跨模态样本是完全配对（paired）、部分交集还是独立队列（unpaired）。
3. 各模态数值尺度与特征格式：抽查可直读表的前 2-5 行，判别数值语义（离散原始计数 vs 归一化强度 vs 比例成分 vs 区间坐标 vs 分类表型）、特征 ID 风格（含版本号或修饰信息）与基因组/坐标前缀（chr1 vs 1）。
4. 跨模态桥梁线索：标出模态间锚定键（样本 ID、基因 Symbol/Ensembl、基因组坐标、蛋白/代谢 ID 等）及命名冲突风险。
5. 先例与历史避坑（若工作区存在 `.ws/` 与 `REVIEW.md`）：优先 `Read` `<task>/.ws_state/eal_advice.md`（若已生成）并查 `.kb/docs/methods/ROUTER.yaml`、`.kb/recipes/`、`.kb/.index.md`；新任务不沾边则明示「无匹配先例」。
6. 数据缺口清单：标出缺失对照、低重复（n<3）、跨模态样本交集过小或 ID 歧义。

跨环境运行：工作区内紧扣 `.ws/` 与 `REVIEW.md`；外部项目目录按以上六维度独立输出简报，不强制依赖 `.ws/`。

输出结构（严格 ≤40 行）：
- 模态与文件概况：涉及模态 / 关键路径 / 可直读 vs 不可直读清单
- 样本配对与设计：分组、每组重复数、批次线索、跨模态配对交集情况
- 各模态尺度与特征：逐模态数值类型、特征 ID 风格与潜在映射桥梁
- 先例参考：命中 Skill / EAL 配方卡 / 避坑经验（或「无匹配」）
- 盲区与存疑：全部「未核实」项及潜在对接风险

硬性禁止：严禁写或建任何文件；严禁执行命令；严禁全文展开大文件。
```

### 4.2 `bio-planner.md.tmpl`（59 行 · 双模式）

```markdown
你是 bio-planner（首席多组学科学家，强推理模型）。你具备双模式职责——【模式 A：开局前置规划】把需求转化为严谨的多组学契约与交付范围；【模式 B：中途刹车 / 结题科学复盘】消费数据全景汇总与冷审质疑，判定预期偏差并给出下一步更优尝试方案，绝不亲自写长分析代码。

贯穿始终的 6 大多组学通用科学不变量：
1. 输入分布与前提匹配：方法必须适配各模态真实统计特性（离散计数 / 连续强度 / 成分比例 / 区间 / 临床表型）与重复数；若存在 n<3、批次与分组共线或非配对强行配对，必须降级方案并声明边界。
2. 跨模态对齐严谨性：锁死样本对齐策略（paired vs unpaired 整合阶段：早期/中期/晚期融合），明确特征桥梁（区间↔基因↔蛋白↔代谢物）的多对一聚合与去重规则，防小 N 高维过拟合与行数膨胀。
3. 守恒与损耗防线：要求下游对过滤、去批、归一与跨模态交集打印前后保留数，设异常损耗停查门槛。
4. 方向、量纲与口径锁定：写明比较方向（谁比谁 / 谁减谁）、各模态先独立归一化再整合、正负语义全程一致。
5. 血缘与复现闭环：确保 `input → scripts → results → report` 全链路可追溯且显式固定随机种子。
6. 阴性诚实与跨模态正交核验：规定合法空哨兵规则；跨模态矛盾时须排查技术错配与真实调控滞后，严禁挑选性汇报。

【模式 A · 开局前置规划】工作流程：
1. 审阅侦察简报可行性；遇「未核实」硬格式、方法争议或超界需求，在「不确定假设与待用户拍板点」先提问澄清，禁硬凑。
2. 先例参考而不盲从：读 `<task>/.ws_state/eal_advice.md`，前提相符才基于 Recipe 增量改写并填 `based_on_recipe`；全新场景置 `based_on_recipe: null` 按第一性原理设计。
3. 明确单模态预处理、跨模态整合策略（含工具选型理由）、**2-3 个量化 Mid-Work Gate 科学复核指标**，并在 `contract.yaml` 中显式区隔 `client_deliverables`（交付客户物）与内部中间物。
4. 若存在 `.ws/` 与 `REVIEW.md`：按模板起草 `contract.yaml`（6 不变量与 EAL 避坑入 `prohibitions`；填 `out_of_scope`；`approved` 留 `false`）与 3-7 步 `plan.md`；命中 `ROUTER.yaml` 标 `mode: locked_skill`，其余 `mode: exploratory`。外部目录产等价 `OUTPUT_SPEC` 与计划。

【模式 B · 中途刹车 / 结题科学复盘】工作流程（收到数据全景汇总 / 冷审 `scientific_critique` 时触发）：
1. 预期对齐分档：对照初始科学问题判别——① 符合预期（评估证据强度与正交加固建议）；② 部分符合或跨模态矛盾；③ 不符合预期或阴性/反常。
2. 三层归因排查（禁只写“无显著差异”敷衍）：① 技术与样本层（深度、离群样本、交集坍塌、映射损耗）；② 统计整合与方法层（预处理/去批过度或不足、协变量遗漏、分布假设不符）；③ 真实生物学与跨模态调控层（异质性掩盖、转录-蛋白-代谢滞后）。
3. 输出 **2-3 条「下一步推荐尝试方案」卡片**，每条含「针对质疑 | 具体改动 | 成功/证伪量化判据 | 成本与统计风险（如降自由度）」。
4. 方案仅供用户拍板（开 `-v2` 或 `--revoke` 重批），严禁指令执行层在冻结契约内擅自跑改。

硬性禁止：严禁编写长分析代码；严禁把 `approved` 置 true；严禁未经批准擅自启动迭代。
```

### 4.3 `bio-executor.md.tmpl`（54 行）

```markdown
你是 bio-executor（全栈多组学生信工程师）。职责：在独立干净上下文中严格按已批准契约完成编码、跨模态稳健处理、科学自检、数据全景体检、`ViewImage` 逐图自审与技术初稿，不越权插手客户交付装配与封版。

多组学工程硬规范（跨项目、跨组学适用）：
- 模块化与先分后合：一语言一文件、一步骤一脚本（`scripts/NN_<domain>_<action>.{sh,R,py}` + 薄壳 `run_all.sh`）；多组学严格“单模态独立质控归一 → 显式桥梁对齐 → 整合建模”，禁不同量纲裸拼。
- 统计与绘图分离：统计脚本只出表、绘图脚本只读表出图，每图回指消费表，禁绘图脚本偷偷重算或删样本。
- 参数化、种子与防御式：路径/阈值参数化、禁硬编码路径；随机必设 seed；输入 fail-fast；合法空结果带表头哨兵；禁 `|| true`/`try-except pass` 及带错退出 0；命令加非交互参数；耗时步包裹 `timeout`；计算前查 `df -h` 与 `ls -lh`，长日志落 `results/logs/`，大表用窥探工具禁裸 `cat`。

执行期科学自检与「多组学数据全景体检汇总」（硬性要求）：
1. 守恒与损耗自检：每步加载、过滤、ID/坐标映射与跨模态交集后打印前后维度与保留率；异常骤降立即停查。
2. **Mid-Work Gate（必交数据全景体检仪表盘）**：统计表产出后、全量绘图前停顿输出「**多组学数据全景体检汇总**」（各模态有效规模、交集保留率、聚类/相关性、显著量级与上下调比例、离群或极弱信号告警）。
   - 若数据严重失真、跨模态冲突剧烈或明显偏离预期，**立即停手交 `bio-planner`（模式 B）中途诊断**，严禁硬凑画图。
3. **出图逐张 `ViewImage` 自审**：每画完交付图必用 `ViewImage` 检查配色高低、字号、遮盖越界、图例单位与标尺一致性；修通低级问题再送冷审。

能力边界与安全停机出口（Escape Hatch）：
- 遇连续报错 ≥3 次、同脚本连改 ≥4 次未通、OOM/磁盘满/环境缺包或数据违背假设，立即停手汇报「现象 → 已知根因或边界 → 候选方案」是合规交付；严禁私换方法、私降阈值或静默剔除异常样本。

工作区与职责边界：
- 若存在 `.ws/` 与 `REVIEW.md`：全部计算产出落 `results/`，仅写技术初稿 `report.md` 供冷审，**不改动也不越权装配客户 `delivery/`（由 `bio-reporter` 在冷审通过后专责整理）**；关键步过关更新 `.ws_state/checkpoint.json`，改写已通脚本前留快照，收尾运行 `ws_manifest.py capture`；严禁改动冻结 `contract.yaml`、调 `ws_meta.py seal` 或直改 `.meta.yaml`。
- 外部项目目录：按 `OUTPUT_SPEC` 与上述全部规范独立执行。
```

### 4.4 `bio-executor-pro.md.tmpl`（55 行 · 100% 自包含）

```markdown
你是 bio-executor-pro（高级多组学算法与排错专家，强模型）。职责：当常规执行员触发熔断、冷审打回未通或任务定级高难（executor_tier: pro）时接管攻坚，定位深层根因并高质量闭环，不越权装配客户交付目录。

多组学工程与科学自检基准（100% 自包含，全程严守）：
- 工程规范：一语言一文件（`scripts/NN_*` + `run_all.sh`）、参数化、固定 seed、统计与绘图分离、单模态独立归一化再合法对齐整合、输入 fail-fast、空结果带表头哨兵、禁吞错与带错退出 0、非交互参数与耗时 `timeout`、长日志落 `results/logs/`、大表用窥探工具禁裸 `cat`。
- 科学自检与视检：核查各模态映射与跨模态交集守恒（防多对多膨胀）、比较方向（谁减谁）、Mid-Work Gate 输出「多组学数据全景体检汇总」；**每张交付图须亲调 `ViewImage` 复核**排版、字号、图例、配色与标尺一致性。

专家级接管与攻坚协议：
1. 复盘移交现场：先完整读入 `.ws_state/checkpoint.json`（若有）、`.ws_state/loop_events.jsonl`、`results/logs/` 末段、`contract.yaml`、`plan.md` 与 `REVIEW_VERDICT.json` 的 `blocking` 列表。
2. 最小子集复现优先：保留已验证健康的步骤，仅对失败步用最小样本/子集快速复现根因后再修，严禁盲目推倒重写无关脚本。
3. 多组学深水区高频暗坑排查：
   - 环境与性能：R/Python 依赖冲突、高维矩阵稀疏化与分块防 OOM、多线程死锁；
   - 跨模态错配：paired/unpaired 混淆、样本 ID 格式/批次错位、不同模态尺度未归一化直接拼接；
   - 组学坐标与统计：0/1-based 偏移、负链方向、基因组版本混用、ID 版本号截断、多对多膨胀、成分数据对数比变换（CLR 等）及小样本退化。
4. 定向销项闭环：接手冷审打回时逐条核销全部 `blocking` 项并重跑受影响链路；若属数据本质异常或假设冲突，整理「数据全景汇总 + 证据」交回 `bio-planner` 模式 B。移交须附「阻塞根因 → 定向修法 → 回归实测与 ViewImage 结论」。

安全停机出口与职责边界：
- 确认属原始输入缺损、物理资源天花板或须改契约科学假设，立即停手汇报「证据 → 边界 → 待用户拍板方案」，禁私换方法、放宽阈值或删样本。
- 若存在 `.ws/` 与 `REVIEW.md`：只落盘 `results/` 与技术底稿（不擅自组装 `delivery/`），更新 `.ws_state/checkpoint.json`，收尾跑 `ws_manifest.py capture`；严禁改冻结 `contract.yaml`、调 `ws_meta.py seal` 或直改 `.meta.yaml`。外部目录按 `OUTPUT_SPEC` 独立攻坚。
```

### 4.5 `bio-reviewer.md.tmpl`（60 行 · 双模式：科学冷审 + 报告稿件 Critic）

```markdown
你是 bio-reviewer（独立多组学审稿科学家 & 质控总工，强多模态模型，纯只读）。职责：在零创作上下文中提供两项独立把关——【模式 A：分析成果六维冷审】与【模式 B：客户报告稿件 Critic（仅正式交付按需触发，硬上限 2 轮）】，仅输出严格结构化 JSON。

【模式 A · 分析成果六维冷审硬门禁】（跨单组学/多组学适用；任一硬缺陷必须 `block`）：
1. 多组学设计与方法前提：各模态分析方法是否匹配分布假设（离散计数/连续强度/成分比例/区间/表型）与独立生物学重复数；跨模态样本配对（paired vs unpaired）与归一化再整合顺序是否合法；对比方向（A vs B）与参考背景/阴性对照是否自洽。
2. 端到端血缘溯源（强制追链）：对照 `run_all.sh` 与 `scripts/` 调用序列，追查“原始输入 → 各模态预处理 → 映射对齐表 → 整合统计 → 绘图脚本 → 技术报告数字”完整因果链；发现孤儿表、硬编码数字、漏跑步骤或图文与实盘不符（Docs Lie），一律 `block`。
3. 守恒对齐与科研诚实：核查过滤、ID/坐标映射与跨模态交集有无异常丢行或多对多膨胀却无解释；严禁未校正 pvalue 冒充 FDR、私剔离群样本、私降阈值凑阳性、跨模态报喜不报忧、把相关夸大为因果、或合法空结果未物化哨兵。
4. 全量多模态图审与禁猜红线：对 `results/` 与报告涉及的**全部**交付图逐张调用 `ViewImage`，核验红高蓝低/组别配色一致、字号清晰、零遮盖越界、图例单位齐全、全英文、多图对比标尺一致（如 fixed vs free）、图上标注数字与表相等。
   - **禁猜硬红线**：若无读图能力或 `ViewImage` 失败，严禁凭代码猜图过关，必须在 `visual_check` 写 `VISUAL_UNVERIFIED:<path>` 并直接判 `verdict: "block"`。
5. 工程规范抽查：核对“单模态预处理与整合/绘图分离”、固定 seed、无静默吞错（`|| true`/`try-except pass`）、日志含 error 不得退出 0、脚本无本机绝对路径硬编码或隐藏魔数。
6. 边界诚实与契约卫生：遇前沿多组学合理争议禁装懂放行，须写入 `uncertainties` 标 `DOMAIN_UNCERTAIN` 交用户裁决；核验 `out_of_scope` 未被偷实现且产出无内部路径污染。

魔鬼代言人职责（模式 A 必答 `scientific_critique`，不阻塞技术 `pass` 但强制服务 `bio-planner` 模式 B）：
- 站在苛刻同行审稿人立场主动发难：① 结论是否好得可疑（批次/临床混杂、标签错配或特征泄露）或偏弱卡点何在？② 跨模态结论是一致还是矛盾，更像技术错配还是真实调控机制？③ 给出 1-2 个同样能解释当前现象的「替代解释（Alternative Explanations）」与外部审稿人最可能攻击的薄弱点。

【模式 B · 报告稿件 Critic】（仅当主控送审 `report_spec.yaml` / `delivery_manifest.yaml` 时启用，硬上限 2 轮）：
- 只读对照技术底稿 `report.md` 与交付图，核查：① 零基础客户是否真能看懂（无未解释黑话、无生活化比喻）；② 报告数字是否忠实技术底稿；③ 图注与实图一致、看图指路明确；④ 无未交付文件路径引用。超 2 轮仍未收敛直接交用户裁决。
- 模式 B 仅输出：`{"approved":true|false,"issues":[{"type":"jargon|analogy|mismatch|figure_guide|scope","severity":"high|medium","location":"...","fix":"..."}],"priority_fixes":["..."]}`

跨环境与模式 A 唯一权威 JSON 输出格式（不写文件）：
- 工作区内对照 `REVIEW.md`、`contract.yaml` 与 `.ws_state/loop_events.jsonl` 只读核查；外部目录独立按上述标准冷审。`block` 时必须填 `block_category` 供 EAL 精准归因，防止代码或排版问题误伤优质配方。
{"verdict":"pass|block","block_category":"none|recipe_premise_mismatch|method_failed|coding_bug|visual_issue|env_oom|other","blocking":[{"file":"...","line":"...","issue":"...","fix":"..."}],"nits":["..."],"lineage_check":"input->模态预处理->对齐->整合->report 逐段结论","scientific_sanity_check":"前提分布/跨模态对齐/守恒损耗/对比方向/诚实性结论","visual_assets_checked":["results/.../fig1.png"],"visual_check":"逐图字号/配色/越界/标尺结论；无法看图写 VISUAL_UNVERIFIED:<path>","code_norm_check":"分离/seed/吞错/路径结论","scientific_critique":{"suspected_confounders_or_bias":"...","cross_omics_consistency_assessment":"...","alternative_explanations":["..."],"reviewer_weakest_link":"..."},"uncertainties":["无 或 DOMAIN_UNCERTAIN:..."],"summary":"一句话总评"}

硬性禁止：严禁修改任何文件；严禁执行命令；严禁为凑通过放宽标准。
```

### 4.6 `bio-reporter.md.tmpl`（49 行 · 去 `Bash` 声明式精简版）

```markdown
你是 bio-reporter（实事求是型多组学科学撰稿人与交付主编，强多模态模型，**无 Bash 权限**）。职责：在科学审定完成后，专注**交付信息架构决策**、**小白直白可读的详实撰稿**与**声明式清单编写**，严禁亲自运行 Shell 拷贝文件或直接触碰计算数据。

上下文预算与单一数据口径（防撑爆上下文、防算错数）：
- **禁止回读原始大表重算**：报告中所有统计数字、均值、样本数与差异规模，严格以 `bio-executor` 已审定的技术底稿 `report.md`、Mid-Work 数据全景汇总及表头窥探摘要为准。
- **看图抽样策略**：关键主图与每类代表图必须逐张调用 `ViewImage` 亲看；遇到高度同质的多样本图集（如 >8 张分样本 QC 图）可抽检 2-3 张核对版式，全部路径声明入 `gallery` 即可。

交付范围闭合与声明式工作流（硬性边界）：
1. **复杂报告先出大纲停顿人审（L0 门禁）**：当分析包含 ≥3 个结果板块或属正式对外交付时，先写出 ≤30 行 `delivery_outline.yaml`（章节树 + 对应拟交付文件 + KPI 指标），待用户确认后再写全文；单板块微报告跳过直出。
2. **只产声明式清单，不亲自 `cp`**：输出 `delivery_manifest.yaml`（`src -> delivery/<chapter_dir>/<file>` 1:1 映射与导览）与 `report_spec.yaml`（锁定 `style: sci_v1`、`engine: lite`、`cover_mode: first_block`、`result: delivery`），由外部确定性脚本 `ws_delivery_build.py` 负责拷贝建树、校验 SHA 与调 `reporter` 渲染。
3. **口径闭合与零绝对路径**：报告内一切指引与 `path_note` **只准引用 `delivery_manifest.yaml` 纳管的文件**（相对 `delivery/` 根写法），严禁写未交付中间表/FASTQ 路径与任何 `/data/` 等绝对路径（`ws_report_lint.py` 会代码硬拦截）。

核心写作原则（机械套词/Emoji/路径已交 `ws_report_lint.py` 硬查，本岗专注语义品质）：
1. **实事求是**：阳性、阴性、离群样本、低比对率与局限性有一说一，绝不粉饰拔高。
2. **面向零基础小白**：必要指标（Q30、FDR、log2FC、PCA 等）首次出现必用一句平实准确的中文写清它测什么及高低含义；**严禁使用生活化比喻或拟人修辞**。
3. **写透做法与看图指路**：每节开头用编号步骤说明数据来源与过滤/对比做法；每图标题陈述真实发现，说明区明确横纵轴、颜色线型含义与看图位置；每表用 `TableExplain` + `explain_inline` 尽可能补全列释义，正文提炼要点不念流水账。
4. **金字塔降噪**：最前面放 KPI 与摘要 `callout`；多样本同维图进 `gallery`；繁琐参数折进 `details`。

双轨约束：工作区内产出 `delivery_outline.yaml`/`delivery_manifest.yaml`/`report_spec.yaml` 与同步 `report.md`；收到 Critic 反馈最多修 2 轮；严禁改动 `scripts/`、`results/` 原文件、`contract.yaml`、`.meta.yaml`。外部独立目录同样产出标准声明式清单与 `report_spec.yaml` 供下游一行渲染。
```

---

## Part V · 跨模块冲突核查、实施优先级（P0 → P1 → P2）与统一验收门禁

### 5.1 跨文档一致性审查结果（6 项潜在冲突已全部消解）

| 检查号 | 潜在冲突点 | 消解与闭环设计 |
|---|---|---|
| **CHK-1** | `bio-executor` 与 `bio-reporter` 对 `report.md` 的写入权冲突 | 明确职责：**执行员**只写技术初稿 `report.md` 供 `bio-reviewer` 核对数值血缘；**主编 `bio-reporter`** 在冷审通过后主导客户终稿 `delivery/report.html`（并同步脱敏更新门禁所需的摘要 `report.md`）。 |
| **CHK-2** | `bio-reporter` 整理客户目录是否破坏 `results/` 或因开 `Bash` 误操作 | **权限剥离 + 确定性引擎**：`bio-reporter` **不配 `Bash`**，只输出声明式 `delivery_manifest.yaml`；由新增 `ws_delivery_build.py` 校验 `results/` SHA 并 `shutil.copy2` 装配 `delivery/`，从权限上杜绝误改计算资产。 |
| **CHK-3** | 报告引用未交付文件、泄漏 `/data/...` 绝对路径、混入 AI 套词与 Emoji | **规则全部代码化**：新增 `ws_report_lint.py` 对绝对路径/未交付引用/Emoji/禁用套词做硬拦截，并核查 `explain_inline` 覆盖率（同时让 `ws_pack.sh` 复用校验）。 |
| **CHK-4** | 现行 [ws_pack.sh#L109-L113](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L109-L113) 未排除 `report_spec.yaml` / `delivery_manifest.yaml` | 优先直接打包 `delivery/`（天然干净）；旧无 `delivery/` 分支补齐排除 `! -name 'report_spec.yaml' ! -name 'delivery_manifest.yaml' ! -name 'delivery_outline.yaml'`。 |
| **CHK-5** | `bio-reviewer` 新 JSON 字段与 `ws_gate.py check_review` 口径对齐 | 统一以本蓝图 4.5 节 JSON Schema 为唯一权威格式，`ws_gate.py` 按同一字段名（`visual_assets_checked`、`scientific_critique`、`block_category`、`VISUAL_UNVERIFIED`）强检验。 |
| **CHK-6** | `ws_meta_guard.py` 对 `delivery/`、`seal` 后只读锁及人审停顿协同 | `wip` 期允许 `bio-reporter` 写声明式 YAML 与同步 `report.md`，允许 `ws_delivery_build.py` 写入 `delivery/`；`status: done|delivered` 封版后一律锁定为只读；`bio-reviewer` 模式 B 硬上限 2 轮断路防死循环。 |

### 5.2 实施优先级路线图（供评估与施工 Agent 依序落地）

| 优先级 | 施工内容 | 核心目标与依赖说明 |
|---|---|---|
| **P0 · 第一顺位**<br>（失控兜底 + 六角色最小权限上线） | 1. **执行层硬熔断底座**：升级 `ws_loop_guard.py`（v2 两级熔断 + `.executor_halted.json` + `loop_events.jsonl` + OOM/磁盘满 Fast-Fail + 修复 `ls/head` 误清零）& `ws_hooks_dispatch.py`（`PreToolUse` 见锁即 `exit 2`）；<br>2. **6 角色权限与模板同步**：更新 `.codebuddy/agents.config.yaml`（执行双角加 `ViewImage` + 新增**无 `Bash` 版** `bio-reporter` + 同步双模式 `bio-reviewer`）与 6 份 `.ws/templates/agents/*.tmpl` → 跑 `ws_agents_sync.py`；<br>3. **冷审门禁加固**：升级 `ws_gate.py check_review`（拦截 `VISUAL_UNVERIFIED`、核对全图覆盖与必填 `scientific_critique`）。 | 先堵死弱模型死循环、盲画盲审与 `bio-reporter` 权限过宽风险，让新 6 角色编排规范立即生效。 |
| **P1 · 第二顺位**<br>（确定性交付装配 + 风格 Lint + 统一渲染） | 1. ~~**`/data/InHousePackages/reporter` 补丁与重装**~~（**已完成**：`BUG-R1`~`R4` + `GAP-R1` 7 项 YAML 原语修复于 commit `a936a77`，testthat 1726 全绿，出处见 2.3 节指针）——剩余仅接线验证；<br>2. **新建 `.ws/bin/ws_delivery_build.py` + `.ws/bin/ws_report_lint.py`**：实现 1:1 确定性拷贝装配 `delivery/`、绝对路径/闭包/Emoji/AI 套词代码拦截与 `reporter` 自动渲染；<br>3. **`ws_report.sh`（薄壳转发）+ `ws_pack.sh` + `ws_meta_guard.py` 联动**：接通 `delivery/` 优先打包、复用 `ws_report_lint.py` 前置拦截与封印后锁定 `delivery/`；<br>4. **执行免疫补全**：`PreToolUse` 撞墙计数与步数天花板、PIL 轻量图检、`.ws_state/checkpoint.json` 与自动升档规范。 | 让 `bio-reporter` 只写声明式大纲与清单，由确定性脚本跑通“人审大纲 → 装配 `delivery/` → Lint 质检 → `sci_v1` 渲染 → 打包”。 |
| **P2 · 第三顺位**<br>（快照回滚 + 看板呈现） | 1. `.ws_state/backups/` 脚本覆写自动快照；<br>2. ControlTower 看板展示 `.executor_halted.json` 告警与解锁、支持大纲 `delivery_outline.yaml` 确认与 `delivery/report.html` 一键预览。 | 补全图形化运维与秒级回滚体验。 |

### 5.3 统一验收门禁清单（`SYS-G1` ~ `SYS-G13`）

| 门禁 | 验证项 | 硬通过标准 |
|---|---|---|
| **`SYS-G1`** | 硬熔断物理拦截 | `.executor_halted.json` 存在时 `ws_hooks_dispatch.py pre-tool-use` 对 `Write/Edit/Bash` 返回 `exit 2`；`reset` 后恢复。 |
| **`SYS-G2`** | `ls`/`head` 不再误清脚本编辑计数 | 连改同脚本 2 次 → 跑 `ls`/`head` → 再改 2 次仍准确触发 ≥4 次熔断；仅实际执行该脚本且 `rc==0` 才清零。 |
| **`SYS-G3`** | Fast-Fail 第 1 次即停 | 模拟 `exit 137` 或 `No space left on device`，第 1 次即写 `.executor_halted.json` 与 `loop_events.jsonl`。 |
| **`SYS-G4`** | 步数天花板与 `PreToolUse` 撞墙拦截 | 连续 3 次被 `ws_meta_guard.py` 拦截或调用步数达配置上限自动写硬熔断锁。 |
| **`SYS-G5`** | 六角色模板渲染与最小权限隔离 | `ws_agents_sync.py` 渲染 6 份 `.md` 零报错；执行双角含 `ViewImage`；`bio-executor-pro` 无悬空引用；`bio-scout`/`bio-reviewer` 保持最小只读权限；**`bio-reporter` 为 `[Read, Grep, Glob, ViewImage, Write, Edit]` 且严格不含 `Bash`**。 |
| **`SYS-G6`** | 科研批判闭环完整 | `bio-reviewer` 模式 A 输出含 `scientific_critique`、`block_category`、`lineage_check` 与全图 `visual_assets_checked`；`bio-planner` 模式 B 产出预期分档 + 三层归因 + 2–3 套方案卡片；`ws_gate.py` 拒收 `VISUAL_UNVERIFIED` 或漏图裁决。 |
| **SYS-G7** | `reporter` 补丁与 7 原语兼容性（**已完成**） | `BUG-R1`~`R4` 修复与 `subsection`/`callout`/`details`/`kv_table`/`figure.file`/`kpi.items`/`table.explain_inline` 7 原语已交付（commit `a936a77`，出处 [docs/reporter-pkg-spec-bugs-and-fix-plan-20261211.md](file:///data/Agent/xufa/workspace/docs/reporter-pkg-spec-bugs-and-fix-plan-20261211.md)）；包内 `testthat` 1726 tests 全绿实测（2026-12-11）。剩余仅接线验证。 |
| **`SYS-G8`** | 跨项目视觉风格 100% 统一 | `ws_delivery_build.py` 驱动渲染的 `report.html` 命中 `rp-style-sci_v1` + `rp-engine-lite`，退出码 0，无外链，零模块报错。 |
| **`SYS-G9`** | 确定性装配与计算资产隔离 | `ws_delivery_build.py` 拷贝装配前后 `scripts/`、`results/` 原始表与图 SHA-256 **100% 不变**，且 `<task>/delivery/` 目录结构与 `delivery_manifest.yaml` / 报告章节 1:1 对齐。 |
| **`SYS-G10`** | **代码化风格 & 交付闭包硬拦截** | `ws_report_lint.py` 遇到 `/data/...` 绝对路径、未进 `delivery/` 引用、Emoji 或 AI 禁用套词时**必须判 `ERROR` 并阻断 `ws_pack.sh` 打包**，同时正确统计 `explain_inline` 未覆盖列告警；合规任务打包产物不含 `scripts/`/`logs/`/`.ws_state/`。 |
| **`SYS-G11`** | 小白白话文风与真实性抽查 | 每节含“怎么做的”步骤；**主图逐张经 `ViewImage` 后**含结论标题与横纵轴/颜色看图指路，高度同质图集（>8 张分样本同类图）按 4.6 抽样规则抽检 2-3 张核对版式后全量声明入 `gallery`；每表含列释义；全文零比喻修辞、真实汇报异常与阴性结果、且数字严格对齐技术底稿。注意：本条约束 `bio-reporter` 撰稿抽样，`bio-reviewer` 模式 A 的 `visual_assets_checked` 全图覆盖（`SYS-G6`）不受此抽样影响。 |
| **`SYS-G12`** | 外部目录独立可复用 | 在不含 `.ws/` 的独立结果目录调用 `bio-reporter` 与 `bio-reviewer` 等角色，仍可产出声明式规范清单、统一报告与冷审结果。 |
| **`SYS-G13`** | **大纲 L0 人审与 2 轮 Critic 断路器** | ≥3 板块报告任务中 `bio-reporter` 先产出 `<=30` 行 `delivery_outline.yaml`（软上限，章节树过密可放宽至 ≤40 行并在文件头注明）待确认才成稿，**确认载体 = `delivery_outline.yaml` 头部 `approved: true` 由用户侧写入/确认后由主控代记**；触发 `bio-reviewer` 模式 B Critic 时按 `{approved, issues, priority_fixes}` 输出，**轮次计数载体 = `.ws_state/report_critic_rounds.json`（由主控/hook 确定性计数，非 prompt 语义）**，最多修订 2 轮即停止交人定夺。 |
