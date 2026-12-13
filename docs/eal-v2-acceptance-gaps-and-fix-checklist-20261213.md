# EAL v2 复核验收未达标项与修复清单

- **验收基准文档**：[`docs/eal-v2-audit-remediation-and-upgrade-plan-20261212.md`](file:///data/Agent/xufa/workspace/docs/eal-v2-audit-remediation-and-upgrade-plan-20261212.md)（EAL v2.1 方案，`R-01` ~ `R-18`）
- **被验收提交**：
  - 主仓库 `workspace`：`aa5ac0f`（`feat(eal-v2): EAL v2 remediation R-01~R-18 with guard self-lock incident fixes`）
  - 知识库 `.kb`：`a40df8e`（`chore(kb): sync 2026-12-13`）
- **验收时间**：2026-12-13
- **文档用途**：汇总 EAL v2 实施后**未如期执行、部分达标或新引入缺陷**的全部项目，明确问题代码位置、触发后果、修复方案与独立复验命令，供第三方审核 Agent 逐项核查实施过程并指导最终修复。

---

## 一、整体验收结论

### 1.1 基线检查结果（验收时实测）

| 检查命令 | 实测结果 | 备注 |
|---|---|---|
| `python3 .ws/bin/ws_agents_sync.py --check` | `RC=0` (`agents config in sync`) | 通过 |
| `python3 .ws/bin/ws_config.py self-test` | `RC=0` (`self-test: ALL PASS`) | 通过 |
| `bash .ws/bin/ws_kb.sh check` | `RC=0` (`[OK] 语法体检通过：5 个文件`) | 含 2 条工具路径 `[WARN]`（见 `GAP-06`） |
| `python3 -m unittest discover -s .ws/tests -p 'test_eal*.py' -v` | `Ran 15 tests in 3.213s`, `OK`, `RC=0` | 存在 `ResourceWarning` 及覆盖空白（见 `GAP-07`） |
| `python3 .ws/tests/test_harness_v36.py` | `PASS=81 FAIL=0`, `RC=0` | 执行期间向生产 `.kb/recipes/` 写入夹具产物（见 `GAP-02`） |
| `python3 .ws/bin/ws_learn.py audit` | `RC=0`, `memory_staging=5`, `stale_memories_180d=[]`, `scope_fragments=["data-report"]` | 通过，口径细节见 `GAP-05` |
| `python3 .ws/bin/ws_learn.py advise --product global --query "guard hook 拦截" --dry-run` | `RC=0` | 实测推荐了回归夹具 `- Recipe global-fx-gate [active] reuse=0 cx=0: 回归夹具`（见 `GAP-02`） |

### 1.2 分项通过 vs 未达标总览

- **已如期通过（12 项，无需返工）**：`R-02`、`R-03`、`R-05`、`R-06`、`R-07`、`R-08`、`R-09`、`R-11`、`R-12`、`R-13`、`R-16` 主测试套件通过、`R-17`（Fuse 归因重构与 Guard 自救）。
- **未如期完成 / 存在缺陷（7 项，`GAP-01` ~ `GAP-07`）**：见下表。

---

## 二、问题汇总速查表

| 编号 | 对应规划项 | 严重度 | 状态判定 | 核心问题摘要 | 涉及文件 |
|---|---|---|---|---|---|
| `GAP-01` | `R-04` | **P0** | FAIL | `ws_gate.py approve --revoke` 将删除 `.contract_preapproved.json` 嵌套在 `if isfile(receipt_p):` 内，纯预授权任务无法解锁契约冻结 | [`ws_gate.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L602-L626) |
| `GAP-02` | 新发现回归 | **P0** | REGRESSION | `test_harness_v36.py` 等封板夹具通过 `ws_meta.seal_task` 污染生产 `.kb/recipes/` 并被推送提交，导致 `advise` 真实推荐“回归夹具” | [`ws_meta.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L544-L550), [`global-fx-gate.yaml`](file:///data/Agent/xufa/workspace/.kb/recipes/global-fx-gate.yaml) |
| `GAP-03` | `R-18` | **P1** | PARTIAL | `rehabilitate` 仅改状态未归档/清零 `counterexample_tasks`，平反后仍因 `cx >= 2` 永远无法再次晋升 `promote_ready` | [`ws_learn.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L650-L657), [`ws_learn.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L789-L796) |
| `GAP-04` | `R-10` | **P1** | PARTIAL | `_build_recipe` `keywords` 正则仅提英文（纯中文丢空）、`advise`/`ws_memory.py search` trigger 仍整句互包含、`parse_triggers` 漏中文标点、存在死函数 `_tokenize` | [`ws_learn.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L301-L305), [`ws_learn.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L457-L458), [`ws_learn.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L559-L561), [`ws_memory.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L154-L162), [`ws_memory.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L641-L642) |
| `GAP-05` | `R-14`/`R-15` | **P1** | PARTIAL | `ws_meta.py` `resistance_memory_required` 仅看 `mem_via_yaml` 而与 `extracted` 判定脱节；`ws_learn.py audit` 的 `stale_memories_180d` 仍沿用旧 `hits` 口径未统一 | [`ws_meta.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L622-L625), [`ws_meta.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L658-L661), [`ws_learn.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L928-L932), [`ws_memory.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L390-L396) |
| `GAP-06` | `R-01` | **P2** | PARTIAL | `.ws/config.yaml` 中 `tools.python` 与 `tools.rscript` 仍指向不存在路径，导致 `ws_kb.sh check` 每次报 2 条路径 `[WARN]` | [`config.yaml`](file:///data/Agent/xufa/workspace/.ws/config.yaml) |
| `GAP-07` | `R-16` | **P2** | GAP | `test_eal.py` 缺少 `R-02`/`R-03`/`R-04`/`R-05`/`R-08`/`R-12`/`R-13`/`R-18` 多项核心分支单测，且存在未关闭文件句柄的 `ResourceWarning` | [`test_eal.py`](file:///data/Agent/xufa/workspace/.ws/tests/test_eal.py) |

---

## 三、逐项详细分析与修复指南

### GAP-01 (`R-04` FAIL / P0)：纯预授权任务无法通过 `approve --revoke` 解除契约冻结

#### 1. 规划要求
- `R-04` 要求：对通过 pre-approve 自动预授权冻结 `contract.yaml` 的任务，执行 `ws_gate.py approve --task-dir <dir> --revoke` 时必须同步删除 `.contract_preapproved.json`（及若存在的 `.contract_approved.json`），使 [`ws_meta_guard.py`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L201-L209) 解除 `contract.yaml` 的编辑锁定。

#### 2. 实际实现与代码位置
在 [`ws_meta_guard.py#L201-L209`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L201-L209) 中，只存在 `.contract_approved.json` 或 `.contract_preapproved.json` 之一即冻结 `contract.yaml`。然而在 [`ws_gate.py#L602-L626`](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L602-L626) 中，删除 `_ppr`（`.contract_preapproved.json`）被错误地嵌套进了 `if os.path.isfile(receipt_p):` 分支内部：

```python
602:     st = state_dir(task_dir)
603:     receipt_p = os.path.join(st, ".contract_approved.json")
604:     if args.revoke:
605:         if os.path.isfile(receipt_p):
606:             os.remove(receipt_p)
607:             # R-04（EAL v2）：预授权回执同步作废——解锁预授权任务的契约冻结闭环
608:             _ppr = os.path.join(st, ".contract_preapproved.json")
609:             if os.path.isfile(_ppr):
610:                 os.remove(_ppr)
...
624:             return 0
625:         print(json.dumps({"ok": False, "error": "无批准凭据可作废"}, ensure_ascii=False))
626:         return 1
```

#### 3. 实际运行后果
- 对于**纯预授权任务**（只经过 `check-contract` 命中 `preapprove.yaml` 生成 `.contract_preapproved.json`，从未人工跑过 `approve` 生成 `.contract_approved.json`）：
  1. 执行 `ws_gate.py approve --task-dir <dir> --revoke` 时，`os.path.isfile(receipt_p)` 为 `False`。
  2. 命令直接跳到第 625 行返回 `{"ok": false, "error": "无批准凭据可作废"}` 并以 `exit 1` 失败。
  3. `.contract_preapproved.json` 未被移除，任务契约一直处于死锁冻结状态。

#### 4. 修复方案
将 `receipt_p` 和 `_ppr` 解耦为同级独立检查：
1. 在 `if args.revoke:` 内分别检查并删除存在的 `.contract_approved.json` 和 `.contract_preapproved.json`，记录 `revoked_files`（至少删除其一即视为成功）。
2. 若任一回执被删除，再检查更新 `contract.yaml` 的 `approved: true` -> `approved: false`（若原本为 `false` 则保持不变）；在输出 JSON 中如实返回被作废的凭据路径列表。
3. 仅当两者**都不存在**时，才返回 `{"ok": false, "error": "无批准凭据可作废"}` 和 `return 1`。

#### 5. 复核与验证命令
- 静态核查：阅读 `ws_gate.py` 第 602-626 行与 `ws_meta_guard.py` 第 201-209 行。
- 动态验证（修复后）：构造仅含 `.state/.contract_preapproved.json`（无 `.contract_approved.json`）的临时任务目录，运行 `ws_gate.py approve --task-dir <tmp_task> --revoke`，应返回 `exit 0` 且 `.contract_preapproved.json` 被删除；再经 `ws_meta_guard.py` 验证允许编辑 `contract.yaml`。

---

### GAP-02 (新增严重回归 / P0)：回归测试夹具污染生产 `.kb/recipes/` 且已被提交推荐

#### 1. 问题说明
虽然 `R-06` 通过在 `.ws/bin/ws_meta.py` 中对 `seal_task` 接入 `ws_learn.py extract` 修复了“闭环自动沉淀只在文档而未进代码”的问题，但实施时**未隔离测试/回归夹具任务**，导致运行既有回归测试套件（如 `test_harness_v36.py` 中的 `fx_gate`）时直接向工作区生产 `.kb/recipes/` 写入测试数据。

#### 2. 实际证据与代码位置
1. [`ws_meta.py#L544-L550`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L544-L550)：

```python
544:         _learn = os.path.join(ROOT, '.ws', 'bin', 'ws_learn.py')
545:         if os.path.isfile(_learn):
546:             _py = _shutil.which(str(_cfg_get('tools.python', 'python3') or 'python3')) or sys.executable
547:             _tmo = int(_cfg_get('harness.gate_sub_timeout_sec', 120) or 120)
548:             _p1 = _sp.run([_py, _learn, 'extract', '--task-dir', task_dir],
549:                           capture_output=True, text=True, timeout=_tmo)
```

2. 生产 `.kb/recipes/` 已被写入两个夹具 Recipe（并随 `.kb` `a40df8e` 提交推送）：
   - [`global-fx-gate.yaml`](file:///data/Agent/xufa/workspace/.kb/recipes/global-fx-gate.yaml)（325 字节，`recipe_id: global-fx-gate`，`task_pattern: 回归夹具`）
   - `global-fx-gate-2b6e43.yaml`（325 字节；本次验收跑 `python3 .ws/tests/test_harness_v36.py` 时再次被刷新写入，时间戳更新为 `22:18`）
3. `ws_learn.py advise` 实测已将污染内容推荐给用户任务：
   ```text
   $ python3 .ws/bin/ws_learn.py advise --product global --query "guard hook 拦截" --dry-run
   - Recipe global-fx-gate [active] reuse=0 cx=0: 回归夹具
   ```

#### 3. 实际运行后果
- 每次跑 `test_harness_v36.py` 都会在 `.kb/recipes/` 生成或覆写脏 Recipe，污染真实知识库并干扰 `advise` 检索与后续 `promote` 账本。

#### 4. 修复方案
1. **阻断测试夹具污染生产知识库**（建议双保险）：
   - **源头隔离**：在测试套件（如 `test_harness_v36.py` 调用 `seal_task` 的夹具路径）中传入临时/隔离的知识库或环境变量开关（例如 `WS_SKIP_EAL_EXTRACT=1` 或 `--ws-root <tmpdir>`），确保回归夹具不向生产 `.kb/` 写文件；同时不放宽测试断言。
   - **提取防呆**：在 `ws_meta.seal_task`（或 `ws_learn.cmd_extract`）增加保护，若任务位于临时测试目录（如 `/data/tmp/test_harness*`、系统 `/tmp/` 且非明确 `--ws-root` 隔离测试），或 `WS_SKIP_EAL_EXTRACT=1` 时跳过生产知识库沉淀，并在 `eal_status` / 回执中明确标注 skipped reason。（注意：不能误伤 `test_eal.py` 中使用 `tempfile.TemporaryDirectory` 并显式传入 `--ws-root <tmpdir>` 的单元测试。）
2. **清理既有污染数据**：
   - 从 `/data/Agent/xufa/workspace/.kb/recipes/` 删除 `global-fx-gate.yaml` 与 `global-fx-gate-2b6e43.yaml`，检查 `.kb/` 下 `recipes/ledger.json`（及 `.staging`）是否残留 `global-fx-gate*` 记录并一并清理，然后提交到 `.kb` 仓库。

#### 5. 复核与验证命令
- 清理并修复后，先删除污染文件并运行：
  - `python3 .ws/tests/test_harness_v36.py`
  - `ls -la .kb/recipes/ | grep fx-gate`（应无输出）
  - `git -C .kb status -s`（应保持干净）
  - `python3 .ws/bin/ws_learn.py advise --product global --query "guard hook 拦截" --dry-run`（输出中不应再出现 `global-fx-gate` / `回归夹具`）。

---

### GAP-03 (`R-18` PARTIAL / P1)：`rehabilitate` 未归档或重置反例，导致平反后仍永久锁死无法再次晋升

#### 1. 规划要求
- `R-18` 要求新增 `ws_learn.py rehabilitate` 为 `needs_review` 的 Recipe 提供平反回流 `active` 的出口，使其能重新参与 `reuse_count` 累计并在继续稳定复用后达到 `promote_ready`。

#### 2. 实际实现与代码位置
1. [`ws_learn.py#L789-L796`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L789-L796)（`cmd_rehabilitate`）：只把 `status` 改回 `"active"`，没有归档或清空旧 `counterexample_tasks`：

```python
790:         def _mut(data):
791:             r = data.setdefault("recipes", {}).setdefault(args.recipe, {})
792:             r["status"] = "active"
793:             r["rehabilitated_at"] = today()
794:             r["rehabilitation_note"] = note[:200]
795:         ledger_update(ws_root, _mut)
```

2. [`ws_learn.py#L650-L657`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L650-L657)（`cmd_record_usage` 中的晋升判定）：直接统计 `len(rec.get("counterexample_tasks") or [])`：

```python
650:                     cx = len(rec.get("counterexample_tasks") or [])
651:                     if len(entries) >= PROMOTE_THRESHOLD and cx < NEEDS_REVIEW_THRESHOLD \
652:                             and rec.get("status") not in ("promoted", "needs_review"):
653:                         # R-18：仅状态首次跃迁时置位+播报（prev_status 由外层捕获）
654:                         if rec.get("status") != "promote_ready":
655:                             touched["promote_ready"] = True
656:                         rec["status"] = "promote_ready"
```

#### 3. 实际运行后果
- 一个 Recipe 触发 `needs_review` 时，`len(counterexample_tasks) >= NEEDS_REVIEW_THRESHOLD`（当前阈值 `2`）。
- 运行 `ws_learn.py rehabilitate` 后，虽然 `status` 变为 `"active"`，但 `counterexample_tasks` 长度依然 `>= 2`。
- 后续哪怕该 Recipe 再连续成功复用 100 次，第 651 行条件 `cx < NEEDS_REVIEW_THRESHOLD` 永远为 `False`，它**永远无法再次进入 `promote_ready`（更无法进一步 `promote-skill`）**。

#### 4. 修复方案
在 `cmd_rehabilitate` 中：
1. 若 `r.get("counterexample_tasks")` 非空，将其追加归档至 `r.setdefault("archived_counterexamples", [])`（保留历史审计记录，如记录归档时间 `rehabilitated_at` 和原任务列表），并将 `r["counterexample_tasks"] = []`。
2. 同步补充校验：若此前已经因旧反例停在 `needs_review`，平反重置当前周期反例后，`cx` 归 0，后续新反例重新从 0 累计，再复用达到门槛即可正常跃迁到 `promote_ready`。
3. 核对 `ws_learn.py` 中所有展示反例数的逻辑（如 `advise`），确认展示口径与新周期一致或注明历史归档数。

#### 5. 复核与验证命令
- 编写并运行完整生命周期单测：Recipe 累计 2 个反例进入 `needs_review` -> 调用 `rehabilitate` 回 `active` -> 再记录 5 个干净 `reuse` -> 断言 `status == "promote_ready"` 且 `promote_ready_now` 播报正常。

---

### GAP-04 (`R-10` PARTIAL / P1)：中英文分词与 `trigger` 匹配仍不统一，且存在死代码 `_tokenize`

#### 1. 规划要求
- `R-10` 要求统一中英文/混合分词规则（`tokenize_terms`），修复旧分词仅匹配 `[a-z0-9]{2,}` 丢弃中文词元、以及 `trigger` 整句互包含匹配失效的问题。

#### 2. 实际实现与代码位置
当前代码中共有 4 处残留未对齐：
1. [`ws_learn.py#L301-L305`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L301-L305)（`_build_recipe` 自动生成 `keywords`）：仍然使用纯英文正则 `[a-z0-9]{2,}`，纯中文 `task_pattern` 会算出 `keywords: []`：
   ```python
   301:     keywords: List[str] = []
   302:     for tok in re.findall(r"[a-z0-9]{2,}", (slug + " " + product + " " + task_pattern).lower()):
   303:         if tok not in keywords:
   304:             keywords.append(tok)
   305:     keywords = keywords[:8]
   ```
2. [`ws_learn.py#L457-L458`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L457-L458)：保留了与上面相同正则的死函数 `_tokenize`，全文件没有任何调用点（旁边 `cmd_advise` 已经改调 `_mem.tokenize_terms`）：
   ```python
   457: def _tokenize(text: str) -> set:
   458:     return set(re.findall(r"[a-z0-9]{2,}", str(text).lower()))
   ```
3. [`ws_learn.py#L559-L561`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L559-L561)（`cmd_advise` 匹配 memory `trigger`）与 [`ws_memory.py#L641-L642`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L641-L642)（`search` 匹配 memory `trigger`）：仍然按整句规范化字符串互相包含判定（`t in qn or qn in t`），当 `trigger` 是多词短语或与 `query` 词序/修饰语不同步时，极易漏掉命中：
   ```python
   # ws_learn.py L559-561
   559:             trigs = [_mem.normalize_trigger(t) for t in _mem.parse_triggers(item.get("trigger"))]
   560:             qn = _mem.normalize_trigger(args.query)
   561:             hits = sum(1 for t in trigs if t and (t in qn or qn in t))
   ```
   ```python
   # ws_memory.py L641-642
   641:             triggers = [normalize_trigger(t) for t in parse_triggers(item.get("trigger"))]
   642:             trig_hits = sum(1 for t in triggers if t and (t in q_norm or q_norm in t))
   ```
4. [`ws_memory.py#L154-L162`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L154-L162)（`parse_triggers`）：正则 `r"[,;;\s]+"` 中 ASCII `;` 重复写了两次，未包含中文分隔符（`，`、`；`、`、`）：
   ```python
   154: def parse_triggers(v: Any) -> List[str]:
   ...
   161:     return [t for t in re.split(r"[,;;\s]+", str(v)) if t.strip()]
   ```

#### 3. 实际运行后果
- 自动沉淀纯中文任务的 Recipe 时 `keywords` 为空列表，降低后续检索召回。
- 含中文顿号/逗号/分号标量的 `trigger` 不会按词条切分。
- `trigger` 使用组合短语而 query 表达略不同（如多了一个修饰词或换了语序）时，`trig_hits` 退化为 0，未能发挥 `R-10` `tokenize_terms` 词元重合召回能力。

#### 4. 修复方案
1. `_build_recipe` 的 `keywords` 提取改为复用 `_mem.tokenize_terms`（或共享中英文词元提取逻辑），保障中文与混合关键词入库。
2. 删除 `ws_learn.py` 第 457-458 行无用的死函数 `_tokenize`。
3. `parse_triggers` 分隔正则改为 `r"[,;，；、\s]+"`。
4. 在 `ws_memory.py search` 和 `ws_learn.py advise` 匹配 `trigger` 时：保留整串/子串精确命中基础上，对 `trigger` 与 `query` 补充 `tokenize_terms` 词元重合/覆盖判定（至少部分命中权重或阈值），并与既有测试确认分值边界。

#### 5. 复核与验证命令
- 检索确认无 `_tokenize` 死函数残留：`grep -n "_tokenize" .ws/bin/ws_learn.py`。
- 验证纯中文 `task_pattern` 的 Recipe 沉淀产物含非空 `keywords`；验证中文顿号/逗号分隔的 `trigger` 与乱序/短语型 `query` 在 `ws_memory.py search` 与 `ws_learn.py advise` 中均可命中。

---

### GAP-05 (`R-14`/`R-15` PARTIAL / P1)：收尾检查字段语义冲突 & 180 天陈旧记忆统计口径未完全统一

#### 1. 规划要求
- `R-14`：解决 `ws_meta.py seal_task` 检验逻辑与 EAL 自动萃取之间的冲突。
- `R-15`：统一 `ws_memory.py` 与 `ws_learn.py` 的统计读取口径（统一以账本 `effective_hits` / `applied_tasks` 并集为准）。

#### 2. 实际实现与代码位置
两处细节仍不一致：
1. [`ws_meta.py#L622-L625`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L622-L625) 与 [`ws_meta.py#L658-L661`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L658-L661)：
   ```python
   622:     eal_recipe = bool(eal_receipt and eal_receipt.get('ok')
   623:                       and (eal_receipt.get('recipe') or eal_receipt.get('memory_draft')))
   624:     mem_via_yaml = extracted
   625:     extracted = extracted or eal_recipe
   ...
   658:     if resistance and not mem_via_yaml and not no_memory:
   659:         r2['resistance_memory_required'] = ('本任务存在阻力信号（熔断/打回/返工），但尚无关联的'
   660:                                             '.staging 避坑草稿——EAL extract 应已自动起草，'
   661:                                             '请人工补充完善后 promote')
   ```
   当 `resistance=True` 且 `eal_receipt` 创建了 `.kb/recipes/` 的 recipe（但未写 `.kb/memory/.staging/` yaml）时，`memory_check` 汇总的 `extracted` 为 `True`，但下方 `resistance_memory_required` 看的是 `not mem_via_yaml`，导致同一返回结果同时呈现“已提取 (`extracted=True`)”和“尚无关联的 .staging 避坑草稿”两套矛盾信息。
2. [`ws_learn.py#L928-L932`](file:///data/Agent/xufa/workspace/.ws/bin/ws_learn.py#L928-L932)（`cmd_audit` 中的 `stale_memories_180d`）对比 [`ws_memory.py#L390-L396`](file:///data/Agent/xufa/workspace/.ws/bin/ws_memory.py#L390-L396)：
   ```python
   # ws_learn.py L928-932
   928:             rec = (ledger.get("memories") or {}).get(sid) or {}
   929:             legacy = int(item.get("hits", item.get("retrieved_hits", 0)) or 0)
   930:             if int(rec.get("hits") or 0) + legacy == 0 \
   931:                     and _created_epoch(item, fpath) < stale_cut:
   932:                 stale_mems.append(sid)
   ```
   `cmd_audit` 自己手写了 `rec.get("hits") + legacy`，未直接复用 `ws_memory.py` 提供的 `effective_hits(...)` / `union_applied_tasks(...)` 公共函数（且若某条 memory 已在 `applied_tasks` 有应用记录但仅 `hits` 为 0，也可能被判成 stale）。

#### 3. 修复方案
1. 在 `ws_meta.py` 中明确统一 `resistance_memory_required` 与 `extracted` 的边界：若 EAL `extract` 已成功产出 `memory_draft` 或关联 `recipe`，且要提示人工把阻力经验落成 `.kb/memory/.staging/` 避坑规则，应将字段命名或文案与 `extracted` 区分清楚（如明确是“建议将本次 EAL 沉淀补充为避坑 memory 并 promote”），或统一以 `not extracted` 触发缺失告警、`mem_via_yaml` 仅作为提示。
2. 在 `ws_learn.py cmd_audit` 中直接调用 `_mem.effective_hits(item, rec)` 与 `_mem.union_applied_tasks(item, rec)` 判断零使用（仅当有效命中和有效应用均为空且超 180 天才列入 `stale_memories_180d`），彻底消除双套统计逻辑。

#### 4. 复核与验证命令
- 检查 `ws_learn.py cmd_audit` 是否已改为调用 `_mem.effective_hits` / `_mem.union_applied_tasks`（无自写 `legacy = int(item.get("hits", ...))`）。
- 构造带 `resistance=True` 且仅产出 `eal_recipe`（无 `.staging` memory）的测试任务跑 `seal_task`，核查 `memory_check` 与 `resistance_memory_required` 输出语义一致。

---

### GAP-06 (`R-01` PARTIAL / P2)：`.ws/config.yaml` 工具路径仍指向不存在位置，健康检查持续告警

#### 1. 规划要求
- `R-01` 要求配置真实存在的本机解释器路径（消除环境检查报错/告警与硬编码失效路径）。

#### 2. 实际实现与代码位置
[`config.yaml`](file:///data/Agent/xufa/workspace/.ws/config.yaml) 仍配置为：
```yaml
tools:
  python: "/data/softwares/anaconda3/bin/python3.8"  # 本机解释器（EAL-NEW-01 止血：原 python3 链接不存在，实测仅 python3.8）
  rscript: "/usr/local/bin/Rscript"
```
而本机实测 `which python3 Rscript` 结果为 `/usr/bin/python3` 和 `/usr/bin/Rscript`。运行 `bash .ws/bin/ws_kb.sh check` 每次输出两条告警：
```text
[WARN] 配置的 WS_PYTHON=/data/softwares/anaconda3/bin/python3.8 不存在或不可执行，回落 python3
[WARN] 配置的 WS_RSCRIPT=/usr/local/bin/Rscript 不存在或不可执行，回落 Rscript
```

#### 3. 修复方案
将 `.ws/config.yaml` 中的 `tools.python` 与 `tools.rscript` 更新为本机实际可执行路径（或与仓库兼容机制对齐后的动态/有效路径，例如 `/usr/bin/python3` 与 `/usr/bin/Rscript`），并检查是否还有 `.ws/config.example.yaml` 需保持模板说明一致（`config.example.yaml` 若面向跨机器模板则保留占位说明，`.ws/config.yaml` 作为本机生效配置应零 `[WARN]`）。

#### 4. 复核与验证命令
- 运行 `bash .ws/bin/ws_kb.sh check`，确认输出不再包含 `[WARN] 配置的 WS_PYTHON=` 或 `WS_RSCRIPT=`，且返回 `RC=0`。

---

### GAP-07 (`R-16` 覆盖空白与测试卫生 / P2)：核心改造点缺少单元测试，存在 `ResourceWarning`

#### 1. 实际状况
[`test_eal.py`](file:///data/Agent/xufa/workspace/.ws/tests/test_eal.py) 目前包含 15 个测试（`EALG1`~`EALG5`、`G7`、`G9`~`G12`），全部能通过，但以下 v2 新增/修改的核心行为**无单元测试覆盖**：
1. `R-02`：`check_review` 解包 `payload["raw"]`、无图纯文本/脚本生信任务自动放行（不再因缺图误拦截）、区分 `VISUAL_UNVERIFIED:` 前缀与普通文字、`verdict == pass` 强制要求 `block_category == "none"`。
2. `R-03` / `R-04` / `R-05`：preapprove `expected_outputs` 缺失拒绝放行、`.contract_preapproved.json` 被篡改哈希后失效及幂等去重追加（不重复写 `preapprove_usage.jsonl`）、[`ws_meta_guard.py#L185`](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L185) 拦截改写 `.ws/preapprove.yaml` / `.ws/preapprove_usage.jsonl`、`approve --revoke` 解冻纯预授权任务。
3. `R-08`：命中已有 Recipe 时复用只递增计数而不新建/覆写原 Recipe，`null` 字符串参数归一化。
4. `R-12` / `R-13`：`promote-skill` -> `publish-skill` 端到端链路（验证不泄漏日期前缀、拒绝非法格式如 `20261211_slug`）。
5. `R-18`：`rehabilitate` 归档反例后重新达到 `promote_ready` 的完整闭环。
6. **测试卫生**：`test_eal.py` 内多处直接 `open(...).write(...)` 未用 `with` 上下文管理器，运行 unittest 时会产生大量 `ResourceWarning: unclosed file`。

#### 2. 修复方案
- 在修复 `GAP-01` ~ `GAP-05` 的同时，在 [`test_eal.py`](file:///data/Agent/xufa/workspace/.ws/tests/test_eal.py) 中按上述 5 组场景补齐回归单测（使用隔离临时目录 `--ws-root`，不得写入生产 `.kb/`），并将裸 `open(...)` 统一改为 `with open(...)` 或 `Path.write_text(...)`。

---

## 四、建议修复优先级与总体验收清单

### 建议修复顺序
1. **P0（先止血并清理现场）**：
   - 修复 `GAP-01`（`ws_gate.py approve --revoke` 独立清理 `.contract_preapproved.json`）
   - 修复 `GAP-02`（隔离测试夹具对生产 `.kb` 的写入，并清理 `.kb/recipes/global-fx-gate*.yaml` 后提交 `.kb`）
2. **P1（补齐核心闭环与一致性）**：
   - 修复 `GAP-03`（`rehabilitate` 归档反例，恢复重新晋升通道）
   - 修复 `GAP-04`（`_build_recipe` 中文分词、删 `_tokenize`、修 `parse_triggers`、增强 `trigger` 分词命中）
   - 修复 `GAP-05`（对齐 `ws_meta.py` `resistance_memory_required` 语义与 `ws_learn.py cmd_audit` `effective_hits` 口径）
3. **P2（消警与补全回归防线）**：
   - 修复 `GAP-06`（更新 `.ws/config.yaml` 中 `tools.python` / `tools.rscript` 真实路径）
   - 修复 `GAP-07`（补齐 5 组缺口单测并消除 `ResourceWarning`）

### 修复完成后最终全量验收命令

```bash
python3 .ws/bin/ws_agents_sync.py --check
python3 .ws/bin/ws_config.py self-test
bash .ws/bin/ws_kb.sh check
python3 -m unittest discover -s .ws/tests -p 'test_eal*.py' -v
python3 .ws/tests/test_harness_v36.py
ls -la .kb/recipes/ | grep fx-gate || echo "CLEAN: no fx-gate pollution"
git -C .kb status -s
python3 .ws/bin/ws_learn.py audit
python3 .ws/bin/ws_learn.py advise --product global --query "guard hook 拦截" --dry-run
```

**全量通过标准**：
- 上述命令全部 `RC=0`，`test_harness_v36.py` 维持 `FAIL=0` 且运行后 `.kb/recipes/` 无 `fx-gate*` 污染、`git -C .kb status -s` 干净；
- `test_eal*.py` 无 `ResourceWarning` 且覆盖 `GAP-01` ~ `GAP-07` 新增断言；
- `ws_kb.sh check` 无 `WS_PYTHON`/`WS_RSCRIPT` `[WARN]`。
