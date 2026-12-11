# EAL（Evidence-Gated Adaptive Learning · 证据门控自学习闭环）底层逻辑与实施方案（v1.2 审核整改闭环版）

> **定位**：总设计师 & 项目验收官独立技术规格书（v1.1 已吸收外部评估意见，补齐冷启动策略、两阶段技能发布、5 处接口新建标注、熔断落盘前置步、反例归因与 `EAL-G8`~`G11` 门禁；v1.2 进一步补齐 `bio-reviewer.md.tmpl` 与 `stage_report.md` 的 `block_category` 生产端闭环（含 `other` 枚举对齐）、移除 `ws_loop_guard.py` 中无 setter 的 `CODEBUDDY_TASK_DIR` 死引用，并在 `EAL-G5` 补齐生产端渲染校验；**v1.2.1 施工标注（2026-12-11）：Step 2B 与 Step 5.5 的生产端改造由并发卡 `scratch/202612/20261211_bio-agents-p0` 承接并落地，EAL 仅消费其产物并在 `EAL-G5` 做渲染校验**）  
> **科学命名**：**EAL（Evidence-Gated Adaptive Learning · 证据门控自学习闭环）**  
> **替代对象**：`.ws/bin/` 休眠实验原型（`ws_rrsi.py`、`ws_rsiflow_diag.py`、`ws_disco_distill.py`、`ws_embodied_plan.py`、`ws_open_science_wal.py`）及 `ws_memory.py` 中的 MemT-1.0 误衰减橡皮擦  
> **核心理念**：**过关才提炼轻量配方卡（Recipe），遇阻才自动起草避坑记忆（MEMEX），开局自动增量建议，跨任务真实复用并验证通过 ≥3 次后先入技能 `.staging/` 经人工审核再进正式索引；全过程用确定性门禁与归因反例记账替代无真值基准的随机演化。**

---

## 一、现状诊断：为什么现行 RSI / RRSI / DisCo / MemT 必须替换

### 1.1 实盘事实核查：概念庞大，真实运行产出为零

| 引擎 / 组件 | 宣称机制 | 磁盘实测状态 | 实证事实 |
|---|---|---|---|
| **RRSI + HGM + RQGM + Harness²** ([ws_rrsi.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py)) | 443 行，融合余弦退火预算、演化树 CMP、周期 Calibration、对比合成 | ❌ **零运行** | `.kb/rrsi_ledger.jsonl` 不存在、`.kb/rrsi_state.json` 不存在、`.kb/harness2_library` 不存在、`.kb/bench` 不存在 |
| **RSIFlow 瓶颈诊断器** ([ws_rsiflow_diag.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_rsiflow_diag.py)) | `ARTIFACTS/HARNESS/MODEL_REPLAY` 路由 + 错误词检索 + 配对增益 | ❌ **零运行** | `.kb/memory/rsiflow_meta_skills.json` 不存在 |
| **DisCo 三层蒸馏器** ([ws_disco_distill.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_disco_distill.py)) | 四段式把完成任务蒸馏成 `SKILL.md` + `plan_skeleton.yaml` | ⚠️ **1 个示例后冻结** | 生成了早期 demo 技能，后续再无任务跑通且包装脚本为空壳 |
| **Embodied Plan 情景/假设图** (`m1`/`m2`) | `m1_episodes.jsonl` + `m2_hypothesis_graph.json` | ❌ **空转僵尸** | `m1_episodes.jsonl` 仅 1 行（278 字节）；`m2_hypothesis_graph.json` 41 行（1096 字节），长期无增长 |
| **MEMEX 经验记忆库** ([ws_memory.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py)) | 结构化 YAML 踩坑记录 + 去重 + `.staging/` 暂存 | ⚠️ **半激活（写多读少）** | 实盘积累 **17 条正式 + 12 条 `.staging/` = 29 条实战教训**；但正式库仅 2 条 `hits > 0`，`.staging/` 全部 `hits = 0`，`applied_tasks >= 3` 为 **0** |

### 1.2 宏观（Macro）失配：算法前提与个人科研场景不成立

1. **论文假设“高吞吐真值 Benchmark”，你的系统是“低频定制科研分析”**：
   - RRSI（`T=20` 轮演进）、HGM（多分支演化树 + Thompson Sampling）、RQGM（周期人工校准集）以及 Harness²（同一任务连续跑 `k >= 3` 次基线 rollout 做对比合成），全部建立在 **自动化评测器 + 标准答案（ground truth） + 极低单次执行成本** 的刷榜假设上。
   - 个人生信工作空间每年处理的是 **20–60 个需求各异、无自动标准答案、每次生信计算耗时分钟到小时级** 的真实项目。没有自动真值分数 `S'`，RRSI 的“提案 → 评测 → `delta_S - w_c * delta_C` 选择 → 回滚”数学闭环从第 1 步起无法闭合。
2. **过度工具化反而引入阅读与规则噪声**：
   - 现行体系已把质量门禁落在 `ws_gate.py` + `ws_manifest.py` + `ws_loop_guard.py` + `bio-reviewer`，把模型分工落在 `.codebuddy/agents.config.yaml` + `.ws/config.yaml`。停留在 `.ws/bin/` 与 `README.md` 中的 5 个休眠进化脚本反而增加 Agent 误判和阅读开销。

### 1.3 五处实证代码硬伤（Micro 级缺陷）

