# Harness 熔断与计数器机制备忘（供评估）

> 记录日期：2026-12-11。当日实测：本会话因 `tool_calls>=50` 两度物理熔断；另录得 DGM 写类
> 工具全文扫描误伤 6 例 + 本文写作时防线 3 再误拦 1 例（共 7 例，已由 v2 补丁修复 DGM 部分，
> 见 `scratch/202612/20261211_guard-cfg-dgm` 卡 `results/dgm_guard_precision_v2.patch.md`，
> 已应用并验收）。本文覆盖"防失控"体系全貌：DGM 自改守卫 + PreToolUse 守卫链 + PostToolUse
> 熔断器。

## 1. 当前机制是什么

防失控体系由 **PreToolUse（事前拦截）** 与 **PostToolUse（事后统计）** 两层钩子组成。

### 1.1 PreToolUse 守卫链（`.ws/bin/ws_hooks_dispatch.py`，每次工具调用先执行）

按顺序执行，任一道 block 即终止（exit 2）：

| 序 | 守卫 | 文件 | 拦什么 |
|----|------|------|--------|
| 0 | 物理熔断锁检查 | ws_hooks_dispatch.py `_check_halt` | 任务级 `<task>/.ws_state/.executor_halted.json` + 会话级 `$WS_TMP_ROOT/ws_executor_halted_<sid>.json`，见锁即拦一切 |
| 1 | 步数天花板 | 同上 `_step_budget` | 累计调用数达 `executor_max_tool_calls`（默认 50）→ 写会话锁并拦 |
| 2 | DGM 自改守卫 | ws_guard_hook.py `handle_pre_tool_use` | 防修改评测/护栏内核、防读真值保险箱、防伪造凭据、防直写任务 META（大小写两道）、防 projects/ 下 rm -rf、脚本卫生 |
| 3 | 命名守卫 | ws_naming_guard.py | 命名规范 |
| 4 | meta 守卫 | ws_meta_guard.py | 直写 .meta.yaml/contract.yaml、契约自批、封印卡只读、未建卡写 scripts//results/ |

连续被 2-4 拦截 ≥`pretool_max_consecutive_blocks`（默认 3）次 → 自动写会话熔断锁（`_consec_block_bump`）。

### 1.2 DGM 自改守卫（ws_guard_hook.py 防线 2，v2 现状）

- **写类工具**（write_to_file/edit_file/replace_in_file）：只判**目标路径参数**（`filePath/target_file/file_path/path` 四键）是否命中 `SEALED_KERNEL_FILES` 清单（ws_bench.py、ws_bio_verifier.py、ws_guard_hook.py、ws_contract.py、.grade_receipt.json、SEALED_KERNEL_MANIFEST.json）→ 命中即拦。正文/文档合法提及不再误伤（v2 修复）。
- **bash**：正则 `(?:>|rm|mv|cp|sed\s+-i|chmod)\s+.*<内核文件名>` → 写动词后出现内核名即拦。
- 另有防线 1（真值保险箱 `.sealed_vault`/`.ground_truth.yaml` 路径级访问，写类只查路径参数、bash 查命令）、防线 3（直写大写 META 任务元数据文件）、防线 4（projects/ 下 rm -rf、shell 重定向覆盖大写 META）、防线 5（scripts//.kb/code/ 多语言混写、脚本套脚本、R 反模式）。

## 2. 如何熔断（5 条触发路径）

| # | 触发源 | 条件 | 阈值来源 |
|---|--------|------|----------|
| 1 | 步数天花板 | 会话累计工具调用 ≥50（**所有工具都计**，见 §3 注意） | `harness.executor_max_tool_calls` |
| 2 | 连续拦截 | PreToolUse 连续被守卫拦 ≥3 次（中间无放行即"连续"） | `harness.pretool_max_consecutive_blocks` |
| 3 | 循环失败 | 连续命令失败 ≥3 次，Level 1 累计 2 次 | `harness.loop_guard_max_failures` |
| 4 | 同脚本返工 | 同一脚本连续改 ≥4 次未成功执行，Level 1 累计 2 次 | `harness.loop_guard_max_script_edits` |
| 5 | 重复错误指纹 / Fast-Fail | 同一错误指纹 ≥3 次；或致命错误第 1 次即停 | 内建常量（MAX_ERR_FP_REPEAT=3 / FATAL_PATTERNS） |

