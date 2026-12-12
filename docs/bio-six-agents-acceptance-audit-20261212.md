# 六角色多组学智能体架构部署验收报告与整改规范（2026-12-12）

> [!IMPORTANT]
> **已被 v2.0 权威定稿取代（请勿直接照本初稿施工）**：本文档已完成复核勘误并结合用户三项最终拍板决议，全部升级为唯一施工与审核基准 [bio-six-agents-audit-recheck-and-prompt-engineering-20261212.md](file:///data/Agent/xufa/workspace/docs/bio-six-agents-audit-recheck-and-prompt-engineering-20261212.md)（v2.0）。请后续评估/施工 Agent 直接按该 v2.0 文档执行。

> **审查基准**：对照权威总蓝图 [bio-six-agents-master-blueprint-20261211.md](file:///data/Agent/xufa/workspace/docs/bio-six-agents-master-blueprint-20261211.md)（v1.1，含 `SYS-G1`~`SYS-G13` 与 P0/P1/P2 路线图），核查当前仓库 `HEAD 9025b67`（含 `bd35635`、`ac1e431`、`8e3e324`、`02ece31`、`9025b67` 等提交）、工作树现状、`/data/InHousePackages/reporter` 及沙箱实测结果。  
> **角色定位**：本文档由总设计师 & 项目验收官只读审查生成，供下游施工 Agent 直接按序执行修复并复验；本报告未修改任何代码或配置资产。

---

## 1. 验收总评与裁决（Executive Verdict）

### 1.1 总体裁决

**验收结论：`CONDITIONAL REJECT`（有条件退回整改）**

当前部署已搭起六角色分工、独立报告引擎、两级熔断守卫、脚本覆写快照及看板熔断红标/解锁的主干骨架，但**存在 4 项 P0 阻断缺陷、7 项 P1 重要缺口与 5 项 P2 收尾项**。在 4 项 P0 阻断缺陷修复之前，新流水线无法跑通正常冷审与封版闭环，也无法阻止不良措辞或外部绝对路径经 `report_spec.yaml` / 渲染产物泄漏至客户包。

### 1.2 核查范围与肯定项

- **核查范围**：`.codebuddy/agents.config.yaml`、`.codebuddy/agents/bio-*.md`、`.ws/templates/agents/bio-*.md.tmpl`、`.ws/templates/contract.yaml.tmpl`、`.ws/bin/{ws_gate,ws_delivery_build,ws_report_lint,ws_loop_guard,ws_hooks_dispatch,ws_meta_guard,ws_script_snapshot,ws_config,ws_board}.py`、`.ws/bin/{ws_pack,ws_report}.sh`、`.ws/config.example.yaml`、`.ws/board/app.js`、`.ws/tests/test_harness_v36.py`、`/data/InHousePackages/reporter/R/{spec,context}.R`。
- **已验证的高完成度落地项**：
  1. **六角色工具边界基本到位**：[.codebuddy/agents.config.yaml](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml) 中 `bio-executor` 与 `bio-executor-pro` 均已补齐 `ViewImage`；`bio-reporter` 已装配为 `[Read, Grep, Glob, ViewImage, Write, Edit]` 且**严格移除 `Bash`**；`bio-reviewer` 已配置为双模式（模式 A 冷审 + 模式 B Critic ≤2 轮）。
  2. **双视图隔离与 `results/` SHA-256 校验严密**：[.ws/bin/ws_delivery_build.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L107-L115) 与 [#L205-L213](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L205-L213) 严格核验 `results/` 在装配前后的 SHA-256 不变，且严守蓝图不向 `results/` 镜像写入 `report.html`。
  3. **单渲染入口与封印锁定到位**：[.ws/bin/ws_report.sh](file:///data/Agent/xufa/workspace/.ws/bin/ws_report.sh#L34-L36) 检测到 `report_spec.yaml` 即薄壳 `exec` 至 `ws_delivery_build.py`；[.ws/bin/ws_meta_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L178-L185) 在 `status: done|delivered` 后同步锁定 `delivery/` 与三份声明式文件。
  4. **`reporter` 7 项 YAML 原语已就位（`SYS-G7`）**：核实 [/data/InHousePackages/reporter/R/spec.R](file:///data/InHousePackages/reporter/R/spec.R#L371-L469) 已包含 `explain_inline`、`figure.file`、`kpi.items`、`subsection`/`callout`/`details`/`kv_table` 及相对路径脱敏 `empty_block` 修复。
  5. **P2 快照与看板红标/解锁主体已通**：[.ws/bin/ws_script_snapshot.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_script_snapshot.py) 自检 `6/6 PASS`；[.ws/bin/ws_board.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L915-L936) 与 [.ws/board/app.js](file:///data/Agent/xufa/workspace/.ws/board/app.js#L102-L114) 已接入任务级 `.executor_halted.json` 红标与 `POST /api/unhalt` 二次确认解锁。

---

## 2. 统一门禁逐项验收矩阵（`SYS-G1` ~ `SYS-G13` + 既有回归）

| 门禁编号 | 验证项 | 验收结果 | 实测证据与偏离说明 | 关联缺陷号 |
|---|---|---|---|---|
| **`SYS-G1`** | 硬熔断物理拦截与解锁 | ⚠️ 部分通过 | 存在 `.executor_halted.json` 时 `ws_hooks_dispatch.py pre-tool-use` 拦截返回 `rc=2`、`decision: block`；但 `ws_loop_guard.py reset` 未传 `--session` 时误删全机其他会话状态（实测 `other_session_survived: False`）。 | `ACC-P1-01c` |
| **`SYS-G2`** | `ls`/`head` 不误清脚本编辑计数 | ❌ 未通过 | `ls <dir>` 保留计数（`True`）；但 `head -n 5 scripts/01_qc_stat.R` 因命令含脚本 `basename` 仍触发 `_precise_clear` 清零（实测 `G2_head_script_keeps_count_alert: False`）。 | `ACC-P1-01a` |
| **`SYS-G3`** | Fast-Fail 第 1 次即停 | ✅ 通过 | 模拟 `rc=137` 首次即写 `<task>/.ws_state/.executor_halted.json` 与 `loop_events.jsonl`（注：`rc=None` 纯文本致命错误与 `rc=0` 同错空转需补全，见 `ACC-P1-01b`）。 | `ACC-P1-01b` |
| **`SYS-G4`** | 步数天花板与 `PreToolUse` 撞墙拦截 | ⚠️ 部分通过 | 3 次被 `ws_meta_guard` 拦截后 `PreToolUse` 返回 `rc=2` 与 `/data/tmp/ws_executor_halted_<sid>.json`；但**未写入任务级 `.ws_state/.executor_halted.json` 与 `loop_events.jsonl`**，导致看板红标与 `/api/unhalt` 均不可见；且 `dispatch` 缺 `flock`、`tool_calls` 与 `loop_guard` 语义重复计数。 | `ACC-P1-02`, `ACC-P0-04` |
| **`SYS-G5`** | 六角色模板渲染与最小权限隔离 | ⚠️ 部分通过 | 工具权限与无 `Bash` 隔离 100% 合规；但工作树直接手改了 3 份渲染成品 `.codebuddy/agents/bio-{planner,reporter,scout}.md`，`ws_agents_sync.py --check` 报 3 处漂移；且 `bio-planner.md` 将“6 大多组学”改窄为“NGS多组学”；`agents.config.yaml` 中 `bio-scout`/`bio-planner` `description` 未同步更新。 | `ACC-P0-04`, `ACC-P2-03` |
| **`SYS-G6`** | 科研批判闭环与冷审门禁 | ❌ **未通过（P0）** | `ws_gate.py record-review` 将 Reviewer JSON 包进 `payload["raw"]`，而 `check_review` 直接查顶层键，实测完全合规 JSON 100% 失败（`scientific_critique 缺失或全空`）；另 0 图纯表任务被误拒、同名图 `basename` 碰撞可绕过漏图检测。 | `ACC-P0-01` |
| **`SYS-G7`** | `reporter` 包补丁与 7 原语 | ✅ 通过 | 核实 `/data/InHousePackages/reporter/R/spec.R#L371-L469` 7 项原语及脱敏修复已在盘就位。 | — |
| **`SYS-G8`** | 跨项目统一渲染与门禁兼容 | ❌ **未通过（P0）** | `ws_gate.py#L379` `check_report` 仍写死检查 `results/report.html`，仅生成 `delivery/report.html` 时实测返回 `False` 无法封版；另 `ws_delivery_build.py` 未挂载 `reporter/library` 且硬编码 `Rscript`。 | `ACC-P0-02`, `ACC-P1-03` |
| **`SYS-G9`** | 确定性装配与计算资产隔离 | ⚠️ 部分通过 | `results/` SHA-256 校验通过；但缺失 `delivery/README_交付说明.txt` 生成、重复装配不清理已被清单删除的陈旧交付文件、`manifest.src` 未限制越界路径。 | `ACC-P1-03`, `ACC-P0-03` |
| **`SYS-G10`** | 代码化风格 & 交付闭包硬拦截 | ❌ **未通过（P0）** | `report.md` 检查生效；但 `ws_report_lint.py` C3/C4/C5 **漏扫 `report_spec.yaml`**、`ws_delivery_build.py` 渲染 `delivery/report.html` 后不再复扫 Lint、引用不存在相对路径静默放行、`explain_inline` 为空时跳过列释义告警。实测将 `综上所述` + `🎉` + `01_QC/ghost_fig.png` 写入 `report_spec.yaml` 后 `ws_delivery_build.py --skip-render` 竟 `rc=0` 放行；另 `ws_pack.sh` `delivery/` 分支未排除 dotfiles。 | `ACC-P0-03`, `ACC-P1-07` |
| **`SYS-G11`** | 小白白话文风与真实性抽查 | ⏳ 待实机复核 | 模板规范已对齐蓝图 4.6；需在 P0/P1 修复后以真实多板块生信任务实跑抽查成稿与 `ViewImage` 实效。 | — |
| **`SYS-G12`** | 外部目录独立可复用 | ❌ 未通过 | `ws_delivery_build.py#L85-L86` 强要求 `.meta.yaml`，对无 `.ws/` 的外部项目目录实测直接 `rc=1` 失败退出。 | `ACC-P1-03` |
| **`SYS-G13`** | 大纲 L0 人审与 2 轮 Critic 断路器 | ❌ 未通过 | **全仓零代码实现**：无 `delivery_outline.yaml` `approved: true` 检查，无 `ws_gate.py record-critic` 与 `.ws_state/report_critic_rounds.json` 确定性轮次计数。 | `ACC-P1-05` |
| **回归套件** | `.ws/tests/test_harness_v36.py` | ❌ 未通过 | 实测 `PASS=74 FAIL=6`：失败项为 `R-04d`、`R-04e`、`G-10a2`、`G-11a`、`R-07a3`、`Step02i`。 | `ACC-P0-04` |
| **P1/P2 附加** | PIL 轻量图检 / 快照 / 看板预览 | ⚠️ 部分完成 | PIL 图检零代码；`ws_script_snapshot.py` 在新建未落 `.ws_state/` 的卡上跳过且多目标 Bash 提前 `return`；看板缺 `delivery_outline.yaml` 确认与 `delivery/report.html` 一键预览。 | `ACC-P1-04`, `ACC-P1-06`, `ACC-P2-01` |

---

## 3. 详细缺陷清单与精确修复方案（按 P0 → P1 → P2 排序）

---

### 【P0 阻断缺陷】必须首批修复，否则流水线无法闭环或规则被绕过

#### `ACC-P0-01` · `ws_gate.py record-review` 与 `check_review` 结构契约断裂导致所有冷审必败

- **定位**：
  - [ws_gate.py#L807-L814](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L807-L814)（`cmd_record_review`）
  - [ws_gate.py#L490-L540](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L490-L540)（`check_review`）
- **问题机制与实测证据**：
  1. `cmd_record_review` 将 Reviewer 的裁决 JSON 整体塞入 `payload["raw"]` 子对象中（仅在顶层保留 `verdict`、`round`、`scripts_sha256`、`recorded_at`、`raw`）。
  2. 然而蓝图 P0/CHK-5 升级后的 `check_review`（`L514-L536`）直接在 `verdict` 顶层读取 `scientific_critique`、`block_category`、`visual_assets_checked`，**未解包 `verdict.get("raw")`**！
  3. 实测向 `ws_gate.py record-review` 传入完全符合蓝图 4.5 节 Schema 的裁决 JSON（`rc=0` 落盘后），紧接着调用 `ws_gate.check_review(t6, "bioinfo", "exploratory")` 实测返回：
     `False scientific_critique 缺失或全空（魔鬼代言人质疑为模式A必答项）`。
  4. **连带 3 处逻辑隐患**：
     - **0 图纯表任务误拒（`L522-L523`）**：若 `results/` 下无任何图片（`len(imgs) == 0`），且 Reviewer 按实填写 `visual_assets_checked: []`，`if not isinstance(checked, list) or not checked:` 直接报错拒收。
     - **同名图碰撞绕过（`L532`）**：`os.path.basename(c) == os.path.basename(rel)` 允许仅检查 `mouse/pca.png` 时直接放行 `rat/pca.png`（与 `check_evidence` `BUG-6.4` 同款问题，已在证据校验修复却在图审回归）。
     - **枚举未收紧（`L519`）**：`block_category` 仅检查非空字符串，未校验属于 `{none, recipe_premise_mismatch, method_failed, coding_bug, visual_issue, env_oom, other}`。
- **精确修复方案**：
  1. 在 `check_review` 解析 `REVIEW_VERDICT.json` 后构造语义视图 `data = verdict.get("raw") if isinstance(verdict.get("raw"), dict) else verdict`（兼容平铺与 `raw` 包裹两种形态）；从顶层读取 `verdict`、`round`、`scripts_sha256`，从 `data` 读取 `scientific_critique`、`block_category`、`visual_assets_checked`。
  2. 对 `results/` 下图片扫描 `imgs` 后：
     - 当 `len(imgs) == 0` 时，允许 `visual_assets_checked == []`（只要 `isinstance(checked, list)`）；当 `len(imgs) > 0` 时要求 `checked` 非空。
     - `norm_checked` 与 `imgs` 统一规范化为相对 `task_dir` 的 POSIX 路径（去前导 `./`），比对条件收紧为 `c == rel`（仅当 `c` 不含 `/` 且 `imgs` 中该 `basename` 唯一时才允许按 `basename` 回退）。
  3. 校验证据 `block_category` 属于 `{"none", "recipe_premise_mismatch", "method_failed", "coding_bug", "visual_issue", "env_oom", "other"}`（`pass` 时建议为 `"none"`），否则报错阻断。

---

#### `ACC-P0-02` · `ws_gate.py check_report` 仍硬编码 `results/report.html`，新流程无法过门禁封版

- **定位**：[ws_gate.py#L375-L388](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L375-L388)（`check_report`）
- **问题机制与实测证据**：
  1. 蓝图 2.3 节明确新流程由 `ws_delivery_build.py` 渲染至 `delivery/report.html` 且**严禁向 `results/` 镜像写入**（`SYS-G9`），并注明“旧门禁路径兼容由 `ws_gate.py` 直接读取 `delivery/report.html` 解决”。
  2. 当前 `check_report`（`L379`）仍写死 `hp = os.path.join(task_dir, "results", "report.html")`。
  3. 实测存在 `report.md` 与 `delivery/report.html`、但 `results/report.html` 不存在时，`ws_gate.check_report(t6, "bioinfo")` 返回：
     `False results/report.html 不存在或空（ws_report.sh 渲染）`。
- **精确修复方案**：
  1. 在 `check_report` 中定义：
     - `spec_p = os.path.join(task_dir, "report_spec.yaml")`
     - `hp_delivery = os.path.join(task_dir, "delivery", "report.html")`
     - `hp_legacy = os.path.join(task_dir, "results", "report.html")`
  2. 判定规则：若存在 `report_spec.yaml`（新声明式交付链），强制要求 `hp_delivery` 存在且非空（杜绝退回旧 HTML 蒙混）；否则按 `hp_delivery` 优先、`hp_legacy` 回退的顺序检视（支持无 `report_spec.yaml` 的老任务向后兼容）。
  3. 保留 `report.md` 存在性及 `_check_md_tables(rp)` 对齐校验。

---

#### `ACC-P0-03` · `ws_report_lint.py` 与 `ws_delivery_build.py` 存在 5 处高危漏检与陈旧文件残留

- **定位**：
  - [ws_report_lint.py#L133-L223](file:///data/Agent/xufa/workspace/.ws/bin/ws_report_lint.py#L133-L223)
  - [ws_delivery_build.py#L118-L204](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L118-L204)
- **问题机制与实测证据**：
  1. **`report_spec.yaml` 完全逃脱 C3/C4/C5 检查**：`ws_report_lint.py` 的 Emoji（`L156`）、AI 套词（`L164`）、比喻（`L178`）循环只扫描 `(delivery/report.html, report.md)`，**完全未扫描 `report_spec.yaml`**！
  2. **`ws_delivery_build.py` 仅在渲染前跑 Lint，渲染后从不复查（执行序倒置）**：`ws_delivery_build.py#L146-L155` 先跑 `ws_report_lint.py`，直到 `#L160-L203` 才渲染生成 `delivery/report.html`。因此无论是 `report_spec.yaml` 传入的 AI 套词/Emoji，还是 `reporter` R 包在渲染期可能注入的路径/文本问题，均在渲染后的 `delivery/report.html` 上零检查！实测构造含 `综上所述` + `🎉` + `01_QC/ghost_fig.png` 的 `report_spec.yaml`，运行 `ws_delivery_build.py --skip-render` 返回 **`rc=0`** 顺利放行！
  3. **幻觉相对路径被闭包校验静默放行**：`ws_report_lint.py#L149-L153` 仅在“文件不在 `delivery/` 且恰好在 `task_dir/` 存在”时才报错；若 `bio-reporter` 写了不存在的幻觉相对路径（如 `01_QC/ghost_fig.png`），或 `table.file` / `figure.file` / `table.join` / `kpi.table` 引用了带 `.txt` 扩展名或纯文件名（不含 `/`）的缺失交付物，`ref_token_re`（要求至少含 1 个 `/` 且不含 `.txt`）直接静默跳过。
  4. **`explain_inline` 为空时列释义检查自动失效**：`ws_report_lint.py#L217` 写的是 `if missing and explain_keys:`——一旦 `report_spec.yaml` 中压根没写任何 `explain_inline`，`explain_keys` 为空集合，整段告警逻辑彻底哑火，且完全未结合 `TableExplain.xlsx` 已有列名。
  5. **二次装配残留陈旧交付文件**：`ws_delivery_build.py#L118` 只 `makedirs(delivery, exist_ok=True)` 并覆盖写入，若第 2 轮 `delivery_manifest.yaml` 删减了某些多余文件，旧文件仍残留在 `delivery/` 中并被 `ws_pack.sh` 打包发给客户。
- **精确修复方案**：
  1. **`ws_delivery_build.py` 装配洁净化 + 双端 Lint**：
     - 在 Step 4（copy2 建树）前，先扫描 `delivery/` 下所有既有文件（保留稍后生成的 `.delivery_sha256.json`/`README_交付说明.txt`/`report.html` 外），对比本次 `manifest` 的 `target` 集合，删除已从清单剔除的陈旧文件与空子目录；
     - 若存在 `report_spec.yaml` 且运行了渲染（Step 6 之后、`results/` SHA 断言之前），**必须对已生成的 `delivery/report.html` 再执行一次 `ws_report_lint.py`**，任何 `ERROR` 均阻断返回非零码（`skip_lint` 时跳过）。
  2. **`ws_report_lint.py` 补全闭包与文本审计**：
     - C3/C4/C5 扫描目标扩展为 `(spec_p, "report_spec.yaml")`, `(html_p, "delivery/report.html")`, `(md_p, "report.md")`（其中对 `spec_p` 按 YAML 字符串值迭代或原文扫描行号，避免匹配 YAML 键名）；
     - 闭包校验拆成两层：① 对 `report_spec.yaml` 结构化块键（`figure.file`、`table.file`、`table.join`、`kpi.table`）结合 `section.dir` 拼接，**必须**在 `delivery/` 中真实存在（不存在即 `ERROR DELIVERY_CLOSURE_MISSING`）；② `ref_token_re` 补充 `.txt` 后缀，命中路径在 `task_dir/` 存在却未进 `delivery/` 报 `DELIVERY_ABSENT_FROM_PACKAGE`，两处皆不存在且非明确 URL/版本字符串时报 `DELIVERY_REF_NOT_FOUND`（`ERROR`）；
     - C5 列释义覆盖率检查：去掉 `and explain_keys` 的自杀条件；当 `delivery_manifest.yaml` 或 `report_spec.yaml` 存在且 `delivery/` 下有 `.tsv/.csv/.txt` 表时，先读取 `reporter` 内置表列名全集或配置白名单（若无法读取 R `TableExplain.xlsx`，可缓存一份轻导出列白名单或支持在 `ws_config` 配置常用基础列名集合），叠加 `explain_inline` 后统计真实未解释列；即使 `explain_inline` 为空也给出准确 `EXPLAIN_COVERAGE WARN`；清理 `L189-L190` 空循环。

---

#### `ACC-P0-04` · 既有回归套件 `test_harness_v36.py` 出现 6 项 FAIL，配置与渲染模板同步破裂

- **定位**：
  - [ws_config.py#L63-L73](file:///data/Agent/xufa/workspace/.ws/bin/ws_config.py#L63-L73) vs [config.example.yaml#L72-L84](file:///data/Agent/xufa/workspace/.ws/config.example.yaml#L72-L84)
  - [.codebuddy/agents/bio-{planner,reporter,scout}.md](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-planner.md) vs [.ws/templates/agents/bio-*.md.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/agents/bio-planner.md.tmpl)
  - [test_harness_v36.py#L112-L135](file:///data/Agent/xufa/workspace/.ws/tests/test_harness_v36.py#L112-L135) & [#L305-L307](file:///data/Agent/xufa/workspace/.ws/tests/test_harness_v36.py#L305-L307)
- **问题机制与实测证据**：
  实测 `python3 .ws/tests/test_harness_v36.py` 报 **`PASS=74 FAIL=6`**：
  1. **`Step02i`（`drift=['harness']`）**：`config.example.yaml` 在 `02ece31` 新增了 `executor_max_tool_calls: 50`、`executor_warn_tool_calls: 40`、`pretool_max_consecutive_blocks: 3`，但未同步写入 `ws_config.py` `DEFAULTS['harness']`（同时 `ws_delivery_build.py#L32` 读取的 `paths.reporter_pkg_dir` 也未在 `ws_config.py` 与 `config.example.yaml` 注册！）。
  2. **`G-11a` & `R-07a3`（`agents sync --check rc!=0`）**：工作树中有人直接手改了 3 份渲染成品（`bio-planner.md` 将“6 大多组学通用科学不变量”意外窄化为“NGS多组学通用科学不变量”，`bio-reporter.md` 改字、`bio-scout.md` 改字），未改 `.tmpl` 也未跑 `ws_agents_sync.py`，导致 `ws_agents_sync.py --check` 返回 `rc=1` 漂移，且下次 sync 将直接覆盖这些手改。
  3. **`R-04d` & `R-04e`（非任务区 `docs/` 与 `contract` 放行失败 `rc=2`）**：`test_harness_v36.py` 的 `dispatch()` 测试未隔离 `WS_TMP_ROOT`，同一测试流程前序（或其它无 `session_id` 调用）累计写入 `/data/tmp/ws_toolcalls_anonymous.json` / `ws_executor_halted_anonymous.json` 后，第 0 道 `_check_halt("anonymous")` 把后面所有未传 `session_id` 的测试全部以 `rc=2` 拦截！这也同时暴露了生产风险：**任何不传 `session_id` 的 CLI/Subagent 都会共享同一个 `"anonymous"` 会话锁，互相连坐熔断**。
  4. **`G-10a2`（熔断后计数清零断言过时）**：v2 故意修复 EX-1（Level 1 触发后不清零 `consec_fail` 而是保留计数并发出预警），测试 `test_harness_v36.py#L307` 仍用旧 v1 语义 `st.get("consec_fail") == 0` 断言，导致必然 FAIL。
- **精确修复方案**：
  1. 同步更新 `ws_config.py` `DEFAULTS` 与 `ENV_MAP`：在 `harness` 补齐 `executor_max_tool_calls: 50`、`executor_warn_tool_calls: 40`、`pretool_max_consecutive_blocks: 3`，并在 `ws_config.py` + `config.example.yaml` 双向注册 `paths.reporter_pkg_dir: "/data/InHousePackages/reporter"`（与 `WS_REPORTER_PKG` env 映射）。
  2. 将 `.codebuddy/agents/` 中合理的文案微调合回 `.ws/templates/agents/bio-*.md.tmpl`（注意**回滚** `bio-planner.md` 中“NGS多组学”的窄化误改，恢复“6 大多组学通用科学不变量”），然后执行 `python3 .ws/bin/ws_agents_sync.py`，使 `--check` 恢复 `rc=0`。
  3. 在 `ws_hooks_dispatch.py` / `ws_loop_guard.py` 中：当未获取到宿主 `session_id` 时，回落到 `ppid` 隔离键（如 `"pid_%d" % os.getppid()`，或由 `--session` 显式传入）而非全局唯一共享 `"anonymous"`；同时在 `test_harness_v36.py` 中为临时夹具隔离 `WS_TMP_ROOT`。
  4. 更新 `test_harness_v36.py#L305-L308`（`G-10a2`）以对齐蓝图 v2 语义：断言第 3 次失败后 `consec_fail == 3` 且 `trip_count == 1`（保留计数），再失败 1 次后 `trip_count == 2` 并落盘 `.executor_halted.json`。

---

### 【P1 重要缺口】核心免疫能力或交付门禁存在漏洞，需紧随 P0 落地

#### `ACC-P1-01` · `ws_loop_guard.py` 存在 `head` 误清零、EX-3 死代码及 `reset` 误删跨会话文件三项缺陷

- **定位**：
  - [ws_loop_guard.py#L255-L264](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L255-L264)（`_precise_clear`）
  - [ws_loop_guard.py#L353-L381](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L353-L381)（`rc==0` 与 `err_fp_repeat` 分支）
  - [ws_loop_guard.py#L281-L305](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L281-L305)（`reset` 子命令）
- **问题机制与实测证据**：
  1. **`head/cat` 查看被改脚本误清 `script_edits`（`SYS-G2` FAIL）**：`_precise_clear` 只检查脚本 `basename` 是否出现在 `command` 中。当 Agent 执行 `head -n 5 .../scripts/01_qc_stat.R`、`cat scripts/01_qc_stat.R`、`grep foo scripts/01_qc_stat.R`、`wc -l` 等只读窥探命令时，`rc==0` 直接删掉了 `script_edits[fp]`！实测 `G2_head_script_keeps_count_alert: False`。
  2. **EX-3“退出码 0 但连续相同报错空转”完全是死代码（实测 `EX3_rc0_repeat_alert: False`）**：
     - `L353-L357` 只要 `rc == 0` 就强制重置 `err_fp_repeat = 0` 并跳过 `_error_fingerprint` 检查；
     - `L372` 与 `L377` 把 `elif consec_fail >= 3` 和 `elif err_fp_repeat >= 3` 放在互斥分支且阈值均为 3，由于 `consec_fail` 总先达到或同步达到 3，即使 `rc != 0`，`error_fingerprint` 分支也几乎不可达；
     - 另 `rc is None`（`L351`）直接 `pass`，若宿主返回纯文本致命报错（`FATAL_PATTERNS`）但无数字退出码，Fast-Fail 会漏防。
  3. **`reset` 未传 `--session` 时误删其他并发会话计数器（`SYS-G1` 隐患）**：`ws_loop_guard.py reset --task-dir <dir>` 会删除 `WS_TMP_ROOT` 下**所有** `ws_executor_halted_*`、`ws_loop_state_*`、`ws_toolcalls_*`、`ws_blocks_*` 文件（包括看板 `/api/unhalt` 调用时也是不带 `--session` 调用的！），实测独立第三方会话 `ws_loop_state_otherSession999.json` 被误删（`other_session_survived: False`）。
- **精确修复方案**：
  1. `_precise_clear` 增加两道校验：① 命令首段/管道段动作若属于只读/辅助命令集合 `{"ls","head","tail","cat","less","more","wc","grep","rg","stat","file","md5sum","sha256sum","lsattr","ws_table_peek.py"}` 或 `sed -n` 时，**禁止清零**；② 仅当命令实际以解释器或可执行形态调用脚本（如匹配 `(?:^|[;&|]\s*)(?:Rscript|python3?|bash|sh|source|\./|\S+/)...<basename>`）时才清零对应 `script_edits[fp]`。
  2. `rc == 0` 分支：仅当 `text` 中提取不到错误指纹（`_error_fingerprint(text) == ""`，注意 `rc==0` 仅对含明确报错词 `error|exception|traceback|失败|错误` 且非测试/预期 PASS 上下文的行提指纹，避免把普通 `print` 误判）时才重置 `err_fp_repeat = 0`；否则累加 `err_fp_repeat` 并在独立 `if` 分支触发 `error_fingerprint` 熔断（不互斥隐藏在 `elif consec_fail >= 3` 之下）。此外在 `rc is None` 时补充检查 `FATAL_PATTERNS`。
  3. `reset` 子命令：优先从 `<task>/.ws_state/.executor_halted.json` 读取记录的 `"session"` 字段并精准只清该 `session` 的 `/data/tmp/ws_*_<sid>.json`；仅在显式传入 `--all-sessions` 时才清理全部临时文件。

---

#### `ACC-P1-02` · `ws_hooks_dispatch.py` 的 `PreToolUse` 熔断不落任务锁/事件，且存在竞态与双重步数计数

- **定位**：[ws_hooks_dispatch.py#L105-L178](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L105-L178) & [#L248-L285](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L248-L285)
- **问题机制与实测证据**：
  1. `ws_hooks_dispatch.py` 在 `_step_budget`（≥50 步）或 `_consec_block_bump`（连续拦截 ≥3 次）触发时，仅调用 `_write_session_halt(sid, reason)` 写 `/data/tmp/ws_executor_halted_<sid>.json`，**从未调用任务级 `.ws_state/.executor_halted.json` 落盘，也从未追加 `.ws_state/loop_events.jsonl`**！实测 `G4` 连续 3 次被 `ws_meta_guard` 拦截后，只有会话锁文件，看板 `scan_tasks()` 完全看不到 `🔴 熔断`，点击 `/api/unhalt` 也会报“该任务没有任务级熔断锁”（P2 看板与 P0 熔断在 `PreToolUse` 路径上是断链的）。
  2. `_step_budget` 与 `_consec_block_bump` 读写 `ws_toolcalls_<sid>.json` / `ws_blocks_<sid>.json` **未加 `fcntl.flock`**，并行工具调用时会丢计数。
  3. **双重步数计数与 40 步预警无效**：`ws_hooks_dispatch.py` 在 `ws_toolcalls_<sid>.json` 计 1 次，`ws_loop_guard.py` 又在 `ws_loop_state_<sid>.json` 计 1 次；且 40 步预警仅写 `sys.stderr.write(...)`（未注入 `additionalContext`，Agent 看不到预警）。
- **精确修复方案**：
  1. 当 `_step_budget` 或 `_consec_block_bump` 触发熔断时，复用 `_infer_task_dir(tool_input)`（或从前序操作缓存 `ws_last_task_<sid>.json`），同时写 `<task>/.ws_state/.executor_halted.json` 与追加 `.ws_state/loop_events.jsonl`（保持与 `ws_loop_guard.py` 完全一致的 payload 结构）。
  2. 为 `ws_hooks_dispatch.py` 的临时状态文件读写增加 `fcntl.flock` 文件锁。
  3. 统一两处步数计数口径或让 `ws_loop_guard.py` 复用 `ws_toolcalls_<sid>.json` 单一计数器（避免重复）；40 步预警时在 allow 输出中附带 `hookSpecificOutput.additionalContext`，让 Agent 在触顶前收到温和提示。

---

#### `ACC-P1-03` · `ws_delivery_build.py` 缺 `README_交付说明.txt`、缺独立模式、R 路径加载有隐患

- **定位**：[ws_delivery_build.py#L83-L204](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L83-L204)
- **问题机制与实测证据**：
  1. **缺失 `delivery/README_交付说明.txt` 生成**：蓝图 2.1 stage 4 明确要求按章节输出 `delivery/README_交付说明.txt`，实测 `G10_README_exists: False`。
  2. **阻断 `SYS-G12` 外部无 `.meta.yaml` 目录复用**：`L85-L86` 写死 `缺少 .meta.yaml（须为任务卡目录）`，实测对独立项目目录执行 `--skip-render` 直接 `rc=1` 失败。
  3. **R 包加载与可配置性瑕疵（`L167-L187`）**：
     - 未读取 `ws_config.get("tools.rscript", "Rscript")`，硬编码 `"Rscript"`；
     - 未把 `file.path(pkg, "library")` 预置进 `.libPaths()`（即 `reporter/README.md` 官方私库安装位）；
     - 解析 `DESCRIPTION` `Imports` 时直接按 `,` split，若将来某依赖带版本约束如 `ggplot2 (>= 3.4.0)` 会直接 `library()` 失败，需先 `sub("\\s*\\(.*$", "", ...)` 剥离版本括号与换行。
  4. **`manifest.src` 未限定在 `task_dir` 之内**：`L98` 允许 `manifest.src` 写绝对路径把任意服务器文件拷贝进客户 `delivery/`，存在数据越界打包风险。
- **精确修复方案**：
  1. 在建树完成后，由 `delivery_manifest.yaml`（提取 `target` 与可选 `desc`/`summary` 字段，若存在 `delivery_outline.yaml` 可读章名）确定性生成 `delivery/README_交付说明.txt`（纯相对路径，按章节分组列清每个文件用途）。
  2. 新增 `--standalone` 标志（或当 `.meta.yaml` 不存在时自动切入 standalone 模式并输出 stderr 提示），跳过 `.ws_state/` 回执落盘，使外部项目目录一键复用 `ws_delivery_build.py`（满足 `SYS-G12`）。
  3. 修正 R 调用：从 `ws_config.get("tools.rscript", "Rscript")` 取解释器；R 脚本头部加 `lib_priv <- file.path(pkg, "library"); if (dir.exists(lib_priv)) .libPaths(c(lib_priv, .libPaths()))`；解析 `DESCRIPTION` 用 `trimws(sub("\\s*\\(.*$", "", strsplit(..., ",")[[1]]))`。
  4. 校验 `manifest.src` 的 `os.path.realpath(src_abs)` 必须位于 `os.path.realpath(task_dir)` 之内（除非显式传入 `--allow-external-src`）。

---

#### `ACC-P1-04` · `ws_gate.py` 缺失蓝图 3.2 第 6 项“PIL 轻量图像检查”

- **定位**：[ws_gate.py#L490-L540](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L490-L540)（或 `check_acceptance` / `check_review`）
- **问题机制与实测证据**：全仓检索 `PIL` / `Image.open` 为 0 命中。蓝图 Part III 3.2 第 6 项与 P1 路线图第 4 项要求“新增轻量 PIL 图像检查（防空白图/零尺寸异常）”，目前完全未实现，0 字节或纯白空白 PNG 只要 `visual_assets_checked` 填了名字就能通过。
- **精确修复方案**：
  在 `ws_gate.py` 新增 `_check_images_sanity(task_dir)`（挂载在 `check_acceptance` 或独立子检内）：遍历 `results/` 与 `delivery/` 下的 `.png/.jpg/.jpeg`（排除 `logs/`）：
  1. 检查 `os.path.getsize(p) > 0`；
  2. 若系统安装 Pillow（`from PIL import Image`），调用 `img = Image.open(p); img.verify()` 后重新打开检查 `w, h = img.size`（均须 `>= 10`），并对 `img.convert("RGB").getextrema()` 检查是否全部通道 `min == max`（纯单色空白图直接报 `BLANK_IMAGE` 失败）；
  3. 若无 Pillow 环境，fail-open 降级检查 PNG/JPEG 魔数头（`\x89PNG` / `\xff\xd8\xff`）与最小字节阈值。

---

#### `ACC-P1-05` · `SYS-G13` 大纲 L0 人审门禁与 2 轮 Critic 确定性断路器零代码实现

- **定位**：[ws_delivery_build.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py)、[ws_gate.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py)
- **问题机制与实测证据**：
  蓝图 5.3 节 `SYS-G13` 明确约定两项**确定性载体**（非 Prompt 语义）：
  1. `delivery_outline.yaml` 头部 `approved: true` 由用户侧确认后才允许成稿；
  2. `.ws_state/report_critic_rounds.json` 由主控/脚本确定性计数 Critic 轮次，满 2 轮熔断停机交人定夺。
  当前仓库全仓搜索 `delivery_outline` 与 `report_critic_rounds` 仅在模板/白名单中提及，**无任何代码校验 `delivery_outline.yaml` 批准状态，也无脚本写/判 `.ws_state/report_critic_rounds.json`**。
- **精确修复方案**：
  1. **`ws_delivery_build.py` 大纲 L0 门禁**：若任务目录存在 `delivery_outline.yaml`（复杂报告启用了大纲停顿），装配前解析其顶层 YAML，若 `approved` 不为 `True` 则报错阻断（支持传入 `--allow-unapproved-outline` 供预览草稿使用），并在 `ws_meta_guard.py` 对 `delivery_outline.yaml` 增加防 Agent 自写 `approved: true` 的拦截（同步提供 `ws_gate.py approve-outline --task-dir <dir>` 用户确认命令或由主控在用户回复确认后登记）。
  2. **`ws_gate.py record-critic` 子命令**：接收 `--task-dir`、`--verdict-json '<json>|@file'`，校验 JSON 结构符合模式 B `{approved, issues, priority_fixes}`，原子读写 `<task>/.ws_state/report_critic_rounds.json`（记录 `rounds` 列表与 `round_count`）。当 `round_count >= 2` 且 `approved is not True` 时，输出 `circuit_open: true` 与提示 `"Critic 已达 2 轮硬上限，停止自动润色并交人类定夺"`。

---

#### `ACC-P1-06` · `ws_script_snapshot.py` 两处边界漏拍（新卡缺 `.ws_state/` 跳过、多目标命令提前 `return`）

- **定位**：[ws_script_snapshot.py#L156-L157](file:///data/Agent/xufa/workspace/.ws/bin/ws_script_snapshot.py#L156-L157) & [#L170](file:///data/Agent/xufa/workspace/.ws/bin/ws_script_snapshot.py#L170)
- **问题机制**：
  1. `L156-L157` 写有 `if not os.path.isdir(state_dir): continue`：某些历史任务卡或刚 `ws_new_task.sh` 建好却尚未跑过门禁/契约的卡，目录下还没有 `.ws_state/`，导致 `scripts/` 覆写快照静默失效（实际上 `L146` 已经校验过 `.meta.yaml` 存在！）。
  2. `L170` 在 `for cand in _candidate_paths(tool, text):` 循环体末尾直接 `return 0`，若单条 Bash 命令（如 `cp a.R b.R` 或 `sed -i ... 01_a.R 02_b.R`）命中多个候选脚本，只快照第 1 个就退出。
- **精确修复方案**：
  1. 删除 `L156-L157` 的 `if not os.path.isdir(state_dir): continue`（保留 `.meta.yaml` 与 `realpath` 位于 `scripts/` 之下的双重校验，直接允许 `os.makedirs(bdir, exist_ok=True)`）。
  2. 将 `L170` `return 0` 移出 `for` 循环之外，并在 `_candidate_paths` 对候选列表去重且在 `snapshot` 内对已处理 `real` 路径去重，确保单条 Bash 覆写多脚本时全量留存快照。

---

#### `ACC-P1-07` · `ws_pack.sh` `delivery/` 打包分支未排除 dotfiles 且缺 `--include-scripts` 长参数

- **定位**：[ws_pack.sh#L26-L37](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L26-L37) & [#L126-L139](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L126-L139)
- **问题机制与实测证据**：
  1. `L138-L139` 的 `find "$t/delivery" "$t/scripts" -type f ! -name '*.tar.gz' ! -name '*.zip' -print0` **未加 `! -name '.*'`**！未来一旦在 `delivery/` 放置内部隐藏校验文件（如 `.delivery_sha256.json` 或 `.DS_Store`），会被直接打进客户包。实测 `find` 确认 `.delivery_sha256.json` 会被收录。
  2. `L138` 无条件扫 `"$t/scripts"`（仅在循环里跳过），若用户明确按蓝图 2.1 stage 5 文档描述传长参数 `--include-scripts`（目前只认 `-S`），`getopts` 会报未知选项报错。
- **精确修复方案**：
  1. `delivery/` 分支的 `find` 增加 `! -name '.*'` 排除全部隐藏文件，且仅在 `include_scripts -eq 1` 且 `-d "$t/scripts"` 时追加扫描 `"$t/scripts"`。
  2. 在 `getopts` 前增加简易长参数预处理（把 `--include-scripts` 转为 `-S`），保持向后兼容与文档一致。

---

### 【P2 完善与工程卫生】看板体验、配置同步与文档细节

- **`ACC-P2-01` · P2 看板仍缺蓝图 5.2 第 2 项的“大纲确认”与“`delivery/report.html` 一键预览”**
  - **定位**：[.ws/bin/ws_board.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py)、[.ws/board/app.js](file:///data/Agent/xufa/workspace/.ws/board/app.js)
  - **现状**：`9025b67` 已实现熔断红标与 `/api/unhalt` 解锁，但看板尚未提供 `delivery_outline.yaml` 审阅确认入口与 `delivery/report.html` 优先预览（现有报告查看仅查 `results/report.html`）。
  - **建议修复**：在 `ws_board.py` 报告查看/预览路由优先提供 `delivery/report.html`（回落 `results/report.html`）；新增 `POST /api/approve-outline`（或交付清单概览弹窗）将确认写回 `delivery_outline.yaml`。

- **`ACC-P2-02` · `.ws/templates/contract.yaml.tmpl` 缺 `client_deliverables` 示例字段**
  - **定位**：[.ws/templates/contract.yaml.tmpl#L24-L30](file:///data/Agent/xufa/workspace/.ws/templates/contract.yaml.tmpl#L24-L30)
  - **现状**：模板只有 `expected_outputs`，缺少蓝图 1.4/2.1 强调的 `client_deliverables` 显式区隔字段，容易让 `bio-planner` 混为一谈。
  - **建议修复**：在模板第 25 行后补 `client_deliverables: []  # 明确交付给客户的终态产物（留空=由 bio-reporter 从 expected_outputs 裁剪，不含中间表）`。

- **`ACC-P2-03` · `.codebuddy/agents.config.yaml` 中 `bio-scout` 与 `bio-planner` 的 `description` 未同步蓝图定位**
  - **定位**：[.codebuddy/agents.config.yaml#L29](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L29), [#L36](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L36)
  - **现状**：`bio-scout` 仍写“探查生产目录、表头”，未提多组学与样本配对/尺度；`bio-planner` 仍写“制定 contract.yaml 与 plan.md”，未提模式 B 中途刹车与结题复盘职责（这会影响主控自动路由识别）。
  - **建议修复**：更新两处 `description` 为多组学/双模式准确描述，并执行 `ws_agents_sync.py`。

- **`ACC-P2-04` · 代码清理与小细节**
  - [ws_loop_guard.py#L257](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L257)：未使用变量 `words = ...` 应删除。
  - [ws_report_lint.py#L46](file:///data/Agent/xufa/workspace/.ws/bin/ws_report_lint.py#L46) 与 [#L189-L190](file:///data/Agent/xufa/workspace/.ws/bin/ws_report_lint.py#L189-L190)：未使用的 `REF_EXTS` 常量与无作用的 `for s in _iter_strings(spec): pass` 空循环应清理；同时把 `CLICHE_ERROR_RES` 等配置化词表支持从 `.ws/config.yaml` 可选追加覆写。

- **`ACC-P2-05` · 缺失六角色蓝图（`SYS-G1`~`SYS-G13`）自动化回归测试文件**
  - **现状**：`.ws/tests/` 目前只有 `test_harness_v36.py`（v3.6/v3.7 套件），新落地的 `ws_delivery_build.py`、`ws_report_lint.py`、`ws_loop_guard` v2（`SYS-G1`~`G4`）、`ws_gate.py check_review`（`SYS-G6`）、`delivery_outline`（`SYS-G13`）均无持久化回归用例。
  - **建议修复**：新增 `.ws/tests/test_six_agents_v11.py`，将 `SYS-G1`~`SYS-G13` 与 `ACC-P0/P1` 修复全部固化为可重复运行的自清理单元测试（测试中隔离 `WS_TMP_ROOT`）。

---

## 4. 建议施工先后顺序与复验清单

### 4.1 推荐施工批次

1. **第一批（解除 P0 阻断，立即开工）**：
   - `ACC-P0-01`（修通 `ws_gate.py record-review` 与 `check_review` 口径）
   - `ACC-P0-02`（修通 `ws_gate.py check_report` 支持 `delivery/report.html`）
   - `ACC-P0-03`（`ws_delivery_build.py` 删旧文件+渲染后复检 + `ws_report_lint.py` 扫 `report_spec` 文本、结构化闭包、`explain_inline` 默认告警）
   - `ACC-P0-04`（对齐 `ws_config.py`、合并三份 Agent 模板并 sync、隔离测试与未命名会话锁、更新 `G-10a2` 断言）
2. **第二批（补齐 P1 核心免疫与缺席门禁）**：
   - `ACC-P1-01`（`ws_loop_guard.py` `_precise_clear` 只读免疫、EX-3 生效、`reset` 按会话精准清理）
   - `ACC-P1-02`（`ws_hooks_dispatch.py` 落任务锁/事件 + `flock` + 步数统一/预警注入）
   - `ACC-P1-03`（`ws_delivery_build.py` 生成 `README_交付说明.txt`、`--standalone`、R `.libPaths` 与 `src` 越界防护）
   - `ACC-P1-04`（`ws_gate.py` PIL 轻量图像检查）
   - `ACC-P1-05`（`SYS-G13` 大纲 `approved: true` 门禁 + `ws_gate.py record-critic` 2 轮断路器）
   - `ACC-P1-06`（`ws_script_snapshot.py` 放开无 `.ws_state/` 新卡 + 取消循环提前 `return`）
   - `ACC-P1-07`（`ws_pack.sh` `delivery/` 分支补 `! -name '.*'` 与 `--include-scripts`）
3. **第三批（P2 收尾与自动化回归固化）**：
   - `ACC-P2-01` ~ `ACC-P2-05`。

### 4.2 整改完成后的硬复验命令（交付验收官复查标准）

整改 Agent 完成后，必须亲自运行以下全部命令并把输出附入提交说明/任务汇报：

```bash
# 1. 既有回归全绿（0 FAIL）
python3 .ws/tests/test_harness_v36.py

# 2. 六角色配置与模板零漂移
python3 .ws/bin/ws_agents_sync.py --check

# 3. 脚本快照与配置加载自检
python3 .ws/bin/ws_script_snapshot.py selftest
python3 .ws/bin/ws_config.py self-test

# 4. 静态合规巡检
bash .ws/bin/ws_check.sh

# 5. 新增六角色 v1.1 专项回归（SYS-G1 ~ SYS-G13 全覆盖，含至少 1 次真实 Rscript render_spec）
python3 .ws/tests/test_six_agents_v11.py
```

---

## 5. 跨项冲突与无矛盾自检

- **`ACC-P0-01` vs EAL 负反馈记账**：`ws_gate.py#L816-L830` 的 `cmd_record_review` 已经直接从传入 `verdict`（而非解包前字段）读取 `block_category` 传给 `ws_learn.py record-usage`；因此仅调整 `check_review` 解包 `verdict.get("raw")` 并与 `record-review` 共享枚举校验，**零冲突**。
- **`ACC-P0-02` vs `SYS-G9` 资产隔离**：让 `check_report` 优先读取 `delivery/report.html`（而非在 `results/` 创建镜像）彻底消除了与 `SYS-G9`（`results/` SHA 不变）的潜在对冲。
- **`ACC-P0-03` vs `ws_pack.sh`**：`ws_delivery_build.py` 渲染后与 `ws_pack.sh` 打包前共享同一份 `ws_report_lint.py` 规则源，保证汇编态与打包态口径一致。
- **`ACC-P1-02` vs P2 看板 `/api/unhalt`**：修通 `ws_hooks_dispatch.py` 在 `PreToolUse` 熔断时同步落盘 `<task>/.ws_state/.executor_halted.json` 后，[ws_board.py#L928](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L928) 的“必须存在任务级锁”前提才真正被满足，看板解锁功能方可覆盖所有 5 条熔断路径。
