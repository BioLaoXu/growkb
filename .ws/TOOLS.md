# .ws/bin 工具速查卡（v3.6 三层分层）

> 原则：日常只用 Tier 1；Tier 2 封存只读禁改；Tier 3 挂起原型不进主干链。
> 细则手册：`docs/workspace-ops-reference.md`；验收门禁总入口：`ws_gate.py`。

## Tier 1 · 核心现役（日常必用）

| 工具 | 用途 | 关键用法 |
|---|---|---|
| `ws_new_task.sh` | 建任务卡（`-S` 临时卡） | `-P <项目> -t <slug> -r "<需求>"` |
| `ws_new_project.sh` | 建项目 | `-b <批次> -p <产品> -s <生产目录名>` |
| `ws_meta.py` | .meta.yaml 唯一写入口（flock+rev 原子） | `patch` / `seal`（硬验门禁回执）/ `set-deliverable` / `stamp-session` |
| `ws_gate.py` | **v3.6 统一门禁**：八项检查 + 契约批准凭据 + 冷审落盘 | `--task-dir <任务> [--skip-review/--legacy]`；`approve --task-dir`（用户终端执行）；`record-review` |
| `ws_manifest.py` | **v3.6 复现清单**：capture/diff | `capture --task-dir`；`diff A.json B.json` → BIT_IDENTICAL/SCHEMA_MATCH_VALUE_DIFF/DIVERGED |
| `ws_script_lint.py` | 脚本 L0 检查（七B） | `--target-dir <任务>/scripts` |
| `ws_naming_lint.py` | 命名 L0 检查（七C，v3.6 放行 tsv/csv/env.R） | `--task-dir <任务>` |
| `ws_acceptance.py` | 生成 ACCEPTANCE.md 双道验收单 | `--task-dir <任务>` |
| `ws_table_peek.py` | 表格安全预览（禁 cat 大表） | `ws_table_peek.py <表>` |
| `ws_find.sh` / `ws_check.sh` / `ws_index.sh` | 回溯 / 体检 / 索引刷新 | 见 README §回溯 |
| `ws_pack.sh` / `ws_deliver.sh` | 打包（v3.6 零内部文件泄漏）/ 同步（默认预演） | `-T <任务>`；`-y` 确认写入 |
| `ws_receipt.sh` | 回执写入 .outbox/ | `-T <任务> -s accepted\|done\|delivered` |
| `ws_report.sh` | report.md → results/report.html | `-T <任务>` |
| `ws_kb.sh` | KB 脚手架/检查/索引/同步 | `new -l R\|python -t <主题> -n <名称>` |
| `ws_board.py` / `ws_board.sh` | 看板（api 受理写 .ws_state/.env_check.yaml） | `--self-test` |
| `ws_backup.sh` | 元数据+工具区备份（KB 级） | 删除类操作前随手跑 |
| `ws_session_find.py` | 会话检索（B 层 jsonl） | `--list` / `--text <关键词>` |
| `ws_agents_sync.py` | **v3.6 多智能体配置同步 + v3.7 model 候选 List/换档/巡检** | `--scope project\|user`；`--dry-run`；`--check`；`--model-failed <角色>`（委派失败右移换档）；`--model-reset <角色>`；`--record-check @json`（ListModels 差集落盘） |
| `ws_hooks_dispatch.py` | PreToolUse 守卫调度链 | （Hook 自动挂载，不手工调） |
| `ws_meta_guard.py` | **v3.6 第三道守卫**：小写 .meta.yaml 补漏/契约自批/封印与建卡硬护栏 | （Hook 自动挂载） |
| `ws_loop_guard.py` | **v3.6 PostToolUse 熔断**：连续失败≥3/同脚本改≥4 → 强停汇报 | （Hook 自动挂载） |
| `ws_learn.py` | **EAL 编排核心**：extract（seal 钩子自动）/ advise（建卡自动注入 eal_advice.md）/ record-usage / promote-skill / publish-skill / audit；除 publish-skill 外全 fail-open | `audit` 盘点 staging 积压；`publish-skill --slug <slug>`（人工拍板）；`rehabilitate --recipe <id> --note "..."`（needs_review 康复） |
| `ws_memory.py` | MEMEX 记忆库（EAL L1）：search 纯只读、scope 别名归一、共享脱敏器 | `search --ws-root . --query ...`（可选 `--scope`）；`add`（stage_report SOP 手工入库）；`audit --ws-root .` |
| `ws_env_skill_router.py` | SKILL 两阶段路由 + SKILL_INDEX 重建（相对路径）+ 生产目录深核验 | `build-index --ws-root`；`check --ws-root --task-dir ...`（受理预检） |
| `ws_config.py` | 工作区配置读写（kb.scope_aliases / org.sanitize_extra_patterns 等） | `get <键>`；`--self-test` |

## Tier 2 · 封存内核（只读，禁改禁伪造）

共 4 个文件（**封存守卫源码内 `SEALED_KERNEL_FILES` 常量为唯一权威清单**，此处不誊抄文件名以免触发保护）：
① DGM 自改守卫（拦截直改封存资产/伪造评分回执）；② 胶囊评分基准（产出评分回执封存资产）；③ 领域幻觉核验器（扫 tables/）；④ 事件/错误契约 emit_* 公共层。

> v3.6 起其职责由 `ws_gate.py` 外围补齐（results/** 盲区、统一单链），内核本体不动。
> 评分回执的 `.ws_state/` 新位置读取已由 `ws_acceptance.py` 兼容。

## Tier 3 · 挂起原型（[EXPERIMENTAL]，不进日常链）

已归档（2026-12-11，`.ws/archive/` 保留 git `R` 历史）：`ws_embodied_plan.py` / `ws_rrsi.py` / `ws_rsiflow_diag.py` / `ws_open_science_wal.py` / `ws_disco_distill.py`。
原挂起的 `env_skill_router` / `memory` 已随 EAL 落地升入 Tier 1 主链。

## 已废弃入口

- `check_inbox.py` / `suggest_title.py`：已合并入 `session_context.py` / `prompt_guard.py`（保留文件仅为回滚，settings.json 不再挂载）。