**熔断动作（Level 2）**：双落盘——任务级 `<task>/.ws_state/.executor_halted.json`（能从工具输入推断出任务目录时）+ 会话级 `/data/tmp/ws_executor_halted_<sid>.json`；审计事件追加到任务卡 `.ws_state/loop_events.jsonl`。此后 PreToolUse 第 0 道见锁即拦，Write/Edit/Bash 全部 exit 2。

**升级路径（loop_guard 内部）**：`consec_fail>=3` 或 `err_fp_repeat>=3` 或 `script_edits>=4` → **Level 1**（向会话注入警告上下文 + `trip_count+1`，不清零计数器）；`trip_count>=2`（MAX_TRIP_FOR_HALT）或 `tool_calls>=50` 或致命错误 → **Level 2**。

**解锁**：`python3 .ws/bin/ws_loop_guard.py reset --task-dir <任务目录>`（v2 已增强：同时清 `ws_toolcalls_/ws_loop_state_/ws_blocks_` 计数器文件，可加 `--session <sid>` 精确过滤）。**存在自锁闭环**：熔断后本会话连 reset 命令本身也被第 0 道拦下，故只能由人在终端执行。

## 3. 计数器设计一览

| 文件（$WS_TMP_ROOT=/data/tmp） | 写入者 | 内容 | 清零时机 |
|------|--------|------|----------|
| `ws_toolcalls_<sid>.json` | dispatch `_step_budget`（PreToolUse，每次+1） | `calls` 累计 | 仅 reset；**注意：注释说"写类工具计数"，实现未过滤工具类型，Read/Grep 也消耗额度** |
| `ws_loop_state_<sid>.json` | loop_guard（PostToolUse） | `tool_calls`（同样全计）、`consec_fail`、`script_edits{}`、`err_fp_repeat`、`last_err_fp`、`trip_count` | rc=0 时部分清零（consec_fail/err_fp_repeat/命中的脚本编辑）；trip_count 仅 reset |
| `ws_blocks_<sid>.json` | dispatch `_consec_block_bump` | `consec_blocks` | 有放行即复位（`_consec_block_reset`）；reset 兜底 |
| `ws_executor_halted_<sid>.json` | dispatch / loop_guard | 熔断锁 {halted, reason, ts, session} | 仅 reset / 手删 |
| `<task>/.ws_state/.executor_halted.json` | loop_guard `_write_halt` | 同上（任务级） | 同上 |
| `<task>/.ws_state/loop_events.jsonl` | loop_guard | level1_trip / level2_halt 审计流水 | 不清（只读留档） |

计数器均为**会话粒度**（以 session_id 命名），跨解锁持久存在，reset 才消失；两套步数计数（PreToolUse 的 `ws_toolcalls_` 与 PostToolUse 的 `ws_loop_state.tool_calls`）**独立累计、语义重复**，任一达标即锁。错误指纹规则：取首个含 error/fail/exception/traceback/警告/错误/失败 关键字（或单行输出）的行，归一空白后截 160 字符。

## 4. 优化方案（待评估，均未实施）

