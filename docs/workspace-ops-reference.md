# 工作空间操作手册（Workspace Ops Reference）

> 本手册是 `.codebuddy/rules/workspace-convention.md`（常驻精简版，v3.6）的按需细则承接。
> 载荷来源：原 152 行常驻规则全文 + Harness v3.6 新增契约/门禁/复现闭环。
> 低频命令速查另见 `.ws/TOOLS.md`；回溯优先跑工具（`ws_find.sh` / `ws_check.sh`），不靠猜。

## 1. 任务分级与落盘归属

| 级别 | 定义 | 动工前动作 |
|---|---|---|
| `L0` | 问答 / 只读查询 / 临时示意 | 不建卡、不建 `contract.yaml`，直接回答 |
| `L1`（`profile: engineering`） | 工程修复 / 单步轻量修改 | 建卡 + 极简 `contract.yaml`（只填 `profile/mode/expected_outputs`，待 approve）+ `ws_gate.py --profile engineering`（跳过报告 HTML 与生物证据检查） |
| `L2`（`profile: bioinfo`） | 标准 / 探索生信分析 | 全套闭环（见 §6 收尾链） |

落盘归属（判断不了先问用户合同号或生产目录路径，不要猜，不要落根目录）：

| 场景 | 位置 |
|---|---|
| 有合同/项目归属 | `projects/<年>/<批次号>/<YYYYMMDD>_<slug>/`（批次号来自工作台） |
| 无合同归属临时任务 | `scratch/<YYYYMM>/<YYYYMMDD>_<slug>/`（`ws_new_task.sh -S`） |
| 跨项目复用资源 | 软链指向生产目录，不在工作空间内复制 |

**动工前置门禁**：任何实际动工前必须确认任务卡存在，并把卡的相对路径写进当次回复。用户说"直接开始/先做吧"不豁免本门禁。归属不明但给了生产路径 → 从路径解析批次号（`SP\d+`）与产品；解析不出先问，禁止裸跑。违反门禁 = 先跑后补卡：立即补建卡迁移交付物，`.meta.yaml` notes 记录原因。

**契约批准（v3.6 新增，防自批）**：`contract.yaml` 由 Agent 从模板 `.ws/templates/contract.yaml.tmpl` 起草（`approved` 必须保持 `false`）；**批准只能由用户在终端执行** `python3 .ws/bin/ws_gate.py approve --task-dir <任务>`（写入 `.ws_state/.contract_approved.json` 凭据 + 契约哈希，并置 `approved: true`）。批准后契约冻结；修订流程 = `ws_gate.py approve --revoke` 作废凭据 → 改契约 → 用户重跑 approve 重批。守卫 `ws_meta_guard.py` 会硬拦 Agent 自改。

## 2. 开工前置语义契约（L2 MUST）

- **目标受众与核心问题**：开工前写明报告读者与要回答的科学问题；需求写目标，约束写**禁止项/验收标准**，不得借约束夹带新功能。
- **工具显式申报**：在 `plan.md` 写明统计/注释/绘图工具及选择理由（如 `DESeq2` / `ChIPseeker` / `ws_table_peek.py`）。
- **输入语义核验（Input Semantics Gate）**：写代码前核查数值类型（raw count vs TPM/CPM）、物种与注释版本、重复数/批次混杂、上游过滤与转换；数据契约不支持所提问题时先拦截并说明盲区，禁止制造生物学假象。
- **刻意排除项（Intentionally Left Out）**：在 `contract.yaml` 的 `out_of_scope` 与 `plan.md` 写明，缩小错误面。
- **契约透传**：调用 Subagent / Reviewer 时，把计划、工具、禁止项、刻意排除项原样透传。

## 3. 建目录必须用脚本

- `bash .ws/bin/ws_new_project.sh -b <批次号> -p <产品> [-y <年>] -s <生产目录名>`（或 `-f <生产目录全路径>`）
- `bash .ws/bin/ws_new_task.sh -P <项目相对路径> -t <slug> -r "<客户需求>"`（`-d YYYYMMDD` 自选日期；临时任务用 `-S`）
- 任务目录 = 客户的一个需求批次；脚本自动分配 `batch`（b01…）与 `contract`，**不要手工改**。
- 任务内固定两个子目录：`scripts/` 放脚本、`results/` 放结果与图（v3.6 起机器控制文件统一进 `.ws_state/` 隐藏子目录）；输入软链放任务根，命名 `input.*`。
- 命名：`a-z 0-9 . _ -`，slug 小写连字符，日期 `YYYYMMDD`，禁空格中文。项目目录名例外（原样复制生产目录名）。

## 4. 数据只读，软链不拷贝

