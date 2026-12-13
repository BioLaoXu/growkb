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

**升级路径（loop_guard 内部）**：`consec_fail>=3` 或 `err_fp_repeat>=3` 或 `script_edits>=4` → **Level 1**（向会话注入警告上下文 + `trip_count+1`，不清零计数器）；`trip_count>=2`（MAX_TRIP_FOR_HALT）或 `tool_calls>=50` 或致命错误 → **Level 2**。（v3 落地注记：`tool_calls` 步数硬锁已移除——Track 1 改为单轮 Turn Pause 软暂停且拦第 TURN_MAX+1 次，见 §6.3/§6.5。）

**解锁**：`python3 .ws/bin/ws_loop_guard.py reset --task-dir <任务目录>`（v2 已增强：同时清 `ws_toolcalls_/ws_loop_state_/ws_blocks_` 计数器文件，可加 `--session <sid>` 精确过滤）。**存在自锁闭环**：熔断后本会话连 reset 命令本身也被第 0 道拦下，故只能由人在终端执行。

## 3. 计数器设计一览

> **v3 落地注记（2026-12-12，卡 20261212_fuse-v3-st1）**：下表为 v2 历史现状存档。Fuse v3 起 `ws_toolcalls_`/`ws_loop_state_`/`ws_blocks_` 三族文件**不再写入**，全部合并进唯一状态文件 `ws_fuse_<sid>.json`（规格见 §6.4，落地见 §6.5）；旧族文件仅由 `ws_loop_guard.py reset` 兜底清扫，`ws_executor_halted_<sid>.json` 保留为硬锁兼容锁。

| 文件（$WS_TMP_ROOT=/data/tmp） | 写入者 | 内容 | 清零时机 |
|------|--------|------|----------|
| `ws_toolcalls_<sid>.json` | dispatch `_step_budget`（PreToolUse，每次+1） | `calls` 累计 | 仅 reset；*(2026-12-12 复核勘误：`.codebuddy/settings.json#L41,#L53` 的 `matcher` 为 `Write\|Edit\|Bash\|execute_command\|write_to_file\|replace_in_file`，`Read`/`Grep` 并不进入该钩子；实际导致误熔的根因是跨轮次终身累计+与无进展衰减叠加，详见 §6.1)* |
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

---

## 6. 现行优化方案（A1~F）专业评估与 Fuse v3 底层升级方案（2026-12-12 权威定稿）

### 6.1 根因诊断：为什么把天花板从 50 调到 120 依然难用？

现行熔断器把“防执行器失控”的三类完全不同性质的风险（预算失控、不收敛失控、环境致命失控）全部揉进同一把“会话级终身累积物理硬锁”里，导致 4 项结构性缺陷：

