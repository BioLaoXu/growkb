# [Stage-Gated SOP: 报告校验与收尾阶段 (`wip` -> `done`)]
1. **证据键规范**：
   - 正例：`实验组显著上调峰共 128 个（FDR < 0.05, log2FC >= 1），其中 STAT1 位点富集最显著 [diff_peaks.tsv#Table1:rows=500,sig=180]`
   - 反例（严禁）：`见 [表1]`、`[diff_peaks.tsv]`（无锚点）、引用未校正 pvalue 宣称显著、编造不在表中的基因名。
2. **统一收尾链（v3.6 单链，禁跳步；废除裸 `--grade` 自评绕过）**：
   - `python3 .ws/bin/ws_manifest.py capture --task-dir <dir>` 生成 `results/run_manifest.json`（脚本/输入/输出指纹）；
   - `python3 .ws/bin/ws_gate.py --task-dir <dir> --skip-review` 免费确定性预检（lint/命名/表对齐/预期产物非空），未过直接打回修复，不带病进冷审；
   - L2 exploratory：唤醒只读冷审 `bio-reviewer` 子代理（不喂创作过程聊天记录）输出结构化裁决 JSON → 主控 `python3 .ws/bin/ws_gate.py record-review --task-dir <dir> --round <N> --verdict-json '<json>'` 落盘绑定 `scripts_sha256`；裁决 JSON 必填 `"block_category": "none|recipe_premise_mismatch|method_failed|coding_bug|visual_issue|env_oom|other"`（`pass` 填 `"none"`；`block` 时必须给出有效归因，不得缺省——`ws_gate.py` 终检强制校验，且 `verdict=="block"` 时主控须确认 JSON 已携带有效 `block_category` 再执行 `record-review`，EAL 依赖该字段做反例归因记账）；
   - `python3 .ws/bin/ws_gate.py --task-dir <dir>` 终检签发 `.ws_state/.gate_receipt.json`（`ok: true`）；
   - `python3 .ws/bin/ws_meta.py seal <任务>` 封印（status=done + 产物只读 + 会话烙印；硬验门禁回执与脚本指纹，脚本改动后必须重跑 `ws_gate.py`）。
3. **阻力信号经验提炼**：仅当本任务曾经历 `blocked`、错误重试或 `-v2` 返工时，调用 `ws_memory.py add` 将泛化经验存入 `.staging/`（严禁带入合同号、日期、具体路径）。
