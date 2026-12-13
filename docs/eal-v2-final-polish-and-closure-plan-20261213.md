# EAL v2 复验最终修复与工程收官清单

- **复验基准**：
  - 主仓库 `workspace`：`792c57c`（`fix(eal-v2): remediate acceptance gaps GAP-01~GAP-07 from user audit`，叠于 `220fb1b` Fuse v3 修复与 `aa5ac0f` EAL v2 `R-01`~`R-18` 之上；另 `0c1af51` 已顺带收口 `ws_fuse.py` 的 `with open(...)`）
  - 知识库 `.kb`：`974abd2`（含 `cea3da2` 清理 `fx-gate` 夹具污染与 `974abd2` 将 5 条 `.staging` 记忆晋升为正式记忆）
- **复验时间**：2026-12-13
- **文档定位**：汇总本次复验新发现的 **1 个必修 Bug（`FIX-01`）**、**4 项工程卫生与收尾优化（`OPT-01` ~ `OPT-04`）**，以及**完整的 EAL 工程结构全景与收官验收指南**。

---

## 零、复验基线结论总览

### 0.1 实测命令结果

| 检查命令 | 实测结果 | 备注 |
|---|---|---|
| `python3 .ws/bin/ws_agents_sync.py --check` | `RC=0` (`agents config in sync`) | 通过 |
| `python3 .ws/bin/ws_config.py self-test` | `RC=0` (`self-test: ALL PASS`) | 通过 |
| `python3 -W default -m unittest discover -s .ws/tests -p 'test_eal*.py' -v` | `Ran 32 tests in 6.120s`, `OK`, `RC=0` | 0 条 `ResourceWarning`（原 15 用例扩充至 32 用例） |
| `python3 .ws/tests/test_harness_v36.py` | `PASS=81 FAIL=0`, `RC=0` | `.kb/recipes/` 与 `.kb/.eal_usage.json` 零 `fx-gate` 污染，`git -C .kb status -s` 干净 |
| `python3 -W default -m unittest discover -s .ws/tests -p 'test_fuse*.py' -v` | `Ran 10 tests in 6.619s`, `OK`, `RC=0` | 含 1 条 `ResourceWarning`（位于 `test_fuse_v3.py:185`，见 `OPT-01`） |
| `python3 .ws/bin/ws_learn.py audit` | `RC=0` | `memory_staging=[]`, `skill_drafts=[]`, `stale_memories_180d=[]`, `promote_ready=[]`, `needs_review=[]`, `scope_fragments=["data-report"]` |
| `python3 .ws/bin/ws_learn.py advise --product global --query "guard hook 拦截" --dry-run` | `RC=0` | 已不再推荐 `global-fx-gate`，命中 `global-fuse-v3-fix` 与 3 条 MEMEX |

### 0.2 上轮 `GAP-01` ~ `GAP-07` 验收判定

