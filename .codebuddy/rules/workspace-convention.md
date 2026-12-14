---
description: 工作空间项目制管理规范（v3.6 强制精简版；细则与操作手册见 docs/workspace-ops-reference.md）
alwaysApply: true
enabled: true
updatedAt: 2026-12-10T00:00:00.000Z
---

# 工作空间任务规范（v3.6）

> 细则手册：`docs/workspace-ops-reference.md`（pwb 信息卡受理、七B/七C 命名细则、回执、KB 入库、MEMEX、备份/Git 规程）；低频命令查 `.ws/TOOLS.md`。

1. **任务分级与双门禁**：`L0` 问答/只读直接回答不建卡；`L1` 工程、`L2` 生信分析必须 ① 建卡（`bash .ws/bin/ws_new_task.sh`，临时任务加 `-S`）② 写 `<task>/contract.yaml`（模板 `.ws/templates/contract.yaml.tmpl`），并经**用户**执行 `python3 .ws/bin/ws_gate.py approve --task-dir <任务>` 批准后方可写代码（Agent 禁自改 `approved:`）。**分级预授权豁免**（EAL 选项 B）：例行类任务可由用户在 `.ws/preapprove.yaml` 台账登记分类条目（仅用户可维护，Agent 禁改台账），契约登记 `preapprove_ref` 指向条目 id 后，`check_contract` 台账命中即免逐卡 approve；新类型/核心框架类仍走逐卡 approve，预授权不豁免 global-safety 高危命令红线。**预授权开工签发**（PA-GAP-02）：契约命中 `preapprove_ref` 后，不依赖 `ws_flow.py` 的 L1 工程卡在开工写代码前由主控执行 `python3 .ws/bin/ws_gate.py check-approval --task-dir <任务>` 即刻签发 `.contract_preapproved.json` 冻结契约（`--dry-run` 只探测不落盘）。报告、判定 JSON、最终图表必须落卡内 `results/`，temp 目录不算交付；每次回复写明卡路径。
2. **数据只读与软链**：`/data/Report`、`/data/rawdata`、`/data/database` 只读；输入一律 `ln -s` 命名 `input.*`，禁 `cp` 大文件；单任务产出 ≤ 200MB；禁删 `projects/` 下任何内容。
3. **双轨执行律**：命中 `.kb/docs/methods/ROUTER.yaml` 的需求走 `mode: locked_skill` 锁路径直调标准脚本；未命中走 `mode: exploratory` 锁终点（目录/表头/指标先定，交用户确认）。工程底线：一语言一文件、一步骤一脚本（`scripts/NN_<domain>_<action>.{sh,R,py}` + 薄壳 `run_all.sh`）、统计与绘图分离、脚本可单跑（禁硬编码路径）；长输出卸载 `results/logs/`，查表用 `ws_table_peek.py` 禁 `cat`。
4. **运行时纪律**：连续报错 ≥3 次或同脚本连改 ≥4 次未跑通 → 立即停手汇报「现象→根因→候选方案」，禁私换方法/放宽阈值；统计表产出后、大规模绘图与写报告前执行 Mid-Work Gate 停顿复核。
5. **统一收尾门禁**：禁直改 `.meta.yaml`（一切修改走 `ws_meta.py patch`）；收尾依次 `ws_manifest.py capture` → `ws_gate.py --skip-review`（L2 exploratory 须加只读冷审 + `record-review`）→ `ws_gate.py` 终检 → `ws_meta.py seal`；`ACCEPTANCE.md` 由 `ws_acceptance.py` 生成，废除作者自评打分。
6. **回溯与查询**：用户问「做过哪些分析 / 某分析在哪」先跑 `ws_find.sh` / `ws_check.sh` 结合 `.index.md` 回答；受理新需求前先查 `.kb/.index.md` 避免重复造轮子。

命名细则与检查器裁决（`ws_naming_lint.py` / `ws_script_lint.py`）见手册 §7；既有 `done`/`delivered` 任务产物只读，重做建 `<日期>_<slug>-v2` 新任务。
7. **L2 六角色编排律**：`L2 bioinfo` 任务开工先执行 `ws_flow.py init --task-dir <任务>`；每步结束后必须执行 `ws_flow.py advance` 与 `ws_flow.py next` 并严格按返回状态派发对应子代理/脚本，严禁凭经验跳步或擅自越权合并角色职责。
8. **交接首行契约**：派发六角色子代理时，任务首行固定写 `TASK_DIR=<相对或绝对路径>  MODE=<角色模式>  ROUND=<n>`，并要求其结束前按对应 Schema 落盘 `.ws_state/out/<role>.json`。
9. **状态机等待人工指令**：当 `ws_flow.py next` 返回 `ask_user` / `wait_tty`（如契约审批、大纲确认、Mid-Work 异常复盘或超过重做上限）时，立即停下来向用户展示证据与候选方案，严禁私自代签或硬推下一步。