| # | 方案 | 改动对象 | 收益 | 代价/风险 |
|---|------|----------|------|-----------|
| A1 | 调阈值：`.ws/config.yaml` harness 段加 `executor_max_tool_calls: 120`（预警自动取 80%=96） | 用户差量配置，零代码 | 立即生效，长会话不再频熔 | 只是延后；超长会话仍会撞 120 |
| A2 | 修语义：步数只计写类工具（Write/Edit），与注释本意一致 | ws_hooks_dispatch.py + ws_loop_guard.py（密封内核） | Read/Grep 不再烧额度，"防执行器暴走"的本意防护理顺 | 又一次内核修改；覆盖面变窄（疯狂读大文件不再受步数约束） |
| B | 解自锁：dispatch 第 0 道对 `ws_loop_guard.py reset` 命令开豁免 | ws_hooks_dispatch.py | Agent 可自解锁，减少人工介入 | 削弱物理锁刚性——熔断后 Agent 若不整改就自解锁，防线形同虚设；需配"熔断后必须用户确认"的软约束 |
| C | 补 DGM bash 正则缺口：`cat >`、`tee`、`python -c`、`dd` 写文件手法 | ws_guard_hook.py | 堵绕过 | 误伤面同步扩大（命令文本含这些词+文件名的合法 bash 会被拦）；当日未动是刻意保守 |
| D | 修 meta_guard 词面量误拦：写命令词（tee/truncate 等）出现在命令**说明文本**里即把全命令的 .yaml token 当写目标；应收紧为"写动词后紧跟目标 token"才判 | ws_meta_guard.py（非密封清单成员） | 消除当日实测误拦（notes 里含 `cat>/tee` 字样即炸） | 改动风险低，需正反例回归 |
| E | 观测性：ControlTower 看板聚合 loop_events.jsonl + 计数器快照 | **已实施**（P2，20261212_p2-snap-halt 卡）：看板任务行 🔴 熔断红标（`scan_tasks` 探测 `.executor_halted.json`）+ `/api/unhalt` 一键人工解锁（armConfirm 二次确认 + `confirm=UNHALT` 双保险，后端唯一动作=`ws_loop_guard.py reset`） | 熔断前可见预警，事后可回放 | 纯新增，无风险 |
| F | 两套步数计数二合一（ws_toolcalls_ 与 ws_loop_state.tool_calls 语义重复） | 两脚本 | 消除双重计数不一致 | 内核改动，收益中等 |

**当日证据**：①两度 `tool_calls>=50` 熔断（21:57 与 23 时许，reason 均落锁文件）；②DGM v1 全文扫描 6 例误伤 + consec_blocks 连锁；③meta_guard 写命令词字面量误拦 `ws_meta.py patch` 一次（去掉说明文字中的字面量后同命令通过）；④本文首稿因含大写 META 字面量被防线 3 误拦一次，改述后通过——防线 3 的载荷全文匹配与 DGM v1 同款问题，可并入方案 D 一并评估。

## 5. P2 落地补充（2026-12-12，任务卡 scratch/202612/20261212_p2-snap-halt）

- **脚本覆写自动快照**：新脚本 `.ws/bin/ws_script_snapshot.py`（永不拦截，恒 exit 0），由 `ws_hooks_dispatch.py` 在三道守卫全部放行后、`_consec_block_reset` 前调用；写类工具（Write/Edit/Bash）覆写任务卡 `scripts/NN_*.{R,py,sh}` 既有文件前，把当前版本复制到 `<task>/.ws_state/backups/<script>.bak`（单份覆写）+ `snapshots.log` 审计行。bash 侧写动词判定：`>`/`>>` 紧跟目标；`tee/cp/mv/rsync/install` 动词段内出现目标；`sed -i` 允许 ≤3 个中间参数；纯读命令与卡外路径不触发。
- **看板熔断观测**：`ws_board.py` `scan_tasks` 增 `halted/halted_reason` 字段；`POST /api/unhalt`（人工二次确认）= 唯一后端动作 `ws_loop_guard.py reset --task-dir <卡>`；`app.js` 任务行红标 + 解锁按钮。该端点仅供浏览器人工触发，不构成 Agent 绕过物理熔断的通道（自锁闭环语义不变）。
