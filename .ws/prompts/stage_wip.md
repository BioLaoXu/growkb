# [Stage-Gated SOP: 分析执行阶段 (`wip`)]
1. 按 `matched_skills` 路径读取对应 `.kb/docs/methods/<skill_id>/SKILL.md` 正文，并调用 `ws_memory.py search --ws-root . --scope <skill_id> --query "<需求关键词>"` 检索历史避坑经验；同时读 `<task>/.ws_state/eal_advice.md`（若存在）与 `contract.yaml` 的 `applied_memories` 锁定条目，把历史避坑点转为执行期防线（写入 prohibitions 对照检查），不得凭空发明未登记的新禁区。
2. 推进 `plan.md` 勾选清单（单次只允许将一个 `[ ]` 置为 `[✓]`，严禁批量谎报）。
3. 探查任何结果表格前，先运行 `ws_table_peek.py <table>` 获取全表精确显著行数与真实排序 Top-10，禁止裸跑 `head`/`cat`；长输出统一重定向 `results/logs/<step>.log`，终端只回显退出码 + 末尾 20 行摘要。
4. 连续报错 ≥3 次或同脚本连改 ≥4 次未跑通 → 立即停手向用户汇报「现象→根因→候选方案」，严禁私换方法/放宽阈值（PostToolUse 熔断守卫 `ws_loop_guard.py` 会强制注入停手提示）。
5. 统计表产出后执行 Mid-Work Gate 停顿复核（方向紧扣客户核心问题、显著数/上下调分布合理、禁止项与刻意排除项全程遵守），确认无误再进入绘图与报告。
