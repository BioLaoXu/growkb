# CHANGELOG —— 工作空间版本历史

> 语义化版本：架构变更 → 主版本（v3）；加功能/脚本 → 次版本（v2.x）；修 bug → 补丁（v2.0.x）。
> 每次变更：先改这里，再 `git commit` + `git tag`。

## v2.8.0 — 2026-12-11（EAL 证据门控自学习闭环 + 分级预授权）

- **EAL 落地**：新增 ws_learn.py 六子命令（extract/advise/record-usage/promote-skill/publish-skill/audit，除 publish-skill 外全 fail-open）；ws_memory.py 改纯只读 search + scope 归一化 + 共享脱敏器；seal/建卡/record-review/会话哨兵全链接线；规格书 docs/eal-self-learning-architecture-20261211.md（v1.2.1）
- **分级预授权（选项 B）**：ws_gate.py check_contract 台账匹配分支（过期/profile/mode/slug_pattern/max_uses 五道）+ preapprove add/list/remove 子命令（TTY 守卫）+ .ws/preapprove.yaml 台账（仅用户可维护）；契约模板 preapprove_ref 字段
- **Phase C**：5 休眠原型 git mv 归档 .ws/archive/；validate_harness2_tree 精简并入 ws_kb.sh check（三铁律断链核验）；REVIEW.md 去 ws_disco_distill.py 强绑、High 级改 1 人 approve + Reviewer 冷审闭环；SKILL_INDEX 相对路径 + verified:false 路由过滤
- **并发批次 bio-agents P0/P1**：six-agents 蓝图（bio-reporter 新角色 + 模板）、ws_report_lint/ws_delivery_build 报告引擎、ws_loop_guard v2（loop_events.jsonl 任务级落盘）、check_review block_category 强校验

## v2.6.0 — 2026-11-14（v5-afk-pack 推荐项接入）

- **WAL 幂等重试**：新增 ws_open_science_wal.py —— `pre-exec` 预执行意图日志 + `reconcile-retry` 重试前查盘（长脚本超时中断后不再重复执行，产物落盘即 SKIP_RETRY）+ `bind-lineage` 参数血缘绑定（每张图倒查代码+参数快照）+ `scrub-env-run` 凭据剥离执行
- **RSIFlow 诊断路由**：新增 ws_rsiflow_diag.py —— 先诊断后干预：单任务局部错 → ARTIFACTS 任务内修（禁动全局 SKILL/规则）；跨任务复发接口错 → 才允许 HARNESS 改框架；失败也记账 + 一次干预只计一次支持事件（防记忆置信度虚高）
- **REVIEW.md 审查契约**（Anthropic 六层防御）：四断路器（≤3 轮硬上限 / 第 2 轮起只审新增 Diff / Nit≤2 条 / 意见指纹幂等）+ 风险分级审批（Low 0 人 / Medium 1 人 / High 2 人，SHA 绑定失效）
- **借鉴加固**：ws_board.py 加 `allow_reuse_address`（治端口 TIME_WAIT 打不开假死）+ `--self-test` 自检；ws_guard_hook.py 加凭据目录路径级拒读（~/.ssh、~/.aws——凭据不过模型）
- 未采纳：pack settings.json（env-var 协议在 CodeBuddy 不可用）、pack ws_meta/bench/memory（本地版更全）、pack .kb（已有脱敏版）；暂缓：AFK 无人值守循环、规则微内核化

## v2.5.0 — 2026-11-08（v4-full-pack 挑选式接入）

- **三新引擎**：
  - ws_disco_distill.py（DisCo 四段蒸馏：已交付任务 → 三层技能包 SKILL+plan_skeleton+references+scripts；`route` 两级路由树 ROUTER.yaml）
  - ws_embodied_plan.py（零发散计划编译器：前置口径拦截——如 promoter 必先问 ±N kb；`compile-plan` 模板直出 plan.md + `.plan_lock.json` 结构锁，执行期只许勾选；M1 轨迹/M2 假设图/M3 认知三层记忆，`works-with` 协同边锁定 Code+Skill 最佳拍档）
  - ws_rrsi.py（自进化调度：L0 退火编辑预算/防泄漏筛查/L2 复杂度成本锁/L1 剪枝 + Harness² `validate-tree` 出场三铁律 + HGM/RQGM）