- `/data/Report`、`/data/rawdata`、`/data/database` 只读。
- 输入一律 `ln -s`（命名 `input.*`），禁 `cp` 大文件；单任务产出 ≤ 200MB；小于 100MB 的结果文件可复制。

## 5. `.meta.yaml` 生命周期与状态机

1. 建卡时写 `request`（客户原话）。
2. 开工置 `status: wip`（走 `ws_meta.py patch`，禁直改文件）；卡住置 `blocked` 并在 notes 写卡点。
3. 勾选清单状态机：`plan.md` 用 `[ ]`→`[✓]`→`[✗]`，单次回复只允许直接完成一项；禁止复活已取消项。
4. 收尾（不可跳过）：补 `methods` / `scripts` / `output`；写 `report.md`（骨架 `.ws/templates/report.md.tmpl`）并 `ws_report.sh` 渲染 `results/report.html`。
5. 收尾链（v3.6 统一单链，禁跳步）：`ws_manifest.py capture` → `ws_gate.py --skip-review`（免费预检，未过打回修复）→ L2 exploratory 加只读冷审（`bio-reviewer` 子代理出 JSON 裁决 → 主控 `ws_gate.py record-review` 落盘绑定 `scripts_sha256`）→ `ws_gate.py` 终检 → `ws_meta.py seal`（status=done + 产物只读 + 会话烙印）。`ACCEPTANCE.md` 由 `ws_acceptance.py` 生成；**废除作者自评打分**（原 report-scoring 的整理型核查点并入冷审清单；人类终审只裁业务结论与图表样式）。
6. 刷新索引（不可跳过）：`bash .ws/bin/ws_index.sh`。
7. 提炼入库（收尾时评估）：可泛化函数/CLI 用 `ws_kb.sh new -l R|python -t <主题> -n <名称>` 生成脚手架入 `.kb/`（R 用 Roxygen、Python 用 Google docstring、CLI 用 optparse/argparse），填好后 `ws_kb.sh check` + `ws_kb.sh index`。
8. 受理新需求前先查库：读 `.kb/.index.md` 判断现成可复用；有更新随手 `ws_kb.sh sync "feat: 说明"` 同步 growkb。

## 6. 收尾自检与交付两步走

**报告表格排版强制自检**（`ws_check.sh` 体检项 [2] 自动复查）：每行以 `|` 开头结尾；数据行列数与表头一致（空列写 `| |`）；单元格内禁裸 `|`（用 `\|`）。渲染器打 WARN 必须回改，不带病交付。

```bash
bash .ws/bin/ws_pack.sh -T <任务>          # 打包 → 任务目录/<合同>_<任务>_<日期>.tar.gz（就地）
bash .ws/bin/ws_deliver.sh -T <任务>       # 预演（默认，只打印清单）
bash .ws/bin/ws_deliver.sh -T <任务> -y    # 确认后同步到生产 Analysis/<日期>/（只做新增）
```

- 打包只含分析产物：v3.6 起自动排除全部内部控制文件（一切 `.*` 隐藏文件、`.ws_state/`、`plan.md`、`contract.yaml`、`REVIEW_VERDICT.json`、`results/logs/`、`results/run_manifest.json`）；同名压缩包报错退出，不覆盖。
- 打包后回填走 `ws_meta.py set-deliverable`（嵌套 `deliverable.packed` 原子写入）。
- 同步到生产目录前需向用户确认目标路径；只新增，不覆盖任何既有文件。
- 交付回执：`ws_receipt.sh -T <任务> -s accepted|done|delivered` 写 `.outbox/`（脚本生成，禁手工伪造）。

## 7. 命名与脚本规范（七B / 七C，检查器为最终裁决）

