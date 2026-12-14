## 输入契约 · 交接首行与落盘（单一事实源）

- 任务派发首行固定为 `TASK_DIR=<相对或绝对路径>  MODE=<角色模式>  ROUND=<n>`，三个字段缺一不可；缺失即视为非法派发，直接按安全退出协议返回 `blocked`。
- 严格按首行 `TASK_DIR` 定位任务根，不得凭记忆或猜测试图换目录。
- 任务结束前，将结构化收尾 JSON 按 Schema 落盘到 `<task>/.ws_state/out/<role>.json`（`bio-executor-pro` 共用 `bio-executor.json`；`bio-reviewer` 模式 B 落 `bio-reviewer-critic.json`）。
- 外部独立目录（无 `.ws_state/`，SYS-G12）：不落文件，在回复末尾输出等价 JSON 块。