- **升级**：ws_bench.py v3.5（真值隔离 .sealed_vault + HMAC 防伪回执 + `eval-pass-power-k` pass³ 稳定性）；ws_memory.py v3.5（MemT 对称橡皮擦 + 90 天半衰期遗忘门 + 每 scope 32 槽位上限），回植本地 `list` 子命令与 XJYF/SP 反具体化模式
- ws_meta.py 补 dump/load_simple_yaml（新引擎 import 依赖）
- **PreToolUse 守卫上线**：stdin 协议改造（pack 的 $TOOL_* 环境变量协议在 CodeBuddy 不展开，曾致编辑工具全锁死）+ 异常 fail-open + 真值保险箱路径级拦截（文档正文提及放行）
- .kb 入库 mouse-peak-anno-promoter 技能包 + promoter_ratio.R + kb_tsv_stats.py + m1/m2 假设图；全库真实合同号脱敏（demo_* 占位）

## v2.4.0 — 2026-11-01（专家架构合并）

- **并发安全**：ws_meta.py 新增 flock 排他锁 + rev 乐观锁 CAS + os.replace 原子替换（`patch --expected-rev`）
- **收尾封印工作流**：`ws_meta.py seal <任务> --grade` = 评分门禁（≥0.8 才允许）+ 产物 chmod 只读 + .kb 知识快照烙印 + 回显收尾阶段 SOP
- **阶段门控 SOP**：.ws/prompts/stage_accept|wip|report.md，状态切换时由 ws_meta 回显对应细则（规则微内核化第一步）
- **MEMEX 两级暂存**：经验 add 默认入 .staging/（promote 转正）；knowhow 类反具体化门禁（拦截合同号/批次/日期/路径写进经验）
- **单行哨兵**：SessionStart 只注入 "Inbox pending: N | Active WIP: M"，修复续跑会话被收件箱劫持
- **深度环境探针**：.env_check.yaml 增加 broken symlink/0-byte/sample.txt sha256 指纹（记录不阻断）
- **五个新工具**：ws_env_skill_router（两阶段漏斗路由）、ws_table_peek（防位置偏见大表摘要）、ws_bio_verifier（证据键源表反查）、ws_run（进程组沙箱）、ws_contract（统一 emit 契约）
- 修复：ws_memory glob 漏配去重失效、看板错误包装 elif 互斥、ws_meta 双 main 冲突

## v2.3.0 — 2026-10-31（P1 六项）

- ws_memory.py：MEMEX 冲突层工具（add/update/delete/search/list，事件契约输出，六场景实测）
- ws_bench.py：胶囊基准（pack 答案剔除/list/grade 覆盖率+证据键三梯度）
- 看板错误协议化：{message, retriable, next_steps[]} + POST Cache-Control: no-store
- HARNESS.md 升版 + 评审专文 agent-workspace-harness-review.md

## v2.2.0 — 2026-10-31（P0 十二项）

- 方案库 SKILL 范式（SKILL_FORMAT.md + method-skill 模板 + 首个种子方案 data-report-inhouse）
- 受理环境预核验（.env_check.yaml）+ 报告证据键协议 + 评分协议（report-scoring.md）
- MEMEX schema 定稿 + 3 条种子经验（真实事故沉淀）
- plan.md 勾选清单模板 + 断点续跑条款 + 工具目录表 tools-catalog.yaml
- ControlTower 动态看板全量（筛选/分页/回收站/帮助浮层/事件错误契约）

## v2.1.0 — 2026-10-29（发起通道与调研）

- ws_dispatch.sh 一键发起（建项目/任务 + 信息卡；-C 卡-only 模式）+ SessionStart Hook 查收
- ws_migrate.sh 迁移工具（一键换路径/pack/deploy/handover 四模式）
- check_inbox Hook 兼容工作台缩进式信息卡
- ROADMAP 六大能力规划 + 智能体全景/深度调研（26+ 项目）

## v2.0.0 — 2026-10-27

**基线版本：无 DB 架构 + 年份/批次号三级目录 + 隐藏元数据 + 双知识库 + pwb 对接协议**

- 移除 ws.db 台账数据库：.meta.yaml 是唯一事实来源，.index.md 即台账
- 项目目录定稿三级：projects/<年>/<批次号>/<YYYYMMDD>_<slug>/
- 配置/元数据文件隐藏化：.meta.yaml / .project.yaml / .source / .notes.md / .index.md（input.* 保持可见）
- 交付包瘦身：只含 scripts/ 与 results/（含 report.html），排除元数据与软链
- 新增报告能力：report.md（收尾源稿）→ ws_report.sh → results/report.html
- 新增知识库 .kb/：code（R Roxygen / Python Google docstring）+ cli（optparse / argparse）+ docs（需求/方法/参考/结果）
- 新增 ws_kb.sh：index / check / new / sync（GitHub 私库 growkb）
- 新增 pwb 对接协议：项目信息卡提单（HANDOFF.md）+ .outbox/ 回执对账
- 新增 ws_backup.sh 扩容版：元数据 + 任务脚本 + report.md + .ws 工具区（results 不进包）
- 权限三档方案文档化（README 9.2，由用户执行 chmod）
