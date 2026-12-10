# Workspace Harness v3.6 逐项验收审查报告与 Bug 修复施工书（2026-12-10）

> 制定角色：总设计师 & 项目验收官  
> 验收基线与范围：`03353a8`（v3.6 蓝图定稿基线）→ `HEAD d7469ff`（10 个提交，46 个变更文件）  
> 验收结论：**有条件通过——基础框架与安全防线已成型，需先集中修复实测复现的 BUG-1 ~ BUG-6 后按 R-01 ~ R-08 提交复验签收**  
> 使用方式：**请直接将本文档交给实施 Agent——先逐项核对实证行号，再按「三、6 项实测 Bug 修复方案」与「四、进阶优化」施工，完成后按「五、复验 Pass Gate（R-01 ~ R-08）」贴出实跑输出交验。**

---

## 一、总体评价与超预期亮点

对照 [harness-v3-architecture-upgrade-20261210.md](file:///data/Agent/xufa/workspace/docs/harness-v3-architecture-upgrade-20261210.md) 与 `G-01` ~ `G-14` 验收门禁，本次施工核心骨架完整落地，且有以下突出亮点：

1. **红线零突破（`G-01` / `G-08` 全绿）**：`git diff 03353a8..HEAD` 验证 4 个封存内核文件（`ws_guard_hook.py`、`ws_bench.py`、`ws_bio_verifier.py`、`ws_contract.py`）与 `projects/` 下全部历史任务数据均为 **0 字节改动**；`python3 -m py_compile`、`ws_check.sh`、`ws_board.py --self-test`（60 tasks）全部零报错。
2. **规则与 Hook 架构落地扎实（`G-02` / `G-09`）**：[workspace-convention.md](file:///data/Agent/xufa/workspace/.codebuddy/rules/workspace-convention.md) 从 152 行压至 **19 行**，3 份规则文件引用路径 100% 实存；`SessionStart(startup)` 合并单脚本 [session_context.py](file:///data/Agent/xufa/workspace/.codebuddy/hooks/session_context.py) + `PreCompact(manual|auto)` [precompact_snapshot.py](file:///data/Agent/xufa/workspace/.codebuddy/hooks/precompact_snapshot.py) + `UserPromptSubmit` 合并单脚本 [prompt_guard.py](file:///data/Agent/xufa/workspace/.codebuddy/hooks/prompt_guard.py) 两步接力逻辑清晰。
3. **主动工程增值与自查**：
   - `8a0bac6`：新增 `WS_TMP_ROOT`（默认 `/data/tmp`）参数化，减少对根分区 `/tmp` 的依赖；
   - `c429b2b` / `5e7f12f` / `d7469ff`：在 [ws_agents_sync.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_agents_sync.py) 与 [agents.config.yaml](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml) 落地了候选模型列表、激活指针右移/归零（`--model-failed` / `--model-reset`）及 `ListModels` 7 天新鲜度巡检（状态文件 `agents.model_state.json` 已入 `.gitignore`）；
   - `9410a73`：实施自查及时修复了 `ws_gate.py approve` 行尾注释匹配与哈希顺序 Bug。

但在对全部脚本做对抗性边界实测后，定位出 **6 项明确 Bug（含 3 项 P0 级阻断/门禁失效/数据污染问题）**，详列如下。

---

## 二、Pass Gate（G-01 ~ G-14）逐项验收明细表

| 门禁 | 结论 | 实测验证方式与实证结果 | 关联 Bug |
|---|---|---|---|
| **G-01 封存内核零改动** | ✅ **通过** | `git diff 03353a8..HEAD -- .ws/bin/ws_guard_hook.py .ws/bin/ws_bench.py .ws/bin/ws_bio_verifier.py .ws/bin/ws_contract.py` 输出 **0 字节**；`projects/` 改动 **0 字节** | — |
| **G-02 规则瘦身与无断链** | ✅ **通过** | `workspace-convention.md` **19 行**（≤70）；3 份规则引用 `docs/workspace-ops-reference.md`、`.ws/TOOLS.md`、`.ws/templates/contract.yaml.tmpl`、`ROUTER.yaml`、`docs/ngs/*.md` 全部存在 | — |
| **G-03 Hook 补漏与契约自批** | ❌ **未通过** | 常规 `Write` 小写 `.meta.yaml` / `Bash` 重定向 / 纯 `approved: true` 返回 `rc=2`；但 **`approved: true  # user said ok` 与 IDE 工具 `execute_command` 写 `.meta.yaml` 均返回 `rc=0` 放行** | **BUG-4** |
| **G-04 未建卡写代码/封印护栏** | ✅ **通过** | 无 `.meta.yaml` 目录写 `scripts/01_deg_run.R` 返回 `rc=2`；`status: done` 目录写脚本返回 `rc=2`；`wip` 与 `extensions/` 写文件返回 `rc=0` | — |
| **G-05 门禁正反例/拍板/冷审** | ❌ **未通过** | 未 `approve` 时门禁 `rc=1`、非 TTY `approve` `rc=1`、`record-review` `rc=0` 均正常；但 **`ACCEPTANCE.md` 保留未填默认值 `PENDING` 时，`ws_gate.py` 仍返回 `ok: true, gate_score: 1.0`** | **BUG-2** |
| **G-06 `seal` 防绕过与防篡改** | ✅ **通过** | 无回执传 `--grade 0.95` 拒绝（`ok=false`）；改脚本 1 行后 `seal` 拒绝（`ok=false`）；重跑 `record-review` + `ws_gate.py` 后 `seal` 成功并锁定 `results/deg/deg.a_vs_b.sig.tsv` 为 `0o444` | — |
| **G-07 复现清单 (`ws_manifest.py`)** | ❌ **未通过** | 同输入返回 `BIT_IDENTICAL`；但 **`env.kb_head` 恒为 `null`**，且把表头 `c1\tc2` 彻底改为 `X_NEW\tY_NEW\tZ_NEW` 后 `diff` 仍误报 `SCHEMA_MATCH_VALUE_DIFF` | **BUG-5** |
| **G-08 现有系统零回归** | ✅ **通过** | `py_compile`（`.ws/bin/*.py` + `.codebuddy/hooks/*.py`）、`ws_check.sh`、`ws_board.py --self-test`（20 项目 / 60 任务 / 0 pending / 0 duplicates）全部正常退出 | — |
| **G-09 防压缩两步接力实测** | ⚠️ **部分通过** | 有 `contract.yaml` 时 `precompact_snapshot.py` + `prompt_guard.py` 首轮注入 `true`、次轮幂等 `false`；但**老 `wip` 任务无 `contract.yaml` 时 `session_context.py` 仍泄漏 2 行空 `⚡ Active Contract` 头** | **BUG-6.1** |
| **G-10 PostToolUse 熔断实测** | ⚠️ **部分通过** | 3 次 `execute_command` `exit_code=1` 输出 `[false, false, true]`，成功 `rc=0` 后清零；但 **`is_error: true` 无退出码形态与相对路径 `scripts/...` 存在漏计风险** | **BUG-6.5** |
| **G-11 多智能体配置同步与隔离** | ⚠️ **部分通过** | `ws_agents_sync.py --check` (`rc=0`) 与 `--scope user --dry-run` (`rc=0`) 正常，`bio-reviewer.md` 工具严格限于 `[Read, Grep, Glob, ViewImage]`；但 **`--check` 漏检 `enabled: false` 残留 `.md`** | **BUG-6.6** |
| **G-12 实机子代理委派验证** | ❌ **未通过** | `a308f5b` 仅将 `bio-scout`/`bio-reviewer` 设为 `disable-model-invocation: false`；**`bio-executor` 与 `bio-executor-pro` 仍为 `true`（不可委派），阶梯成本模型与 Pro 兜底路由失效** | **BUG-1** |
| **G-13 交付包防泄漏 & 原子回填** | ❌ **未通过** | `ws_pack.sh` 排除清单补齐了 `.ws_state/`、`contract.yaml`、`REVIEW_VERDICT.json`、`run_manifest.json`、`results/logs/`；但 **`ws_meta.py set-deliverable` 把 `synced_to: None` 写入为字符串 `'None'`** | **BUG-3** |
| **G-14 命名与脚本 lint 校准** | ✅ **通过** | 对含 `env.R`、`01_deg_run.py`（注释含 `library()`）、`deg.a_vs_b.sig.tsv`、`smallrna.qc.summary.csv`、`mouse.tpm.violin.png` 的夹具跑 `ws_naming_lint.py` 与 `ws_script_lint.py`，`error_count == 0` 且无 `MISSING_VECTOR_PDF` 刷屏 | — |

---

## 三、6 项实测 Bug 详细机制与修复施工方案

### 🔴 BUG-1（P0 · 架构阻断 · G-12）：`bio-executor` 与 `bio-executor-pro` 仍不可委派，阶梯路由与 Pro 候选池失效

- **实证位置**：
  - [agents.config.yaml#L37-L50](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L37-L50)
  - [agents.config.example.yaml](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.example.yaml)
  - [bio-executor.md#L13](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-executor.md#L13)、[bio-executor-pro.md#L13](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-executor-pro.md#L13)
- **缺陷机制**：
  - 提交 `a308f5b` 的 commit log 已明确实测结论：**CodeBuddy 当前宿主构建中，`disable-model-invocation: true` 会把对应子代理从可委派类型清单中整体移除（而非官方文档所写的“仅隐藏自动选择”）**。
  - 当前 `bio-executor`（低积分模型 `hy4flash-free`）与 `bio-executor-pro`（规划级兜底池 `glm-5.3 > deepseek-v4-pro > minimax-m4 > kimi-k3-2`）仍保持 `disable-model-invocation: true`，导致主控无法将分析执行派给低积分模型执行员，也无法在熔断/返工后升档派给 `bio-executor-pro`，整体退化为 `general-purpose` 子代理，既丢失专属执行 SOP 与熔断系统提示词，又令双层执行架构与 `d7469ff` 配置的用户自定义候选池失效。
- **修复方案**：
  1. 在 [agents.config.yaml](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml) 与 [agents.config.example.yaml](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.example.yaml) 中，将 `bio-executor` 与 `bio-executor-pro` 的 `disable-model-invocation` 均改为 `false`；
  2. 同步修正 `bio-scout` 第 28 行过期注释（原写 `disable-model-invocation: false # 仅允许由主控/规划点名委派`）；
  3. 执行 `python3 .ws/bin/ws_agents_sync.py` 重渲染 `.codebuddy/agents/*.md`，再跑 `python3 .ws/bin/ws_agents_sync.py --check` 确认全部 5 个角色均与配置一致；并在 CodeBuddy 实机验证主控可点名委派 `bio-executor` / `bio-executor-pro`。

---

### 🔴 BUG-2（P0 · 门禁失效 · G-05）：`ws_gate.py check_acceptance()` 被模板标签欺骗，未做图视检仍放行

- **实证位置**：
  - [ws_gate.py#L233-L250](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L233-L250)
  - [ws_acceptance.py#L122-L127](file:///data/Agent/xufa/workspace/.ws/bin/ws_acceptance.py#L122-L127), [#L202-L203](file:///data/Agent/xufa/workspace/.ws/bin/ws_acceptance.py#L202-L203)
- **缺陷机制与实测复现**：
  - `ws_acceptance.py` 生成的 `ACCEPTANCE.md` 默认包含第 203 行：
    `- **Agent 图视检结论（第一道门）**：PENDING — Agent 必须逐图读图视检后回填（配色/元素/图例/英文/占位图同检）`
  - `ws_gate.py` `check_acceptance()` 在检测到 `results/` 下有图后，仅检查 `re.search(r"视检|图检|视觉|读图|visual", text, re.I)`。由于模板标签本身就含“图视检”三字，**任何未做读图视检、保留 `PENDING` 默认文本的 `ACCEPTANCE.md` 都会 100% 命中该正则并放行**。
  - 本次实测对含 `.png` 夹具运行默认 `ws_acceptance.py` 后直接运行 `ws_gate.py`，返回 `ok: true, gate_score: 1.0`。
- **修复方案**：
  1. 在 [ws_gate.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py) `check_acceptance()` 含图分支中，先用正则抽取图视检结论行的值部分：
     ```python
     m = re.search(r"图视检结论[^：\n:]*[：:]\s*(.+)", text)
     placeholder_re = re.compile(r"\b(?:PENDING|TODO|TBD)\b|待填|待补|未检", re.I)
     ```
  2. 若命中该行，抽取 `val = m.group(1).strip()`，要求 `val` 非空、长度 ≥ 4 字符且 `not placeholder_re.search(val)`；
  3. 若文件非 `ws_acceptance.py` 模板生成（未匹配到该标题行），则要求全文命中 `视检|图检|视觉|读图|visual` **且**不匹配 `PENDING\s*[—\-–]|图视检[^。\n]*(?:PENDING|待填|TODO)`；
  4. 增加正反例单测验证：默认 `ws_acceptance.py` 生成结果跑 `ws_gate.py` 必须返回 `ok: false`；带 `--visual-self-check "PASS: 图1/图2配色与图例完整无截断"` 生成后跑 `ws_gate.py` 返回 `ok: true`。

---

### 🔴 BUG-3（P0 · YAML 数据污染 · G-13）：`ws_meta.py set-deliverable` 将 `null` 写成字面字符串 `"None"`

- **实证位置**：
  - [ws_meta.py#L185-L197](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L185-L197), [#L211-L227](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L211-L227), [#L260-L262](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L260-L262)
- **缺陷机制与实测复现**：
  - `set_deliverable()` 组装 `deliver = {'packed': 'foo.tar.gz', 'synced_to': None}` 后传入 `atomic_patch_meta(mp, {'deliverable': deliver})`。
  - `atomic_patch_meta()` L261 直接用 `str(v)` 转成 Python dict repr 字符串 `"{'packed': 'foo.tar.gz', 'synced_to': None}"` 并原样写回 `.meta.yaml`：
    `deliverable: {'packed': 'foo.tar.gz', 'synced_to': None}`
  - **YAML 中 `null` 是关键字，而 `None` 不是**！PyYAML `safe_load()` 读回后变为 `{'packed': 'foo.tar.gz', 'synced_to': 'None'}`（实测 `type(synced_to) == str`），导致未同步到生产目录的任务被判为已有 `synced_to="None"`，污染看板与 `ws_check.sh` 交付体检。
- **修复方案**：
  1. 修改 `atomic_patch_meta()` 与 `_format_meta_value()`：当 `isinstance(v, (list, dict))` 时，**禁止直接 `str(v)`**：
     - 方案 A（推荐 · 最小无侵入且符合 `.meta.yaml` 单行兼容习惯）：用 `json.dumps(v, ensure_ascii=False)` 序列化（JSON 是合法的 YAML 1.2 流式子集，会自动把 `None`→`null`、`True`→`true`、`False`→`false`，且生成单行 `{"packed": "foo.tar.gz", "synced_to": null}`，与旧正则 `_minimal_parse` 及 PyYAML 完全兼容）；
     - 或方案 B：对 `dict` 生成标准两空格块缩进 YAML（`deliverable:\n  packed: ...\n  synced_to: null`），注意此时需确保 `parse_meta()` 无 PyYAML 兜底也能解析两层嵌套缩进 `null`（`parse_meta` 既有实现已支持，但方案 A 更稳妥零歧义）。
  2. 只读排查工作空间已有 `.meta.yaml` 是否已被之前的 `ws_pack.sh` 回填污染过 `'synced_to': None` 字符串（如发现有污染先列出路径汇报用户后再清理）。

---

### 🟠 BUG-4（P1 · 守卫绕过 · G-03）：`ws_meta_guard.py` 与 `PreToolUse` 三处漏拦与路径/白名单漏洞

- **实证位置**：
  - [settings.json#L39-L49](file:///data/Agent/xufa/workspace/.codebuddy/settings.json#L39-L49)、[settings.example.json#L39-L49](file:///data/Agent/xufa/workspace/.codebuddy/settings.example.json#L39-L49)
  - [ws_hooks_dispatch.py#L17-L21](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L17-L21)
  - [ws_meta_guard.py#L26-L42](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L26-L42), [#L98-L170](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L98-L170), [#L201-L223](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L201-L223)
- **实测复现的 3 处缺陷**：
  1. **行尾注释绕过契约自批**：`CONTRACT_APPROVED_TRUE_RE`（L41）写为 `r"^approved:\s*(?:true|yes|1)\s*$"`，不允许行尾注释。实测写入 `approved: true  # user said ok` 到未批准 `contract.yaml` 返回 **`rc=0` 放行**！
  2. **IDE 工具名 `execute_command` 漏拦**：`PostToolUse` 已配 `"Bash|Write|Edit|execute_command|write_to_file|replace_in_file"`，但 `PreToolUse` 的 `settings.json` 仍只写了 `"Write|Edit|Bash"`；且 `ws_meta_guard.py` 的 `BASH_TOOLS` / `TOOL_ALIASES` 与 `ws_hooks_dispatch.py` 的 `TOOL_NAME_ALIASES` 均漏了 `"execute_command"`（也未覆盖 `"write_to_file"` / `"replace_in_file"` 在 `PreToolUse` 触发）。实测传 `tool_name="execute_command"` 执行 `echo x > .meta.yaml` 返回 **`rc=0` 放行**！
  3. **相对路径计算不一致、死代码与 Bash 白名单子串绕过**：
     - `check_write_tool()` L121 用 `os.path.join(root, path)` 拼接相对路径，而 L103、L124、L152 却用 `os.path.abspath(path)`（依赖进程 `cwd`，若 `cwd != root` 会算错 `rel`）；
     - L124 `task_dir = _task_root(...) or os.path.dirname(...)` 导致非任务目录也被赋了值，L150 `if task_dir is None:` 成为永远走不到的死代码；
     - L206 `any(w in cmd for w in BASH_WHITELIST)` 为全局子串匹配，任何 `echo x > .meta.yaml # .ws/bin/ws_meta.py` 或 `python3 -c "open('.meta.yaml','w')..."` 均可绕过。
- **修复方案**：
  1. `CONTRACT_APPROVED_TRUE_RE` 改为：`re.compile(r"^approved:\s*(?:true|yes|1)(?:\s+#.*)?\s*$", re.I | re.M)`；
  2. [settings.json](file:///data/Agent/xufa/workspace/.codebuddy/settings.json) 与 [settings.example.json](file:///data/Agent/xufa/workspace/.codebuddy/settings.example.json) 的 `PreToolUse` matcher 同步更新为 `"Write|Edit|Bash|execute_command|write_to_file|replace_in_file"`；`ws_hooks_dispatch.py` 增补 `"execute_command": "execute_bash"`；`ws_meta_guard.py` 在 `BASH_TOOLS` / `TOOL_ALIASES` 中补全 `"execute_command"`；
  3. `check_write_tool()` 入口统一计算 `abs_path = os.path.abspath(path if os.path.isabs(path) else os.path.join(root, path))`，后续 `_is_below`、`_task_root`、`os.path.relpath` 全用 `abs_path`；用独立变量 `real_task_dir = _task_root(abs_path, root)` 判定是否处于任务区（非任务区跳过步骤 4/5，彻底消除死代码）；
  4. 收紧 `check_bash()`：白名单改为判定首条命令且无链式写入重定向（`re.match(r"^\s*(?:python3?\s+|bash\s+)?(?:\S*/)?\.ws/bin/(?:ws_meta\.py|ws_new_task\.sh|ws_board\.py|ws_gate\.py)\b", cmd)` 且不含 `[;&|]\s*.*>` 及写重定向目标）；补充启发式拦截 `python -c` 含 `(.meta.yaml|contract.yaml)` 且含写意图（`'w'`/`open(`/`write_text`/`Path(`）的命令（同样遵循 `_target_in_workspace` 边界，fail-open）。

---

### 🟠 BUG-5（P1 · 复现清单失真 · G-07）：`ws_manifest.py` 抓不到 `.kb` HEAD、漏比表头变更、缺目录崩溃

- **实证位置**：
  - [ws_manifest.py#L70-L79](file:///data/Agent/xufa/workspace/.ws/bin/ws_manifest.py#L70-L79), [#L138-L139](file:///data/Agent/xufa/workspace/.ws/bin/ws_manifest.py#L138-L139), [#L155-L175](file:///data/Agent/xufa/workspace/.ws/bin/ws_manifest.py#L155-L175)
- **实测复现的 3 处缺陷**：
  1. L73 在 `os.path.join(task_dir, ".kb")` 执行 `git rev-parse --short HEAD`，但 `.kb` 位于工作空间根目录（`WS_ROOT/.kb`），任务目录下并无 `.kb`，导致 **实测 `env.kb_head` 恒为 `null`**；
  2. `diff()`（L165-171）只比较文件名集合是否一致（`same_sets`），完全未对比 `capture()` 已经采集的表格 `header`！**实测把 `a.tsv` 表头从 `c1\tc2` 彻底改成三列 `X_NEW\tY_NEW\tZ_NEW`，`diff` 仍误判为 `SCHEMA_MATCH_VALUE_DIFF`**；
  3. L139 `atomic_write_json(out, manifest)` 写入 `results/run_manifest.json` 前未调用 `os.makedirs(rdir, exist_ok=True)`，对于尚无 `results/` 目录的 L1 工程任务会直接抛出 `FileNotFoundError`。
- **修复方案**：
  1. 通过脚本自身路径推导工作空间根 `WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))`，优先检查 `os.path.join(WS_ROOT, ".kb")`（fallback 到 `WS_ROOT` 自身 Git 仓库或 `task_dir/.kb`）；
  2. `diff()` 对共有表产物逐一校验 `ra[key].get("header") == rb[key].get("header")`，任意表 `header` 不一致即记入 `schema_diff_files`，判定降级为 **`DIVERGED`**（并在 JSON 输出附 `schema_diff_files` 字段明确指出哪张表的列头变了）；
  3. 写 `run_manifest.json` 前补 `os.makedirs(rdir, exist_ok=True)`。

---

### 🟡 BUG-6（P2 · 边界瑕疵与规则一致性，建议本轮一并修完）

1. **老任务泄漏空契约头（`G-09` · [_ws_ctx.py#L57-L83](file:///data/Agent/xufa/workspace/.codebuddy/hooks/_ws_ctx.py#L57-L83)）**：
   - 机制：`_load_contract(task_dir)` 在无 `contract.yaml` 时返回 `None`，但 L61 写成 `c = _load_contract(task_dir) or {}` 并继续拼装 `⚡ Active Contract` 和 `task_dir` 两行注入上下文（实测老 `wip` 任务无契约时仍泄漏 2 行空头）；且多 `wip` 并存时 `find_active_task()` 可能选中没有契约的老任务。
   - 修复：`_load_contract(task_dir)` 返回 `None` 时 `contract_summary_lines()` 直接 `return []`；`find_active_task()` 优先返回**存在 `contract.yaml` 的最新 `wip` 任务**（再回退普通 `wip`）。
2. **`approve --revoke` 未翻回 `contract.yaml`（[ws_gate.py#L340-L348](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L340-L348)）**：
   - 机制：`--revoke` 只删除了 `.ws_state/.contract_approved.json`，未把 `contract.yaml` 中 `approved: true` 改回 `false`。解冻后 Agent 若使用 `Write` 全量覆写修订 `contract.yaml`（仍保留了原文件里的 `approved: true`），会立即被 `ws_meta_guard.py` 自批规则拦死。
   - 修复：`--revoke` 删凭据的同时，原子将 `contract.yaml` 中的 `^approved:\s*true\b` 翻回 `approved: false`。
3. **`ws_gate.py` `profile` 自动推断与 `engineering` 契约校准（[ws_gate.py#L130-L133](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L130-L133), [#L417](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L417)）**：
   - 机制：① 未显式传 `--profile` 时 L417 直接默认 `"bioinfo"`，忽略了 `contract.yaml` 里声明的 `profile: engineering`，导致 L1 任务不加参数就报错缺 `report.html`；② 按蓝图设计，L1 `engineering` 需建极简 `contract.yaml` 并校验 `approved` + 凭据 + `expected_outputs`，当前 `check_contract()` L131 对 `engineering` 整项直接跳过。
   - 修复：`profile = args.profile or (contract.get("profile") if isinstance(contract, dict) and contract.get("profile") in ("bioinfo", "engineering") else "bioinfo")`；`check_contract()` 对 `engineering` 同样执行契约、批准凭据与 `expected_outputs` 校验。
4. **指纹空值短路 & 多物种同名表覆盖（[ws_gate.py#L278](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L278), [#L316](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L316) & [ws_meta.py#L266](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L266)）**：
   - 机制：L316（及 `ws_meta.py` L266）用 `if verdict.get("scripts_sha256") and verdict["scripts_sha256"] != cur:`，若 JSON 中 `scripts_sha256` 被改为 `""` 或 `null` 会跳过校验；另 L278 `check_evidence` 用 `os.path.basename` 建表索引，当任务同时存在 `results/mouse/qc.summary.tsv` 与 `results/rat/qc.summary.tsv` 时后者会静默覆盖前者。
   - 修复：指纹校验改为强制比对（`verdict.get("scripts_sha256") != cur`），`evidence_check` 支持按相对路径（如 `mouse/qc.summary.tsv`）优先匹配，重名 basename 未写前缀时明确报错提示补全子路径。
5. **`ws_loop_guard.py` 盲区（[ws_loop_guard.py#L47-L65](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L47-L65), [#L120](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L120)）**：
   - 机制：若宿主 `tool_response` 只传 `{"is_error": true, "content": "..."}` 而无数字 `exit_code`，`_extract_exit_code()` 返回 `None` 漏计；L120 `"/scripts/" in fp` 漏掉相对路径 `"scripts/01_x.R"`。
   - 修复：`_extract_exit_code()` 补充检查 `resp.get("is_error") or resp.get("isError")`（为真返回 `1`）及 `resp["content"]/["stderr"]` 文本正则；L120 改为 `norm = fp.replace("\\", "/"); if "/scripts/" in norm or norm.startswith("scripts/"):`。
6. **4 处细节修补**：
   - [ws_agents_sync.py#L174-L180](file:///data/Agent/xufa/workspace/.ws/bin/ws_agents_sync.py#L174-L180) `--check` 补上 `elif act == "remove":` 检查禁用角色是否还残留旧 `.md`；L240 `cmd_model_reset` 改 `old = min(pointer_of(state, role), len(cands) - 1)` 防缩短候选列表后 `IndexError`；
   - [prompt_guard.py#L40](file:///data/Agent/xufa/workspace/.codebuddy/hooks/prompt_guard.py#L40), [#L77-L84](file:///data/Agent/xufa/workspace/.codebuddy/hooks/prompt_guard.py#L77-L84) 写 `ws-title-*` 标记前加 `os.makedirs(tmp_root, exist_ok=True)`，压缩重注入优先对比 `.last_compact`/`.last_injected` 文件内 ISO 时间戳，避免同秒/粗粒度 mtime 碰撞；
   - [ws_board.sh#L8-L15](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.sh#L8-L15) 将硬编码 `8792` 改为 `PORT="${WS_BOARD_PORT:-8792}"`（否则改端口启动时 `ss` 杀错进程、探活打错端口）；
   - [README.md#L198-L200](file:///data/Agent/xufa/workspace/README.md#L198-L200) 将插在工具表格正中的引用块移到表格末尾，修复后半张表渲染断表头问题。

---

## 四、4 项进阶工程优化（建议随本轮或 v3.6.1 顺手落地）

1. **打通 `ACCEPTANCE.md` 与 `ws_gate.py` 评分展示**：[ws_acceptance.py#L148-L164](file:///data/Agent/xufa/workspace/.ws/bin/ws_acceptance.py#L148-L164) 目前只认老 `.grade_receipt.json`，导致 v3.6 任务永远显示 `ws_bench 评分：NOT_GRADED`。建议优先读 `.ws_state/.gate_receipt.json`，在 Gate 1 区块展示 `ws_gate` 总分及 8 项分项结论（兼容旧 `.grade_receipt.json`）。
2. **`ws_meta.py` `.meta.rev` 迁移连续性**：[ws_meta.py#L241-L256](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L241-L256) 在 `.ws_state/` 目录新建后直接读 `.ws_state/.meta.rev`（不存在即当 `0`），若老任务根目录已有 `.meta.rev`（如 `rev=5`），新建 `.ws_state/` 会令并发锁版本号回退为 `0`。若 `.ws_state/.meta.rev` 不存在且任务根 `.meta.rev` 存在，应继承（读取或原子迁入）根目录版本号。
3. **补全 `WS_TMP_ROOT` 与备份覆盖面**：[ws_pack.sh#L93](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L93), [#L127](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L127) 与 [ws_backup.sh#L35](file:///data/Agent/xufa/workspace/.ws/bin/ws_backup.sh#L35) 的 `mktemp` 应显式设置 `TMPDIR="${WS_TMP_ROOT:-/data/tmp}"`（`mkdir -p` 后使用）；且 `ws_backup.sh` 建议把 `contract.yaml`、`plan.md`、`.ws_state/*.json` 与 `.codebuddy/agents.config.yaml` 纳入元数据备份范围。
4. **固化一键回归测试 `.ws/tests/test_harness_v36.py`**：把本次 `G-01`~`G-14` 及 `BUG-1`~`BUG-6` 全套纯 `/tmp` 夹具测试固化进仓（零修改 `projects/`），确保后续任何改造均可 3 秒内一键回归。

---

## 五、修复后复验 Pass Gate（R-01 ~ R-08，交验必贴输出）

| 复验编号 | 对应 Bug | 验收命令 / 用例 | 通过硬标准 |
|---|---|---|---|
| **R-01** | BUG-1 | 检查 `agents.config.yaml` 与 `ws_agents_sync.py --check` + 实机委派 `bio-executor` 1 次 | 五角色全 `disable-model-invocation: false`（除非 `enabled: false`）；`--check` 退出 0；实机成功路由至对应候选模型 |
| **R-02** | BUG-2 | 含 PNG 夹具先跑默认 `ws_acceptance.py` 跑 `ws_gate.py`，再填真实视检结论跑 `ws_gate.py` | 默认 `PENDING` 时 `ws_gate.py` **必须失败 (`rc=1`)**；填入结论后通过 (`rc=0`) |
| **R-03** | BUG-3 | `ws_meta.py set-deliverable <tmp_task> --packed a.tar.gz` 后用 `yaml.safe_load` 读取 | `meta["deliverable"]["synced_to"] is None`（`NoneType`，严禁 `'None'`） |
| **R-04** | BUG-4 | 向 `ws_hooks_dispatch.py` 喂入 `approved: true  # ok`、`execute_command` 写 `.meta.yaml`、`echo x > .meta.yaml # ws_meta.py`、非任务区 `docs/contract.yaml` | 前三者全 **`rc=2` (`block`)**，非任务区写 `docs/` 文件 **`rc=0` (`allow`)** |
| **R-05** | BUG-5 | 在含 `.kb` 根工作区下创建无 `results/` 夹具跑 `ws_manifest.py capture`，再改 1 表表头列数跑 `diff` | `kb_head` 非 `null`；无 `results/` 不崩溃；改表头后 `diff` 返回 **`DIVERGED`** |
| **R-06** | BUG-6 | 测无契约 `wip` 调 `session_context.py`；测 `--revoke` 后再写新 `contract.yaml`；测只传 `--task-dir` 的 `engineering` 契约任务；测多物种同名表 `results/{mouse,rat}/qc.tsv` | 无空 `Active Contract` 泄漏；`--revoke` 翻回 `approved: false`；`engineering` 自动识别且检 `expected_outputs`；同名表无覆盖 |
| **R-07** | BUG-6.6 | `ws_agents_sync.py --check` 验证临时改 `enabled: false`；`WS_BOARD_PORT=8799 ws_board.sh start/stop` | `--check` 报出禁用残留 `.md`；`ws_board.sh` 使用 `8799` 探活与停服 |
| **R-08** | 零回归 | `python3 .ws/tests/test_harness_v36.py` + `git diff 03353a8..HEAD -- .ws/bin/ws_guard_hook.py .ws/bin/ws_bench.py .ws/bin/ws_bio_verifier.py .ws/bin/ws_contract.py` | 回归全绿，封存 4 内核与 `projects/` 仍 **0 字节改动** |
