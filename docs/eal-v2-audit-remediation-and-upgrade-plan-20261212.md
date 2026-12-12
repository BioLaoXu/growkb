# EAL v1 复验核查、漏洞深挖与 v2 系统化升级方案（v2.1 二次对抗复核终版 · 2026-12-12）

> **核查对象**：[eal-implementation-audit-and-fix-plan-20261212.md](file:///data/Agent/xufa/workspace/docs/eal-implementation-audit-and-fix-plan-20261212.md)（v1 复查汇总）及全仓 EAL v1 实盘部署代码  
> **设计基准**：[eal-self-learning-architecture-20261211.md](file:///data/Agent/xufa/workspace/docs/eal-self-learning-architecture-20261211.md)（v1.2）  
> **核查方式**：源码逐行交叉比对 + 实盘任务（`20261211_eal-v1`、`20261212_p2-snap-halt`、`20261211_pa-suggest`）与本地 `.ws/config.yaml`、`/data/tmp/`、脱敏正则脚本实测验证（未修改任何代码或配置）  
> **v2.1 复核增补**：已完成二次对抗复核，消解 `chip` vs `chip_seq` 规范产品码冲突，补齐 `README.md`/`.ws/TOOLS.md` 错写参数修正，并加固 7 项实现级边界条件（`R-01`、`R-02`、`R-04`、`R-05`、`R-08`、`R-15`、`R-18`）。

---

## 一、对原复查文档的逐条核验结论（属实 / 打假 / 修法纠正）

对 [eal-implementation-audit-and-fix-plan-20261212.md](file:///data/Agent/xufa/workspace/docs/eal-implementation-audit-and-fix-plan-20261212.md) 中列出的 **13 项问题（`EAL-FIX-01` ~ `EAL-FIX-13`）** 逐一做实盘与代码核验：

| 原编号 | 核验结论 | 实盘/代码核实细节与纠正说明 |
|---|---|---|
| `EAL-FIX-01` | ✅ **完全属实** | [ws_gate.py#L807-L814](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L807-L814) 将裁决包进 `payload["raw"]`，而 [ws_gate.py#L514-L536](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L514-L536) 在顶层取 `scientific_critique` / `block_category` / `visual_assets_checked`，且无图任务（`len(imgs)==0`）也会被第 522 行硬拦截。 |
| `EAL-FIX-02` | ✅ **完全属实** | [ws_gate.py#L280-L286](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L280-L286) 命中 `preapprove_ref` 后直接 `return _check_preapprove(...)`，整段跳过第 299–319 行 `expected_outputs` 非空校验。 |
| `EAL-FIX-03` | ⚠️ **主体属实，遗漏配套漏洞** | `.ws/preapprove.yaml` 缺 PreToolUse 写拦截、`.contract_preapproved.json` 未冻结与 `--revoke` 解锁、`.ws/preapprove_usage.jsonl` 未入 `.gitignore` 均属实；但遗漏了 **`_check_preapprove()` 每次都用当前 `contract.yaml` 哈希覆盖写入 `.contract_preapproved.json`** 的篡改盲区（见 `EAL-NEW-03`）。 |
| `EAL-FIX-04` | ✅ **完全属实** | [ws_meta.py#L545-L552](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L545-L552) 无条件将 `loop_events.jsonl`/`.executor_halted.json` 记为 `method_failed`。实盘 `scratch/202612/20261211_eal-v1/.ws_state/.executor_halted.json` 正是因为 `tool_calls>=50` 触锁，若带 `based_on_recipe` 就会被误扣配方分。 |
| `EAL-FIX-05` | ⚠️ **属实，但并非 `.kb/recipes/` 为空的首要实盘原因** | `ws_learn.py#L322-L330` 确实错误拦截了 L1 与 `locked_skill`；但实盘检查部署后已封版的 5 个任务（含 `20261211_eal-v1`、`20261212_p2-snap-halt`、`20261211_pa-suggest`）发现 **`.ws_state/.eal_extract.json` 一个都没生成**——头号实盘杀手是 `ws_meta.py#L539` 调用了本机不存在的 `tools.python` 路径（见 `EAL-NEW-01`）。 |
| `EAL-FIX-06` | ✅ **完全属实** | `ws_learn.py audit` 实盘复现：`20261031-report-citation-keys.yaml`（`scope: data-report`、`created: 2026-10-31`）同时出现 `scope_fragments: []` 漏报与 `stale_memories_180d` 误报。 |
| `EAL-FIX-07` | ⚠️ **主体属实，遗漏分域隔离与技能路由器同源问题** | 实盘 `scratch/202612/20261212_p2-snap-halt/.ws_state/eal_advice.md` 已直接复现错误推荐生信模板 `data-report-inhouse`。同时原文档未发现：① `scratch` 工程任务（`--product global`）被挡在 `scope: harness` 之外；② 生信任务会被 `workspace` 工程记忆干扰；③ `ws_env_skill_router.py#L86` 同样未接入 `scope_match()`（见 `EAL-NEW-05`）。 |
| `EAL-FIX-08` | ❌ **部分判断不属实 + 原修法会引入新 Bug** | **① 打假**：“`promote-skill` 写入 `20261211_foo-bar` 必然触发 `publish-skill` 日期正则自锁”**不属实**。实测 `_mem.sanitize_text('["20261211_foo-bar","20261209_hck-five"]')` 返回 `hits=[]`——因为 `\b202\d[-_]?\d{2}[-_]?\d{2}\b` 尾部 `\b` 不匹配 `_`（`_` 属 `\w`）！真实危害恰恰相反：**原始任务 ID 与日期会静默泄漏进正式 `SKILL.md`**。<br>**② 原修法引入新 Bug**：原方案提议“对最终 `dump_simple_yaml(recipe)` 全文执行 `_mem.sanitize_text()` 兜底”，实测 `created_at: 2026-12-11` 会被误杀改写为 `created_at: [[REDACTED]]`，直接破坏 Recipe YAML 元数据！ |
| `EAL-FIX-09` | ✅ **完全属实** | `ws_learn.py#L216` 写死 `eal-auto-draft`，与 `ws_meta.py#L579` 搜索 `tid` 及未排除 `.superseded/`、未计入 `memory_draft` 脱节。 |
| `EAL-FIX-10` | ✅ **完全属实** | `ws_memory.py` 缺 `audit` 子命令（`session_context.py#L93` 提示无效）、只读路径调用 `mkdir` 违反 `EAL-G9`、`search` 截断前写账本且与 `audit` 的 `hits` / `applied_tasks` 口径分裂。 |
| `EAL-FIX-11` | ✅ **完全属实** | 实跑 `test_harness_v36.py` 确为 `PASS=74 FAIL=6`（`R-04d`、`R-04e`、`G-10a2`、`G-11a`、`R-07a3`、`Step02i`）。 |
| `EAL-FIX-12` | ✅ **完全属实** | `ws_loop_guard.py#L182-L230` 缺最新 `wip` `.meta.yaml` 兜底扫描且 `_write_event` 缺 `fcntl.flock`。 |
| `EAL-FIX-13` | ⚠️ **基本属实（1 项非异常）** | `record-usage` 重复播报、`run_manifest.json` 未合并、`ws_new_task.sh` `TODO` 查询、僵尸 `m1`/`m2` 文件均属实；但 `.ws/bin/ws_gate.py` 与 `ws_board.py` 均为 `0664`（全仓统一 `python3 .ws/bin/...` 调用），`ws_learn.py` 无 `+x` 并非缺陷，降为可选统一样式。 |

---

## 二、原文档漏报的 5 个关键新问题（`EAL-NEW-01` ~ `EAL-NEW-05`）

### `EAL-NEW-01`（🔴 P0）· `ws_meta.py seal` 调用失效的 `tools.python` 导致 EAL 在实盘 100% 静默失活

- **实盘铁证**：
  - 本机 `.ws/config.yaml` 中配置了 `tools: {'python': '/data/softwares/anaconda3/bin/python3', 'rscript': '/usr/local/bin/Rscript'}`，但 `/data/softwares/anaconda3/bin/python3` 在本机**物理不存在**。
  - Bash 脚本通过 [_lib.sh#L39-L41](file:///data/Agent/xufa/workspace/.ws/bin/_lib.sh#L39-L41) 做了存在性校验并回落 `python3`，但 Python 侧 [ws_meta.py#L539-L554](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L539-L554) 直接读取 `_cfg_get('tools.python', 'python3')` 传给 `subprocess.run()`（反观 [ws_gate.py#L825](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L825) 与 [ws_learn.py#L661](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L661) 均使用 `sys.executable`）。
  - 结果：`seal` 每次执行 `_sp.run(['/data/softwares/anaconda3/bin/python3', ...])` 直接抛出 `FileNotFoundError`，随后被第 553 行 `except Exception` 当作 `fail-open` 静默吞掉。这就是为什么部署 EAL 后已封版的 5 个任务**无一生成 `.ws_state/.eal_extract.json`**，`.kb/.eal_usage.json` 中 `"recipes"` 至今为空 `{}`。
- **修复方案**：
  1. [ws_meta.py#L539](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L539) 改为 `shutil.which(str(_py)) or sys.executable`（或直接优先 `sys.executable`），彻底消除子进程解释器不存在风险。
  2. 在 `seal` 返回 JSON 中新增可观测字段 `"eal_status": "ok"|"failed"|"skipped"` 与 `"eal_error"`（仅失败时附带短摘要），保留 `fail-open` 不阻塞封版的同时消灭“静默失活黑洞”。
  3. 同步修正本机 `.ws/config.yaml` 中失效的 `tools.python` 与 `tools.rscript`。

### `EAL-NEW-02`（🔴 P0 · 架构缺陷）· 复用现有配方时 `extract` 引发“配方碎片爆炸”或“静默覆写”

- **位置**：[ws_learn.py#L244,#L281-L290,#L332-L338](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L244)
- **问题**：`cmd_extract()` 完全未读取 `contract.yaml` 中的 `based_on_recipe`。当任务 B 选用既有配方 `R` 完成分析并封版时：
  - 若任务 B 的 `slug` 与 `R` 不同：会再生成一张与 `R` 高度雷同的新配方 `R2`，重演 EAL 2.1 节最担心的“每做完一个任务多一张重复资产”的碎片爆炸；
  - 若任务 B 的 `slug` 与 `R` 相同（或 `-v2` 去掉后缀后相同）：会直接用任务 B 的 `pipeline_skeleton` 与 `key_parameters` **静默覆盖** `.kb/recipes/<R>.yaml` 原配方内容。
- **更优方案（Novel / Reuse / Fork 三态分流）**：
  1. 若 `contract.yaml` 中 `based_on_recipe` 非空且未传入 `--fork-recipe`：判定为 **Reuse**，`cmd_extract()` **不生成/不覆写 `.kb/recipes/*.yaml`**，仅检测阻力信号按需起草 `.staging/` 记忆，并在 `.eal_extract.json` 写入 `{"recipe": based_on_recipe, "reused": True, ...}`。
  2. 仅当 `based_on_recipe` 为空（**Novel**）或显式传入 `--fork-recipe`（**Fork**）时才生成新 Recipe；生成前若目标文件名已存在且非 `--overwrite`，自动追加简短哈希或递增后缀防止静默覆写原配方。

### `EAL-NEW-03`（🔴 P0）· `_check_preapprove()` 静默覆写回执哈希，预授权契约防篡改失效

- **位置**：[ws_gate.py#L263-L270](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L263-L270)
- **问题**：每次调用 `_check_preapprove()` 都无条件重新计算当前 `contract.yaml` 的 SHA256 并覆写 `.ws_state/.contract_preapproved.json`，完全没有核对已有回执的 `contract_sha256` 与 `entry_id`。即便后续按 `EAL-FIX-03` 加上了 PreToolUse 冻结，一旦任务目录通过非工具渠道或先期已被篡改，`ws_gate.py` 门禁终检仍会用新哈希覆盖旧凭据并放行。
- **修复方案**：若 `.ws_state/.contract_preapproved.json` 已存在，强制校验 `existing.get("contract_sha256") == csha` 且 `existing.get("entry_id") == ref`；任一不匹配直接 `return False, "contract.yaml 哈希或 preapprove_ref 与已签发预授权凭据不一致，请用户终端执行 ws_gate.py approve --revoke 后重审"`。

### `EAL-NEW-04`（🟠 P1）· 脱敏正则盲区（`20261211_slug` / `/volume1/`）+ `publish-skill` frontmatter 替换脆弱性

- **位置**：[ws_memory.py#L38-L42](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L38-L42)、[ws_learn.py#L647-L648](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L647-L648)
- **问题**：
  1. `STRUCTURAL_LEAK_PATTERNS` 中的日期正则 `\b202\d[-_]?\d{2}[-_]?\d{2}\b` 在 `20261211_hck-five` 下**完全失效**（`_` 属于 `\w`，导致尾部 `\b` 边界不成立），同时路径正则未覆盖原始数据目录 `/volume1/` 与动态 `WS_ROOT`/`HOME`。
  2. `cmd_publish_skill()` 使用 `re.sub(r"^verified:\s*false\s*$", "verified: true", ...)`：既大小写敏感（YAML `False` 不匹配）、不容忍行尾注释，也不校验替换后 frontmatter 解析值，人工微调草稿后可能把 `verified: False` 草稿误发进正式目录。
- **修复方案**：
  1. 日期正则升级为 `(?<![0-9])202\d[-_]?\d{2}[-_]?\d{2}(?![0-9])`，路径正则补入 `/volume1/` 及动态 `Path(WS_ROOT)` / `Path.home()` 绝对路径剥离；仅对业务正文/参数/关键词等字段脱敏，**不对系统元字段 `created_at` 脱敏**。
  2. `cmd_publish_skill()` 使用 `re.I` 且容忍行尾注释，写入前重新解析 frontmatter 强校验 `status == "active"` 且 `verified is True`。

### `EAL-NEW-05`（🟠 P1）· `harness` 记忆对 `scratch` 隐身、技能路由器未接别名、`level2_halt` 重复刷屏

- **位置**：[ws_learn.py#L438](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L438)、[ws_env_skill_router.py#L86](file:///data/Agent/xufa/workspace/.ws/bin/ws_env_skill_router.py#L86)、[ws_loop_guard.py#L396-L405](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L396-L405)
- **问题**：
  1. **工程/生信域错配**：`scratch` 工程任务建卡时传 `--product global`，但 `ws_learn.py#L438` 只放行 `{"global", "workspace"}`，导致 `.kb/memory/.staging/` 里的 `scope: harness` 工程经验（以及未来晋升的 `harness` 记忆）永远无法被 `scratch` 工程任务检索到；反过来生信任务（如 `cut_tag`）却会把 `workspace` 工程经验带进 `eal_advice.md`。
  2. **技能路由器脱节**：[ws_env_skill_router.py#L86](file:///data/Agent/xufa/workspace/.ws/bin/ws_env_skill_router.py#L86) 使用 `product.lower() in prod_codes`，未调用 `ws_memory.scope_match()`，导致 `ws_env_skill_router.py check --product cut_tag` 同样匹配不到 `CUT&Tag`。
  3. **熔断事件重复刷屏**：实盘 `scratch/202612/20261211_eal-v1/.ws_state/loop_events.jsonl` 被连续写入 **21 条完全相同的 `level2_halt (tool_calls>=50)`** 记录，因 `ws_loop_guard.py#L399-L405` 未检查任务级 `.executor_halted.json` 是否已处于同原因熔断状态。
- **修复方案**：
  1. 在 `ws_learn.py` 中明确**分域过滤**：`product in ("global", "engineering", "workspace", "harness")` 时纳入 `{"global", "workspace", "harness"}`；生信产品线（`atac`/`cut_tag`/`chip`/`rnaseq`/`cfrna` 等）只纳入本产品线规范集合与 `"global"`，不混入 `workspace`/`harness` 工程记忆。
  2. [ws_env_skill_router.py#L86](file:///data/Agent/xufa/workspace/.ws/bin/ws_env_skill_router.py#L86) 接入 `ws_memory.scope_match()`（`fail-open` 回落小写匹配）。
  3. [ws_loop_guard.py#L399-L405](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L399-L405) 写入 `level2_halt` 前若 `.executor_halted.json` 已存在且 `reason == do_halt_reason`，跳过重复写 `loop_events.jsonl`。

---

## 三、更完善的 EAL v2 架构系统设计（五大升级）

1. **单一公共内核（Eliminate Drift）**：将 `scope_aliases`（覆盖实盘 `['atac', 'cfRNA', 'chip', 'cut_tag', 'cuttag', 'rnaseq']` 及 `ATAC-seq`/`ChIP-seq`/`CUT&Tag`）、`parse_triggers()`、中英文 2-gram `tokenize_terms()`、`effective_hits()` 与字段级 `sanitize_text()` 收敛为公共函数，供 `ws_memory.py`、`ws_learn.py`、`ws_env_skill_router.py` 三端统一调用。
2. **三态配方流转 + 配方康复闭环**：
   - `extract` 按 `based_on_recipe` 分流为 **Novel / Reuse / Fork**，阻止复用任务制造重复或覆盖原配方；
   - 状态机增加 **`ws_learn.py rehabilitate --recipe <id> --note "<修复说明>"`**：当 `needs_review` 配方经人工修订验证后，将其状态恢复为 `active`（记录康复审计历史并重置/归档旧反例计数，避免配方永久死刑）。
3. **高信噪比双反馈控制律**：物理熔断在 `seal` 时只记入 `non_recipe_incidents`（`env_oom`/`unknown`）；仅 `bio-reviewer` 的 `block_category ∈ {recipe_premise_mismatch, method_failed}` 或人工显式复核扣减 `counterexample_count`。
4. **双域隔离与草稿隔离的精准召回**：生信分析域与工程 Harness 域记忆严格分域；未润色自动草稿携带 `needs_refinement: true`，在 `advise` 中屏蔽，直至人工 `ws_memory.py update`/`promote` 摘除标记后才进入建议；无 `product_codes` 通用技能须词面命中才推荐。
5. **可观测 `fail-open` 与预授权契约硬闭环**：`seal` 显式输出 `eal_status`/`eal_error` 杜绝隐性故障；`.ws/preapprove.yaml` 写入由 `ws_meta_guard.py` 硬拦截，`.contract_preapproved.json` 具备完整“签发 → 校验防篡改 → 冻结 → `--revoke` 解冻”四步闭环。

---

## 四、最终修复与升级总清单（共 18 项：P0 × 8 / P1 × 7 / P2 × 3）

> 已完成去重、打假纠偏与新漏项合并，可直接作为施工工单执行。

### 🔴 P0 · 阻断主链与安全底线（8 项）

| 编号 | 来源 | 目标文件与行号 | 精准修复动作 | 验收指标 |
|---|---|---|---|---|
| **`R-01`** | `EAL-NEW-01` | [.ws/bin/ws_meta.py#L539-L554](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L539-L554)、`.ws/config.yaml` | 子进程解释器改用 `shutil.which(str(_py)) or sys.executable`；`seal` 直接解析 `ws_learn.py extract` 的返回码与 stdout JSON，细分为 `eal_status: "extracted" \| "reused" \| "skipped" \| "failed"` 并附 `eal_reason`/`eal_error`（消除 `skipped` 不落 `.eal_extract.json` 时的观测盲区）；修正本机 `.ws/config.yaml` 中失效的 `tools.python` 与 `tools.rscript`。 | `seal` 返回清晰 `eal_status` 且正常生成 `.ws_state/.eal_extract.json`，无 `FileNotFoundError` |
| **`R-02`** | `EAL-FIX-01` | [.ws/bin/ws_gate.py#L509-L539](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L509-L539) | `check_review()` 改为从 `raw = verdict.get("raw") or verdict` 读取 `scientific_critique`、`block_category`、`visual_assets_checked`；`#L511` 收紧为 `"VISUAL_UNVERIFIED:" in blob`（避免冷审文本写“无 VISUAL_UNVERIFIED”被误伤）；`pass` 时强校验 `raw.get("block_category") == "none"`（与 `stage_report.md#L8` 一致）；当 `results/` 无交付图（`len(imgs)==0`）时允许 `visual_assets_checked` 为 `[]`。 | L2 有图/无图冷审任务经 `record-review` 后均可正常通过 `ws_gate.py` |
| **`R-03`** | `EAL-FIX-02` | [.ws/bin/ws_gate.py#L280-L319](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L280-L319) | `check_contract()` 命中 `preapprove_ref` 时校验 `_check_preapprove()`：失败即返 `False`，成功不再提前 `return`，继续执行第 299–319 行 `expected_outputs` 非空与 `.skip.txt` 检查。 | 预授权任务缺失 `expected_outputs` 时被 `ws_gate.py` 硬拦截 |
| **`R-04`** | `EAL-FIX-03` | [.ws/bin/ws_meta_guard.py#L147-L260](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L147-L260)、[ws_gate.py#L544-L579](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L544-L579)、[.gitignore](file:///data/Agent/xufa/workspace/.gitignore) | `ws_meta_guard.py` 精确匹配工作区相对路径 `rel == ".ws/preapprove.yaml"` 且置于 `#L171`（`if real_task_dir is None: return None`）**之前**拦截 Write/Edit，同时拦截 Bash 写重定向与 `python -c` 写意图（白名单放行有 TTY 守卫的 `ws_gate.py preapprove`）；契约冻结同时检查 `.contract_approved.json` 与 `.contract_preapproved.json`；`ws_gate.py _refuse_non_interactive()`（`#L545`）改为遍历 `host.session_env_vars`（含 `ANTIGRAVITY_CONVERSATION_ID`），且 `approve --revoke` 同步支持作废 `.contract_preapproved.json`；根 `.gitignore` 追加 `.ws/preapprove_usage.jsonl`。 | Agent 直改 `.ws/preapprove.yaml` 与已预授权 `contract.yaml` 返回 `rc=2`；`--revoke` 可正常解冻 |
| **`R-05`** | `EAL-NEW-03` | [.ws/bin/ws_gate.py#L263-L270](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L263-L270) | `_check_preapprove()` 若发现 `.ws_state/.contract_preapproved.json` 已存在，强制比对 `contract_sha256 == csha` 与 `entry_id == ref`：不一致则拒绝放行并引导 `--revoke`；**完全一致时幂等放行并跳过重复覆写回执与重复追加 `.ws/preapprove_usage.jsonl`**。 | 修改预授权任务 `contract.yaml` 后门禁立即拦截；多次门禁不重复刷写日志 |
| **`R-06`** | `EAL-FIX-04` | [.ws/bin/ws_meta.py#L545-L552](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L545-L552) | `seal` 解析 `.executor_halted.json`/`loop_events.jsonl`：命中 `fast_fail`/OOM 传 `--reason-code env_oom`，其余传 `unknown`（只进 `non_recipe_incidents` 不扣配方分）；配方负反馈扣分严格交由 `bio-reviewer` `block_category`。 | 触发 `tool_calls>=50` 或代码返工熔断后通过的任务 `counterexample_count == 0` |
| **`R-07`** | `EAL-FIX-05` | [.ws/bin/ws_learn.py#L322-L331](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L322-L331) | `cmd_extract()` 仅在 `profile == "bioinfo" and mode == "exploratory"` 时强制 `REVIEW_VERDICT.json == "pass"`；`engineering`（L1）与 `locked_skill` 任务只要 `gate_receipt.ok is True`（且若存在 `REVIEW_VERDICT` 不为 `block`）即可抽离 Recipe。 | L1 工程任务与 `locked_skill` 任务 `seal` 后成功产出 Recipe |
| **`R-08`** | `EAL-NEW-02` | [.ws/bin/ws_learn.py#L236-L338,#L509,#L760-L765](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L236-L338) | `cmd_extract()` 与 `cmd_record_usage()` 统一归一化 `based_on_recipe`（`""`/`"null"`/`"none"`/`"~"` 忽略大小写一律视为 `None`）；实施 **Novel / Reuse / Fork** 三态：非空且无 `--fork-recipe` 时走 Reuse 不新建/覆写配方，`.eal_extract.json` 写 `{"recipe": based_on_recipe, "reused": true}`；Novel/Fork 遇重名自动防覆写。 | 复用配方封版不再生成冗余 Recipe 或覆盖原配方；字符串 `"null"` 不再误判复用 |

### 🟠 P1 · 核心闭环、脱敏安全与检索准确度（7 项）

| 编号 | 来源 | 目标文件与行号 | 精准修复动作 | 验收指标 |
|---|---|---|---|---|
| **`R-09`** | `EAL-FIX-06` | [.ws/bin/ws_learn.py#L703-L728](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L703-L728) | `cmd_audit()` 统计原始未映射 `scope` token 再与 `alias_keys` 求交集；新增 `_created_epoch()` 依次回退 `created_epoch` → `created_at`/`created` → 文件 `mtime`。 | 实跑 `audit` 检出 `scope_fragments: ["data-report"]`（不误报 `chip`）且不误报 42 天前条目 |
| **`R-10`** | `EAL-FIX-07` + `EAL-NEW-05` | [config.example.yaml#L49-L53](file:///data/Agent/xufa/workspace/.ws/config.example.yaml#L49-L53)、[ws_config.py#L51-L52](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py#L51-L52)、[ws_memory.py#L45-L48,#L523](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L45-L48)、[ws_env_skill_router.py#L86](file:///data/Agent/xufa/workspace/.ws/bin/ws_env_skill_router.py#L86)、[ws_learn.py#L254,#L367-L455](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L254) | 扩展 `scope_aliases` 并与实盘 `.meta.yaml` 既有规范码 `chip` 保持一致（`cut&tag: cut_tag`、`atac-seq: atac`、`atacseq: atac`、`chip-seq: chip`、`chipseq: chip`、`chip_seq: chip`、`rna-seq: rnaseq`、`sc-atac: scatac`）；`ws_env_skill_router.py` 接入 `scope_match()`；提取公共 `parse_triggers()`（支持标量按分隔符切分且跳过空查询）；复用 `tokenize_terms()` 支持中文 2-gram；Recipe 增设 `pm > 0 or overlap > 0` 与 `score > 0` 门槛、`needs_review` 不做正面基线仅末行警告；`advise` 合并为单次 `ledger_update()`。 | `advise --product cut_tag --query "启动子热图 promoter heatmap"` 命中 `mouse-peak-anno-promoter` |
| **`R-11`** | `EAL-NEW-05` + `EAL-FIX-07` | [.ws/bin/ws_learn.py#L384-L455](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L384-L455) | **双域隔离与草稿降噪**：`product in ("global","engineering","workspace","harness")` 时纳入 `{"global","workspace","harness"}`，生信产品线仅查本产品线+`global`（不混入工程记忆）；无 `product_codes` 的 Skill 须词面命中 `overlap > 0` 才推荐；`.staging/` 记忆乘 `0.6` 权重并跳过 `needs_refinement is True`（及 `task == "eal-auto-draft"`）占位草稿。 | `scratch` 任务可命中 `harness` 记忆且不被生信报告 Skill 污染；生信任务不被工程记忆污染 |
| **`R-12`** | `EAL-FIX-08`（纠偏） | [.ws/bin/ws_learn.py#L244-L279,#L604-L618](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L244-L279) | `_build_recipe()` 多 `product` 的 `recipe_id` 用 `_` 替代 `,`，递归脱敏 `key_parameters`/`keywords`/`slug`（**不破坏系统元字段 `created_at`**）；`cmd_promote_skill()` 草稿中只写 `reused_pass_count` 与脱敏年月（不写含 `YYYYMMDD_` 原始任务名），且关联记忆仅按 `applied_tasks ∩ reused_tasks` 或同 `product` 筛选后仅输出记忆 `id`。 | `promote-skill` 生成的草稿无原始任务名/日期泄漏且可直接通过 `publish-skill` |
| **`R-13`** | `EAL-NEW-04` | [.ws/bin/ws_memory.py#L38-L42](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L38-L42)、[ws_learn.py#L647-L651](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L647-L651) | 日期正则升级为 `(?<![0-9])202\d[-_]?\d{2}[-_]?\d{2}(?![0-9])`，路径正则补 `/volume1/` 与动态 `WS_ROOT`/`HOME`；`cmd_publish_skill()` 对 `status`/`verified` 用 `re.I` + 行尾注释容忍替换后重新解析 frontmatter 强验 `status == "active" and verified is True`。 | `20261211_foo-bar` 与 `/volume1/...` 可被准确拦截，人工编辑过的草稿不漏发 `verified: false` |
| **`R-14`** | `EAL-FIX-09` | [.ws/bin/ws_learn.py#L212-L229](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L212-L229)、[.ws/bin/ws_meta.py#L573-L588,#L616-L619](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L573-L588) | `_draft_resistance_memory()` 写入真实 `task_id` 至 `task`/`applied_tasks` 并标 `needs_refinement: True`（`ws_memory.py update`/`promote` 置 `False`）；`ws_meta.py seal` 遍历跳过 `.superseded/` 且 `has_resistance_mem` 计入 `eal_receipt.get("memory_draft")`。 | 有阻力信号任务自动起草后 `seal` 不再误报 `resistance_memory_required` |
| **`R-15`** | `EAL-FIX-10` | [.ws/bin/ws_memory.py#L227,#L299-L348,#L530-L570](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L227) | `ws_memory.py` 新增 `audit` 子命令（委托 `ws_learn.py audit`）；仅写命令（`add`/`update`/`delete`/`promote`）调用 `mkdir`，只读 `search`/`list` 零创建目录；`search` 排序截断 Top-5 后单次写统计；统一 `effective_hits = int(item.get("hits") or item.get("retrieved_hits") or 0) + int(rec.get("hits") or 0)`（防 `hits: null` 遮蔽 `retrieved_hits`）与 `applied_tasks` 并集展示口径。 | `EAL-G9` 无 `.staging` 只读副本 `search` 退出 `0`；`ws_memory.py audit` 正常执行 |

### 🟡 P2 · 稳定性、回归测试与工程打磨（3 项）

| 编号 | 来源 | 目标文件与行号 | 精准修复动作 | 验收指标 |
|---|---|---|---|---|
| **`R-16`** | `EAL-FIX-11` | [.ws/tests/test_harness_v36.py](file:///data/Agent/xufa/workspace/.ws/tests/test_harness_v36.py)、[ws_config.py#L63-L73](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py#L63-L73)、`.ws/templates/agents/*.tmpl`、新建 `.ws/tests/test_eal.py` | 回迁 `.codebuddy/agents/{bio-planner,bio-reporter,bio-scout}.md` 改动至 `.tmpl` 并重跑 `ws_agents_sync.py`；在 `ws_config.DEFAULTS["harness"]` 补齐 `executor_max_tool_calls: 50`、`executor_warn_tool_calls: 40`、`pretool_max_consecutive_blocks: 3`；更新 `test_harness_v36.py`（`G-10a2` 适配 v2、`t_g03` 隔离 `session_id`）；新建 `.ws/tests/test_eal.py` 固化 `EAL-G1`~`G11`。 | `ws_agents_sync.py --check` 返回 `0`；`test_harness_v36.py` 与 `test_eal.py` 全绿 `FAIL=0` |
| **`R-17`** | `EAL-FIX-12` + `EAL-NEW-05` | [.ws/bin/ws_loop_guard.py#L182-L230,#L399-L405](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L182-L230) | `_infer_task_dir` 无路径命中时兜底扫描 `CODEBUDDY_PROJECT_DIR or ws_root` 最新 `wip` `.meta.yaml`（优先含 `contract.yaml`）；`_write_event()` 加 `fcntl.flock(LOCK_EX)`；写 `level2_halt` 前若同 `reason` `.executor_halted.json` 已存在则跳过重复追加。 | 无路径 Bash 熔断可落 `loop_events.jsonl` 且连续拦截不再重复刷屏 |
| **`R-18`** | `EAL-FIX-13`（纠偏）+ 架构升级 2 + CLI 文档对齐 | [.ws/bin/ws_learn.py#L270,#L523-L526](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L270)、[ws_new_task.sh#L112,#L145](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_task.sh#L112)、[README.md#L198](file:///data/Agent/xufa/workspace/README.md#L198)、[.ws/TOOLS.md#L31-L32](file:///data/Agent/xufa/workspace/.ws/TOOLS.md#L31-L32)、`.kb/memory/` | `record-usage` 仅状态首次跃迁时播报 `promote_ready`/`needs_review`；新增 `rehabilitate --recipe <id> --note "..."` 恢复 `needs_review` 配方；`extract` 合并 `results/run_manifest.json` 产物类型；`ws_new_task.sh` 遇 `TODO` 需求改传 `$slug` 给 `advise` 并安全解析计数；修正 `README.md#L198` 与 `.ws/TOOLS.md#L31-L32` 错误参数名（`--request`→`--query`、`--id`→`--slug`、`ws_memory.py search --ws-root . --query ...`）；归档 `.kb/memory/m1_episodes.jsonl` 与 `m2_hypothesis_graph.json`。 | 状态机可康复，无重复播报，无 `TODO` 盲搜，CLI 文档与代码 100% 一致，目录整洁 |

---

## 五、跨条目冲突与依赖核验矩阵

| 耦合边界 | 涉及清单项 | 核验结论 |
|---|---|---|
| `tools.python` 缺失 vs Python 自举 | `R-01` | `ws_meta.py` 首选 `shutil.which(_py) or sys.executable`，即使本机 `.ws/config.yaml` 指向错误历史路径也不会出现 `seal` EAL 全失效，同时保留修正本地配置。 |
| 预授权校验、防篡改、冻结与解锁 | `R-03` ↔ `R-04` ↔ `R-05` | `R-03` 保证预授权不漏检 `expected_outputs`；`R-05` 禁止复验时静默覆写 `.contract_preapproved.json`；`R-04` 保护 `.ws/preapprove.yaml` 并在存在 `.contract_preapproved.json` 时冻结 `contract.yaml`，同时打通 `approve --revoke` 合法解锁路径——**全闭环无死锁**。 |
| `Reuse` 不新建配方 vs `seal` 沉淀检查 | `R-06` ↔ `R-08` ↔ `R-14` | `R-08` 走 Reuse 分支时虽不新建/覆写配方卡，但仍在 `.eal_extract.json` 写明 `{"recipe": based_on_recipe, "reused": true}`；`ws_meta.py` 的 `eal_recipe` 判断依然为真，不会误发 `memory_warning`。 |
| 严格日期正则 vs 系统日期元字段 | `R-12` ↔ `R-13` | `R-13` 将日期正则收紧为捕获 `20261211_slug` 后，`R-12` 改为按业务字段脱敏，避免误伤 Recipe 的 `created_at` 与记忆 YAML 的系统时间戳，同时 `publish-skill` 对正文的严格校验依然能拦住泄漏的任务名。 |
| 分域召回 vs 自动草稿 `needs_refinement` | `R-11` ↔ `R-14` | `R-14` 为自动草稿写入真实 `tid` 供 `seal` 精确核查，并标记 `needs_refinement: true`；`R-11` 在 `advise` 屏蔽 `needs_refinement: true` 且将 `workspace`/`harness` 与生信产品线隔离——**既精准溯源又零噪音污染**。 |
| `scope_aliases` & `harness` 键一致性 | `R-10` ↔ `R-16` | `kb.scope_aliases` 新别名与 `harness.*` 3 个缺失默认键同步写入 `config.example.yaml` 与 `ws_config.py DEFAULTS`，确保 `test_harness_v36.py Step02i` 严格通过。 |
| `chip` 规范码与 `audit` 验收一致 | `R-09` ↔ `R-10` | 以实盘 `.meta.yaml` 与 `.kb/memory/` 既有规范名 `chip` 为准（`chip-seq`/`chipseq`/`chip_seq` 映射至 `chip`），确保 `scope: chip` 不被误报碎片，与 `R-09` 只检出 `data-report` 完全对齐。 |

---

## 六、四阶段施工路线图与全量验收命令

### 6.1 分阶段施工顺序

1. **Phase 0 · 止血与安全底线（`R-01` ~ `R-08`）**：
   - 先修 `.ws/config.yaml` 与 `ws_meta.py` 解释器回落（`R-01`），恢复 `seal` 链路；
   - 再修 `ws_gate.py`（`R-02, R-03, R-04, R-05`）与 `ws_meta_guard.py` / `.gitignore`（`R-04`）；
   - 最后修 `ws_meta.py` 归因隔离（`R-06`）与 `ws_learn.py` 分级抽离 + 三态防膨胀（`R-07, R-08`）。
2. **Phase 1 · 脱敏、召回与账本口径闭环（`R-09` ~ `R-15`）**：
   - 先修 `ws_memory.py` 正则、触发器/别名公共函数与只读/子命令/口径修复（`R-10, R-13, R-15`）；
   - 再更新 `ws_config.py` / `config.example.yaml` / `ws_env_skill_router.py` 与 `ws_learn.py`（`R-09, R-10, R-11, R-12, R-13, R-14`）及 `ws_meta.py` 阻力自检（`R-14`）。
3. **Phase 2 · 稳定化与自动化测试固化（`R-16` ~ `R-18`）**：
   - 修复 `ws_loop_guard.py` 兜底扫描、写锁与刷屏去重（`R-17`）；
   - 完成 `rehabilitate`、`ws_new_task.sh` 与细节打磨（`R-18`）；
   - 回迁 3 个 agent 模板漂移重跑 `ws_agents_sync.py`，修通 `test_harness_v36.py` 全部 80 项并新建 `.ws/tests/test_eal.py`（`R-16`）。
4. **Phase 3 · 实盘存量收尾（人工确认执行）**：
   - 对实盘 `.kb/memory/.staging/` 现有 4 条待审记忆与 `20261031-report-citation-keys.yaml`（`scope: data-report`）执行 `ws_learn.py audit` 后统一清理/归一化；
   - 按需用 `ws_learn.py extract --task-dir <高质量任务> --seed-approved` 为已封版的标杆任务补抽首批验证配方。

### 6.2 通关验收命令集

```bash
# 1. 静态、同步与配置一致性
python3 .ws/bin/ws_agents_sync.py --check
python3 .ws/bin/ws_config.py self-test
bash .ws/bin/ws_kb.sh check

# 2. 全量 Harness + EAL 自动化测试
python3 .ws/tests/test_harness_v36.py
python3 -m unittest discover -s .ws/tests -p 'test_eal*.py' -v

# 3. 实盘 EAL CLI 行为复验
python3 .ws/bin/ws_learn.py audit
python3 .ws/bin/ws_memory.py audit --ws-root .
python3 .ws/bin/ws_learn.py advise --product cut_tag --query "启动子热图 promoter heatmap" --dry-run
python3 .ws/bin/ws_learn.py advise --product global --query "guard hook 拦截" --dry-run
```
