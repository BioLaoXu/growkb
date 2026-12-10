# [Stage-Gated SOP: 受理与环境预核验阶段 (`planned`)]
1. 运行 `.ws/bin/ws_env_skill_router.py check --ws-root . --task-dir <dir> --source-dir <src> --product <prod> --request "<req>"`。
2. 检查输出的 `.ws_state/.env_check.yaml`（兼容旧任务根 `.env_check.yaml`）：若存在 `broken_symlinks`、`empty_files` 或 `missing_required_inputs`，立即保持 `planned` 或切为 `blocked` 向用户汇报，禁止猜路径。
3. 阅读 `candidate_skills` 的 `load_when` 与 `skip_when`，确定双轨模式（命中 `.kb/docs/methods/ROUTER.yaml` → `locked_skill` 锁路径；未命中 → `exploratory` 锁终点），按模板 `.ws/templates/contract.yaml.tmpl` 起草 `<task>/contract.yaml`（`approved` 保持 `false`），连同 `plan.md` 草案一并交用户确认。
4. **用户**在终端执行 `python3 .ws/bin/ws_gate.py approve --task-dir <dir>` 批准（生成 `.ws_state/.contract_approved.json` 凭据）之后，才可通过 `ws_meta.py patch --expected-rev <rev> --set 'matched_skills=["<skill_id>"]' --set status=wip` 正式开工；Agent 禁自改 `approved:`。