- **已完全通过（5 项）**：`GAP-01`（`approve --revoke` 解耦 `.contract_preapproved.json`）、`GAP-02`（夹具双保险隔离并清理 `.kb`）、`GAP-03`（`rehabilitate` 归档反例并恢复重晋升）、`GAP-05`（`resistance_memory_required/hint` 两态分离及 `audit` 口径复用）、`GAP-07`（补齐 `G13`~`G17` 共 17 个单测且 `test_eal.py` 零 `ResourceWarning`）。
- **核实为只读沙箱路径差异（无需改代码）**：`GAP-06`（宿主机 `/usr/local/bin/Rscript -> /opt/R/current/bin/Rscript` 与 `/data/softwares/anaconda3/bin/python3.8` 为宿主机真实路径、仅当前只读沙箱未挂载，维持 [`.ws/config.yaml`](file:///data/Agent/xufa/workspace/.ws/config.yaml) 现状）。
- **额外安全加固**：`792c57c` 在补测 `G15-d` 时主动捕获并修复了 [`ws_meta_guard.py#L252-L254`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L252-L254) 的 `>>` 追加重定向漏检缺陷（`(?:>\s*|>>\s*)` 修正为 `(?:>>\s*|>\s*)`）。
- **尚余 1 个细节 Bug（`PARTIAL`）**：`GAP-04` 中多词英文/连字符 `trigger` 的次级词元匹配因对已规范化字符串分词而失效（见下节 `FIX-01`）。

---

## 一、必修 Bug（P1 · 复验新发现）

### FIX-01：多词英文 / 连字符 `trigger` 的次级词元匹配失效（`GAP-04` 遗留细节）

#### 1. 问题位置
- [`ws_learn.py#L559-L566`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L559-L566)（`cmd_advise`）
- [`ws_memory.py#L642-L649`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L642-L649)（`search`）
- 相关基础函数：[`ws_memory.py#L150-L151`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L150-L151)（`normalize_trigger` 会抹掉 `[-_\s]+`）与 [`ws_memory.py#L165-L172`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L165-L172)（`tokenize_terms` 依赖 `[-_/]` 与空白拆出英文单词）。

#### 2. 当前代码（原样摘录）

[`ws_learn.py#L559-L566`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L559-L566)：
```python
559:             trigs = [_mem.normalize_trigger(t) for t in _mem.parse_triggers(item.get("trigger"))]
560:             qn = _mem.normalize_trigger(args.query)
561:             # GAP-04：精确命中权重不变；词元交集非空计次级命中 0.5（与 search 口径一致）
562:             hits = sum(1 for t in trigs if t and (t in qn or qn in t))
563:             if not hits:
564:                 q_tokens = set(_mem.tokenize_terms(args.query))
565:                 hits = sum(0.5 for t in trigs
566:                            if t and q_tokens & set(_mem.tokenize_terms(t)))
```

[`ws_memory.py#L642-L649`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L642-L649)：
```python
642:             triggers = [normalize_trigger(t) for t in parse_triggers(item.get("trigger"))]
643:             # GAP-04：精确命中（整句互包含）权重不变；词元交集非空计次级命中 0.5，
644:             # 兑现 R-10 tokenize_terms 的词面召回（短语/语序变体不再退化漏检）。
645:             trig_hits = sum(1 for t in triggers if t and (t in q_norm or q_norm in t))
646:             if not trig_hits:
647:                 q_tokens = set(tokenize_terms(args.query))
648:                 trig_hits = sum(0.5 for t in triggers
649:                                 if t and q_tokens & set(tokenize_terms(t)))
```

#### 3. 根因与实测复现
- `trigs` / `triggers` 在进入次级分词前已经被 `normalize_trigger(t)` 删除了所有空格、`-` 和 `_`：
  - `normalize_trigger("guard hook")` -> `"guardhook"` -> `tokenize_terms("guardhook")` -> `['guardhook']`
  - 与 `query = "hook check"` 的词元 `{'hook', 'check'}` 交集为 `set()`（实测 `on normalized: set()`，而 `on raw: {'hook'}`）。
- **影响**：中文 trigger 因为走 2-gram 不受空格影响，但**多词英文或带连字符/下划线的 trigger**（如 `"guard hook"`、`"promoter-heatmap"`）在乱序或局部单词查询下无法触发 `+0.5` 次级命中。

#### 4. 修复方案
1. 在 `ws_learn.py cmd_advise` 与 `ws_memory.py search` 中保留未去分隔符的原始 trigger 列表：
   - `raw_trigs = _mem.parse_triggers(item.get("trigger"))`（`ws_memory.py` 中为 `raw_triggers = parse_triggers(item.get("trigger"))`）
   - `trigs = [_mem.normalize_trigger(t) for t in raw_trigs]`（整句子串精确命中逻辑保持不变）
   - 在 `if not hits:` / `if not trig_hits:` 次级词元匹配分支中改为对 `raw_trigs` / `raw_triggers` 调用 `tokenize_terms(raw_t)`。
2. 在 [`test_eal.py`](file:///data/Agent/xufa/workspace/.ws/tests/test_eal.py) 增补回归单测：验证 `"guard hook"`、`"promoter-heatmap"` 等多词/连字符英文 trigger 对部分词/乱序 query（如 `"hook check"`、`"heatmap promoter"`）在 `ws_memory.py search` 与 `ws_learn.py advise` 中均可命中，并同时验证中文多词/顿号分隔 trigger 召回正常。

---

## 二、工程优化与收尾清理项（P2）

### OPT-01：收口全仓残留裸 `open()`（消除 `test_fuse_v3.py` 警告）

- **现状**：
  1. [`ws_fuse.py#L212-L216`](file:///data/Agent/xufa/workspace/.ws/bin/ws_fuse.py#L212-L216) 的裸 `open()` 已在 `0c1af51` 提交收口（工作区代码已干净）。
  2. 另外还有 3 处已观察到的裸 `open()` 未用上下文管理器包装：
     - [`ws_meta.py#L590`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L590)：`_halt_blob = open(_hf, encoding='utf-8', errors='ignore').read().lower()`
     - [`ws_meta.py#L613`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L613)：`eal_receipt = json.load(open(_rp, encoding='utf-8'))`
     - [`test_fuse_v3.py#L185`](file:///data/Agent/xufa/workspace/.ws/tests/test_fuse_v3.py#L185)：`lines = open(ev, encoding="utf-8").read().splitlines()`（在 `python3 -W default` 下已产生 1 条 `ResourceWarning: unclosed file`）。
- **建议修法**：将上述 3 处全部改为 `with open(...) as ...:`，与 `FIX-01` 合并提交，使 `test_eal*.py` 和 `test_fuse*.py` 在 `-W default` 下均达到 **0 条 `ResourceWarning`**。

### OPT-02：归一化 `.kb/memory/` 最后 1 处碎片 `scope`

- **现状**：`python3 .ws/bin/ws_learn.py audit` 唯一非空列表为 `scope_fragments: ["data-report"]`。
- **位置**：[`20261031-report-citation-keys.yaml#L3`](file:///data/Agent/xufa/workspace/.kb/memory/20261031-report-citation-keys.yaml#L3) 当前为 `scope: data-report`（[`ws_memory.py#L52`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L52) 与 [`config.example.yaml#L63`](file:///data/Agent/xufa/workspace/.ws/config.example.yaml#L63) 均已将其别名为 `"data-report": "report"`）。
- **建议修法**：将该文件第 3 行改为 `scope: report` 并提交 `.kb` 仓库，随后重跑 `python3 .ws/bin/ws_learn.py audit` 确认 5 项巡检指标全空 `[]`。

### OPT-03：施工收官后回调 `.ws/config.yaml` 临时单轮步数预算

- **现状**：[`.ws/config.yaml#L14-L15`](file:///data/Agent/xufa/workspace/.ws/config.yaml#L14-L15) 仍处于施工期临时配额：
  - `turn_max_tool_calls: 500`（注释：`施工期临时单轮预算（用户 2026-12-12 指定 500；施工完成后调回 40）`）
  - `turn_warn_tool_calls: 400`
- **模板默认**：[`.ws/config.example.yaml#L89-L90`](file:///data/Agent/xufa/workspace/.ws/config.example.yaml#L89-L90) 默认 `turn_max_tool_calls: 40`、`turn_warn_tool_calls: 30`。
- **建议修法**：全部改造与测试收官后，将 `turn_max_tool_calls` 与 `turn_warn_tool_calls` 调回 `40` / `30`（或删除这两行以直接继承默认）。

### OPT-04：整理工作区未追踪文档，收净 `git status`

- **现状**：主仓库当前有未追踪文档：
  - [`eal-v2-acceptance-gaps-and-fix-checklist-20261213.md`](file:///data/Agent/xufa/workspace/docs/eal-v2-acceptance-gaps-and-fix-checklist-20261213.md)
  - [`fuse-v3-acceptance-audit-and-fix-plan-20261213.md`](file:///data/Agent/xufa/workspace/docs/fuse-v3-acceptance-audit-and-fix-plan-20261213.md)
  - 以及本文档 [`eal-v2-final-polish-and-closure-plan-20261213.md`](file:///data/Agent/xufa/workspace/docs/eal-v2-final-polish-and-closure-plan-20261213.md)
- **建议修法**：修复完成并验收后，统一将这些过程/归档文档 `git add` 提交（或清理不再需要的草稿），确保工作区 `git status -s` 保持完全干净。

---

## 三、EAL 工程全景总览

### 3.1 核心脚本与测试套件职责表

| 组件 | 路径 | 核心职责（EAL 相关） |
|---|---|---|
| 经验学习引擎 | [`ws_learn.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py) | `extract`（Recipe 沉淀/复用去重与阻力草稿）、`advise`（Skill > Recipe > MEMEX 建议输出）、`record-usage`（复用与反例归因记账、`promote_ready` / `needs_review` 状态跃迁）、`rehabilitate`（平反归档反例）、`promote-skill` / `publish-skill`、`audit` |
| 记忆管理与检索 | [`ws_memory.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py) | `parse_triggers` / `tokenize_terms` / `jaccard_2gram`、`scope_aliases` 归一化、反具体化脱敏检查、`effective_hits` / `union_applied_tasks` 统一口径、`search` / `add` / `promote` / `audit` |
| 门禁与契约批准 | [`ws_gate.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py) | `check-contract`（含 `preapprove` 匹配与 `.contract_preapproved.json` 防篡改/幂等）、`approve --revoke`（独立作废人工与预授权凭据）、`check-review`（解包 `payload["raw"]`、无图放行、`VISUAL_UNVERIFIED:` 拦截、`block_category` 校验） |
| 任务封板引擎 | [`ws_meta.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py) | `seal_task` 自动调用 `ws_learn.py extract` + `record-usage`（含 `WS_SKIP_EAL_EXTRACT=1` 与 `commonpath` 夹具双保险隔离）、记录 `loop_trip`、产出 `resistance_memory_required` / `resistance_memory_hint` |
| 写保护守卫 | [`ws_meta_guard.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py) | 拦截直改 `.meta.yaml`、冻结期改写 `contract.yaml`、Agent 伪造 `.ws/preapprove.yaml` / `.ws/preapprove_usage.jsonl`（含 `>>` 追加重定向） |
| 熔断与派发 | [`ws_fuse.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_fuse.py), [`ws_hooks_dispatch.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py) | 单轮步数/连续失败/返工熔断归因（`loop_events.jsonl`、`.executor_halted.json`）供 `seal_task` 与 `record-usage` 消费 |
| 配置与 Agent 同步 | [`ws_config.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py), [`ws_agents_sync.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_agents_sync.py) | 统一配置读取与自检；同步审核/执行角色模板（含 `bio-reviewer` 裁决输出约束） |
| 测试套件 | [`test_eal.py`](file:///data/Agent/xufa/workspace/.ws/tests/test_eal.py), [`test_harness_v36.py`](file:///data/Agent/xufa/workspace/.ws/tests/test_harness_v36.py), [`test_fuse_v3.py`](file:///data/Agent/xufa/workspace/.ws/tests/test_fuse_v3.py) | EAL 核心 32 个隔离单测（`EALG1`~`G17`）、Harness 全量 81 项集成验收、Fuse v3 10 个单测 |

### 3.2 `.kb/` 知识资产与账本结构

- **记忆资产**：`.kb/memory/`（正式记忆 YAML，当前已纳入 `974abd2` 晋升的 5 条规则）与 `.kb/memory/.staging/`（待审草稿；`advise`/`search` 权重 `0.6`，`needs_refinement: true` 或 `eal-auto-draft` 不推荐）。
- **配方资产**：`.kb/recipes/`（任务方法骨架 YAML，如 [`global-fuse-v3-fix.yaml`](file:///data/Agent/xufa/workspace/.kb/recipes/global-fuse-v3-fix.yaml)）。
- **运行账本**：[`.kb/.eal_usage.json`](file:///data/Agent/xufa/workspace/.kb/.eal_usage.json)（统一记录 `memories` 的 `hits` / `applied_tasks` 与 `recipes` 的 `reused_tasks` / `counterexample_tasks` / `archived_counterexamples` / `status`）。
- **技能产出**：`.kb/docs/methods/.staging/<slug>/SKILL.md`（`promote-skill` 草案）-> `.kb/docs/methods/<slug>/SKILL.md`（`publish-skill` 发布正式技能，强制校验无日期前缀等命名规范）。

### 3.3 EAL 全生命周期闭环

```mermaid
flowchart LR
    A["任务启动: ws_learn advise"] --> B["契约准入: ws_gate check-contract / preapprove"]
    B --> C["执行与守卫: ws_meta_guard + ws_fuse + bio-reviewer"]
    C --> D{"ws_meta seal_task"}
    D -- "外部目录或 WS_SKIP_EAL_EXTRACT=1" --> S["跳过 EAL 沉淀 (防夹具污染)"]
    D -- "工作区内真实任务" --> E["ws_learn extract + record-usage"]
    E --> F["累计复用/反例账本 (.eal_usage.json)"]
    F -- "cx >= 2" --> NR["needs_review"]
    NR -- "rehabilitate (归档并清零 cx)" --> F
    F -- "reuse >= 3 且 cx < 2" --> PR["promote_ready"]
    PR -- "promote-skill -> publish-skill" --> SK["正式 Skill (.kb/docs/methods/)"]
```

### 3.4 EAL 相关文档索引（`docs/`）

| 时间 | 文档 | 用途 |
|---|---|---|
| 2026-12-11 | [`eal-self-learning-architecture-20261211.md`](file:///data/Agent/xufa/workspace/docs/eal-self-learning-architecture-20261211.md) | EAL v1 初始架构设计蓝图 |
| 2026-12-12 | [`eal-implementation-audit-and-fix-plan-20261212.md`](file:///data/Agent/xufa/workspace/docs/eal-implementation-audit-and-fix-plan-20261212.md) | EAL v1 实施复验问题汇总（已并入 v2.1） |
| 2026-12-12 | [`eal-v2-audit-remediation-and-upgrade-plan-20261212.md`](file:///data/Agent/xufa/workspace/docs/eal-v2-audit-remediation-and-upgrade-plan-20261212.md) | EAL v2.1 升级规划基准（`R-01` ~ `R-18`） |
| 2026-12-13 | [`eal-v2-acceptance-gaps-and-fix-checklist-20261213.md`](file:///data/Agent/xufa/workspace/docs/eal-v2-acceptance-gaps-and-fix-checklist-20261213.md) | 针对 `aa5ac0f` 的验收缺口清单（`GAP-01` ~ `GAP-07`，已在 `792c57c` 基本解决） |
| 2026-12-13 | [`eal-v2-final-polish-and-closure-plan-20261213.md`](file:///data/Agent/xufa/workspace/docs/eal-v2-final-polish-and-closure-plan-20261213.md) | **本文档**：针对 `792c57c` 复验的最终 Bug（`FIX-01`）、工程收尾优化（`OPT-01` ~ `OPT-04`）与收官指南 |

---

## 四、推荐执行顺序与最终收官验收命令

### 执行顺序
1. **`FIX-01`**：修改 `ws_learn.py` 与 `ws_memory.py` 中次级词元命中为使用未去分隔符的原始 trigger 列表，并在 `test_eal.py` 补充英文多词/连字符 trigger 回归测试。
2. **`OPT-01`**：把 `ws_meta.py#L590`、`ws_meta.py#L613`、`test_fuse_v3.py#L185` 的裸 `open()` 改为 `with open(...)`，连同 `FIX-01` 一起提交主仓库。
3. **`OPT-02`**：将 `.kb/memory/20261031-report-citation-keys.yaml` 第 3 行改为 `scope: report`，提交 `.kb`。
4. **`OPT-03` & `OPT-04`**：把 `.ws/config.yaml` 的 `turn_max_tool_calls` / `turn_warn_tool_calls` 回调至 `40` / `30`（本机配置不入 Git），整理提交 `docs/` 下过程与收官文档。

### 最终收官验证命令（应在宿主机或完整运行环境全部 `RC=0`）

```bash
python3 .ws/bin/ws_agents_sync.py --check
python3 .ws/bin/ws_config.py self-test
bash .ws/bin/ws_kb.sh check
python3 -W default -m unittest discover -s .ws/tests -p 'test_eal*.py' -v
python3 -W default -m unittest discover -s .ws/tests -p 'test_fuse*.py' -v
python3 .ws/tests/test_harness_v36.py
python3 .ws/bin/ws_learn.py audit
python3 .ws/bin/ws_learn.py advise --product global --query "hook check" --dry-run
git status -s
git -C .kb status -s
```

**收官通过标准**：
- 上述全部测试套件 `RC=0`，且 `-W default` 下 `test_eal*.py` 与 `test_fuse*.py` 均 **0 条 `ResourceWarning`**；
- `test_harness_v36.py` 保持 `PASS=81 FAIL=0`，且 `.kb/recipes/` 无测试夹具污染；
- `ws_learn.py audit` 的 5 项巡检集合全部为空 `[]`；
- `git status -s` 与 `git -C .kb status -s` 均干净。
