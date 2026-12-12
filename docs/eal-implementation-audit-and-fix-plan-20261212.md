# EAL 实施复查与修复方案（2026-12-12）

> **审计基准**：[eal-self-learning-architecture-20261211.md](file:///data/Agent/xufa/workspace/docs/eal-self-learning-architecture-20261211.md)（v1.2）  
> **审计范围**：`.ws/bin/`、`.ws/templates/`、`.ws/prompts/`、`.ws/config.example.yaml`、`.ws/preapprove.yaml`、`.ws/tests/`、`.codebuddy/`、`.kb/`、`.gitignore`  
> **审计方式**：源码逐行核查 + 只读实测（不改动现有代码与数据）

---

## 一、实测现状与总览

### 1.1 只读实测摘要

| 检查项 | 执行命令 / 对象 | 实测结果 | 暴露问题 |
|---|---|---|---|
| 知识库与静态断链检查 | `bash .ws/bin/ws_kb.sh check` | 退出 `0`（5 个文件通过） | 配置里的 `WS_PYTHON`/`WS_RSCRIPT` 路径在本机不存在，回落默认命令 |
| EAL 盘点 | `python3 .ws/bin/ws_learn.py audit` | 退出 `0`；`memory_staging=4`，`stale_memories_180d=["mem-20261031-003"]`，`scope_fragments=[]` | `mem-20261031-003` 实为 `scope: data-report`、`created: 2026-10-31`（仅 42 天），却出现**碎片漏报 + 陈旧误报**（`EAL-FIX-06`） |
| EAL 开局建议 | `python3 .ws/bin/ws_learn.py advise --product cut_tag --query "启动子热图 promoter heatmap" --dry-run` | 退出 `0`；推荐 `data-report-inhouse` + 3 条记忆（含 `.staging/` 的 `mem-p2-snap-rex-join`） | 漏掉 `mouse-peak-anno-promoter`，却推荐无 `product_codes` 技能与 `.staging/` 工程噪音记忆（`EAL-FIX-07`） |
| 智能体模板同步校验 | `python3 .ws/bin/ws_agents_sync.py --check` | 退出 `1`；`bio-planner.md`、`bio-reporter.md`、`bio-scout.md` 内容漂移 | `.codebuddy/agents/*.md` 存在未回写 `.tmpl` 的手工改动（`EAL-FIX-11`） |
| 配置层自检 | `python3 .ws/bin/ws_config.py self-test` | `ALL PASS` | `config.example.yaml` 与 `ws_config.DEFAULTS["harness"]` 存在 3 项键漂移（`EAL-FIX-11`） |
| Harness 回归测试 | `python3 .ws/tests/test_harness_v36.py` | `PASS=74 FAIL=6` | `R-04d`、`R-04e`、`G-10a2`、`G-11a`、`R-07a3`、`Step02i` 失败，且尚无 EAL 专属测试（`EAL-FIX-11`） |
| `.kb/recipes/` 存量 | `ls -la .kb/recipes/` | 仅 `.gitkeep`（0 条配方） | 除尚未封版新任务外，L1/locked_skill 免冷审任务在 `extract` 也被无条件拦截（`EAL-FIX-05`） |

### 1.2 问题总览速查表（共 13 项：P0 × 5 / P1 × 5 / P2 × 3）

| 编号 | 级别 | 核心位置 | 问题摘要 | 修复批次 |
|---|---|---|---|---|
| `EAL-FIX-01` | 🔴 **P0** | [ws_gate.py#L514-L536](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L514-L536) | `check_review()` 读错 `REVIEW_VERDICT.json` 嵌套层级（`payload["raw"]`），且无图任务仍强要求 `visual_assets_checked` 非空，导致所有 L2 冷审必死锁 | Batch 1 |
| `EAL-FIX-02` | 🔴 **P0** | [ws_gate.py#L280-L286](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L280-L286) | `check_contract()` 命中 `preapprove_ref` 后直接 `return`，整段跳过 `expected_outputs` 非空校验 | Batch 1 |
| `EAL-FIX-03` | 🔴 **P0** | [ws_meta_guard.py#L147-L260](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L147-L260)、[ws_gate.py#L561-L579](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L561-L579)、[.gitignore](file:///data/Agent/xufa/workspace/.gitignore) | `.ws/preapprove.yaml` 缺 PreToolUse 写拦截；`.contract_preapproved.json` 未加入契约冻结与 `--revoke` 解锁；`.ws/preapprove_usage.jsonl` 未入 `.gitignore` | Batch 1 |
| `EAL-FIX-04` | 🔴 **P0** | [ws_meta.py#L545-L552](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L545-L552) | `seal` 对任意 `loop_events.jsonl`/`.executor_halted.json` 一律记 `loop_trip --reason-code method_failed`，导致 OOM/拼写返工/步数上限误杀优质配方 | Batch 1 |
| `EAL-FIX-05` | 🔴 **P0** | [ws_learn.py#L322-L330](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L322-L330) | `extract` 无条件校验 `REVIEW_VERDICT.json == "pass"`，与 `ws_gate.py` 跳过 `engineering`/`locked_skill` 冷审的规则冲突，导致 L1 与锁定技能无法沉淀 Recipe | Batch 1 |
| `EAL-FIX-06` | 🟠 **P1** | [ws_learn.py#L703-L728](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L703-L728) | `audit` 先把 `scope` 映射归一再与别名表求交集（碎片恒漏报），且缺 `created_epoch` 的老记忆回退成 `0` 误报为 180 天陈旧 | Batch 2 |
| `EAL-FIX-07` | 🟠 **P1** | [ws_learn.py#L367-L455](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L367-L455)、[ws_memory.py#L45-L48,#L523](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L45-L48)、[config.example.yaml#L49-L53](file:///data/Agent/xufa/workspace/.ws/config.example.yaml#L49-L53) | `advise` 四重召回缺陷：`scope_aliases` 漏覆盖 `CUT&Tag`/`ATAC-seq`/`ChIP-seq` 且空 `product_codes` 盲推；标量 `trigger` 逐字遍历；`_tokenize` 丢弃全部中文；Recipe 无门槛且 `.staging` 占位草稿同权污染 | Batch 2 |
| `EAL-FIX-08` | 🟠 **P1** | [ws_learn.py#L244-L279,#L604-L643](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L244-L279) | `key_parameters`/`slug`/`keywords` 脱敏漏口、多 `product` 文件名含逗号；`promote-skill` 写入带 `YYYYMMDD_` 日期的 `reused_tasks` 导致 `publish-skill` 日期正则自锁；关联记忆盲取全局前 5 | Batch 2 |
| `EAL-FIX-09` | 🟠 **P1** | [ws_learn.py#L212-L229](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L212-L229)、[ws_meta.py#L573-L588,#L616-L619](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L573-L588) | 自动起草草稿写入 `task: eal-auto-draft`（不含 `tid`），`seal` 搜不到 `tid` 且未把 `memory_draft` 计入阻力自检而恒误报；`os.walk` 未排除 `.superseded/` | Batch 2 |
| `EAL-FIX-10` | 🟠 **P1** | [ws_memory.py#L227,#L299-L348,#L530-L570](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L227) | `ws_memory.py` 缺 `audit` 子命令（`session_context.py` 提示命令会报错）；只读 `search`/`list` 强行 `mkdir` 违背 `EAL-G9`；`search` 截断 Top-5 前即写账本且与 `audit` 的 `hits` / `applied_tasks` 口径分裂 | Batch 2 |
| `EAL-FIX-11` | 🟡 **P2** | [test_harness_v36.py](file:///data/Agent/xufa/workspace/.ws/tests/test_harness_v36.py)、[ws_config.py#L63-L73](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py#L63-L73)、`.codebuddy/agents/*.md` | `test_harness_v36.py` 存在 6 项 `FAIL`（agent 模板漂移、`DEFAULTS["harness"]` 缺 3 键、v2 熔断跨用例污染）；缺少 EAL 专属回归测试 `test_eal.py` | Batch 3 |
| `EAL-FIX-12` | 🟡 **P2** | [ws_loop_guard.py#L182-L230](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L182-L230) | `_infer_task_dir` 缺“最新 `wip` `.meta.yaml`”兜底扫描，无路径 Bash 命令熔断会静默丢弃 `loop_events.jsonl`；`_write_event` 缺 `fcntl.flock` | Batch 3 |
| `EAL-FIX-13` | 🟡 **P2** | [ws_learn.py#L270,#L523-L526](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L270)、[ws_new_task.sh#L112,#L145](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_task.sh#L112)、`.kb/memory/` | `record-usage` 超过 3 次仍重复播报 `promote_ready`；`extract` 未合并 `run_manifest.json` 产物类型；`ws_new_task.sh` 缺 `-r` 时拿 `TODO` 检索；`ws_learn.py` 缺 `+x`；休眠 `m1`/`m2` 未迁入归档 | Batch 3 |

---

## 二、P0 级缺陷详述与修复方案（阻断主链 / 安全越权）

### `EAL-FIX-01` · `ws_gate.py` `check_review()` 读错 JSON 嵌套层级 + 无图任务误拒

- **缺陷定位**：
  - [ws_gate.py#L807-L814](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L807-L814) 中 `cmd_record_review()` 将 `bio-reviewer` 输出的裁决对象嵌套保存在 `payload["raw"]` 内（顶层仅存 `verdict`、`round`、`scripts_sha256`、`recorded_at`、`raw`）。
  - 但 [ws_gate.py#L514-L536](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L514-L536) 的 `check_review()` 直接在 `REVIEW_VERDICT.json` 顶层读取 `verdict.get("scientific_critique")`、`verdict.get("block_category")`、`verdict.get("visual_assets_checked")`——顶层根本不存在这 3 个键，导致**所有 L2 `bioinfo + exploratory` 任务在 `ws_gate.py` 终检时必定卡死**（报错 `scientific_critique 缺失或全空`）。
  - 边界缺陷：第 522 行无条件要求 `visual_assets_checked` 为非空列表，导致纯表格、无任何 `.png`/`.jpg`/`.jpeg` 交付图的生信任务即使冷审通过也会被拦截。
  - 注记：`cmd_record_review()` 自身（#L819）直接读取入参 `verdict.get("block_category")`，该处无嵌套错位，无需改动取键层级。
- **修复方案**（[ws_gate.py#L509-L539](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L509-L539)）：
  1. 提取冷审原始载荷：`raw = verdict.get("raw") if isinstance(verdict.get("raw"), dict) else verdict`（兼容历史扁平格式与新嵌套格式）。
  2. `scientific_critique` 从 `raw.get("scientific_critique")` 读取，校验逻辑兼容非空字符串与非空列表（`alternative_explanations` 等列表字段存在有效内容也算非空）。
  3. `block_category` 从 `raw.get("block_category")` 读取，校验其必须属于合法枚举 `("none", "recipe_premise_mismatch", "method_failed", "coding_bug", "visual_issue", "env_oom", "other")`。
  4. `visual_assets_checked` 从 `raw.get("visual_assets_checked")` 读取；先统计 `results/` 下的图像文件 `imgs`：
     - 若 `imgs` 非空，强制要求 `isinstance(checked, list) and len(checked) > 0` 且全量覆盖 `imgs`；
     - 若 `imgs` 为空（纯数值/表格任务），允许 `visual_assets_checked` 为空列表 `[]`（但类型仍须为 `list`）。

### `EAL-FIX-02` · `ws_gate.py` `check_contract()` 预授权分支提前 `return`，绕过产物校验

- **缺陷定位**：[ws_gate.py#L280-L286](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L280-L286) 在 `contract.get("approved") is not True` 且配置了 `preapprove_ref` 时直接 `return _check_preapprove(...)`，导致第 299–319 行的 `expected_outputs` 存在性、非空与 `.skip.txt` 校验被整段跳过。
- **修复方案**（[ws_gate.py#L280-L319](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L280-L319)）：
  1. 当 `contract.get("approved") is not True` 时：
     - 若 `ref` 非空，调用 `ok, msg = _check_preapprove(task_dir, contract, cpath, ref, st)`；若 `not ok`，立即 `return False, msg`；若 `ok`，记录 `auth_msg = msg` 并**继续向下执行** `expected_outputs` 检查，不提前 `return`。
     - 若 `ref` 为空，保持原拒绝提示直接 `return False, ...`。
  2. 通过 `expected_outputs` 检查后统一返回 `True, "%s；%d 个预期产物就绪" % (auth_msg, len(outs))`。

### `EAL-FIX-03` · `.ws/preapprove.yaml` 缺 PreToolUse 写拦截 + 预授权契约冻结与 `--revoke` 闭环

- **缺陷定位**：
  1. [preapprove.yaml#L2](file:///data/Agent/xufa/workspace/.ws/preapprove.yaml#L2) 声明“Agent 禁改本文件”，但 [ws_meta_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py) 与 [ws_guard_hook.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_guard_hook.py) 均未对该路径设防，Agent 可通过 `Write`/`Edit` 或 `Bash` 重定向直接改写台账给自己放行。
  2. [ws_meta_guard.py#L155](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L155) 仅检查 `.ws_state/.contract_approved.json`，未检查预授权产生的 `.ws_state/.contract_preapproved.json`，导致预授权任务跑完后契约仍可被中途改写。
  3. 与之配对的 `ws_gate.py approve --revoke`（[#L561-L579](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L561-L579)）目前也只删除 `.contract_approved.json`，若加上 `.contract_preapproved.json` 冻结而不同步扩展 `--revoke`，预授权任务需要修订契约时将无法合法解冻。
  4. [ws_gate.py#L168,L191](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L168) 会在运行期写入 `.ws/preapprove_usage.jsonl`，但根 [.gitignore](file:///data/Agent/xufa/workspace/.gitignore) 未忽略该文件，会持续产生 Git 脏状态。
- **修复方案**：
  1. **保护 `.ws/preapprove.yaml`**：在 `ws_meta_guard.py` 中新增 `PREAPPROVE_RE = re.compile(r"(?<![\w.])preapprove\.yaml", re.I)`：
     - `check_write_tool()`：若目标文件位于工作区 `.ws/preapprove.yaml`（`rel == ".ws/preapprove.yaml"`），直接拦截并提示仅用户可在终端用 `ws_gate.py preapprove add/remove` 维护；
     - `_write_targets()`、`check_bash()` 与 `python -c` 检查：纳入 `PREAPPROVE_RE`，拦截任何通过 Shell 重定向/`sed -i`/`tee`/`truncate`/`perl -i`/`dd` 或内联 Python 写入 `.ws/preapprove.yaml` 的行为（白名单仅放行首命令为 `ws_gate.py preapprove ...` 且该命令自身有 `_refuse_non_interactive()` TTY+会话双守卫，安全闭环）。
  2. **同步冻结与解冻 `.contract_preapproved.json`**：
     - `ws_meta_guard.py#L155` 同时检查 `.ws_state/.contract_approved.json` 与 `.ws_state/.contract_preapproved.json`，任一存在即冻结 `contract.yaml`；
     - `ws_gate.py cmd_approve --revoke`（`#L561-L579`）在存在 `.contract_approved.json` **或** `.contract_preapproved.json` 时均可作废凭据并将 `approved` 翻回 `false`。
  3. **忽略运行期台账**：在根 [.gitignore](file:///data/Agent/xufa/workspace/.gitignore) 追加 `.ws/preapprove_usage.jsonl`。

### `EAL-FIX-04` · `ws_meta.py seal` 无条件把所有熔断记为 `method_failed` 反例

- **缺陷定位**：[ws_meta.py#L545-L552](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L545-L552) 在 `seal` 阶段只要检测到 `.ws_state/loop_events.jsonl` 或 `.ws_state/.executor_halted.json`，就无条件执行 `ws_learn.py record-usage --outcome loop_trip --reason-code method_failed`。
  - 这与 EAL 规格书第 2.3 节“归因隔离防误伤”直接冲突：脚本语法拼写返工（`script_edits >= 4`）、内存/磁盘环境意外（`fast_fail` / `rc=137` / `out of memory`）、50 步预算触顶（`tool_calls >= 50`）在修复并最终通过验证后，都会给 `based_on_recipe` 扣 1 次 `counterexample_count`，累计 2 次即把优质配方打成 `needs_review`（`score -= 1000`）。
- **修复方案**（[ws_meta.py#L545-L552](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L545-L552)）：
  1. `seal` 时读取 `.ws_state/.executor_halted.json` 与 `.ws_state/loop_events.jsonl`：
     - 若命中 `fast_fail`（含 `rc=137`/`124`/`139` 或 OOM / 磁盘满关键字），记 `--reason-code env_oom`；
     - 其余情况（`consec_fail`、`script_edits`、`error_fingerprint`、`tool_calls`）统一记 `--reason-code unknown`。
  2. 按 `ws_learn.py` 规则，`env_oom` 与 `unknown` 均计入 `non_recipe_incidents` 保留阻力留痕，**不扣减 `counterexample_count`**；配方本身的 `recipe_premise_mismatch` / `method_failed` 扣分严格留给 `bio-reviewer` 冷审的 `block_category` 或人工显式执行 `record-usage`。

### `EAL-FIX-05` · `ws_learn.py extract` 无条件强校验 `REVIEW_VERDICT.json`，阻断 L1 与 `locked_skill` 沉淀

- **缺陷定位**：
  - [ws_gate.py#L490-L494](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L490-L494) 规定：`engineering`（L1）与 `locked_skill` 任务合法跳过 `review_check`，不生成 `REVIEW_VERDICT.json`。
  - 但 [ws_learn.py#L322-L330](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L322-L330) 的 `cmd_extract()` 无条件要求 `REVIEW_VERDICT.json` 必须存在且 `verdict == "pass"`，否则直接跳过，导致所有 L1 工程任务和 `locked_skill` 生信任务永远抽不出 Recipe（规格书 2.2 节明确约定 **L1 与 L2** 任务过关皆可抽离 Recipe）。
- **修复方案**（[ws_learn.py#L322-L331](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L322-L331)）：
  1. 默认均要求 `gate_receipt.get("ok") is True`（`--seed-approved` 时豁免）。
  2. 读取 `profile = str(contract.get("profile") or "bioinfo")` 与 `mode = str(contract.get("mode") or "exploratory")`：
     - 仅当 `profile == "bioinfo" and mode == "exploratory"` 时，强制要求 `REVIEW_VERDICT.json` 存在且 `str(rv.get("verdict")) == "pass"`；
     - 对 `engineering`（L1）或 `locked_skill` 任务，`REVIEW_VERDICT.json` 为可选；若文件存在则额外要求 `str(rv.get("verdict")) != "block"`，不存在则允许正常抽离 Recipe。

---

## 三、P1 级缺陷详述与修复方案（检索失效 / 脱敏漏口 / 统计分裂）

### `EAL-FIX-06` · `ws_learn.py audit` 的 `scope_fragments` 漏报与 `stale_memories` 误报

- **实盘复现证据**：
  - [20261031-report-citation-keys.yaml](file:///data/Agent/xufa/workspace/.kb/memory/20261031-report-citation-keys.yaml) 实盘字段为 `scope: data-report`、`created: 2026-10-31`、`hits: 0`。
  - 运行 `ws_learn.py audit` 输出：`scope_fragments: []`（漏报 `data-report`），`stale_memories_180d: ["mem-20261031-003"]`（仅 42 天前却误报超 180 天）。
- **根因定位**（[ws_learn.py#L703,#L709-L711,#L727-L728](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L703)）：
  1. 第 703 行先调用 `_mem.scope_set(...)` 把 `data-report` 映射成 `report`，第 728 行再拿映射后的集合与 `alias_keys` 求交集，导致碎片永远查不到。
  2. 第 710 行 `float(item.get("created_epoch") or 0) < stale_cut`：老格式 YAML 只有 `created: YYYY-MM-DD` 而无 `created_epoch`，被当成 `0`（1970-01-01）。
- **修复方案**：
  1. `scopes_seen` 改为直接按 `,` 切分原始 `item.get("scope", "")` 并 `.strip().lower()`，**不经过 `_mem.scope_set()`**，确保 `alias_keys & scopes_seen` 能精确报出 `data-report` 等碎片条目。
  2. 新增 `_created_epoch(item, fpath)`：依次读取 `created_epoch`（>0）→ 解析 `created_at` / `created`（ISO 8601 或 `YYYY-MM-DD` 转 UTC 时间戳）→ 兜底取 `fpath.stat().st_mtime`。

### `EAL-FIX-07` · `ws_learn.py advise` 四重召回缺陷（别名、标量 `trigger`、中文分词、阈值与降噪）

- **实盘复现证据**：
  - 运行 `ws_learn.py advise --product cut_tag --query "启动子热图 promoter heatmap" --dry-run`，[SKILL_INDEX.yaml#L54-L78](file:///data/Agent/xufa/workspace/.kb/docs/methods/SKILL_INDEX.yaml#L54-L78) 中明明有带 `CUT&Tag` 与 `promoter` 标签的 `mouse-peak-anno-promoter`，却完全未命中；反而推出了与查询无关、无 `product_codes` 的 `data-report-inhouse`，以及 `.staging/` 中关于 Python 正则的工程记忆 `mem-p2-snap-rex-join`。
- **四项根因与修复方案**：
  1. **`scope_aliases` 缺失测序产品官方写法 + 空 `product_codes` 盲推**：
     - 同步更新 [config.example.yaml#L49-L53](file:///data/Agent/xufa/workspace/.ws/config.example.yaml#L49-L53)、[ws_config.py#L51-L52](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py#L51-L52) 与 [ws_memory.py#L45-L48](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L45-L48)，补充：
       `cut&tag: cut_tag`、`atac-seq: atac`、`atacseq: atac`、`chip-seq: chip_seq`、`chipseq: chip_seq`、`chip: chip_seq`、`rna-seq: rnaseq`、`sc-atac: scatac`。
     - 在 `ws_learn.py cmd_advise()`（#L384-L394）中，Skill 候选不能只过滤 `product_codes` 后直接按文件序取前 2，须用与 `ws_env_skill_router.py` 同源的 token 交集打分排序；无 `product_codes` 的通用 Skill（如 `data-report-inhouse`）**仅当 query/tags 词面命中 `overlap > 0` 时才允许推荐**。
  2. **老 YAML 标量 `trigger` 被逐字拆解 + 空 query 恒命中**：
     - [20261031-batch-ascii.yaml](file:///data/Agent/xufa/workspace/.kb/memory/20261031-batch-ascii.yaml) 等 3 条旧正式记忆的 `trigger` 是字符串而非 list；[ws_learn.py#L440](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L440) 与 [ws_memory.py#L523](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L523) 直接 `for x in item.get("trigger")` 会把字符串拆成单个汉字逐字匹配。
     - 修复：在 `ws_memory.py` 暴露公共 `parse_triggers(raw)`（若为 `str` 按 `[;；,，\n]` 切分，若为 `list` 逐项转字符串），`ws_learn.py` 与 `ws_memory.py` 共用；且仅当 `qn` 非空且 `len(t) >= 2` 时计算 `t in qn or qn in t`（避免单字或空串误命中）。
  3. **`_tokenize()` 丢弃全部中文**：
     - [ws_learn.py#L254,#L368](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L254) 的 `re.findall(r"[a-z0-9]{2,}", ...)` 完全忽略中文，导致中文需求与 Recipe `keywords`/`task_pattern` 匹配度归零。
     - 修复：复用 [ws_env_skill_router.py#L70-L74](file:///data/Agent/xufa/workspace/.ws/bin/ws_env_skill_router.py#L70-L74) 的“英文/数字词 + 中文 2-gram”分词逻辑，同时覆盖 `advise` 与 `_build_recipe` 的 `keywords` 提取。
  4. **Recipe 缺相关性门槛 & `.staging/` 未降权过滤 + 多次加锁写盘**：
     - 在 `cmd_advise()` 中：Recipe 仅当 `pm > 0 or len(prod_tokens & kw) > 0` 且 `score > 0` 时才作为正面基线推荐；`status == "needs_review"` 的配方不再作为正面推荐基线（若同 `product` 命中 `needs_review` 配方，可在提示末加一行避雷警告 `⚠️ Skip needs_review recipe ...`）。
     - MEMEX 打分：对 `is_stg`（`.staging/` 条目）乘以 `0.6` 权重（与 `ws_memory.py search#L528` 对齐）；跳过 `item.get("needs_refinement") is True`（或兼容旧草稿 `item.get("task") == "eal-auto-draft"`）的未润色占位草稿，避免把 `"Auto-drafted resistance lesson..."` 模板文本注入新任务 `prohibitions`。
     - 将循环内多次 `bump_hits()` 合并为单次 `ledger_update()`，减少锁竞争与文件读写次数。

### `EAL-FIX-08` · `ws_learn.py` 脱敏漏口 + `promote-skill`/`publish-skill` 自锁 + 关联记忆盲取

- **缺陷定位**：
  1. [ws_learn.py#L244,#L250-L251,#L276-L279](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L244)：`_build_recipe()` 未对 `key_parameters` 字典的值、`slug`、`keywords` 执行 `sanitize_text()`，也未对最终 Recipe YAML 全文做兜底泄漏检查；且多 `product` 时 `recipe_id` 会出现逗号（如 `atac,rnaseq-slug.yaml`）。
  2. [ws_learn.py#L604-L606](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L604-L606) vs [#L640-L643](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L640-L643)：`cmd_promote_skill()` 把含 `YYYYMMDD_` 日期前缀的完整 `reused_tasks` 列表写入 `SKILL.md` 草稿；而 `cmd_publish_skill()` 会调用 `_mem.sanitize_text()` 校验（含 `\b202\d[-_]?\d{2}[-_]?\d{2}\b` 日期正则），**必然触发 `publish blocked: leakage detected` 自锁**。
  3. [ws_learn.py#L617-L618](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L617-L618)：`cmd_promote_skill()` 写入 `## 关联避坑记忆` 时直接取 `[k for k, v in ledger["memories"].items()][:5]`，把完全无关的全局前 5 条记忆写进专业技能。
- **修复方案**：
  1. `_build_recipe()`：对 `recipe_id` 中的多 `product` 用 `_` 拼接替代 `,`；新增 `_sanitize_value(v)` 对 `key_parameters`（标量/列表/嵌套字典）及 `keywords` 脱敏；对最终 `dump_simple_yaml(recipe)` 全文执行一次 `_mem.sanitize_text()` 兜底净化，确保 0 泄漏。
  2. `cmd_promote_skill()`：草稿中不写完整含日期的 `reused_tasks` ID，改写为 `reused_pass_count` 与脱敏年月引用（如 `redacted_202612` 等）；并在生成前对整份 `skill_text` 做 `sanitize_text()` 校验，确保能直接通过 `publish-skill`。
  3. `cmd_promote_skill()` 关联记忆筛选：遍历 `.kb/memory/` 有效条目 + `.eal_usage.json`，仅纳入 **`applied_tasks` 与 `reused_tasks` 有交集** 或 **与 Recipe 同 `product` 且 `hits > 0`** 的 Top-5 记忆。

### `EAL-FIX-09` · `ws_meta.py seal` 阻力记忆自检与 `extract` 自动起草脱节

- **缺陷定位**：
  1. [ws_learn.py#L216,L221](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L216) 自动起草的 `.staging/` 记忆写的是 `task: "eal-auto-draft"`，正文也不含真实 `tid`。
  2. [ws_meta.py#L573-L588,#L616-L619](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L573-L588) 随后检查 `mem_via_yaml` 时在 `.kb/memory/`（包括未过滤的 `.superseded/`！）全文搜索 `tid`，既可能被 `.superseded/` 里的已删条目骗过，又必然搜不到刚才 `extract` 自动起草的 `memory_draft`，且第 616 行未将 `eal_receipt.get('memory_draft')` 纳入判断，导致**存在阻力信号的合法任务仍恒报 `resistance_memory_required`**。
- **修复方案**：
  1. `ws_learn.py` `_draft_resistance_memory()`：增加 `task_id` 参数写入 `task` 与 `applied_tasks`（`task_id` 仅作结构化溯源键，与 `ws_memory.py add --task` 口径完全一致；`content`/`trigger` 仍严格脱敏）；同时在自动草稿 YAML 中写入 `"needs_refinement": True`（人工执行 `ws_memory.py update` 或 `promote` 后自动置为 `False`），既让 `seal` 精准溯源到本任务草稿，又配合 `EAL-FIX-07` 避免未润色占位条进入 `advise`。
  2. `ws_meta.py seal`：第 573 行遍历时显式排除已归档目录 `_dirs[:] = [d for d in _dirs if d != '.superseded']`；第 616 行改为 `has_resistance_mem = mem_via_yaml or bool(eal_receipt and eal_receipt.get('memory_draft'))`，若 `not has_resistance_mem and not no_memory` 才报 `resistance_memory_required`。

### `EAL-FIX-10` · `ws_memory.py` 缺 `audit` 子命令、只读 `mkdir` 违背 `EAL-G9`、统计口径分裂

- **缺陷定位**：
  1. [session_context.py#L93](file:///data/Agent/xufa/workspace/.codebuddy/hooks/session_context.py#L93) 提示用户运行 `ws_memory.py promote/audit`，且规格书 Step 1.4 要求 `ws_memory.py` 补齐 `audit` 子命令，但实盘 [ws_memory.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py) 未注册 `audit`。
  2. [ws_memory.py#L227,#L346-L348](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L227) 在 `main()` 与 `load_all_memories()` 中无条件调用 `mkdir(parents=True, exist_ok=True)`——当对无 `.staging`/`.superseded` 的只读 `.kb/` 副本执行 `ws_memory.py search`（`EAL-G9` 场景）时，在真正只读且缺子目录情况下会直接抛 `PermissionError` 崩溃。
  3. [ws_memory.py#L530-L570](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L530-L570)：① `search` 在截断 `results[:5]` **之前**就对所有 `score > 0.20` 的条目逐个调用 `record_usage_stats`（未入选 Top-5 也被记命中且重复拿锁）；② `hits` 展示写成 `rec.get("hits", legacy_hits)`（账本首次记录 `1` 后反而丢弃旧 YAML 里的历史 `legacy_hits`，与 `ws_learn.py audit#L709` 的相加口径不一致）；③ `applied_tasks_count` 只读 YAML，忽略了账本中的 `applied_tasks`。
- **修复方案**：
  1. 在 `ws_memory.py` 注册 `audit` 子命令（`--ws-root`、`--stale-days`），内部直接委托 `ws_learn.py audit` 执行。
  2. 将 `mkdir` 移入写子命令分支（`add`/`update`/`delete`/`promote`），`search`/`list` 与 `load_all_memories()` 在目录不存在时直接返回空集合，绝不在只读命令中创建目录（100% 满足 `EAL-G9`）。
  3. `search` 先排序并截断 `results[:5]`，再对 Top-5 条目更新统计；`hits` 统一为 `int(legacy_hits) + int(rec.get("hits") or 0)`；`applied_tasks_count` 统计 `set(yaml_tasks) | set(rec.get("applied_tasks") or [])` 的基数（排除 `"eal-auto-draft"` 占位）。

---

## 四、P2 级缺陷、回归失败与工程优化

### `EAL-FIX-11` · 修复 `test_harness_v36.py` 的 6 项 `FAIL` 并补齐 `test_eal.py`

实测 `python3 .ws/tests/test_harness_v36.py` 出现 `PASS=74 FAIL=6`，须连同 EAL 自动化验收测试一并闭环：

1. **`G-11a` & `R-07a3`（agent 模板漂移）**：
   - 根因：[.codebuddy/agents/bio-planner.md](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-planner.md)、[bio-reporter.md](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reporter.md)、[bio-scout.md](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-scout.md) 存在未同步的手工文本微调（例如 `把需求拆解+转化`、`贯穿始终NGS`、`准确专业`、`专有文件格式`）。
   - 修法：将这 3 处有价值的微调合并回 [.ws/templates/agents/](file:///data/Agent/xufa/workspace/.ws/templates/agents) 对应 `.tmpl` 源文件（或回退不要的改动），重新运行 `python3 .ws/bin/ws_agents_sync.py`，确保 `ws_agents_sync.py --check` 返回 `0`。
2. **`Step02i`（配置默认漂移）**：
   - 根因：[config.example.yaml#L78-L80](file:///data/Agent/xufa/workspace/.ws/config.example.yaml#L78-L80) 新增了 `executor_max_tool_calls: 50`、`executor_warn_tool_calls: 40`、`pretool_max_consecutive_blocks: 3`，但 [ws_config.py#L63-L73](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py#L63-L73) 的 `DEFAULTS["harness"]` 漏同步这 3 个键。
   - 修法：在 `ws_config.py DEFAULTS["harness"]` 补齐上述 3 个键（与 `config.example.yaml` 保持同值）。
3. **`G-10a2`、`R-04d`、`R-04e`（旧测试未适配 v2 熔断逻辑与会话隔离）**：
   - 根因：`ws_loop_guard.py` v2 改为 Level 1 不清零计数器（导致 `G-10a2` 期望 `consec_fail == 0` 失败）；`ws_hooks_dispatch.py` v2 连续拦截 3 次后自动向 `anonymous` 会话写物理熔断锁（导致 `R-04a/b` 等前置拦截用例连带锁死后续合法放行用例 `R-04d`/`R-04e`）。
   - 修法：更新 `test_harness_v36.py`：`G-10a2` 改为断言 `trip_count == 1` 且第 2 次触发 `level2_halt`；`t_g03_guard_bypass()` 为拦截用例与放行用例传入不同的 `session_id`（并在清理夹具时一并清理对应测试 `sid` 临时锁）。
4. **新建 `.ws/tests/test_eal.py`**：把 [eal-self-learning-architecture-20261211.md](file:///data/Agent/xufa/workspace/docs/eal-self-learning-architecture-20261211.md) 第 6.2 节的 **`EAL-G1` ~ `EAL-G11`**（含 L1/L2 `extract`、`check_review` 嵌套读取、预授权产物校验、只读 `chmod a-w` 测试、8 进程并发写锁压测、`promote-skill`→`publish-skill` 不自锁）固化为一键可跑的 `unittest` 用例集。

### `EAL-FIX-12` · `ws_loop_guard.py` 无路径命令兜底解析与写锁补全

- **缺陷定位**：
  1. [ws_loop_guard.py#L182-L216](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L182-L216) `_infer_task_dir` 仅从工具参数文本提取路径。当 Executor 在工作目录内执行不带任务路径的短命令（如 `Rscript run.R` 或 `python3 step1.py`）触发熔断时，`_infer_task_dir` 返回空串，导致 `.ws_state/loop_events.jsonl` 与任务级 `.executor_halted.json` **完全漏写**（未落地规格书 Step 2B 的“兜底扫描最新 `wip` `.meta.yaml`”）。
  2. [ws_loop_guard.py#L219-L230](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L219-L230) `_write_event` 追加写入 `loop_events.jsonl` 未加 `fcntl.flock`。
- **修复方案**：
  1. 在 `_infer_task_dir()` 末尾增加兜底：当路径文本解析返回空时，扫描 `os.environ.get("CODEBUDDY_PROJECT_DIR") or ws_root` 下 `projects/*/*/*/.meta.yaml` 与 `scratch/*/*/.meta.yaml` 中 `status == "wip"` 的最新任务（多 `wip` 并存时与 `_ws_ctx.find_active_task()` 一致，优先取存在 `contract.yaml` 的最新任务）。
  2. 在 `_write_event()` 中使用 `<st>/loop_events.jsonl.lock` 加 `fcntl.flock(LOCK_EX)` 后再追加写并 `flush`。

### `EAL-FIX-13` · 细节打磨与目录卫生

1. **`record-usage` 状态跃迁防重复播报**（[ws_learn.py#L523-L526](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L523-L526)）：当配方已经是 `promote_ready` 时，第 4、5 次 `pass` 仍会置 `touched["promote_ready"] = True` 并硬打印“已验证复用 3 次”。改为仅当 `prev_status != "promote_ready"` 发生首次跃迁时置标志并打印实际 `len(entries)` 次。
2. **`extract` 补充合并 `run_manifest.json` 产物类型**（[ws_learn.py#L270](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L270)）：若 `results/run_manifest.json` 存在，合并提取其中的真实产物文件后缀，补全 `contract.expected_outputs` 的抽象表达。
3. **`ws_new_task.sh` 占位符需求优化**（[ws_new_task.sh#L112,#L145](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_task.sh#L112)）：未传 `-r` 时 `request` 会变成 `"TODO：填写客户的原始需求"`，此时传给 `ws_learn.py advise --query` 应改为 `"$slug"`（并用 `python3 -c` 或可靠解析替代脆弱的 `grep -oE` 提取命中数）。
4. **脚本权限与僵尸文件清理**：为 `.ws/bin/ws_learn.py` 补全可执行权限（`chmod +x`）；将 `.kb/memory/m1_episodes.jsonl` 与 `.kb/memory/m2_hypothesis_graph.json` 两个长期不增长的旧原型状态文件迁入 `.ws/archive/`（或 `.kb/memory/.superseded/`），保持正式记忆目录整洁。

---

## 五、跨条目冲突与一致性复查矩阵

在开始编码前，对全部 13 项修复之间的耦合边界做了交叉核验，确认**零内部冲突**：

| 耦合点 | 涉及修复项 | 核验结论 |
|---|---|---|
| 自动起草记忆的溯源 vs 噪音过滤 | `EAL-FIX-07` ↔ `EAL-FIX-09` | `FIX-09` 让自动草稿写入真实 `tid` 供 `seal` 精准自检，同时显式加标 `needs_refinement: true`；`FIX-07` 在 `advise` 中过滤 `needs_refinement: true`，直到人工 `update`/`promote` 摘除标记后才参与推荐——**溯源精准且不污染下游**。 |
| 预授权契约的校验、冻结与解锁 | `EAL-FIX-02` ↔ `EAL-FIX-03` | `FIX-02` 确保预授权不绕过 `expected_outputs`；`FIX-03` 用 `.contract_preapproved.json` 冻结契约，并同步扩展 `ws_gate.py approve --revoke` 支持作废 `.contract_preapproved.json`——**冻结后仍有唯一合法的用户解锁路径，不会死锁**。 |
| L1/locked_skill 免冷审 vs Recipe 准入 | `EAL-FIX-01` ↔ `EAL-FIX-05` | `FIX-05` 与 `ws_gate.py check_review()` 的 `profile == "bioinfo" and mode == "exploratory"` 条件**完全同构**：需要冷审的严格校 `raw` 层级与三要素，合法免冷审的只需 `gate_receipt.ok == True` 即可沉淀 Recipe。 |
| 配置单一事实源一致性 | `EAL-FIX-07` ↔ `EAL-FIX-11` | `kb.scope_aliases` 新增别名与 `harness.*` 新增 3 键同步写入 `config.example.yaml` 与 `ws_config.py DEFAULTS`（及 `ws_memory.py DEFAULT_SCOPE_ALIASES`），保证 `test_harness_v36.py Step02i` 100% 相等通过。 |
| `ws_gate.py` 写与读两端口径 | `EAL-FIX-01` ↔ `cmd_record_review` | `cmd_record_review()` 保持向 `REVIEW_VERDICT.json` 写 `{"verdict","round","scripts_sha256","recorded_at","raw": verdict}`；`check_review()` 改为从 `raw` 读取三项强校验字段，与 `record-review` 写入时立即读取 `verdict.get("block_category")` 记账的逻辑完全自洽。 |

---

## 六、分批施工计划与验收标准

### 6.1 分批修改文件清单

1. **Batch 1（P0 · 门禁与安全底线）**：
   - `.ws/bin/ws_gate.py`（`FIX-01`, `FIX-02`, `FIX-03`）
   - `.ws/bin/ws_meta_guard.py`（`FIX-03`）
   - `.gitignore`（`FIX-03`）
   - `.ws/bin/ws_meta.py`（`FIX-04`）
   - `.ws/bin/ws_learn.py`（`FIX-05`）
2. **Batch 2（P1 · 检索、脱敏与记账闭环）**：
   - `.ws/bin/ws_learn.py`（`FIX-06`, `FIX-07`, `FIX-08`, `FIX-09`）
   - `.ws/bin/ws_memory.py`（`FIX-07`, `FIX-10`）
   - `.ws/config.example.yaml` & `.ws/bin/ws_config.py`（`FIX-07`）
   - `.ws/bin/ws_meta.py`（`FIX-09`）
3. **Batch 3（P2 · 同步、并发锁与自动化测试）**：
   - `.ws/templates/agents/bio-{planner,reporter,scout}.md.tmpl` + `ws_agents_sync.py` 重渲染（`FIX-11`）
   - `.ws/bin/ws_config.py`（`FIX-11` `DEFAULTS["harness"]`）
   - `.ws/bin/ws_loop_guard.py`（`FIX-12`）
   - `.ws/bin/ws_new_task.sh` + `.ws/bin/ws_learn.py` + `.kb/memory/` 归档（`FIX-13`）
   - `.ws/tests/test_harness_v36.py` & 新建 `.ws/tests/test_eal.py`（`FIX-11`）

### 6.2 验收通关标准

- [ ] `python3 .ws/bin/ws_agents_sync.py --check` 返回退出码 `0`。
- [ ] `python3 .ws/bin/ws_config.py self-test` 输出 `ALL PASS`。
- [ ] `bash .ws/bin/ws_kb.sh check` 返回退出码 `0`。
- [ ] `python3 .ws/tests/test_harness_v36.py` 全部用例 `FAIL=0`。
- [ ] `python3 -m unittest discover -s .ws/tests -p 'test_eal*.py' -v` 全绿，覆盖 `EAL-G1` ~ `EAL-G11` 全部验收条件。
- [ ] 实盘运行 `python3 .ws/bin/ws_learn.py audit`：`scope_fragments` 准确检出 `["data-report"]`，`stale_memories_180d` 不再误报 42 天前的 `mem-20261031-003`。
- [ ] 实盘运行 `python3 .ws/bin/ws_learn.py advise --product cut_tag --query "启动子热图 promoter heatmap" --dry-run`：优先命中 `mouse-peak-anno-promoter`，不推荐未润色占位草稿或无关通用报告技能。
