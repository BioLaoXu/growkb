# EAL（Evidence-Gated Adaptive Learning · 证据门控自学习闭环）蓝图、RRSI 评估与全系统深度体检报告（2026-12-11）

> **制定角色**：总设计师 & 项目验收官  
> **科学命名**：**EAL（Evidence-Gated Adaptive Learning · 证据门控自学习闭环）**  
> **覆盖范围**：`.ws/bin/` 知识/自进化引擎家族（`ws_rrsi.py`、`ws_rsiflow_diag.py`、`ws_disco_distill.py`、`ws_memory.py`）、`.kb/memory/` 实盘知识库、自动经验抽离与 `Skill` 升华闭环、独立冷审检验员 `bio-reviewer` 审查深度升级、以及全系统配置/文档/看板协同优化（`OPT-1` ~ `OPT-6`）  
> **核心结论**：**`ws_rrsi.py` / `ws_rsiflow_diag.py` / `ws_disco_distill.py` 属于前提错配、零产出的过度设计，应归档移出主视野；取而代之的 EAL 架构以“任务过关沉淀轻量配方卡（Recipe）+ 遇阻自动提炼避坑记忆（MEMEX）+ 开局增量建议 + 跨任务复用 ≥3 次才升华正式 Skill”形成低成本、强证据、反例可自纠的个人生信自学习闭环，并同步补齐 `bio-reviewer` 在端到端逻辑溯源与多模态图审上的盲区。**

---

## Part I · RRSI / RSI 自进化机制深度科学性评估

### 一、实盘事实核查：概念极其庞大，真实运行产出为零

| 引擎 / 组件 | 宣称机制 | 磁盘实测状态 | 实证事实 |
|---|---|---|---|
| **RRSI + HGM + RQGM + Harness²** ([ws_rrsi.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py)) | 443 行，融合余弦退火预算、演化树 CMP、周期 Calibration、对比合成 | ❌ **零运行** | `.kb/rrsi_ledger.jsonl` 不存在、`.kb/rrsi_state.json` 不存在、`.kb/harness2_library` 不存在、`.kb/bench` 不存在 |
| **RSIFlow 瓶颈诊断器** ([ws_rsiflow_diag.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_rsiflow_diag.py)) | `ARTIFACTS/HARNESS/MODEL_REPLAY` 路由 + 错误词加权得分 + 配对增益 | ❌ **零运行** | `.kb/memory/rsiflow_meta_skills.json` 不存在 |
| **DisCo 三层蒸馏器** ([ws_disco_distill.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_disco_distill.py)) | 把完成任务蒸馏成 `SKILL.md` + `plan_skeleton.yaml` | ⚠️ **1 个示例后冻结** | 早期生成 1 个示例技能；核心打包脚本实为假执行空壳（详见下节硬伤 4） |
| **MEMEX 经验记忆库** ([ws_memory.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py)) | 结构化 YAML 踩坑记录 + 去重 + `.staging/` 暂存 | ✅ **真正在被使用** | 实盘积累 **17 条正式 + 12 条 `.staging/` = 29 条真实高价值教训**（正式仅 2 条 `hits > 0`，`.staging/` 全部 `hits = 0`，`applied_tasks >= 3` 为 0） |
| **Embodied Plan 情景/假设图** (`m1`/`m2`) | 情景记忆 `m1_episodes.jsonl` + 假设图 `m2_hypothesis_graph.json` | ❌ **空转僵尸** | `m1_episodes.jsonl` 仅 1 行（278 字节）、`m2_hypothesis_graph.json` 41 行（1096 字节），长期无增长 |

---

### 二、为什么这套 RRSI / RSI 在你当前系统里“不科学”？

#### A. 统计与工作流前提根本不匹配（Macro 级失配）

1. **论文算法需要“高吞吐真值 Benchmark”，你的系统是“低频定制科研分析”**：
   - RRSI（`T=20` 轮演化预算）、HGM（多分支演化树 + Thompson Sampling）、RQGM（周期人类金标校准）与 Harness²（同一任务连续跑 `k >= 3` 次基线 rollout 做对比合成），全部建立在 **自动化评测器 + 真实标准答案（ground truth） + 极低单次运行成本** 上。
   - 而你的工作空间每年处理的是 **20–60 个高度定制、需求各异、每次生信计算耗时分钟到小时级** 的真实研究任务。没有可批量重跑的自动化真值分数 `S'`，RRSI 的“提案 → 评测 → `delta_S - w_c * delta_C` 选择 → 回滚”闭环**从第 1 步起就无法成立**。
2. **现行系统已在演进中用确定性门禁替代了随机演化**：
   - 确定性质量把关已交给 `ws_gate.py` + `ws_manifest.py` + `ws_loop_guard.py` + `bio-reviewer`；可配置多模型分工已交给 `.codebuddy/agents.config.yaml` + `.ws/config.yaml`。`ws_rrsi.py` 等原型在 `.ws/TOOLS.md` 已被归入挂起原型，却仍留在 `.ws/bin/` 与 `README.md` 主表中制造噪声。

#### B. 代码实现本身的 5 处硬伤（Micro 级缺陷——即便跑起来也会算错）