1. **会话终身累计 ≠ 单轮失控预算**：当前 `ws_toolcalls_<sid>.json` 与 `ws_loop_state.tool_calls` 从会话第 1 步终身累加且仅在人工 `reset` 后清零。哪怕每步 `rc == 0`、稳步推进的大任务或长交互会话，在多轮协作后也必然撞破 50/120 天花板；把 50 改成 120 只是把撞墙延后，没有改变模型。
2. **混淆「预算软停顿（Turn Pause）」与「物理硬熔断（Hard Halt）」**：Agent 连续干 40 步正常分析未出错，只是需要停下向用户汇报或确认预算（预算耗尽）；与连续报错死循环 / OOM 崩溃（安全与收敛失控）**完全不是同一回事**。现有机制一视同仁写 `.executor_halted.json` 并要求用户去终端或看板点 `reset`，造成大量无意义的“健康长任务强制人工解锁”。
3. **无进展衰减（Progress-Blind `trip_count`）**：当前 `trip_count` 一旦记满 `1`（例如开局踩过 1 次路径笔误），即便后续数小时、数十步全部成功执行或跨过多个对话轮次，仍永不清零；几小时后偶发 1 次软熔断直接晋升为 Level 2 硬锁。
4. **状态碎片化、双计数与无类型落盘**：4 份独立临时文件（`ws_toolcalls_`、`ws_loop_state_`、`ws_blocks_`、`ws_executor_halted_`）+ PreToolUse 与 PostToolUse 各自独立计数步数 + `ws_hooks_dispatch.py` 读写 JSON 无 `fcntl.flock` 竞态丢写 + 缺失 `session_id` 全部落入 `"anonymous"` 跨进程连坐 + 重复写 21 条相同 `level2_halt` 审计行；且 `.executor_halted.json` 缺少结构化 `reason_type`，导致 [ws_meta.py#L545-L552](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L545-L552) 把“预算触顶”误判为 EAL `method_failed` 扣分（对应 `EAL-FIX-04`）。

### 6.2 对原 §4 方案（A1~F）的逐项专业裁定

| 方案 | 原设想 | 裁定结果 | 原因与替代演进 |
|---|---|---|---|
| **A1** | `.ws/config.yaml` 将 `executor_max_tool_calls` 调至 `120` | ❌ **弃用作为主方案** | 仅把撞墙从 50 延到 120，长会话仍会死锁；改为**滑动单轮预算 `turn_max_tool_calls: 40`**（每轮用户发言自动清零）+ **会话软预警 `session_warn_tool_calls: 200`**（只提醒 `/compact`，永不硬锁）。 |
| **A2** | 步数只计 Write/Edit，过滤 Read/Grep | ❌ **拒绝** | 实核 `.codebuddy/settings.json#L41,#L53` 已只匹配 `Write\|Edit\|Bash\|execute_command\|write_to_file\|replace_in_file`，`Read/Grep` 本就不进钩子；若剔除 `Bash`，将漏防不报错但死循环跑命令的场景。 |
| **B** | `dispatch` 第 0 道对 `ws_loop_guard.py reset` 开豁免 | ❌ **坚决否决** | 豁免自解锁等于废除物理硬锁。采用 **Track 1（Turn Pause 随用户下轮消息自动解除）** 后，健康长任务**不再触发硬锁**，从根源消灭日常手动 `reset` 需求，同时保住真·失控硬锁刚性。 |
| **C** | 补全 DGM Bash `cat >`、`tee`、`python -c`、`dd` 正则 | ⚠️ **保守精准化** | 仅允许以“写动词/内联写文件模式紧跟 `SEALED_KERNEL_FILES`”做精准匹配，避免重演全文本扫描误伤。 |
| **D** | 收紧 `ws_meta_guard.py` 及 DGM 防线 3 词面量误拦 | ✅ **采纳** | 仿照 DGM v2 思路，`_write_targets` 收紧为“去引号与注释后，写动词直接支配 `.meta.yaml`/`contract.yaml` 路径 token”才拦；DGM 防线 3 大写 `META` 同理收紧为路径参数/写入目标校验。 |
| **E** | ControlTower 看板展示熔断状态与人工解锁 | ✅ **已实施，升级适配** | 保留已有 `/api/unhalt` 与红标 UI，升级读取 `reason_type` 区分显示并接收来自 `PreToolUse` 的任务级 `.executor_halted.json`。 |
| **F** | 合并两套步数计数 | ✅ **采纳并升级** | 彻底废弃 4 文件双计数，合并为 **单文件加锁状态机 `$WS_TMP_ROOT/ws_fuse_<sid>.json`**（共享模块 `.ws/bin/ws_fuse.py`）。 |

### 6.3 Fuse v3 底层架构规格（三类失控分治设计）

```text
工具调用 ──► [Track 3 环境致命错误?] ──(exit 137/124/139/<0 或 FATAL_PATTERNS)──► Level 2 硬锁 (env_fatal)
                 │ 否
                 ▼
            [Track 2 不收敛失控?] ──(连败>=3 / 同脚本盲改>=4 / 同错指纹>=3 / 连拦>=3)
                 │                      ├─ trip=1: Level 1 警告 (有效成功或换轮后自动衰减回 0)
                 │                      └─ trip>=2: Level 2 硬锁 (non_converging / pretool_wall)
                 │ 否
                 ▼
            [Track 1 单轮自治预算] ──(turn_calls 累计)
                                        ├─ >=30 (turn_warn_tool_calls): 注入 additionalContext 温和提醒收尾
                                        └─ >=40 (turn_max_tool_calls):  Turn Pause (exit 2 本轮停手汇报，不写硬锁；
                                                                         用户下轮发言由 prompt_guard 自动清零恢复)
```

1. **Track 1 · 预算失控 → 滑动单轮软停顿（Turn Pause，零人工解锁摩擦）**：
   - 新增配置项：`harness.turn_warn_tool_calls: 30`（触发时通过 `additionalContext` 注入温和收敛提醒，不再只写 `stderr`）、`harness.turn_max_tool_calls: 40`、`harness.session_warn_tool_calls: 200`（每超过 100 步注入一次 `/compact` 上下文压缩提示，**永不锁死会话**）。
   - 触及 `turn_max_tool_calls` 时：`ws_hooks_dispatch.py` 置 `ws_fuse_<sid>.json` 的 `turn_paused = True`，返回 `exit 2` + `permissionDecisionReason: "⏸️ 本轮自治步数已达上限（40 步），请向用户汇报当前已产出成果与下一步计划；用户回复任意消息后本轮预算将自动恢复（无需终端 reset）。"`——**严禁写入 `<task>/.ws_state/.executor_halted.json`**。
   - **自动恢复钩子**：[.codebuddy/hooks/prompt_guard.py](file:///data/Agent/xufa/workspace/.codebuddy/hooks/prompt_guard.py)（`UserPromptSubmit`）每次收到用户新消息时，调用 `ws_fuse.py on-user-prompt --session <sid>`：以 `fcntl.flock` 重置 `turn_calls = 0`、`turn_paused = False`、`turn_warned = False`，并在 `not hard_halted` 时执行跨轮 `trip_count = 0` 衰减。用户只需回复 `"继续"` 即可无缝续跑。
   - **向后兼容旧配置**：当本地 `.ws/config.yaml` 仍只写了旧键 `executor_max_tool_calls`（如 `120`）而未显式设置 `turn_max_tool_calls` 时，代码优先使用新键默认值 `40`（并在 `ws_config.py` / `ws_check.sh` 给出一次迁移提示），避免旧配置把单轮天花板拉高回 120 失去单轮防失控作用。

2. **Track 2 · 不收敛失控 → 进展衰减式两级熔断（Level 1 警告 → Level 2 Hard Halt）**：
   - 保留 4 条收敛判据并修复全部实测漏洞：
     - `consec_fail >= loop_guard_max_failures`（默认 3）；
     - `script_edits[fp] >= loop_guard_max_script_edits`（默认 4；`_precise_clear` 先拒绝只读/辅助命令 `ls/head/tail/cat/less/more/wc/grep/rg/stat/file/md5sum/sha256sum/sed -n/ws_table_peek.py`，再要求命令实际以 `Rscript`/`python3`/`bash`/`sh`/`source`/`./` 或路径可执行方式调用目标脚本且 `rc == 0` 才清零）；
     - `err_fp_repeat >= 3`（**改为独立 `if` 判断**，不再藏在 `elif consec_fail >= 3` 下；即使 `rc == 0`，只要 stdout/stderr 含明确报错词 `error|exception|traceback|失败|错误` 且非测试 PASS 上下文，照常提取指纹并累加）；
     - `consec_blocks >= pretool_max_consecutive_blocks`（默认 3，PreToolUse 守卫连续拦截）。
   - **Progress-Aware 进展衰减机制（核心体验升级）**：只要在未触发 Level 2 硬锁（`not hard_halted`）的前提下发生任意一项“有效进展”信号，自动把 `trip_count` 衰减回 `0`：
     - `PostToolUse` 观测到一次非只读脚本/命令真实执行成功（`rc == 0` 且无错误指纹，清零了 `consec_fail` 或命中的 `script_edits`）；
     - 或 `ws_flow.py advance` 成功推进了一个状态机阶段；
     - 或用户在 `UserPromptSubmit` 开启了新一轮对话。
     这样早期偶发 1 次软熔断不会与几小时后的另一次失误隔空拼成 Level 2 意外硬锁；只有**真正原地连续踩坑未恢复**（连续 2 次 Level 1）才升至 Level 2。
   - **Level 2 Hard Halt（无论从 PreToolUse 还是 PostToolUse 触发，双落盘 + 幂等事件）**：
     - 同步写入 `<task>/.ws_state/.executor_halted.json`（含 `halted: true`, `reason_type`, `reason`, `session`, `ts`）与 `ws_fuse_<sid>.json`（`hard_halted = True`）；
     - 追加 `<task>/.ws_state/loop_events.jsonl` 前先检查任务锁或最后一条事件，**若已处于同 `reason_type` + `reason` 的硬锁态则跳过重复追加**，根治 `EAL-NEW-05` 中 21 行重复刷屏。
     - **精准解锁**：`ws_loop_guard.py reset --task-dir <dir>` 优先从 `<task>/.ws_state/.executor_halted.json` 读取 `session` 字段，只清理该会话的 `ws_fuse_<sid>.json`；只有显式传入 `--all-sessions` 时才清理全部会话状态，禁止误杀并发会话。

3. **Track 3 · 环境致命失控 → Fast-Fail（首次即直达 Level 2 Hard Halt）**：
   - 保持 `rc in (137, 124, 139)` / `rc < 0` 或输出命中 `FATAL_PATTERNS` 第 1 次即直落 Level 2；补充在 `rc is None`（宿主仅回文本未回数字退出码）时同样扫描 `FATAL_PATTERNS`，归类 `reason_type: "env_fatal"`。

### 6.4 统一状态文件 `.ws/bin/ws_fuse.py` 与跨模块联动契约

1. **单一状态文件与并发锁**：合并全部会话临时状态为唯一文件 `$WS_TMP_ROOT/ws_fuse_<sid>.json` + `$WS_TMP_ROOT/ws_fuse_<sid>.lock`（全读写走 `fcntl.flock(..., LOCK_EX)`）；当宿主未传 `session_id` 时使用 `pid_<os.getppid()>` 作为 fallback（不再共用 `"anonymous"`）。

```json
{
  "schema_version": 3,
  "session": "c84c2e41...",
  "turn_calls": 12,
  "session_calls": 84,
  "turn_paused": false,
  "turn_warned": false,
  "consec_fail": 0,
  "script_edits": {},
  "err_fp_repeat": 0,
  "last_err_fp": "",
  "consec_blocks": 0,
  "trip_count": 0,
  "hard_halted": false,
  "halt_reason": "",
  "reason_type": "",
  "last_task_dir": "/data/Agent/xufa/workspace/projects/...",
  "updated_at": "2026-12-12T21:00:00"
}
```

2. **`reason_type` 标准枚举与 EAL 联动（闭环 `EAL-FIX-04`）**：
   - 统一枚举：`budget_pause`（仅单轮停顿，不写任务锁）| `non_converging`（脚本/命令不收敛硬锁）| `pretool_wall`（连续撞 PreToolUse 守卫硬锁）| `env_fatal`（OOM/磁盘满/只读/输入缺失）。
   - `ws_meta.py seal`（`EAL` 反例归因）仅在 `loop_events.jsonl` / `.executor_halted.json` 记录为 **`non_converging`** 时记账 `method_failed`；对 `env_fatal`（或原 `budget_pause` / `pretool_wall`）**绝不扣减优质生信配方的成功分**。
3. **方案 D 误拦收紧（[ws_meta_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py) & [ws_guard_hook.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_guard_hook.py)）**：
   - `ws_meta_guard.py` `check_bash()`：先用正则剥除引号内的备注字符串与 `# ...` 注释文本后再检测重定向/写命令支配的 `.meta.yaml` / `contract.yaml` token；`python -c` 检查仅命中真实写入操作。消除 `ws_meta.py patch --note "... tee ..."` 类文本误拦。
   - `ws_guard_hook.py` 防线 3（大写 `META`）保持零修改封存校验与仅检写入目标原则。
4. **Fuse v3 专项验收用例（`FUSE-T1` ~ `FUSE-T7`）**：
   - `FUSE-T1`：连续 40 次健康 `rc=0` 工具调用 → `turn_paused=True` 拦第 41 次，**不生成 `.executor_halted.json`**；触发一次 `prompt_guard.py`（`UserPromptSubmit`）后自动恢复，`turn_calls=0` 放行。
   - `FUSE-T2`：跨多轮累计 220 次健康调用 → 在 ≥200 时仅注入 `/compact` 软提示，永不硬锁。
   - `FUSE-T3`：触发 Level 1 软熔断（`trip_count=1`）后，执行 1 次真实脚本成功（或新轮用户输入）→ `trip_count` 衰减回 `0`；仅连续未恢复才触发 Level 2 硬锁。
   - `FUSE-T4`：`edit x2` → `head scripts/01.R`（保留计数）→ `edit x2` 触发熔断；`Rscript scripts/01.R`（`rc=0`）准确清零。
   - `FUSE-T5`：`rc=0` 但连续 3 次含同一 `Error:` 文本触发 `err_fp_repeat`；`rc=None` 但 stderr 含 `No space left on device` 触发 `env_fatal` 硬锁（单次即停）。
   - `FUSE-T6`：连续 3 次 `PreToolUse` 拦截写盘任务级 `.executor_halted.json`（`reason_type="pretool_wall"`）+ 单条 `loop_events.jsonl`；连续重复触发不刷屏。
   - `FUSE-T7`：`ws_loop_guard.py reset --task-dir <dir>` 仅清目标任务关联会话，保留并发第三方 `ws_fuse_<other>.json`；且 `ws_meta.py seal` 对 `env_fatal` 不扣 EAL 配方分。

### 6.5 落地状态与验收实贴（2026-12-12，卡 scratch/202612/20261212_fuse-v3-st1）

**已落地**：`ws_fuse.py`（新）/ `ws_hooks_dispatch.py` / `ws_loop_guard.py` / `prompt_guard.py` / `ws_meta_guard.py` 方案 D / `ws_script_snapshot.py` FIX-P1-07 / 测试与配置同步。密封内核零改动（防线 3/4 缓议）。全量回归 `test_harness_v36.py` **PASS=81 FAIL=0**（两轮复跑）；Fuse v3 专项验收 `scratch/202612/20261212_fuse-v3-st1/scripts/90_fuse_acceptance.py` **PASS=23 FAIL=0**（实贴见 `results/stage1_acceptance.md`）。

**实现语义对 §6.4 规格的三处精化（均为实测后定稿）**：
1. **单轮预算边界**：`turn_bump` 改为 `turn_calls > TURN_MAX` 才 pause——前 `TURN_MAX` 步全部放行、拦第 `TURN_MAX+1` 次，与 FUSE-T1 权威表述一致；
2. **嵌套 flock 死锁根除**：`ws_fuse.block_bump` 曾在持有 `fuse_state` 锁的 with 块内调用 `hard_halt`（同进程二次 flock 死锁，表现为 PreToolUse 第 3 次连撞时 120s 挂死）——已改为锁内判定、锁外落硬锁；`ws_loop_guard` 同规则；
3. **EX-3 精化**：rc=0 假成功不衰减 `trip_count`/`err_fp_repeat`（假成功不是有效进展），仅清 `consec_fail`；真实成功（输出无错误特征）才全量衰减。

**用例映射**：验收脚本 T1=doc-T1（40 步放行拦第 41 次+prompt 恢复）；T2b=doc-T2（session_warn 仅提醒）；T2=doc-T3（Progress 衰减）；T3=doc-T4（精准清零）；T4=doc-T5 前半（假成功指纹）；T7=doc-T5 后半（rc137/rc=None 致命文本单次即停）；T5=doc-T6（pretool_wall 任务锁+幂等单条事件）；T6=doc-T7 前半（跨会话精准 reset）。

**遗留归口**：doc-T7 后半（`ws_meta.py seal` 对 `env_fatal` 不扣 EAL 配方分）依赖 `reason_type` 感知，归 Stage 2（ws_gate/ws_meta 合并修复）实施；看板展示归 OPT-5/FIX-P2-01。施工期临时阈值 `turn_max=500`（`.ws/config.yaml` 注释已标）待 Stage 2 开工前回 40/30/200。

**复核修复（2026-12-13，卡 scratch/202612/20261213_fuse-v3-fix，依据 docs/fuse-v3-acceptance-audit-and-fix-plan-20261213.md 六项缺陷裁定）**：
- `FUSE-FIX-01`：删除 `ws_hooks_dispatch._check_halt` 的 `ws_loop_guard.py reset` 子串正则后门（实测 `echo PWNED # ws_loop_guard.py reset` 可 100% 穿透硬锁），恢复硬锁零豁免——方案 B 否决维持，解锁唯一入口=用户终端 reset / 看板 `POST /api/unhalt`；`test_eal.py` G12-a2 断言随之反转为拦截；
- `FUSE-FIX-02`：`ws_loop_guard.cmd_reset` 由 None/set() 重载（`bool(set())==False` 死代码致 sweep 分支不可达）重构为显式 `mode = all | targeted | sweep_halted`——fallback 硬锁（无任务锁）经 `--task-dir <任意目录>` 即可清扫，健康并发会话严格保留；
- `FUSE-FIX-03`：`_check_halt` 改用 `infer_task_dir_ex`，仅 `task_src=="path"` 受任务级锁约束——最新 wip 卡残留锁不再跨会话误拦无路径命令；`_fallback_scan_task_dir` 在 `CODEBUDDY_PROJECT_DIR` 存在时仅扫该根，沙箱夹具不外溢真实工作区；
- `FUSE-FIX-04`：`ws_fuse` 模块级 `_cfg` 导包失败触发 NameError（破坏 fail-open）——`MAX_CONSEC_BLOCKS` 移入 try 块、except 兜底 3；
- `FUSE-FIX-05`：`ENV_MAP` 补 `WS_REPORTER_PKG`；
- `FUSE-FIX-06`：持久化专项回归 `.ws/tests/test_fuse_v3.py`（FUSE-T1~T7 + R1~R3 共 10 用例）。

PRE-01 实机结论（子代理独立 session_id 且其 Bash 不触发工作区钩子链 → 熔断连坐不成立）实录见卡 20261212_fuse-v3-st1 `results/pre01_session_isolation.md`。
