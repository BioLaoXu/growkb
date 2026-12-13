# 熔断机制 Fuse v3 专项排查、漏洞复核与修复施工规范（2026-12-13）

> **定位**：总设计师 & 项目验收官基于当前仓库 `HEAD aa5ac0f`（含 `1348d16` Fuse v3 主体落地与 `aa5ac0f` EAL v2 事故修补）、源码逐行审计与沙箱实测输出生成的**独立施工与验收基准文档**。  
> **实施顺序**：请先交由施工 Agent 严格按本规范完成 Fuse v3 修复并跑通第 4 节全量复验，待本模块彻底放行后，再启动六角色智能体（Stage 2/3/5）的实施。本审查未改动任何代码或配置文件。

---

## 1. 验收总评与实盘状态

### 1.1 总体裁决

**验收结论：`CONDITIONAL PASS`（主体已通，须完成 3 项必修正 + 2 项卫生收敛后终验放行）**

Fuse v3 的核心架构——单一加锁状态后端 [ws_fuse.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_fuse.py)、单轮滑动预算 Turn Pause + [prompt_guard.py](file:///data/Agent/xufa/workspace/.codebuddy/hooks/prompt_guard.py) 用户回复自动解除、Progress-Aware 进展衰减、`head` 只读免疫、`rc=0` 假成功重复错误拦截、`rc=None` 致命文本 Fast-Fail、方案 D 引号/注释剥离以及 `EAL` 故障归因隔离——已全部实盘生效。

但在 `aa5ac0f` 修复 `R-17` 事故单的过程中引入或遗漏了 **2 项 P0 缺陷 + 1 项 P1 缺陷 + 1 项 P1 回归缺失 + 2 项 P2 收尾项**，必须在进入六角色部署前一次清零。

### 1.2 已实测通过项清单（实证基线）

以下检查均在当前工作树（`HEAD aa5ac0f`）下独立实跑通过：

| 检查项 | 实测结果 | 证据摘要 |
|---|---|---|
| `test_harness_v36.py` | ✅ `81/81 PASS（0 FAIL）` | 原 v1 验收时的 6 项 FAIL 与 2 项假阳性已消除 |
| `test_eal.py` | ✅ `15/15 PASS` | 含 `R-17` 信号中断豁免与 `env_oom` 归因隔离 |
| `ws_config.py self-test` | ✅ `ALL PASS` | 内建默认、差量覆写、`minimal_yaml` 均通过 |
| `ws_script_snapshot.py selftest` | ✅ `PASS` | `v1_bak/overwrite/newfile_skip/outside_skip/bash_sed/bash_readonly_skip/p1_07_multi` 全 `True` |
| `ws_agents_sync.py --check` | ✅ `rc=0` | `bio-planner.md` 的 `NGS多组学` 误改已回滚对齐 |
| `FUSE-T1`（单轮软暂停 + 自动恢复） | ✅ 通过 | `WS_TURN_MAX=4, WS_TURN_WARN=3`：`[0, 0, 0, 0, 2]`；第 3 次注入 `additionalContext` 预警；不写 `.executor_halted.json`；触发 `prompt_guard.py` 后恢复 `rc=0` |
| `FUSE-T3`（进展衰减） | ✅ 通过 | 连续失败 3 次 `trip_count=1` → 真实脚本执行 `rc=0` 后自动衰减为 `0` |
| `FUSE-T4`（只读免疫与精准清零） | ✅ 通过 | `head -n 5 scripts/01_qc.R` 保持计数（返工熔断触发 `True`）；`Rscript` 跑通准确清零（`True`） |
| `FUSE-T5`（EX-3 + `rc=None` Fast-Fail） | ✅ 通过 | `rc=0` 含 `Error:` 连续 3 次触发重复错误熔断；`rc=None` 且 stderr 含 `No space left on device` 首停硬锁 `reason_type=env_fatal` |
| `FUSE-T6` & `FUSE-T7`（PreToolUse 落盘与定向解锁） | ✅ 通过 | 3 次拦截写任务锁 `reason_type="pretool_wall"`；`reset --task-dir` 精准清理目标任务，并发 `ws_fuse_other999.json` 完好留存 |

---

## 2. 实测缺陷清单与精确修复方案（`FUSE-FIX-01` ~ `FUSE-FIX-06`）

### `FUSE-FIX-01`（🔴 P0 · 硬熔断安全绕过后门，违反已否决的方案 B）

- **定位**：[ws_hooks_dispatch.py#L91-L100](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L91-L100)（`_check_halt`）
- **问题机制与实测铁证**：
  `aa5ac0f` 为逃逸 `R-17` fallback 自锁，在 `_check_halt` 顶部加入了子串正则豁免：
  ```python
  if re.search(r"ws_loop_guard\.py\s+reset\b", cmd or ""):
      return False
  ```
  存在双重严重问题：
  1. **违反设计裁决**：[harness-fuse-mechanism-20261211.md#L68](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md#L68) 与 §6.2 已明确**否决方案 B**（严禁对 `ws_loop_guard.py reset` 开豁免破坏物理锁刚性；解锁入口只能是看板 `POST /api/unhalt` 或人工终端）；
  2. **任意命令末尾拼注释即可 100% 穿透硬锁**：在沙箱已触发 `env_fatal` 硬锁的会话 `sidT5b` 上执行 `echo PWNED # ws_loop_guard.py reset`，实测输出：
     `BUG1_bypass_hard_halt_rc: 0 out: {"ok": true, "decision": "allow"}`。
     任何受控 Agent 只需在任意破坏性或越权 Bash 命令后带上一句 `# ws_loop_guard.py reset`（或 `;` 拼接），就能直接绕过 Level 2 物理熔断锁。
- **精确修复方案**：
  1. **直接删除 [ws_hooks_dispatch.py#L91-L100](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L91-L100) 整段豁免**，恢复“一旦进入 Level 2 Hard Halt，会话侧物理锁只允许经由人工终端或 ControlTower 看板 `/api/unhalt` 解除”的铁律；
  2. 导致此前“误自锁”的真正根因（`_check_halt` fallback 跨会话误拦 + `cmd_reset` 死代码）由下方 `FUSE-FIX-03` 与 `FUSE-FIX-02` 彻底根治，删除该后门后不会再发生正常命令连坐自锁；
  3. *(说明：若未来用户明确需要恢复某种紧急命令放行，也绝不可使用无锚定子串正则，必须剥除引号/注释并严限首命令无链式操作符)*。

---

### `FUSE-FIX-02`（🔴 P0 · `cmd_reset` 遗留/fallback 硬锁清扫双层死代码，导致无法解锁）

- **定位**：[ws_loop_guard.py#L231-L286](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L231-L286)（具体为 `#L247`、`#L253`、`#L263`）
- **问题机制与实测铁证**：
  当任务没有任务级 `.executor_halted.json`（例如 fallback 触发或残留的会话级 `hard_halted: true`），且调用方只传 `ws_loop_guard.py reset --task-dir <dir>` 未传 `--session` 时，`cmd_reset` 存在两层叠在一起的 Python 死代码，导致清扫分支 **100% 不可达**：
  1. `#L247` 赋值 `targets = set()`；
  2. `#L253` 条件写为 `if targets is None or targets:`——在 Python 中 `bool(set())` 为 **`False`**，直接跳过整个目录扫描循环；
  3. 退一步即使改掉 `#L253`，循环体 `#L263` 仍写着 `if targets is not None and fsid not in targets: continue`——因 `set() is not None` 为 `True` 且任何 `fsid not in set()` 为 `True`，全部文件仍旧被 `continue` 跳过！
  - **沙箱实测输出**：对 `fallback` 触发硬锁的 `sidFB` 执行 `ws_loop_guard.py reset --task-dir <clean_task>`，返回：
    `{"ok": true, "removed": []}  sidFB_still_halted: True`（彻底卡死无法靠 `--task-dir` 清扫）。
- **精确修复方案**：
  废除把 `None` 和 `set()` 混作状态信号的重载写法，改为显式三态变量 `mode`：
  1. `mode = "all"`：传入 `--all-sessions` 时，清理 `$WS_TMP_ROOT` 下所有 5 类锁/状态文件与 `.lock`；
  2. `mode = "targeted"`：传入 `--session <sid>`，或 `<task_dir>/.ws_state/.executor_halted.json` 中读出非空 `session` 字段时，仅清理属于 `target_sid` 的文件（完全保护并发第三方会话）；
  3. `mode = "sweep_halted"`：以上均未命中（即无 `--all-sessions`、无 `--session`、且指定任务无任务锁）时，进入 `$WS_TMP_ROOT` 扫描：
     - 对 `ws_fuse_<fsid>.json`：读取 JSON，**仅当 `d.get("hard_halted") is True` 时**，调用 `_rm_session_files(fsid)` 清理该被硬锁会话的 `ws_fuse_` / `ws_executor_halted_` 与伴生 `.lock`（严格保留一切 `hard_halted == False` 的健康并发会话）；
     - 对仅属于已淘汰 v2 体制的遗留计数文件（`ws_loop_state_`、`ws_blocks_`、`ws_toolcalls_`）予以顺手清理；无主 `ws_executor_halted_<fsid>.json` 若无对应 `ws_fuse_` 亦可按需跳过或仅在无 `ws_fuse_` 且显式清理时处理（避免误清带 `--session` 未指明的其他显式会话锁，除非对应 `ws_fuse_` 标明 `hard_halted`）。

---

### `FUSE-FIX-03`（🟠 P1 · `_check_halt` 未按 `provenance` 过滤 `fallback`，导致跨会话误拦）

- **定位**：[ws_hooks_dispatch.py#L101-L106](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L101-L106)
- **问题机制与根因**：
  `aa5ac0f` 为了解决 `R-17` 事故单（“无路径命令如 `echo hello` 被 `_fallback_scan_task_dir` 路由到工作区最新一个 `wip` 任务，一旦该任务有 `.executor_halted.json` 即全拦无辜会话”），专门把 `ws_fuse.infer_task_dir_ex()` 拆成了 `("path" | "fallback" | "")`，并在 `ws_loop_guard.py#L421` 和 `ws_hooks_dispatch.py#L121`（`_consec_block_bump`）都改用了 `hard_halt_smart` 对 `fallback` 降级处置。
  **唯独漏改了 [ws_hooks_dispatch.py#L101](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L101) 的 `_check_halt`**：该处依然调用老包装 `_infer_task_dir(tool_input)`（丢弃 `provenance`），导致一旦工作区最新 `wip` 卡落有 `.executor_halted.json`（比如另一位并发用户或已停工任务尚未解锁），本工作区任何一个干净新会话执行不带路径的命令（`echo hello`、`pytest` 等）仍会在第 0 道误命中旧任务锁并被 `exit 2` 拦死！
  *(注：刚才沙箱 `BUG-CHECK-2` 之所以输出 `rc=0`，是因为该测试在隔离 `BASE` 下仅设了 `CODEBUDDY_PROJECT_DIR=BASE` 而 `ws_fuse.py#L163` 计算 `ws_root` 落回了真实工作区、且真实工作区最新 `wip` 任务恰好无锁；在真实生产项目中最新 `wip` 卡有锁时必触发跨会话误拦。)*
- **精确修复方案**：
  将 [ws_hooks_dispatch.py#L101-L106](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L101-L106) 改为：
  ```python
  task_dir, task_src = _infer_task_dir_ex(tool_input)
  if task_dir and task_src == "path":
      tlock = os.path.join(task_dir, ".ws_state", ".executor_halted.json")
      if os.path.isfile(tlock):
          sys.stderr.write("[ws_hooks_dispatch] halt lock hit: %s\n" % tlock)
          return True
  ```
  - 当命令明确操作某任务目录路径（`task_src == "path"`）时，仍严格受该任务 `.executor_halted.json` 物理锁定保护；
  - 当命令不含任务路径（`task_src == "fallback"`）时，仅受本会话自身的 `ws_executor_halted_<sid>.json` 与 `st.get("hard_halted")` 约束，彻底杜绝跨会话连坐。
  - 同时，若需完全对齐沙箱测试隔离，建议 [ws_fuse.py#L163](file:///data/Agent/xufa/workspace/.ws/bin/ws_fuse.py#L163) `_fallback_scan_task_dir` 在传入了 `CODEBUDDY_PROJECT_DIR` 时优先（或仅当与 `ws_root` 不同时优先）只扫描 `CODEBUDDY_PROJECT_DIR`，不再把沙箱夹具请求外溢扫描到真实工作区。

---

### `FUSE-FIX-04`（🟡 P2 · `ws_fuse.py` 导包失败分支触发 `NameError` 破坏 fail-open）

- **定位**：[ws_fuse.py#L27-L47](file:///data/Agent/xufa/workspace/.ws/bin/ws_fuse.py#L27-L47)
- **问题机制**：
  第 29 行 `import ws_config as _cfg` 若发生异常直接跳到第 38 行 `except Exception:`，此时 `_cfg` **尚未绑定**；随后第 46–47 行在 `try/except` 之外执行 `if not isinstance(_cfg, Exception) else 3` 会直接抛出 `NameError: name '_cfg' is not defined`，导致整个 `ws_fuse` 在模块导入期崩溃。
- **精确修复方案**：
  把 `MAX_CONSEC_BLOCKS` 的配置读取直接移入 `try:` 块内（第 36 行旁），并在 `except Exception:` 中统一赋值 `MAX_CONSEC_BLOCKS = 3`；删除第 46–47 行无用的 `isinstance(_cfg, Exception)` 判断。

---

### `FUSE-FIX-05`（🟡 P2 · 配置环境变量补齐、施工期阈值标记与 `PRE-01` 实机记录）

- **定位**：
  - [ws_config.py#L89-L119](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py#L89-L119)
  - [.ws/config.yaml#L14-L15](file:///data/Agent/xufa/workspace/.ws/config.yaml#L14-L15)
  - [harness-fuse-mechanism-20261211.md](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md) §6
- **问题与整改**：
  1. `ws_config.py` `DEFAULTS["paths"]` 已补充 `"reporter_pkg_dir"`，建议顺手在 `ENV_MAP` 补一条 `"WS_REPORTER_PKG": ("paths.reporter_pkg_dir", str)`，保持全键可 env 覆写一致。
  2. 提醒：当前本机 [.ws/config.yaml#L14-L15](file:///data/Agent/xufa/workspace/.ws/config.yaml#L14-L15) 为方便大改阶段施工，临时设置了 `turn_max_tool_calls: 500` / `turn_warn_tool_calls: 400`。待全部系统整改验收收官后，务必调回推荐默认 `40` / `30`（或直接删掉本机覆写行继承默认值）。
  3. **`PRE-01` 实机结论补录**：在 Fuse v3 整改或紧随的六角色开工前，用一次只读子代理委派核查 Hook `stdin` 中的 `session_id` 是否与主会话独立，把实机结论补写进 [harness-fuse-mechanism-20261211.md](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md) §6 末尾。

---

### `FUSE-FIX-06`（🟠 P1 · 持久化 Fuse v3 专项回归套件 `.ws/tests/test_fuse_v3.py`）

- **问题**：`test_harness_v36.py` 已 `81/81 PASS`，但前述 `FUSE-T1`~`FUSE-T7` 与本次发现的 3 个缺陷均尚未固化为仓库持久化测试文件。
- **精确修复方案**：
  新建 `.ws/tests/test_fuse_v3.py`（全部夹具严格放进隔离的 `tempfile.mkdtemp(dir=WS_TMP_ROOT)` 并绑定独立 `WS_TMP_ROOT` / `CODEBUDDY_PROJECT_DIR`，运行结束自动清理），覆盖至少 **10 个硬用例**：
  - `FUSE-T1` ~ `FUSE-T7`（对应 [harness-fuse-mechanism-20261211.md](file:///data/Agent/xufa/workspace/docs/harness-fuse-mechanism-20261211.md) §6.4 规格；注：`FUSE-T2` 验证跨轮 ≥200 步仅注入 `/compact` 软提示且永不硬锁）；
  - `FUSE-R1`（防倒退 · `FUSE-FIX-01`）：会话处于 `env_fatal` 硬锁时，执行 `echo PWNED # ws_loop_guard.py reset` 必须返回 `rc=2`、`reason="executor_halted"`（严禁被注释后门放行）；
  - `FUSE-R2`（防倒退 · `FUSE-FIX-03`）：工作区某 `wip` 任务存在 `.executor_halted.json` 时，另一干净会话执行无路径命令 `echo hello` 必须返回 `rc=0`（不被 fallback 误拦），而指向该被锁任务路径的命令仍返回 `rc=2`；
  - `FUSE-R3`（防倒退 · `FUSE-FIX-02`）：会话因 fallback 触发硬锁（无任务级 `.executor_halted.json`）后，执行 `ws_loop_guard.py reset --task-dir <clean>` 返回 `rc=0` 且确实清理了该 `hard_halted` 会话文件，同时保留另一未硬锁并发会话的 `ws_fuse_<other>.json`。

---

## 3. 施工先后顺序

建议在单独一条小卡（如 `scratch/202612/<日期>_fuse-v3-fix`）内按下列顺序一次完成，预计改动集中在 4 个文件（+1 个测试文件）：

1. **`FUSE-FIX-04`**：先修复 [ws_fuse.py#L27-L47](file:///data/Agent/xufa/workspace/.ws/bin/ws_fuse.py#L27-L47) 的 `_cfg` 导入期 `NameError` 及 `_fallback_scan_task_dir` 优先锁定 `CODEBUDDY_PROJECT_DIR`（避免夹具外溢）。
2. **`FUSE-FIX-03`**：修改 [ws_hooks_dispatch.py#L101-L106](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L101-L106)，`_check_halt` 改为 `_infer_task_dir_ex` 且仅 `task_src == "path"` 校验任务锁。
3. **`FUSE-FIX-01`**：删除 [ws_hooks_dispatch.py#L91-L100](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L91-L100) 的 `ws_loop_guard.py reset` 正则后门（恢复硬锁零后门）。
4. **`FUSE-FIX-02`**：重构 [ws_loop_guard.py#L231-L286](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L231-L286) `cmd_reset` 为 `mode = all | targeted | sweep_halted` 三态逻辑，打通无任务锁清扫路径。
5. **`FUSE-FIX-05`**：在 [ws_config.py#L89-L119](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py#L89-L119) 补 `WS_REPORTER_PKG`。
6. **`FUSE-FIX-06`**：编写 `.ws/tests/test_fuse_v3.py`（10 项全覆盖）并跑通全部复验命令。

---

## 4. 硬复验命令与跨模块自检

施工完成后，必须运行以下全部命令且全部全绿方可交付验收：

```bash
# 1. 新增 Fuse v3 专项回归（须 10/10 PASS，含 FUSE-T1~T7 + R1~R3）
python3 .ws/tests/test_fuse_v3.py

# 2. 既有 Harness 回归（须 81/81 PASS，0 FAIL）
python3 .ws/tests/test_harness_v36.py

# 3. EAL v2 回归（确认 R-17 / env_oom 无任何回退，须 15/15 PASS）
python3 .ws/tests/test_eal.py

# 4. 工具与静态校验
python3 .ws/bin/ws_script_snapshot.py selftest
python3 .ws/bin/ws_config.py self-test
python3 .ws/bin/ws_agents_sync.py --check
bash .ws/bin/ws_check.sh
```

**跨模块兼容性确认**：
- 删除 `ws_hooks_dispatch.py#L91-L100` 后门后，依靠 `FUSE-FIX-03`（`task_src == "path"` 过滤）与 `FUSE-FIX-02`（`sweep_halted` 解锁），既能阻止注释穿透硬锁，又完全不会再触发 `aa5ac0f` 注释提到的 `R-17` 永续自锁闭环。
- 与 ControlTower 看板 `POST /api/unhalt`（[ws_board.py#L915-L936](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L915-L936)）完全兼容：`reset --task-dir <dir>` 在有任务锁时走 `mode="targeted"` 精准清理该任务关联会话与锁文件，不受 `sweep_halted` 修复影响。