**脚本独立性铁律**：
- 一语言一文件、一步骤一脚本：`scripts/NN_<domain>_<action>[_<scope>].{sh,R,py}` + 薄壳 `run_all.sh`（`set -euo pipefail`，零业务逻辑）。
- 严禁脚本套脚本：禁 Python 字符串写 `.R`/`.sh`、禁 Bash heredoc 吐 `.R`/`.py`、禁超 1 行的 `Rscript -e` / `python3 -c` 内联执行。
- 独立可单跑：optparse/argparse 接 `--input`/`--output` 类参数，禁硬编码路径。
- 统计/可视化分离：统计只出表、绘图只读表出图（独立脚本）；每张交付图能指出消费哪张表（同名同居即满足）；显著性/阈值显式参数化，禁魔法数字。
- `results/` 主题同居制：`results/<domain>[.<scope>]/`，图与喂图数据同名同居，日志放 `results/logs/`。
- 防御式四层：① 输入与必需列 fail-fast（`[script-error] … -> 修法`，退出 1）；② 计算前守卫（全零/方差 0/样本 <2 → `[script-warn]` 跳过并计数）；③ 合法空结果物化为带表头哨兵 + `*.skip.txt`；④ R 取参数一律 `opt[["原名"]]`，禁 `opt$`。
- R 环境单源：`.libPaths()` 只许出现在 `env.R`；业务脚本头 `source(file.path(dirname(this.path()), "env.R"))`。
- 交付表命名：`<domain>[.<scope>][.<method>].<tier或产物类型>.{txt,tsv,csv}`（tier 推荐 `total/sig/summary/matrix/stats/counts`）；图：`<domain>[.<scope>.<plot_type>][_modifier].{png,pdf,svg}`；弱语义词（tmp/test/fig…）只 WARN，无语义标签（A/foo/bar）阻断。
- 检查器：`ws_script_lint.py --target-dir <任务>/scripts` 与 `ws_naming_lint.py --task-dir <任务>` 全部 error=0 才可交付；由 `ws_gate.py` 串联强制执行。

**运行时纪律**：长输出卸载 `results/logs/<step>.log`，终端只回显退出码 + 末尾 20 行摘要；查表用 `ws_table_peek.py` 禁 `cat`；连续报错 ≥3 次或同脚本连改 ≥4 次未通 → 停手汇报，禁私换方法/放宽阈值（`ws_loop_guard.py` 会自动熔断注入提示）。

**Mid-Work Gate**：统计表产出后、大规模绘图与写报告前停顿复核方向 / 显著数分布 / 禁止项遵守；明显异常（全 0 显著、方向反常）先记录盲区或与用户确认，禁强行凑结论。

## 8. pwb 提单受理（项目信息卡）

用户从 personal-workbench 贴「项目信息卡」（batch/contract/product 必填，site 或 source_dir 二选一）。流程：

1. 批次号项目不存在先建 `ws_new_project.sh`；已存在复用。
2. 先校验再动手：生产目录定位不到就问，禁猜路径。
3. `ws_new_task.sh` 建任务（带 date 加 `-d`），补 `sample_batch`、`species`、`request` 原文与 `notes`。
4. 信息卡 `inputs` 逐条 `ln -s` 成 `input.*`（目标不存在先问）。
5. 环境预注入：核验生产目录（存在性、样本表/config 齐备）写入任务 `.ws_state/.env_check.yaml`（v3.6 起移入 `.ws_state/`，兼容旧根路径读取）；开工提示词必须引用"已核验环境清单"。
6. `ws_receipt.sh -T <任务> -s accepted` 写受理回执。
7. 受理后把 `.inbox/<卡文件>` 移入 `.inbox/accepted/`。
8. 信息卡字段歧义（slug 撞名、产品未知）先问再建。
9. 用户未贴卡、直接给生产路径同样适用本节（从路径解析批次号）；解析不出先问。
10. NGS 黄金实践：开工提示词末尾附 `.kb/docs/methods/ngs-golden-practices.md` 条目（按产品线勾选）。

**会话开场**：新会话第一眼看 SessionStart 哨兵（`Inbox pending: N`）；需要时 `ls -1t .inbox/*_dispatch.yaml | head -5` 并说「受理 <卡文件名>」。

## 9. 不可变约定与结构变更

- 已 `done`/`delivered` 产物不得覆盖；重做建 `<日期>_<slug>-v2` 新任务。
- 状态只写在 `.meta.yaml`（经 `ws_meta.py`）；回执由脚本生成，禁手工伪造 `.outbox/`。
- `.index.md` 由脚本生成，禁手工编辑；备注写 `.notes.md`。
- 禁删 `projects/` 下任何内容（结项归档先向用户确认）。
- **改工作空间结构前先提交**：结构性修改动手前 `git commit`（根仓库，分支 workspace，排除 projects/scratch），改完回归验证再提交并打 tag（架构→主版本、功能→次版本、修复→补丁）。
- **删除类操作前先备份元数据**：`bash .ws/bin/ws_backup.sh`（KB 级，秒级）——全套勾稽不能丢「客户需求」这类人工信息。
- **经验沉淀（MEMEX）**：只从用户消息与生产数据提炼，禁把 Agent 计划/自述当经验；入库走 `python3 .ws/bin/ws_memory.py add <条目.yaml>`（MD5+语义双层去重），矛盾删除写 `--reason`；任务 done 后按 `.kb/memory/_schema.md` 提炼 0-3 条；检索到 ≥3 条同类 → 提示升华进 `.kb/docs/methods/`。