1. **Thompson Sampling 被写死为“固定伪随机 + 贪心覆盖”**（[ws_rrsi.py#L187](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py#L187), [#L317](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py#L317)）：
   - 第 187 行写死 `random.seed(42)`，每次调用采样的随机探索值完全相同；第 317 行 `max(stats, key=lambda x: (x["CMP_hat"], x["thompson_sample"]))` 把确定性的 `CMP_hat` 放主排序键第一位，只要两节点胜率不相等，`thompson_sample` 根本不参与排序，探索机制彻底失效。
2. **RQGM“周期隔离/选择性遗忘”未清洗账本**（[ws_rrsi.py#L325-L358](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py#L325-L358)）：
   - `upgrade-evaluator-rqgm` 只覆盖更新了 `rrsi_state.json`，`rrsi_ledger.jsonl` 中的旧周期记录原封不动留在账本中继续参与后续计算。
3. **复杂度惩罚把“按需知识库”误当“常驻 Prompt 负担”**（[ws_rrsi.py#L91-L104](file:///data/Agent/xufa/workspace/.ws/bin/ws_rrsi.py#L91-L104)）：
   - `measure_harness_footprint_tokens()` 把按需懒加载的 `.kb/docs/methods/` 与 `.kb/memory/` 全量计入 `C'`。结果就是往 `.kb/memory/` 补充越多的好教训，`delta_C` 惩罚反而越大，抑制知识沉淀。
4. **DisCo 蒸馏输出“假执行空壳”与硬编码领域污染**（[ws_disco_distill.py#L160-L183](file:///data/Agent/xufa/workspace/.ws/bin/ws_disco_distill.py#L160-L183), [#L217-L247](file:///data/Agent/xufa/workspace/.ws/bin/ws_disco_distill.py#L217-L247)）：
   - 第 160–183 行生成的包装脚本既不调用 R 也不调用 Python 分析模块，只是 `print(json.dumps(...))` 假装成功；第 217–247 行还将 `"promoter"`、`"TxDb"`、`"ChIPseeker TSS±1kb"`、`peaks.bed` 硬编码在通用蒸馏模板里——蒸馏 RNA-seq 或 smallRNA 技能都会被强行注入 ChIPseeker 教训。
5. **MemT-1.0 橡皮擦公式错位，合法新经验误杀老经验**（[ws_memory.py#L115-L126](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L115-L126)）：
   - 只要同 `scope` 的新旧经验存在触发词重叠（`overlap > 0`），哪怕两条经验完全互补、毫无语义矛盾，旧经验的 `memory_strength` 也会被乘以 `1 - min(0.65, overlap * 0.5)`（单次最高削弱 65%），越高频的领域老铁律衰减消亡越快。

### 1.4 现行 `.kb/memory/` 的 5 个实操病灶

1. **只写不读**：17 条正式条目仅 2 条命中过，12 条 `.staging/` 全部 `hits = 0`，缺少开机/侦察期自动喂入机制。
2. **`.staging/` 积压无提示**：12 条草稿长期躺平无人晋升，会话启动哨兵从不提醒待审数量。
3. **`scope` 碎片化导致漏召回**：实盘同时存在 `cuttag` vs `cut_tag`、`workspace` vs `workspace-harness` vs `harness` 等同义分裂写法（按 `--scope cut_tag` 搜完全漏掉 `scope: cuttag`）。
4. **只读 `search` 偷写盘污染 Git + 字段双轨分裂**（[ws_memory.py#L400-L406](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L400-L406), [#L431](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L431)）：每次运行 `search` 都回写 `.kb/memory/*.yaml` 累加 `retrieved_hits` 和 `applied_tasks`，造成纯只读侦察产生 Git 脏改动且在只读权限下报错；同时早期字段为 `hits`、后来写 `retrieved_hits`，统计口径分裂。
5. **`ws_meta.py seal` 隐藏目录盲区**（[ws_meta.py#L540-L549](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L540-L549)）：第 542 行 `glob.glob(os.path.join(mem_dir, '**', '*.yaml'), recursive=True)` 在 Python 中 **`**` 默认不匹配 `.` 开头的目录**，导致刚通过 `ws_memory.py add` 写入 `.staging/` 的新经验在 `seal` 检查时仍被漏扫报错。

---

## 二、EAL 底层科学逻辑：三层资产漏斗与证据门控闭环

### 2.1 为什么不能“每做完一个任务就直接抽成独立 Skill”？

哪怕需求各不相同，每做完一次分析就直接产出完整 `SKILL.md` 会产生两个反效果：
- **技能库碎片爆炸**：同一产品线（如 `cut_tag` / `atac` / `rnaseq`）做完 20 次定制需求就产生 20 个只差分组方式或参数阈值的重名 Skill，导致路由失灵；
- **偶然特例被神圣化**：某一次单样本/特殊物种的权宜参数一旦直接入驻正式技能库，就会误导后续常规项目。

因此，**EAL 用“漏斗分层 + 证据门控”代替一次性重蒸馏**：**先留轻配方、遇阻才留教训、多次成功复用再升华正式 Skill**。

### 2.2 三层资产漏斗定义

| 资产层级 | 磁盘位置 | 产生方式 | 准入证据门槛 | 在后续类似任务中的作用 |
|---|---|---|---|---|
| **L1 · 避坑记忆（Memory）** | `.kb/memory/*.yaml` 与 `.staging/` | **阻力信号自动起草**（熔断/冷审 `block`/`-v2` 返工） | 不含项目私密信息；人工 `promote` 后进入正式库 | 自动送入 `bio-planner` 的 `contract.yaml` `prohibitions` 与风险防线 |
| **L2 · 轻量配方卡（Recipe）** | `.kb/recipes/<product>_<slug>.yaml` | **`seal` 时确定性自动抽离**（≤40 行，零额外 LLM 调用） | 仅 **L1/L2** 且通过 **`ws_gate` + `bio-reviewer: pass`** | 作为开局“同类参考基线”，`bio-planner` 在其骨架上按新需求增量改写 |
| **L3 · 正式技能（Formal Skill）** | `.kb/docs/methods/<slug>/SKILL.md`（草稿先落 `.staging/`） | **跨任务复用 ≥3 次后生成 `.staging/` 草稿 → 人工 `publish-skill` 入正式索引** | 关联 Recipe 在独立后续任务中 **`reused_pass_count >= 3`** 且非高反例；须经人工审核移出 `.staging/` 才标 `verified: true` | 最高优先级标准 SOP（仅已核验条目进入 `SKILL_INDEX.yaml` / `ROUTER.yaml`） |

### 2.3 EAL 端到端控制论闭环

```text
     [L1/L2 任务经 ws_gate (ok=true) + bio-reviewer (verdict=pass) 封版 seal]
                                        │
                                        ▼  (fail-open, 零额外 LLM 成本)
                             ws_learn.py extract
                   ┌────────────────────┴────────────────────┐
                   ▼                                         ▼
     [产出 A] .kb/recipes/<product>_<slug>.yaml      [产出 B] 仅当检测到“阻力信号”
     (<=40行脱敏骨架+关键参数+产物类型)               (熔断/打回/-v2返工) 才自动起草到
                                                      .kb/memory/.staging/*.yaml
                                        │
                                        ▼
     [新任务开启：ws_new_task.sh 自动生成 + 主控透传至 bio-scout / bio-planner]
                                        │
                                        ▼
               ws_learn.py advise --product <p> --query "<需求>"
             ┌──────────────────────────┼──────────────────────────┐
             ▼                          ▼                          ▼
     1. 正式 Skill 优先推荐      2. Top-2 Recipe 基线       3. Top-3 MEMEX 防线
     (仅 verified:true 条目)    (含成功复用/反例计次)       (强制写入 prohibitions)
                                        │
                                        ▼  (bio-planner 增量改写 contract.yaml，
                                            登记 based_on_recipe & applied_memories)
     [新任务执行、冷审与结局回流 · 按 (task_id, outcome) 去重]
       ├──► 成功通过 ws_gate + bio-reviewer pass 并 seal：
       │      usage[R].reused_pass_count += 1
       │      └─ ≥3 次 → promote-skill 先写 .methods/.staging/（verified:false）
       │               → 人工复核跑 publish-skill 才正式入 SKILL_INDEX/ROUTER
       └──► 触发 Level2 熔断或 bio-reviewer block：
              仅当 reason_code 为 recipe_premise_mismatch / method_failed 时
              usage[R].counterexample_count += 1（coding/visual/OOM 记入非配方事故）
              └─ 达 >=2 次 → 自动标 needs_review 并在 advise 中降权避雷
```

**正负双反馈控制律**：
1. **正反馈收敛（两阶段防误路由）**：单次做好只得 1 张轻配方卡；累计 3 个不同任务复用并过关后，`promote-skill` 只允许先生成草稿进 `.kb/docs/methods/.staging/<slug>/SKILL.md`（`verified: false`，不进路由表），必须等人工执行 `publish-skill` 后才进入 `SKILL_INDEX.yaml` / `ROUTER.yaml`，防止半成品草稿被 `locked_skill` 当成权威 SOP。
2. **负反馈自纠（归因隔离防误伤）**：同一任务可能“先 `block` 返工、后 `pass` 过关”，因此按 `(task_id, outcome)` 去重；且只有明确归因为配方自身缺陷（`recipe_premise_mismatch` / `method_failed`）才扣减配方分；代码拼写错误、看图排版瑕疵或 OOM 环境意外记入 `non_recipe_incidents`，不误伤优质配方。
3. **严防刷量**：`L0` 极简微任务（免建 `contract.yaml` 的查数/改字任务）既不沉淀 Recipe，也不计入 `reused_pass_count`。

### 2.4 存量历史任务冷启动策略（Forward-Only + 可选人工点名种子）

1. **实盘约束核实（经仓库实地统计校正）**：当前工作区共 **64 个** 有效任务目录（含 `.meta.yaml`），其中已有 **`.gate_receipt.json` 9 个**（1 个生信任务 + 8 个 `scratch/202612` 工程任务）、**`.ws_state/` 11 个**（10 个非空）、历史领域语义裁决 `results/judge.verdict.json` 4 个（如 `contaminated` 等非统一格式），而标准 **`REVIEW_VERDICT.json` 为 0 个**（此前外部审核误报的“118 个任务 / 0 个 `.gate_receipt` / 仅 2 个空 `.ws_state`”与实盘不符，在此校正）。
2. **正式策略：向前生效（Forward-Only），绝不做自动全量回溯**：
   - 64 个历史任务绝大部分缺失统一的 `REVIEW_VERDICT.json` 门禁凭据，强行自动批量反抽会把早期标准参差不齐的结果灌入 `.kb/recipes/`，直接破坏 EAL “只有经完整门禁与冷审验证才入库”的质量底线；
   - **第 1 天冷启动并不空手**：现有 `.kb/memory/` 已有 **29 条实战经验**（经本次 Step 7 清扫规范化后），新体系上线首日即可由 `ws_learn.py advise` 立即生效喂给 `bio-scout` / `bio-planner`。
3. **可选人工点名种子模式（`--seed-approved`）**：
   - 若你手工挑选 2–3 个最满意的历史标杆任务作为首批种子配方，可显式运行：
     `python3 .ws/bin/ws_learn.py extract --task-dir <高质量旧任务> --seed-approved`
   - 仅当人为传入 `--seed-approved` 时才豁免缺失的 `.gate_receipt.json` / `REVIEW_VERDICT.json` 校验，依然强制执行全套脱敏与 `<=40` 行规范检查。

---

## 三、数据契约与完整 File Schemas

### 3.1 轻量配方卡 Schema（`.kb/recipes/<product>_<slug>.yaml`）

严格限制在 **40 行以内**，保证任何时候直接供 `bio-planner` / `ws_learn.py` 快速读取且不污染上下文：

```yaml
schema_version: 1
recipe_id: cut_tag-promoter-heatmap-igv
product: cut_tag                       # 经 SCOPE_ALIASES 归一化
keywords: [promoter, tss, igv, motif, heatmap]
task_pattern: 给定目标基因列表，提取启动子区结合信号、IGV可视化与差异峰注释
origin_level: L2                       # L1 | L2（禁止 L0）
source_task_ref: redacted_20261209     # 仅留脱敏年份月份，禁止留真实批次号/客户名
pipeline_skeleton:
  - 01_prepare_peaks_and_bw.sh
  - 02_extract_promoter_signal.R
  - 03_plot_profile_heatmap.R
  - 04_export_igv_snapshot.py
key_parameters:
  upstream_bp: 2000
  downstream_bp: 100
  fdr_cutoff: 0.05
  log2fc_cutoff: 1.0
expected_artifact_types:
  - promoter_signal_table (.tsv)
  - profile_heatmap (.png)
  - igv_track_view (.png)
adaptation_hints:
  - 替换目标基因清单与 BigWig/BAM 分组；多物种须同步校验 genome 参数
sanitized: true
created_at: "2026-12-11"
```

### 3.2 证据与使用统计账本 Schema（`.kb/.eal_usage.json`）

该文件记录纯统计与门控状态，**必须写入 `.kb/.gitignore`**（保证检索与 Git 历史解耦），所有写操作必须经 `.kb/.eal_usage.json.lock` 的 **`fcntl.flock(LOCK_EX)` 加锁 + 临时文件 `os.replace` 原子落盘**，且在只读文件系统下自动 `fail-open`：

```json
{
  "schema_version": 1,
  "updated_at": "2026-12-11T15:00:00",
  "memories": {
    "mem-20261202-chipseeker-coord-scope": {
      "hits": 4,
      "last_hit": "2026-12-11",
      "applied_tasks": ["20261209_hck-five-sample"]
    }
  },
  "recipes": {
    "cut_tag-promoter-heatmap-igv": {
      "hits": 5,
      "last_hit": "2026-12-11",
      "reused_pass_count": 3,
      "reused_tasks": [
        {"task_id": "task_a", "reason_code": "ok", "ts": "2026-12-11"},
        {"task_id": "task_b", "reason_code": "ok", "ts": "2026-12-11"},
        {"task_id": "task_c", "reason_code": "ok", "ts": "2026-12-11"}
      ],
      "counterexample_count": 0,
      "counterexample_tasks": [],
      "non_recipe_incidents": [
        {"task_id": "task_b", "outcome": "block", "reason_code": "visual_issue", "ts": "2026-12-10"}
      ],
      "status": "promote_ready"
    }
  }
}
```
- **唯一去重键与反例归因规则**：按 **`(task_id, outcome)`** 复合去重（如上例 `task_b` 先因图检被 `block`，修正后 `pass` 封版，两笔记录独立留存互不覆盖）；`reason_code` 允许 `recipe_premise_mismatch | method_failed | coding_bug | visual_issue | env_oom | other | unknown`（与 [bio-six-agents-master-blueprint-20261211.md](file:///data/Agent/xufa/workspace/docs/bio-six-agents-master-blueprint-20261211.md) 4.5 节中 `bio-reviewer` 输出的 `block_category` 枚举一致：`pass` 填 `none`，`block` 填上述具体分类，缺失或 `none`/非法值由 `ws_gate.py` 回退为 `unknown`），**仅前两者（`recipe_premise_mismatch` / `method_failed`）计入 `counterexample_count` 扣除配方信誉**，其余均记入 `non_recipe_incidents`。
- `status` 状态机：`active`（默认）→ `promote_ready`（`reused_pass_count >= 3` 且 `counterexample_count < 2`）→ `promoted`（已通过 `publish-skill` 入正式索引） / `needs_review`（`counterexample_count >= 2` 自动降权）。

### 3.3 `contract.yaml` 新增追踪字段（向后兼容 [contract.yaml.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/contract.yaml.tmpl)）

[contract.yaml.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/contract.yaml.tmpl) 现行仅有 `skill_id: null`；需在其下方**显式新增**两项可选字段（旧任务缺失时按空值处理，不破坏既有检查）：

```yaml
based_on_recipe: null       # [新增] EAL 建议并选用的参考配方 ID；全新无先例填 null
applied_memories: []        # [新增] 本次纳入 prohibitions/计划的 MEMEX 经验 ID 列表
```

### 3.4 “阻力信号”联合判定口径（用于决定是否自动起草 `.staging/` 记忆）

> 统一文件命名规范：**各文档一律采用 `<task>/.ws_state/loop_events.jsonl`**（旧文档曾出现的 `.ws_state/.loop_state.json` 已废弃对齐）。

`ws_learn.py extract` 判断当前封版任务是否“遇到过真实阻力”，满足以下任一条即触发自动起草 `.kb/memory/.staging/<id>.yaml`：
1. 任务 `<task>/.ws_state/loop_events.jsonl`（由 Step 2B 改造后的 `ws_loop_guard.py` 实时追加落盘）存在任意熔断记录（**v1.2.1 注**：bio-agents-p0 v2 实际落盘 schema 为 `{"ts","event","detail":{...}}`，extract 判据只看"存在熔断/halt 行"不依赖具体字段名；另将 `.ws_state/.executor_halted.json` 物理锁视为更强阻力信号一并判定）；
2. 任务 `.ws_state/REVIEW_VERDICT.json` 的 `round > 1`（经历过 `bio-reviewer` 打回返修）或历史存在 `block` 裁决记录；
3. 当前任务目录名匹配 `-v[2-9]`（如 `20261130_anxa1-igsf8-peak-v2` 返工任务）。

---

## 四、核心引擎 `ws_learn.py` 完整 CLI 规范与权限协同设计

在 `.ws/bin/ws_learn.py` 新建唯一 EAL 编排核心（纯 Python 标准库 + 复用 `ws_config.py` / `ws_memory.py`）。

### 4.1 关键权限协同设计：解决 `bio-scout` 只读无 `Bash` 的限制

核查实盘配置 [bio-scout.md#L6-L10](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-scout.md#L6-L10)：
- `bio-scout` 工具白名单只有 `[Read, Grep, Glob]` 且 `permissionMode: plan`，**严禁执行命令**。
- 因此，**不要要求 `bio-scout` 自己用 Bash 调 CLI**，而应采用“**前置物化 + 只读消费**”模式：
  1. `ws_new_task.sh` 建卡收尾时（以及主控在委派 `bio-scout` 前若无建议文件时），在宿主机运行：
     `python3 .ws/bin/ws_learn.py advise --product <p> --query "<request>" --out <task>/.ws_state/eal_advice.md`
  2. `bio-scout` 开工只需用 `Read` 读取 `<task>/.ws_state/eal_advice.md`（并可结合 `Glob/Grep` 按需翻看命中的 `.kb/recipes/*.yaml`）即可零 Bash、零越权地把“正式 Skill / Top-2 Recipe / Top-3 MEMEX”写入侦察简报。

### 4.2 六个子命令完整规格

| 子命令 | 参数与作用 | 关键算法与防线 |
|---|---|---|
| **`extract`** | `--task-dir <dir> [--seed-approved]` | 1. 默认校验 `.meta.yaml` + `.ws_state/.gate_receipt.json`（`ok == true`）+ `.ws_state/REVIEW_VERDICT.json`（`verdict == "pass"`），且非 L0（存在已批准 `contract.yaml`）；仅当人类显式传入 `--seed-approved` 挑选标杆旧任务做种子时才允许豁免缺失的门禁与冷审文件；不满足直接 `ok: true, skipped: true` 退出 0。<br>2. 解析 `contract.yaml`、`scripts/run_all.sh` 调用的 `NN_*` 脚本链、`results/run_manifest.json` 产物类型。<br>3. 经与 `ws_memory.py` 共享的脱敏器（批号/合同号正则 + 剥离 `WS_ROOT`/用户家目录绝对路径 + 样本字面量检查）生成 `<=40` 行 Recipe YAML。<br>4. 检查 3.4 节“阻力信号”；命中则根据 `.ws_state/loop_events.jsonl` 与 `REVIEW_VERDICT` 摘要自动起草 1 条待审记忆到 `.kb/memory/.staging/`。<br>5. 整体严格 `fail-open`：异常仅写 `stderr`，永不阻塞 `ws_meta.py seal`。 |
| **`advise`** | `--product <p> --query "<q>" [--out <file>] [--top-recipes 2] [--top-memories 3]` | 1. **100% 纯只读不写 `.kb/memory/*.yaml` 或 `.kb/recipes/*.yaml`**；非 `--dry-run` 时尝试通过 `fcntl.flock` 更新 `.kb/.eal_usage.json` 的 `hits`，遇只读文件系统（`OSError`/`PermissionError`）必须静默降级 `fail-open` 正常返回退出码 `0`。<br>2. 先用 `SCOPE_ALIASES` 归一化 `product`；按“同 `product` > 关键词重叠 > `(reused_pass_count - 2 * counterexample_count)`”排序；`status == "needs_review"` 强降权置于末尾。<br>3. 同步检 `.kb/docs/methods/SKILL_INDEX.yaml`（仅 `verified != false` 正式 Skill）。<br>4. 自动确保 `--out` 父目录存在（`os.makedirs(..., exist_ok=True)`），输出严格裁剪为 **≤ 25 行** Markdown。 |
| **`record-usage`** | `--task-dir <dir> --outcome pass\|block\|loop_trip [--reason-code <code>]` | 1. 读取 `<task>/contract.yaml` 中的 `based_on_recipe` 与 `applied_memories`；无 `contract.yaml`（L0）直接跳过。<br>2. 通过 `.kb/.eal_usage.json.lock` (`fcntl.flock`) + 原子 `os.replace` 按 **`(task_id, outcome)`** 复合键去重更新：<br>   - `outcome == "pass"`：`reused_pass_count += 1`，达 3 次置 `status = "promote_ready"` 并打印 `[EAL] 配方 <R> 已验证复用 3 次，可执行 ws_learn.py promote-skill --recipe <R>`；<br>   - `outcome in ("block", "loop_trip")`：仅当 `reason_code in ("recipe_premise_mismatch", "method_failed")` 才使 `counterexample_count += 1`（达 2 次置 `needs_review`）；其余原因记入 `non_recipe_incidents` 不扣配方信誉。 |
| **`promote-skill`** | `--recipe <id> [--slug <slug>]` | 1. 读取 Recipe 与 `reused_tasks`（至少 3 个，支持 `--force`）。<br>2. 汇总跨任务稳定骨架、参数区间与关联 MEMEX，**仅生成草稿到 `.kb/docs/methods/.staging/<slug>/SKILL.md`（frontmatter 显式标 `status: draft`、`verified: false`），严禁直写 `SKILL_INDEX.yaml` / `ROUTER.yaml`**，并提示人工审核后运行 `publish-skill`。<br>3. 绝不生成假 `print(json)` 空壳脚本。 |
| **`publish-skill`** | `--slug <slug>` | **人工拍板发布正式技能（类似 `ws_memory.py promote`）**：校验 `.kb/docs/methods/.staging/<slug>/SKILL.md` 存在且无泄漏 → 迁移至 `.kb/docs/methods/<slug>/SKILL.md` → 改 `status: active`、`verified: true` → 调 `ws_env_skill_router.py build-index` 写入**相对路径**进 `SKILL_INDEX.yaml` / `ROUTER.yaml` → 把 `.eal_usage.json` 中对应 Recipe 置 `promoted`。 |
| **`audit`** | `[--stale-days 180]` | 一次性盘点并输出 JSON + 可读摘要：① `.kb/memory/.staging/` 积压记忆；② `.kb/docs/methods/.staging/` 待审技能草稿；③ 超 180 天零命中旧记忆；④ `promote_ready` 与 `needs_review` 配方列表；⑤ 碎片 `scope` 检出。 |

---

## 五、存量文件精确改造清单与实施顺序（Step 1 ~ Step 7）

> 严格按依赖顺序施工，避免出现“只读代理调写盘检索”或“删了脚本但 `REVIEW.md` 仍硬卡”的断裂。

### Step 1 · 改造 [ws_memory.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py) 与 [config.example.yaml](file:///data/Agent/xufa/workspace/.ws/config.example.yaml)（MEMEX v4 底座修复）
1. **拆除误衰减橡皮擦**：移除 [#L115-L126](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L115-L126) 同 `scope` 按 `overlap > 0` 自动衰减 `memory_strength` 的逻辑；仅保留人工传入 `--erase-ids` 才将明确被替代的旧条目归入 `.superseded/`。
2. **检索与统计分离，确保 `search` 100% 纯只读**：移除 [#L400-L406](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L400-L406) 直接回写 `.kb/memory/*.yaml` 的代码，统一将 `hits` / `last_hit` / `applied_tasks` 读写迁至 `.kb/.eal_usage.json`（加 `fcntl.flock`，只读文件系统失败静默 `fail-open`，同时兼容读取旧 YAML 里的 `hits` 与 `retrieved_hits` 字段，消除 [#L431](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L431) 双轨分裂）。
3. **新增配置化 `kb.scope_aliases` 与 `org.sanitize_extra_patterns`**：实盘 [config.example.yaml](file:///data/Agent/xufa/workspace/.ws/config.example.yaml) 目前仅有 `org.batch_id_regex`（`SP...`）、`org.contract_id_regex` 与 `org.contract_extract_patterns`（含 `XJYF-...`），**缺少 `SCOPE_ALIASES` 与 `HT\d+` 脱敏正则**；须在 `config.example.yaml` / `ws_config.py` **显式新增** `kb.scope_aliases` 与 `org.sanitize_extra_patterns`（覆盖 `HT\d{6,}` 等），`ws_memory.py` 内置默认兜底并在 `add`/`search`/`list` 时自动归一化（支持逗号分隔多 `scope` 如 `cut_tag,global`），提取公共 `sanitize_text()` 供 `ws_learn.py` 共用。
4. **补齐 `audit` 子命令**（或直接委托 `ws_learn.py audit`）。

### Step 2 · 新建 `.ws/bin/ws_learn.py` 与初始化目录
1. 新建 `.kb/recipes/`、`.kb/docs/methods/.staging/` 与 `.kb/.gitignore`（忽略 `.eal_usage.json` 及 `.eal_usage.json.lock`）。
2. 按第四章实现 `.ws/bin/ws_learn.py` 全部 6 个子命令（含 `fcntl.flock` + 原子写盘 + 只读 `fail-open`）。

### Step 2B · 前置改造 [ws_loop_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py) 写入任务级阻力轨迹（自包含解析，禁跨目录导 `_ws_ctx`）

> **【v1.2.1 施工标注 2026-12-11】本节已由并发卡 `scratch/202612/20261211_bio-agents-p0` 批次 1 #5 实现并落地（v2 两级熔断 + `loop_events.jsonl` 落任务卡 + Fast-Fail + `reset` 子命令）。EAL 不再修改 `ws_loop_guard.py`，仅消费其产物（`loop_events.jsonl` 任一行即阻力信号，`.executor_halted.json` 为强信号）；下述补丁描述保留作历史设计记录。**
- 实盘 `ws_loop_guard.py#L115` 目前仅写 `/data/tmp/ws_loop_state_<sid>.json`（只有 `consec_fail`/`script_edits`，无 `task_id` 与熔断标记）。
- 在 `.ws/bin/ws_loop_guard.py` 增加 **约 15 行自包含增量补丁**（注意：`_ws_ctx.py` 位于 `.codebuddy/hooks/` 而非 `.ws/bin/`，且多任务并发时仅取最近 mtime 易串台，因此必须按以下优先序在脚本内自包含解析当前任务目录；已移除全仓无 setter 的 `CODEBUDDY_TASK_DIR` 死引用，`CODEBUDDY_PROJECT_DIR` 为实盘 Hook 已注入的根目录环境变量）：
  1. 优先从本次 `tool_input` 反推目标任务目录：`Write`/`Edit` 事件读 `file_path`/`filePath`/`path`，`Bash` 事件亦尝试从 `command`/`cwd` 文本正则匹配 `projects/<年>/<批次>/<任务>` 或 `scratch/<月>/<任务>`；
  2. 兜底扫描工作区根目录（`CODEBUDDY_PROJECT_DIR` 或 `os.getcwd()`）下最新 `wip` `.meta.yaml`（多 `wip` 并存时与 `_ws_ctx.find_active_task()` 一致优先取含 `contract.yaml` 的任务）；
  - 每次 `alert` 触发时，`mkdir -p <task>/.ws_state` 并加 `fcntl.flock` 追加一行 JSONL 到 **`<task>/.ws_state/loop_events.jsonl`**（`{"ts","task_id","sid","kind":"consec_fail|script_edits","count"}`，严格 `fail-open`）。

### Step 3 · 改造 [ws_meta.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py)（修 `.staging/` 盲区与调整 `seal` 顺序）
1. **修复隐藏目录盲区**（[#L540-L549](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L540-L549)）：用 `os.walk(mem_dir)` 或显式加入 `.staging/*.yaml` 替换会漏扫隐藏目录的 `glob.glob(..., recursive=True)`。
2. **强制“先抽离 Recipe、再做 `memory_check` 判定”的执行顺序（消除时序冲突）**：
   - 必须**先**在 `lock_artifacts_readonly` 之后、`memory_check`（[#L533-L556](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L533-L556)）**之前** `fail-open` 执行：
     - `ws_learn.py extract --task-dir <task_dir>`
     - `ws_learn.py record-usage --task-dir <task_dir> --outcome pass`
   - 随后在 `memory_check` 中把规则升级为：**存在本任务关联 Memory（含 `.staging/`）或存在本任务刚抽离/关联的 `.kb/recipes/*.yaml` 即视为满足沉淀要求（不发 `memory_warning`）**；仅当任务存在阻力信号（`loop_events.jsonl` 命中 / 冷审打回 / `-v2`）时才仍要求必须有 `.staging/` 避坑草稿。

### Step 4 · 改造 [contract.yaml.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/contract.yaml.tmpl) 与 [ws_new_task.sh](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_task.sh)
1. `.ws/templates/contract.yaml.tmpl` 现行仅含 `skill_id: null`，在其下方**新增** `based_on_recipe: null` 与 `applied_memories: []`。
2. `ws_new_task.sh` 现行仅建 `scripts/` 与 `results/`（且参数为小写 `product`/`request`），须先执行 **`mkdir -p "$task_abs/.ws_state"`**，再 `fail-open` 调用 `ws_learn.py advise --product "${product:-global}" --query "$request" --out "$task_abs/.ws_state/eal_advice.md"`，并在终端打印简短命中条数。

### Step 5 · 接通上游感知与反例记账入口
1. **[.ws/templates/agents/bio-scout.md.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/agents/bio-scout.md.tmpl)**：要求优先用 `Read` 读取 `<task>/.ws_state/eal_advice.md`（若存在）及命中的 `.kb/recipes/` 配方卡，把最匹配配方与 Top-3 避坑点带入 `<=40` 行侦察简报。
2. **[.ws/templates/agents/bio-planner.md.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/agents/bio-planner.md.tmpl)**：若侦察简报存在参考 Recipe，基于其骨架与参数作增量改编，并在 `contract.yaml` 中如实登记 `based_on_recipe` 与 `applied_memories`。
3. **[.ws/prompts/stage_wip.md](file:///data/Agent/xufa/workspace/.ws/prompts/stage_wip.md)**：第 1 步除查 `matched_skills` 外，明确要求消化 `eal_advice.md` 与 `contract.yaml` 中锁定的历史避坑条目。
4. **[.codebuddy/hooks/session_context.py](file:///data/Agent/xufa/workspace/.codebuddy/hooks/session_context.py)**：实盘 [#L42](file:///data/Agent/xufa/workspace/.codebuddy/hooks/session_context.py#L42) 哨兵行仅有 `Inbox pending` 与 `Active WIP`，契约摘要位于 [#L48-L51](file:///data/Agent/xufa/workspace/.codebuddy/hooks/session_context.py#L48-L51)；因此应在 **#L79 之后**新增独立单行提醒 `$$ EAL Status $$ Memory staging: N | EAL promote-ready: M`（仅当 `N > 0` 或 `M > 0` 时拼入，双零时完全静默）。
5. **[.ws/templates/agents/bio-reviewer.md.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/agents/bio-reviewer.md.tmpl) 与 [.ws/prompts/stage_report.md](file:///data/Agent/xufa/workspace/.ws/prompts/stage_report.md)（补齐 `block_category` 生产端）**：
   > **【v1.2.1 施工标注 2026-12-11】本小节由 bio-agents-p0 批次 1 #3 承接（bio-reviewer.md.tmpl 双模式 + block_category，正文=蓝图 4.5）；EAL 不重复改模板，仅在 `EAL-G5` 校验渲染产物 `.codebuddy/agents/bio-reviewer.md` 与 `.ws/prompts/stage_report.md` 含 `block_category` 枚举约束。**

   - 更新 `bio-reviewer.md.tmpl` 第 14 行裁决 JSON Schema，新增必填字段 `"block_category": "none|recipe_premise_mismatch|method_failed|coding_bug|visual_issue|env_oom|other"`（明确 `pass` 时填 `"none"`，`block` 时必填对应归因，不得缺省，确保 EAL 负反馈链路不依赖外部蓝图是否先行落地即可独立生效）；
   - 更新 `stage_report.md` 第 8 行冷审收尾指令，补充含 `block_category` 的裁决 JSON 示例与主控传参提示（`verdict == "block"` 时确认 JSON 携带有效 `block_category` 后再执行 `ws_gate.py record-review`）。
6. **[ws_gate.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py)**：`ws_gate.py` 无需对外新增 `record-usage` 子命令，而是直接改造现有 `cmd_record_review()`（[#L469](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L469) 写入 `REVIEW_VERDICT.json` 后）：当 `payload["verdict"] == "block"` 时，读取 `verdict.get("block_category")`（与上一步 `bio-reviewer.md.tmpl` 及 [bio-six-agents-master-blueprint-20261211.md](file:///data/Agent/xufa/workspace/docs/bio-six-agents-master-blueprint-20261211.md) 4.5 节保持同一字段名与枚举），若缺失、为空、为 `"none"` 或非合法枚举则回退 `unknown`，再 `fail-open` 调用 `ws_learn.py record-usage --task-dir <dir> --outcome block --reason-code <cat>`（同时 `ws_loop_guard.py` 触发熔断时调用 `--outcome loop_trip`）。
7. 重新运行 `ws_agents_sync.py` 将更新后的 `bio-scout.md.tmpl`、`bio-planner.md.tmpl` 与 `bio-reviewer.md.tmpl` 渲染同步至 `.codebuddy/agents/*.md`。

### Step 6 · 规则对齐、路由器修补与旧进化原型归档
1. **先改 [REVIEW.md#L9,L35](file:///data/Agent/xufa/workspace/REVIEW.md#L9)**：移除第 9 行对 `ws_disco_distill.py` 的强绑要求，对齐 `contract.yaml` + EAL 闭环；将第 35 行双人人工审批改为真实单人 `ws_gate.py approve` + `bio-reviewer` 闭环（避免先删脚本导致 `REVIEW.md` 断链报错）。
2. **迁移有用检查至 [ws_kb.sh](file:///data/Agent/xufa/workspace/.ws/bin/ws_kb.sh)**：将 `ws_rrsi.py` 中唯一有实战价值的 `validate_harness2_tree`（静态断链核验）精简并入 `ws_kb.sh check` 的 `do_check` 流程。
3. **归档 5 个休眠原型**：把 `ws_rrsi.py`、`ws_rsiflow_diag.py`、`ws_disco_distill.py`、`ws_embodied_plan.py`、`ws_open_science_wal.py` 迁入 `.ws/archive/`，从 `README.md` 主表与 `.ws/TOOLS.md` 移出，补充登记 `ws_learn.py`；并全仓检索确认 `.ws/prompts/`、`.codebuddy/`、`REVIEW.md` 无残留引用指向旧路径。
4. **修复 [ws_env_skill_router.py#L38,L77](file:///data/Agent/xufa/workspace/.ws/bin/ws_env_skill_router.py#L38) 并重建 [SKILL_INDEX.yaml](file:///data/Agent/xufa/workspace/.kb/docs/methods/SKILL_INDEX.yaml)**：实盘查实 `ws_env_skill_router.py#L38` 目前写死 `fm["path"] = str(md_path)`（绝对路径），只手工改 YAML 下次 `build-index` 会立刻覆盖打回！必须改源码为 `str(md_path.relative_to(ws_root))`，同时在 `route_skills()`（`#L77`）显式跳过 `item.get("verified") is False` 的草稿条目，最后重跑 `build-index` 生成纯相对路径索引。

### Step 7 · 现有 `.staging/` 12 条积压经验集中清扫
- 改造完成后执行 `python3 .ws/bin/ws_learn.py audit`，逐一拍板处理现有 `.kb/memory/.staging/` 的 12 条历史沉淀（晋升优质条目、合并重复 `scope`、淘汰过时条目）。

---

## 六、内置一致性自检与验收门禁（`EAL-G1` ~ `EAL-G11`）

### 6.1 方案自检结论（零阻塞冲突）
- ✅ **只读代理权限适配**：通过 `ws_new_task.sh`（先 `mkdir -p .ws_state`）与主控预生成 `.ws_state/eal_advice.md`，让 `[Read, Grep, Glob]` 权限的 `bio-scout` 无需 Bash 即可获取建议；
- ✅ **两阶段 Skill 发布防误路由**：`promote-skill` 仅写 `.kb/docs/methods/.staging/`（`verified: false`），经人工 `publish-skill` 核验后才进 `SKILL_INDEX.yaml` / `ROUTER.yaml`；
- ✅ **存量历史任务冷启动清晰**：基于实盘 64 任务/0 标准冷审现状，确定 Forward-Only 向前生效 + 可选人工 `--seed-approved` 单任务点名种子；
- ✅ **阻力信号源实盘闭环**：Step 2B 让 `ws_loop_guard.py` 自包含解析任务路径并写入 `<task>/.ws_state/loop_events.jsonl`，彻底激活遇阻起草记忆；
- ✅ **时序、归因与路由三闭环**：`ws_meta.py seal` 先抽离后检 `memory_check`、`bio-reviewer.md.tmpl` 与 `stage_report.md` 产出 `block_category` → `ws_agents_sync.py` 渲染至 `.codebuddy/agents/bio-reviewer.md` → `ws_gate.py` 透传归因、`ws_env_skill_router.py` 源头输出相对路径。

### 6.2 验收测试门禁

| 门禁 | 验证内容 | 实测通过标准 |
|---|---|---|
| **`EAL-G1`** | `search`/`advise` 100% 纯只读 | 连续执行 3 次 `ws_memory.py search` 与 `ws_learn.py advise` 后，`git status -s .kb/memory .kb/recipes` 为**空**；`.kb/.eal_usage.json` 正常累计且被 Git 忽略。 |
| **`EAL-G2`** | `scope` 归一化与 `.staging/` 盲区修复 | 用 `--scope cut_tag` 可检索出旧 `scope: cuttag` 经验；新建测试任务只在 `.staging/` 放入 1 条 YAML，`ws_meta.py` 不再误报“无经验条目”。 |
| **`EAL-G3`** | 过关自动抽离与脱敏底线 | 满足 `ws_gate ok=true` + `bio-reviewer pass` 的 L2 任务运行 `extract`，`.kb/recipes/*.yaml` 存在且 **≤ 40 行**、绝对路径/批号/`HT` 合同号 **0 泄漏**；无阻任务不乱建 `.staging/`；带 `loop_events.jsonl` 熔断/`block`/`-v2` 信号任务自动生成 `.staging/` 草稿。 |
| **`EAL-G4`** | 开局建议预算与 `bio-scout` 消费 | `ws_learn.py advise` 输出 **≤ 25 行**；`ws_new_task.sh` 自动创建 `.ws_state/` 并写出 `eal_advice.md`，且 `bio-scout.md` 指令仅使用 `Read`。 |
| **`EAL-G5`** | 两阶段晋升 + `(task, outcome)` 去重 + 归因隔离 | L0 跳过；渲染产物 `.codebuddy/agents/bio-reviewer.md` 与 `.ws/prompts/stage_report.md` 均包含 `block_category` 枚举约束；连续 3 个 L1/L2 `pass` 任务触发 `promote_ready` → `promote-skill` 仅写 `.kb/docs/methods/.staging/`（`verified:false` 且 `SKILL_INDEX.yaml` 尚未出现）→ `publish-skill` 后才入正式索引（相对路径）；同任务先 `block(coding_bug)` 后 `pass` 均各自记录且**不扣减配方分**；`recipe_premise_mismatch` 累计 2 次触发 `needs_review` 并降权。 |
| **`EAL-G6`** | 归档与 `REVIEW.md` 对齐 | 5 个休眠原型移入 `.ws/archive/`；`ws_kb.sh check` 包含静态断链检查并退出 0；`REVIEW.md` 不再强制引用 `ws_disco_distill.py`；`SKILL_INDEX.yaml` 无绝对路径残留。 |
| **`EAL-G7`** | 会话哨兵与积压盘点 | `ws_learn.py audit` 可准确汇总记忆/技能两个 `.staging/`、`promote_ready` 与碎片 `scope`；待审 > 0 时 `session_context.py` 输出单行 `$$ EAL Status $$`，清空后恢复零噪声。 |
| **`EAL-G8`** | **端到端真实任务全流程闭环** | 在临时测试批次走通：`ws_new_task.sh` 建卡并产 `eal_advice.md` → 填 `contract.yaml`（`based_on_recipe`）→ 过 `ws_gate` + `bio-reviewer pass` → `ws_meta.py seal` 自动 `extract` + `record-usage` → 第二次建相似新卡 `advise` 立即命中该新 Recipe。 |
| **`EAL-G9`** | **只读文件系统 `fail-open`** | 复制 `.kb/` 至 `/data/tmp/eal_ro_test/.kb` 并对临时副本设只读（`chmod -R a-w`，严禁锁死生产 `.kb/.git`），运行 `ws_memory.py search` 与 `ws_learn.py advise --ws-root /data/tmp/eal_ro_test`，正常输出且**退出码 `0`**。 |
| **`EAL-G10`** | **`.eal_usage.json` 并发写锁压测** | 8 个并行进程同时向 `ws_learn.py record-usage` / `advise` 写统计，最终 `.kb/.eal_usage.json` 为合法完整 JSON 且累计总次数 **0 丢失**。 |
| **`EAL-G11`** | **归档后全仓零断链校验** | 迁出 5 个休眠脚本后，全仓 grep `REVIEW.md`、`.ws/`、`.codebuddy/` 均无指向 `.ws/bin/ws_rrsi.py`、`ws_disco_distill.py` 等失效调用，且 `ws_kb.sh check` 全绿退出 `0`。 |