1. **Thompson Sampling 被写死为“固定伪随机 + 贪心覆盖”**（[ws_rrsi.py#L187](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py#L187), [#L317](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py#L317)）：
   - 第 187 行在循环前写死 `random.seed(42)`，每次调用生成的“随机探索抽样”完全相同；第 317 行 `max(stats, key=lambda x: (x["CMP_hat"], x["thompson_sample"]))` 把确定性 `CMP_hat` 放主排序键第一位，只要两节点胜率不等，`thompson_sample` 永远不参与决策——**探索机制完全失效**。
2. **RQGM“周期隔离/选择性遗忘”只写了意图没落账本**（[ws_rrsi.py#L325-L358](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py#L325-L358)）：
   - `upgrade-evaluator-rqgm` 只覆盖更新了 `rrsi_state.json`，`rrsi_ledger.jsonl` 中的旧周期记录原封不动留在账本中继续参与统计。
3. **复杂度惩罚公式把“按需懒加载知识”当成“常驻提示词负担”**（[ws_rrsi.py#L91-L104](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py#L91-L104)）：
   - `measure_harness_footprint_tokens()` 把按需检索的 `.kb/docs/methods/` 和 `.kb/memory/` 全量计入 `C'`，导致往 `.kb/memory/` 补充越多有价值教训，`delta_C` 惩罚就越大，反而抑制知识沉淀。
4. **DisCo 蒸馏生成“假执行空壳”与硬编码领域污染**（[ws_disco_distill.py#L160-L183](file:///data/Agent/xufa/workspace/.ws/bin/ws_disco_distill.py#L160-L183), [#L217-L247](file:///data/Agent/xufa/workspace/.ws/bin/ws_disco_distill.py#L217-L247)）：
   - 第 160–183 行生成的包装脚本仅输出 `print(json.dumps(...))` 假装成功，既不真调 R 也不真调 Python 管线；第 217–247 行还把 `"promoter"`、`"TxDb"`、`"ChIPseeker TSS±1kb"`、`peaks.bed` 硬编码写死在通用蒸馏模板中，蒸馏任何转录组或 smallRNA 任务都会污染出 ChIPseeker 教训。
5. **MemT-1.0 橡皮擦公式错位，合法新经验会误杀旧经验**（[ws_memory.py#L115-L126](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L115-L126)）：
   - 只要同 `scope` 新旧记忆存在任意触发词重叠（`overlap > 0`），哪怕二者完全互补、毫无冲突，也会把旧经验的 `memory_strength` 强行乘以 `1 - min(0.65, overlap * 0.5)`（最高单次削减 65%），越常用领域的老铁律被误伤消亡越快。

---

### 三、对自进化旧组件的“去伪存真”裁决表

| 组件 / 思想 | 处置裁决 | 具体去向 |
|---|---|---|
| `ws_rrsi.py` / `ws_rsiflow_diag.py` / `ws_disco_distill.py` / `ws_embodied_plan.py` / `ws_open_science_wal.py` | 🗄️ **归档移出主视野** | 统一迁入 `.ws/archive/` 保留代码考古价值；仅将有价值的 `validate_harness2_tree` 静态断链检查精简并入 `ws_kb.sh check` |
| **RSIFlow 归因原则**（单次瑕疵修 `ARTIFACTS`、跨任务复发修 `HARNESS`） | ✅ **保留为思维原则** | 写入 `bio-planner` / `bio-reviewer` 排错规范，代替空转 JSON 账本 |
| **MEMEX（`.kb/memory/`）+ 新增配方漏斗（`.kb/recipes/`）** | ⭐ **升级为 EAL 核心** | 构成下文 Part II 的“证据门控自学习闭环” |

---

## Part II · 核心升级方案：EAL（证据门控自学习闭环）架构设计

> **设计出发点（回应你的需求）**：你希望系统能像有记忆的科研团队一样——**每完成一次分析都能自动学到点什么，下一次哪怕需求不完全一致，也能先拿出类似做法作为参考方案、并在其基础上做定制修改；且只有当一类做法真正在实践中站住脚时，才抽成正式 `Skill`，全过程最好少打扰、不必全靠人手工发起 `MEMEX` 学习。**

### 一、为什么不能“每次做完就抽一个正式 Skill”，而必须采用“三层资产漏斗”？

如果你做完 40 个需求各异的定制分析就强行生成 40 个独立 `SKILL.md`：
1. `.kb/docs/methods/` 会迅速膨胀为互有冲突的半成品目录（同一产品线出现 8 个只差 1 个参数的近似 Skill），反而让后续检索失效；
2. 一次偶然成功且参数写死的分析（如特定物种/特定基因列表），直接当成正式 Skill 会误导后续不同样本结构的任务。

因此，**EAL** 把知识资产严格拆分为 **3 个不同门槛的层级**：

| 资产层级 | 存储路径 | 触发来源 | 准入门槛 | 在新任务中的角色 |
|---|---|---|---|---|
| **L1 · 避坑经验（Memory）** | `.kb/memory/*.yaml` + `.staging/` | **遇阻自动起草**（熔断/冷审打回/返工） | 不得含项目私密信息，通过后才可晋升正式库 | 自动注入 `bio-planner` 的 `prohibitions` / 风险防线 |
| **L2 · 轻量配方卡（Recipe）** | `.kb/recipes/<product>_<slug>.yaml` | **过关自动抽离**（`seal` 钩子零额外推理） | 须通过 `ws_gate` + `bio-reviewer: pass` + L1/L2 级别 | 作为开局“参考基线方案”，供 `bio-planner` 增量改写与参数适配 |
| **L3 · 正式技能（Formal Skill）** | `.kb/docs/methods/<slug>/SKILL.md` | **跨任务复用 ≥3 次后人工拍板升华** | 基于同一 Recipe 累计 `reused_pass_count >= 3` 且无高频反例 | 最高优先级标准作业流程（进入 `ROUTER.yaml` / `SKILL_INDEX.yaml`） |

---

### 二、EAL 端到端四步自动闭环机制

```text
  [旧任务通过 ws_gate + bio-reviewer pass]
                   │
                   ▼  (ws_meta.py seal 钩子，fail-open，零额外 LLM 成本)
        ws_learn.py extract
         ├──► 产出 A：.kb/recipes/<product>_<slug>.yaml（≤40 行脱敏配方卡）
         └──► 产出 B（仅当出现熔断/打回/v2返工）：.kb/memory/.staging/<mem>.yaml
                   │
                   ▼
  [新任务开启：ws_new_task.sh / bio-scout / stage_wip]
                   │
                   ▼
        ws_learn.py advise --product <p> --query "<需求>"
         ├──► 命中正式 Skill（ROUTER/SKILL_INDEX）→ 优先推荐标准流
         ├──► Top-2 历史配方卡（Recipe）→ 给出任务骨架与差异点，供增量修改
         └──► Top-3 避坑记忆（MEMEX）→ 注入 contract.yaml prohibitions
                   │
                   ▼  (bio-planner 在 contract.yaml 登记 based_on_recipe)
  [新任务执行与冷审]
         ├──► 若通过并 seal：.kb/.eal_usage.json[R].reused_pass_count += 1
         │       └──► 达 ≥3 次 → 提示执行 ws_learn.py promote-skill（升华正式 Skill）
         └──► 若遇 ws_loop_guard 熔断或 bio-reviewer block：counterexample_count += 1
                 └──► 达 ≥2 次 → 自动标 needs_review 并降权避雷
```

#### Step 1 · 过关即自动抽离：`ws_learn.py extract`（挂载于 `ws_meta.py seal`）

1. **严格门槛（防垃圾沉淀）**：仅当满足以下全部条件时执行抽离，且整个钩子设计为 `fail-open`（报错只记警告，不卡死封版流程）：
   - 任务等级为 `L1` 或 `L2`（跳过仅简单看数/改字的 `L0` 微任务，防止刷量）；
   - `.ws_state/.gate_receipt.json` 存在且通过；
   - `.ws_state/REVIEW_VERDICT.json` 存在且 `verdict == "pass"`。
2. **产出 A · 轻量配方卡（`.kb/recipes/<product>_<slug>.yaml`）**：
   - 纯确定性解析 `contract.yaml`、`.meta.yaml`、`scripts/run_all.sh`（脚本序号与阶段标题）、`results/run_manifest.json` 产物类型、`report.md` 章节骨架；
   - 控制在 **≤ 40 行** 内，强制调用统一脱敏正则（见 Step 4）剥离一切批次号、合同号、样本 ID、客户名与本机用户绝对路径，只保留结构化字段：`recipe_id`、`product`、`keywords`、`task_pattern`、`pipeline_skeleton`、`key_parameters`、`expected_artifact_types`、`origin_level`。
3. **产出 B · 事件驱动的避坑记忆（仅遇阻时才自动起草）**：
   - 正常一帆风顺通过的任务**绝不硬编假教训**；
   - 仅当检测到“阻力信号”之一：① `.ws_state/loop_events.jsonl` 记录过 `ws_loop_guard` 熔断/告警、② `REVIEW_VERDICT` 历史出现过 `block` 后修改通过、③ 任务目录或历史关联包含 `-v2`/`-v3` 返工，才从错误日志/打回记录自动起草 1 条结构化记忆模板写入 `.kb/memory/.staging/`，待用户抽空确认晋升。

#### Step 2 · 开局自动给规划建议：`ws_learn.py advise`（零手工召唤）

1. **三个自动触发入口**：
   - `ws_new_task.sh` 创建完任务草稿后自动运行一次摘要回显；
   - `bio-scout.md.tmpl` 强制规定侦察阶段第一轮调 `ws_learn.py advise`（替代过去靠人记的翻历史习惯）；
   - `stage_wip.md` 在进入规划前校验检索上下文是否已获取建议。
2. **输出预算严格限制在 `≤ 25` 行**：
   - **优先层**：若命中 `.kb/docs/methods/SKILL_INDEX.yaml` 或 `ROUTER.yaml` 正式技能，置顶给出技能路径与适用边界；
   - **参考层（Top-2 Recipes）**：匹配同产品线（经 `SCOPE_ALIASES` 归一化）与关键词重叠度最高的历史配方卡，列出：`配方 ID | 成功复用/反例次数 | 脚本骨架 | 关键假设与需改写处`；
   - **防线层（Top-3 MEMEX）**：返回最相关的正式与已审避坑条目，要求 `bio-planner` 把其中硬约束写入 `contract.yaml` 的 `prohibitions`。
3. **增量规划契约登记**：
   - `bio-planner` 在生成 `contract.yaml` 时不再“从零乱发散”，而是显式参考最匹配的 Recipe 做局部增删（保留已验证过的工具选型与产出规范，仅替换当前任务的比较组、阈值或物种），并在 `contract.yaml` 头部登记：
     ```yaml
     based_on_recipe: "<recipe_id 或 null>"
     applied_memories: ["<mem_id_1>", "<mem_id_2>"]
     ```

#### Step 3 · 证据记账、正反馈晋升与反例自纠（`.kb/.eal_usage.json`）

1. **检索与统计分离（解决脏 Git 与只读权限矛盾）**：
   - `ws_learn.py advise` 与 `ws_memory.py search` **严格纯只读**：绝不回写 `.kb/memory/*.yaml` 或 `.kb/recipes/*.yaml` 源码！
   - 所有检索命中、复用成功与反例计数统一记录到独立的轻量账本 `.kb/.eal_usage.json`（推荐列入 `.kb/.gitignore`，彻底消除只读查看时弄脏 Git 历史的问题）。
2. **正反馈晋升正式 Skill（替代废弃的 `ws_disco_distill.py`）**：
   - 当后续 L1/L2 任务在 `contract.yaml` 中登记了 `based_on_recipe: R`，且完整跑通并再次获得 `bio-reviewer: pass` + `seal` 时，`ws_learn.py record-usage` 将 `usage[R].reused_pass_count += 1`；
   - 当 `reused_pass_count >= 3` 且反例率为低位时，系统主动提醒：`[EAL 晋升就绪] 配方 <R> 已在 3 个独立任务中验证复用成功，可运行 ws_learn.py promote-skill --recipe <R> 升华为正式 Skill`；
   - `promote-skill` 生成的是结构清晰的 `.kb/docs/methods/<slug>/SKILL.md` 草稿（汇总 3 次成功任务的稳定结构、差异参数区间与关联 MEMEX），**不生成任何假 `print(json)` 空壳脚本**，交由你最终拍板微调后登记入 `SKILL_INDEX.yaml`。
3. **负反馈反例降权**：
   - 若基于 `R` 开展的任务触发 `ws_loop_guard` 熔断或被 `bio-reviewer` 判 `block`，计入 `usage[R].counterexample_count += 1`；
   - 当 `counterexample_count >= 2` 时，自动给该 Recipe 挂上 `status: needs_review` 标签并在 `advise` 排序中强力降权，防止过时套路一错再错。

#### Step 4 · 同步修复现有 MEMEX 的 5 个底层病灶（MEMEX v4 必改项）

在 `ws_memory.py` 与 `ws_meta.py` 中直接根治以下已实证的 5 处漏洞：
1. **拆除误衰减自动橡皮擦**（[ws_memory.py#L115-L126](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L115-L126)）：删除同 `scope` 只要触发词重叠就打折 `memory_strength` 的循环；仅保留人工显式传入 `--erase-ids` 时才将过时条目移入 `.superseded/`。
2. **统一 `hits` / `retrieved_hits` 口径并迁移统计到 `.kb/.eal_usage.json`**（[ws_memory.py#L400-L406](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L400-L406), [#L431](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L431)）：消除只读 `search` 直接改写 YAML 文件的漏洞，同时修复 `hits` 与 `retrieved_hits` 双轨不一致。
3. **标准化 `scope` 同义词表**：内置 `SCOPE_ALIASES`（如 `cuttag` / `cut-tag` → `cut_tag`，`workspace-harness` → `harness`，`data-report` → `report`），在 `add` / `search` / `list` / `advise` 统一归一化并支持多 `scope` 逗号查询。
4. **防泄漏正则接入 `ws_config.py`**（[ws_memory.py#L31-L38](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L31-L38)）：把硬编码的 `XJYF-` / `HT` / `SP` 改为从 `ws_config.py` 读取机构规则与工作区根路径，同时供 `ws_learn.py extract` 共享复用。
5. **修复 `ws_meta.py seal` 隐藏目录盲区与新增 `audit` 命令**（[ws_meta.py#L540-L549](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L540-L549)）：修复 `glob.glob(..., recursive=True)` 默认跳过 `.staging/` 隐藏目录导致刚建记忆依然报错的 bug；在 [session_context.py](file:///data/Agent/xufa/workspace/.codebuddy/hooks/session_context.py) 哨兵行追加 `Memory staging: N`（仅 `> 0` 时出现），并新增 `ws_memory.py audit` 一键盘点 `.staging/` 积压、180 天未命中旧条与碎片 `scope`。

---

## Part III · `bio-reviewer`（独立冷审检验员）现状核查与 P0 五维加固设计

> 本节直接回答你的核心追问：**现有的 `bio-reviewer`（代码文件 [.codebuddy/agents/bio-reviewer.md](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md) 与模板 [.ws/templates/agents/bio-reviewer.md.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/agents/bio-reviewer.md.tmpl)）到底检查了什么、哪些地方存在真实盲区、后续如何堵住？**

### 一、逐维核查回答：现状能力 vs 真实盲区

基于对 [.codebuddy/agents/bio-reviewer.md#L1-L28](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md#L1-L28) 与 [REVIEW.md#L1-L35](file:///data/Agent/xufa/workspace/REVIEW.md#L1-L35) 的逐行实证：

| 你关心的审查维度 | 当前覆盖程度 | 代码中的真实做法与局限（实证定位） |
|---|---|---|
| **1. 结果科学性**<br>（方法/输入匹配、统计校验、生物合理性） | ✅ **已明确覆盖（较强）** | `bio-reviewer.md` **第 17 行**明确要求核验：`分析方法与输入语义匹配（raw count vs TPM、物种/基因组、重复数）`；**第 20 行**明确阻断：`未校正 pvalue 冒充 FDR、跨契约制造假象、合法空结果未物化哨兵、日志 error 但退出 0`。与 `REVIEW.md` 的致命缺陷口径一致。 |
| **2. 端到端逻辑链与溯源性**<br>（从第 1 步到最后 1 步是否有完整因果链，还是某步数字凭空跳出） | ❌ **存在明显盲区（弱）** | **第 18 行**只检查 `report.md 关键数字与 results/ 实盘表格逐一对照，禁止 Docs Lie`，**第 23 行**只泛泛列了只读访问 `scripts/`、`results/run_manifest.json`、`report.md`、`ACCEPTANCE.md`。<br>**核心缺陷**：提示词**从未显式命令它沿链路逐段追踪“上游输入 `input.*` → `run_all.sh` 按顺序调起的 `01..NN` 脚本 → 中间汇总表 → 下游绘图/报告引用”**。如果某个图或表格的数值在脚本里是硬编码、或引用了一个未纳入 `run_all.sh` 的手工陈旧文件，只要 `report.md` 抄对了 `results/` 里的数字，当前清单就可能误放行！ |
| **3. 结果视觉完整性与质量**<br>（图片越界、字体大小、遮盖、图例、漏检） | ⚠️ **有框架但有 2 个真实漏洞** | **已有机制**：工具清单明确开启了 `ViewImage`（**第 10 行**）；**第 19 行**规定多模态图视检：`配色方向语义（红=up/高、蓝=down/低）、元素不重叠不截断、图例齐全、全英文、占位图同检`。<br>**真实漏洞 A（多模态降级风险）**：当前代理绑定模型为 `glm-5.3`（**第 5 行**），若跨账号切换模型后对应模型不支持视觉输入或 `ViewImage` 读取异常，提示词**没有禁猜条款**，模型可能靠文件名/脚本文字脑补“视觉通过”。<br>**真实漏洞 B（细粒度排版指标缺失）**：缺少对 **坐标轴文字/字号过小不可读、密集标签互相挤叠、多面板/跨版本图坐标系（`fixed` vs `free`）一致性、以及逐张清点 `results/` 全部图片防抽样跳过** 的明确约束。 |
| **4. 代码规范合规性**<br>（写脚本/命名/目录是否按工作区规范来） | ⚠️ **半覆盖（偏依赖自动化门禁）** | 格式与命名由确定性门禁 `ws_gate.py` 调 `ws_script_lint.py` + `ws_naming_lint.py` 硬卡；但 `bio-reviewer.md` 自身仅在 **第 23 行** 间接写了一句 `对照 REVIEW.md 致命项与 contract.yaml 核验`，**通用 5 条检验清单（第 16–21 行）里没有独立的代码工程规范条目**（例如：统计与绘图是否分离、是否 fail-fast 禁 `set +e` 掩盖错误、是否存在硬编码绝对路径/隐藏阈值、日志是否正确分流至 `logs/`）。 |

---

### 二、`bio-reviewer.md.tmpl` 升级版加固方案（列为 EAL-P0 必改项）

建议同步修改 [.ws/templates/agents/bio-reviewer.md.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/agents/bio-reviewer.md.tmpl) 并通过 `ws_agents_sync.py` 生成到 `.codebuddy/agents/bio-reviewer.md`：

1. **强制升级“全链路因果溯源”条款（堵住盲区 2）**：
   - 规定必须按 `input.*` / `contract.yaml` → `scripts/run_all.sh` 调用序列 → `results/run_manifest.json` 产出表/图 → `report.md` 证据键，逐段核对“每一个写进结论的关键数字、基因、样本统计和主图都能在 `run_all.sh` 现行脚本链路中找到可计算来源”，发现硬编码结论、断链中间表或孤立脚本未纳入 `run_all.sh` 一律判 `block`。
2. **强制升级“多模态图审防伪与可读性”条款（堵住漏洞 3A & 3B）**：
   - 必须对 `results/` 及 `report.md` 引用的**全部** PNG/PDF 产物逐张调用 `ViewImage`（不得仅凭脚本源码推测画面），在原有“红高蓝低/不重叠不截断/图例齐全/全英文”之外，增加核验：**字体清晰可读（无过小或密集刻度挤叠）、多图/对比面板坐标范围与标注含义一致（如 `fixed` vs `free`）**；
   - **视觉不可验证硬红线**：若当前绑定模型不支持图像输入或 `ViewImage` 工具无法打开某张图，**严禁猜测图面合格**——必须在 `visual_check` 中标明 `VISUAL_UNVERIFIED:<path>` 并直接输出 `verdict: "block"`（由用户切回视觉模型重跑）。
3. **补齐独立“脚本工程规范核对”条款（堵住半覆盖 4）**：
   - 在通用清单显式增加一条：核查是否遵守统计与绘图分离、严禁静默吞错（如非预期 `|| true` / `try-except pass`）、禁止在任务脚本中硬编码个人用户目录或未记录的魔数阈值、大数据过程日志按规范落入 `logs/`。
4. **结构化裁决 JSON 字段扩充**（同时向后兼容现有 `verdict` / `blocking` / `nits` / `visual_check` / `summary`）：
   ```json
   {
     "verdict": "pass|block",
     "blocking": [{"file": "...", "line": "...", "issue": "...", "fix": "..."}],
     "nits": ["..."],
     "lineage_check": "逐段端到端溯源结论（input -> run_all.sh -> results -> report.md）",
     "visual_assets_checked": ["results/.../fig1.png"],
     "visual_check": "逐图清晰度/字号/配色/越界/坐标轴结论；不可读则填 VISUAL_UNVERIFIED",
     "code_norm_check": "脚本分离/错误处理/硬编码/日志规范检查结论",
     "summary": "一句话总评"
   }
   ```

---

## Part IV · 全系统还值得优化的 6 项问题（`OPT-1` ~ `OPT-6`）

通过全仓核查（根目录 `.md` 文档、`.ws/bin/`、`.kb/`、ControlTower），另检出以下 **6 项实用度高且可明确落地的优化点**：

### OPT-1（P0 · 工具目录与文档减噪）：归档 `.ws/bin/` 休眠原型与废弃 Hook
- **现状**：`.ws/bin/` 仍留有 5 个零运行/冻结实验原型（`ws_rrsi.py`、`ws_rsiflow_diag.py`、`ws_disco_distill.py`、`ws_embodied_plan.py`、`ws_open_science_wal.py`）和历史废弃 Hook，且占用 [README.md#L200-L206](file:///data/Agent/xufa/workspace/README.md#L200-L206) 主工具表版面。
- **优化**：先将 `ws_rrsi.py` 的 `validate_harness2_tree` 静态断链核验合入 `ws_kb.sh check`，随后将上述 5 个脚本统一移入 `.ws/archive/`（保留 git 历史可查），同步精简 `README.md` 与 `.ws/TOOLS.md`，并把新增的 `ws_learn.py` 补入主表。

### OPT-2（P1 · v3.7 统一配置化残余尾货清扫）
在现役非历史文件中，仍残留几处硬编码路径或未完全接通的配置项：
1. **[SKILL_INDEX.yaml#L29,48,75](file:///data/Agent/xufa/workspace/.kb/docs/methods/SKILL_INDEX.yaml#L29)**：`path:` 仍写死 `/data/Agent/xufa/workspace/.kb/docs/methods/.../SKILL.md` → 应由 `ws_env_skill_router.py build-index` 统一生成工作区相对路径 `.kb/docs/methods/.../SKILL.md`；
2. **[.ws/board/help.md#L49](file:///data/Agent/xufa/workspace/.ws/board/help.md#L49)** 与 **[README.md#L3](file:///data/Agent/xufa/workspace/README.md#L3)**：残留个人路径 `/data/Agent/xufa/workspace` → 改为占位符 `<workspace_root>` 或相对路径；
3. **[ws_report.sh#L188-L195](file:///data/Agent/xufa/workspace/.ws/bin/ws_report.sh#L188-L195)**：仍写死 `lang="zh-CN"` 与 `<h1>分析报告</h1>` → 改为读取配置中的 `org.report_lang` 与 `org.report_title`；
4. **[ws_new_task.sh#L142](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_task.sh#L142)**：提示语写死 `200MB` → 改为读取 `harness.max_task_size_mb` 动态拼接；
5. **`.ws/bin/ws_index.py`** 与其余脚本零星 `META.yaml` 残留（`ws_acceptance.py#L134`、`ws_board.py#L668`、`ws_contract.py#L102`、`ws_embodied_plan.py`、`ws_index.sh#L2`、`ws_naming_guard.py#L66,73`、`ws_new_task.sh#L114`）：核查确属向下兼容读取后统一注释口径，清除失效提示。

### OPT-3（P1 · 顶层文档减负与版本一致化）
- **现状**：根目录堆放 8 个 `.md` 文件且存在代际错位：`BOARD-PLAN.md`（78 行，仍写“待用户确认启动”）、`EXPERT-BRIEF.md`（69 行）、`ROADMAP.md`（76 行，停在旧版）、`HANDOFF.md`（267 行，含大量个人旧路径）；同时 `HARNESS.md`（188 行）仍标注 `v3.6`。
- **优化**：将 `BOARD-PLAN.md`、`EXPERT-BRIEF.md`、`HANDOFF.md`、`ROADMAP.md` 归档至 `docs/archive/`；根目录只保留 **4 份高信号常驻文档**：`README.md`、`HARNESS.md`（同步升级到 v3.8 / EAL）、`REVIEW.md`、`CHANGELOG.md`（补录 v3.6 → v3.7 → EAL 里程碑）。

### OPT-4（P0 · `REVIEW.md` 审查契约与真实流程对齐 — 须与 OPT-1 联动）
- **现状**：[REVIEW.md#L9](file:///data/Agent/xufa/workspace/REVIEW.md#L9) 仍把 `ws_disco_distill.py` / `ws_env_skill_router.py` 列为“未绑定即硬阻断”，且第 [35 行](file:///data/Agent/xufa/workspace/REVIEW.md#L35) 的风险矩阵写着 `High 风险需要 2 人人工审批`，与单人科研工作空间及当前 `contract.yaml + ws_gate.py approve + bio-reviewer` 三层实际流程冲突。
- **优化**：更新 `REVIEW.md`——① 第 9 行删去 `ws_disco_distill.py` 强制绑定，改为对齐 `contract.yaml`（正式 Skill 走 `ROUTER.yaml`/`SKILL.md`，探索分析走经用户确认的 `contract.yaml` 并鼓励引用 `based_on_recipe`）；② 第 35 行风险矩阵改为单人工作流真实闭环（`Low` 自动放行、`Medium/High` 须用户本人确认 `ws_gate.py approve` + `bio-reviewer` 冷审通过）；③ 与 Part III 加固后的 `bio-reviewer` 维度一一对应。

### OPT-5（P2 · ControlTower 看板闭环可视化升级）
- **现状**：v3.6 / v3.7 新增的 `contract.yaml` 批准态、`.ws_state/.gate_receipt.json` 分数、`.ws_state/REVIEW_VERDICT.json` 冷审结论以及 EAL 即将引入的 `.kb/memory/.staging/` 与 `.kb/recipes/` 资产，目前看板均未直接展示。
- **优化**：在 `ws_meta.py scan()` 与 ControlTower 看板中增加只读摘要徽标/Tab：① 契约态（未建/待批/已冻）；② `ws_gate` 得分；③ 冷审结论（`pass`/`block`）；④ 新增「经验与配方（`.staging` / `.recipes`）」只读面板，方便在侧边栏直观审阅。

### OPT-6（P2 · 降低日常 `ws_gate.py approve` 终端操作摩擦）
- **现状**：建好 `contract.yaml` 后必须切终端手动跑 `ws_gate.py approve`（正确防住了 Agent 自批）。
- **优化**：保留 `ws_gate.py approve` 拒绝 `CODEBUDDY_SESSION_ID` 等 Agent 进程自批的安全底线不变，在 ControlTower 任务详情页新增「审阅并批准契约」按钮：先弹窗完整展示参数、`expected_outputs`、`prohibitions` 与 `based_on_recipe`，确认点击后由看板后端以用户身份写入签章（`approved_by: "user_board"`）。

---

## Part V · 全方案一致性审查：冲突与缺漏自检表（7 项核查）

在交付其他 Agent 评估和施工前，总设计师已完成跨模块一致性与边界漏洞复查：

| 检查编号 | 潜在冲突 / 缺漏点 | 具体根因 | 文档内已确定的消解方案 |
|---|---|---|---|
| **CHK-1** | `REVIEW.md#L9` 死依赖 `ws_disco_distill.py` 与 `OPT-1` 归档冲突 | 若先移走 `ws_disco_distill.py` 而未同步改 `REVIEW.md#L9`，任何严格对照 `REVIEW.md` 审查的 Agent 都会判缺脚本阻断 | **绑定同一批次（P0）**：先执行 `OPT-4` 修改 `REVIEW.md`，再执行 `OPT-1` 将 `ws_disco_distill.py` 移入 `.ws/archive/`。 |
| **CHK-2** | 现行 `ws_meta.py#L540-549` 强制每次 `seal` 必写记忆与 EAL “遇阻才写记忆”冲突 | 旧逻辑在所有任务 `seal` 时强索 `.kb/memory/` 条目（且 `**` glob 还漏扫 `.staging/`），若不改会逼 Agent 照旧在顺利任务里编造废话记忆 | **在 P0 同步重构 `ws_meta.py` 封版门禁**：只要本任务已生成有效 `.kb/recipes/` 配方卡 **或** `.kb/memory/`（含 `.staging/`）有对应条目，即判满足知识沉淀要求；若任务曾触发熔断/`block`/返工，则额外要求至少有 1 条 `.staging/` 避坑草稿。 |
| **CHK-3** | 只读代理 `bio-scout` 调检索与 `ws_memory.py search` 写盘冲突 | 现行 `ws_memory.py#L400-406` 在 `search` 时回写 YAML 文件；纯只读环境执行会失败并不断产生 Git 脏改动 | **列为 P0 前置阻塞门禁**：`ws_memory.py search` 与 `ws_learn.py advise` 必须先剥离写入，统计改落 `.kb/.eal_usage.json`（纳入 `.kb/.gitignore`），确保 100% 只读安全，之后才允许接入 `bio-scout`。 |
| **CHK-4** | `ws_rrsi.py` 归档导致 `validate_harness2_tree` 断链检测丢失 | `ws_rrsi.py` 里唯一实用的是检测 `.kb` 索引断链的树校验函数 | **先迁移后归档（P0）**：先把 `validate_harness2_tree` 精简为纯标准库检查合入 `ws_kb.sh check`，再归档 `ws_rrsi.py`。 |
| **CHK-5** | `L0` 微任务刷爆 Recipe 复用计数导致低质量 `Skill` | 若把 `L0` 简单查表/改字任务也计入 `reused_pass_count`，3 次小改就可能把弱模式推向 `promote-skill` | **在 EAL 规则写死级门禁**：`L0` 任务不沉淀新 Recipe，也不累加 `reused_pass_count`；只有 `L1`/`L2` 且经 `ws_gate` + `bio-reviewer: pass` 的任务才会计入晋升依据。 |
| **CHK-6** | `bio-reviewer` 配置非视觉模型时“口头宣称视检通过”的缺口 | 当账号模型配置变化、当前 `bio-reviewer` 不支持多模态时，仅靠 Prompt 写 `ViewImage` 仍可能输出空泛夸奖 | **P0 在 `bio-reviewer.md.tmpl` 写死红线**：无法逐张打开图片时**禁止猜图**，必须输出 `VISUAL_UNVERIFIED:<path>` 并强制 `verdict: "block"`。 |
| **CHK-7** | Recipe 抽出带出本机路径或涉密信息引发跨机污染 | 从 `run_all.sh` / `contract.yaml` 提取骨架参数时，若直接拷贝 `input.*` 软链目标绝对路径或批次号会污染公共配方库 | **P0 强制双层脱敏**：`ws_learn.py extract` 强制复用意在配置化的 `ws_config.py` 脱敏正则，并剥离一切用户目录前缀与样本/批号字面量，仅留参数名与相对骨架。 |

---

## Part VI · 实施优先级路线图（P0 → P1 → P2）与可验证门禁

### 一、优先级执行顺序（供后续施工 Agent 依序认领）

| 优先级 | 批次与实施项 | 核心交付与依赖约束 |
|---|---|---|
| **P0 · 第 1 顺位**<br>（核心把关与闭环底座） | **1. `bio-reviewer` 五维加固**<br>修改 `.ws/templates/agents/bio-reviewer.md.tmpl` 并同步 `.codebuddy/agents/bio-reviewer.md` | 补齐“端到端因果溯源链”、“逐张 `ViewImage` + 字体/坐标可读性 + 不可视禁猜 `VISUAL_UNVERIFIED` 强制 `block`”、“显式代码规范清单”与扩充 JSON 字段。 |
| **P0 · 第 2 顺位**<br>（知识检索只读化与扫盲） | **2. MEMEX v4 底层修复**<br>改造 `.ws/bin/ws_memory.py` + `.ws/bin/ws_meta.py` + `.kb/.gitignore` | 拆除误衰减橡皮擦；`search` 纯只读 + 统计独立至 `.kb/.eal_usage.json`；引入 `SCOPE_ALIASES`；接入 `ws_config.py` 脱敏正则；修 `ws_meta.py#L542` `.staging/` glob 盲区并支持“Recipe 或 Memory”双轨门禁；加 `ws_memory.py audit`。 |
| **P0 · 第 3 顺位**<br>（EAL 自动闭环打通） | **3. 新增 `ws_learn.py` 并接入 5 个触发点**<br>新增 `.ws/bin/ws_learn.py`，联动 `ws_meta.py seal`、`ws_new_task.sh`、`bio-scout.md.tmpl`、`stage_wip.md`、`session_context.py` | 实现 `extract`（Recipe 抽离 + 遇阻起草 `.staging/`）、`advise`（≤25 行技能/配方/避坑推荐）、`record-usage`（≥3 次复用提示升级 + ≥2 次反例自动降权）、`promote-skill`；`session_context.py` 加 `Memory staging: N` 单行提示。 |
| **P0 · 第 4 顺位**<br>（规则对齐与清理起步） | **4. 规则对齐与休眠原型归档（OPT-4 + OPT-1）**<br>先改 `REVIEW.md`（同步 P0-1~3 契约），再将 `validate-tree` 并入 `ws_kb.sh check` 并迁走 5 个休眠脚本至 `.ws/archive/`；集中清理现存 `.staging/` 12 条积压 | 消除文档死链与 2000+ 行休眠干扰代码；同步更新 `README.md` 工具主表与 `.ws/TOOLS.md`。 |
| **P1 · 第 5 顺位**<br>（可移植尾货与文档收敛） | **5. 尾货清扫与顶层文档收口（OPT-2 + OPT-3）**<br>`SKILL_INDEX.yaml` 改相对路径、`ws_report.sh`/`ws_new_task.sh`/`.ws/board/help.md` 接配置去硬编码；归档 4 份旧顶层 `.md` 至 `docs/archive/`，`HARNESS.md`/`CHANGELOG.md` 升版 | 让工作空间真正做到零个人路径残留、顶层只剩 4 份高信号一致文档。 |
| **P2 · 第 6 顺位**<br>（图形交互降摩擦） | **6. ControlTower 可视化与看板审批（OPT-5 + OPT-6）**<br>扩展 `ws_meta.py scan()` 与前端看板状态列、只读资产页签及契约弹窗审批按钮 | 保持防 Agent 自批底线的前提下，把门禁结果、冷审状态、Recipe/MEMEX 与批准流统一收口到 VS Code 侧边栏与宽屏看板。 |

---

### 二、验收门禁清单（`EAL-G1` ~ `EAL-G7`，执行完毕后须逐条实测通过）

| 门禁编号 | 验证目标 | 验收方法与硬通过标准 |
|---|---|---|
| **EAL-G1** | `ws_memory.py search` 严格纯只读 | 连续执行 3 次 `ws_memory.py search` 后，检查 `git diff .kb/memory/` 为**空**；`.kb/.eal_usage.json` 正确累加命中计数且不进入 Git 未跟踪污染。 |
| **EAL-G2** | `scope` 归一化与 `.staging/` 盲区修复 | 用 `--scope cut_tag` 可检索到旧 `scope: cuttag` 记忆；新建任务仅提交 `.staging/*.yaml` 后执行 `ws_meta.py seal` 前置校验不再误报“无经验条目”。 |
| **EAL-G3** | EAL 过关自动抽离 & 防泄漏脱敏 | 模拟通过 `ws_gate` + `bio-reviewer: pass` 的 L1/L2 任务执行 `ws_learn.py extract`，产物 `.kb/recipes/*.yaml` 存在且 `<= 40` 行、经脱敏正则扫描批次/合同/用户绝对路径 **0 命中**；无阻任务不强写 `.staging/`，有熔断/`block`/返工标记任务自动生成 `.staging/` 草稿。 |
| **EAL-G4** | 开局 `advise` 预算与 `bio-scout` 接入 | 运行 `ws_learn.py advise` 输出行数 `<= 25` 行，按优先级展示 `Skill -> Top-2 Recipe -> Top-3 MEMEX`；`bio-scout.md.tmpl` 与 `stage_wip.md` 已包含自动调用要求。 |
| **EAL-G5** | 正反馈晋升与反例降权自纠 | 模拟 3 次带同一 `based_on_recipe` 的 L1/L2 `pass` 任务封版，输出 `promote-skill` 晋升提示（非空壳脚本）；模拟 2 次关联任务 `block`/熔断，`.kb/.eal_usage.json` 触发 `needs_review` 降权。 |
| **EAL-G6** | `bio-reviewer` 升级模板生效 | 核查 `.codebuddy/agents/bio-reviewer.md` 同步包含端到端溯源链检查、逐张 `ViewImage` + `VISUAL_UNVERIFIED` 硬阻断规则、显式代码规范条款，以及 `lineage_check` / `visual_assets_checked` JSON 字段。 |
| **EAL-G7** | 跨机配置残余与归档完整性 | 5 个休眠脚本已移至 `.ws/archive/` 且 `ws_kb.sh check` 通过；`REVIEW.md` 不再引用已归档的 `ws_disco_distill.py`；`SKILL_INDEX.yaml` 无 `/data/Agent/xufa/workspace` 硬编码。 |
