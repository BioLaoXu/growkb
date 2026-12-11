# Workspace 全仓可移植性与统一配置化清单（待核对定稿 · 2026-12-10）

> 制定角色：总设计师 & 项目验收官  
> 文档定位：**独立专项配置设计草案（与 Harness v3.6 验收修复完全解耦）**——用于整理当前项目中所有硬编码的路径、环境变量、组织命名规则、工具链与运行时参数，供你与其他 Agent **核对确认边界与配置键名**后再立项施工，方便未来直接拷贝到其他机器或移植给其他团队。  
> ⚠️ 本轮暂不据此改代码；请先确认第「四」节 5 项决策点。

---

## 一、为什么现在还不够“好移植”？（当前实证痛点）

通过对 `.ws/bin/`、`.codebuddy/hooks/`、`.codebuddy/rules/`、`extensions/controltower-sidebar/src/` 全量扫描，当前系统有以下 **5 类耦合散落在 20+ 个文件中**：

1. **个人目录绝对路径硬编码**：`/data/Agent/xufa/workspace` 直接写死在 ControlTower 扩展（[extension.ts#L9](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/extension.ts#L9)、[serverManager.ts#L8](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/serverManager.ts#L8)、[boardHost.ts#L141](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardHost.ts#L141)）和 [ws_session_map.py#L10-L11](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_map.py#L10-L11)。
2. **组织与公司项目体系写死在代码里**：
   - 生产根目录固定 `/data/Report`（7 处跨脚本硬编码）；
   - 产品目录结构写死 `${product}_project_${year}` / `${product}_${year}`（[_lib.sh#L40](file:///data/Agent/xufa/workspace/.ws/bin/_lib.sh#L40)）；
   - 批次号与合同号识别正则写死公司规则 `SP20\d{9}`、`9\d{10}`、`XJYF-[A-Za-z0-9]+`（[ws_session_index.py#L37-L39](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L37-L39)、[_lib.sh#L74-L82](file:///data/Agent/xufa/workspace/.ws/bin/_lib.sh#L74-L82)）。换团队/换高校实验室几乎必然不匹配。
3. **个人私库绑定**：[ws_kb.sh#L18](file:///data/Agent/xufa/workspace/.ws/bin/ws_kb.sh#L18) 直接写死 `REMOTE="git@github.com:BioLaoXu/growkb.git"`，他人使用若误执行 `ws_kb.sh sync` 会推向原作者仓库并报错。
4. **宿主与运行态参数分散**：端口 `8792`、`127.0.0.1`、会话 JSONL 扫描路径 `~/.codebuddy/projects/*/*.jsonl`、IDE 历史目录、日志路径（`/tmp/ws_board.log` vs `/data/tmp/ws_board.log` 仍未完全对齐）。
5. **工具链与治理阈值散落各处**：Rscript 路径、Python 解释器、单任务 200MB 阈值、项目 2.0GB 告警、最低封印分 0.8、熔断次数 3/4、巡检 7 天、备份保留 10 份全散在各脚本常量中，无集中开关。

---

## 二、全量可提取配置项清单（8 大类 · 36 项）

### 类别 1 · 工作区与外部存储路径（`paths.*`）

| 建议配置键 | 环境变量覆盖 | 当前硬编码值 | 实证落点（`file:line`） | 移植影响 |
|---|---|---|---|---|
| `paths.report_root` | `WS_REPORT_ROOT` | `/data/Report` | [_lib.sh#L38](file:///data/Agent/xufa/workspace/.ws/bin/_lib.sh#L38), [ws_check.sh#L28](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L28), [ws_deliver.sh#L51](file:///data/Agent/xufa/workspace/.ws/bin/ws_deliver.sh#L51), [ws_new_project.sh#L51](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_project.sh#L51), [ws_session_index.py#L44](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L44), [ws_migrate.sh#L15](file:///data/Agent/xufa/workspace/.ws/bin/ws_migrate.sh#L15) | 🔴 必配（不同机器路径完全不同） |
| `paths.rawdata_root` | `WS_RAWDATA_ROOT` | `/data/rawdata` | [workspace-convention.md#L13](file:///data/Agent/xufa/workspace/.codebuddy/rules/workspace-convention.md#L13) | 🟠 推荐（用于规则提示与防写守卫） |
| `paths.database_root` | `WS_DATABASE_ROOT` | `/data/database` | [workspace-convention.md#L13](file:///data/Agent/xufa/workspace/.codebuddy/rules/workspace-convention.md#L13) | 🟠 推荐（参考基因组/注释库只读根目录） |
| `paths.tmp_root` | `WS_TMP_ROOT` | `/data/tmp`（残留 `/tmp`） | [ws_board.py#L33](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L33), [ws_board.sh#L5](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.sh#L5), [ws_loop_guard.py#L22](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L22), [prompt_guard.py#L77](file:///data/Agent/xufa/workspace/.codebuddy/hooks/prompt_guard.py#L77), [serverManager.ts#L85](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/serverManager.ts#L85) | 🟠 推荐（统一大盘 tmp，告别根分区爆盘） |
| `paths.readonly_prefixes` | `WS_READONLY_PATHS` | `[report_root, rawdata_root, database_root]` | 散落规则文件与守卫逻辑 | 🟠 推荐（一处声明只读红线目录） |
| `paths.deliver_subdir_tpl` | `WS_DELIVER_SUBDIR` | `Analysis/{date}` | [ws_deliver.sh#L58](file:///data/Agent/xufa/workspace/.ws/bin/ws_deliver.sh#L58) | 🟡 可选（团队交付子目录约定不同） |
| `paths.workspace_root_fallback` | `WS_ROOT` / VS Code 配置 | `/data/Agent/xufa/workspace` | [serverManager.ts#L8](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/serverManager.ts#L8) 及扩展其余 2 文件 | 🔴 必消（扩展改为优先工作区动态根 + Setting 配置） |

### 类别 2 · 组织与命名规则（`org.*`——解决“组织上不匹配”的核心）

| 建议配置键 | 环境变量覆盖 | 当前硬编码值 | 实证落点（`file:line`） | 移植影响 |
|---|---|---|---|---|
| `org.preset` | `WS_ORG_PRESET` | 无（隐式公司制） | 新增抽象（如 `enterprise_batch` / `academic_lab` / `custom`） | 🟠 推荐（一键切命名预设） |
| `org.product_dir_templates` | — | `["{product}_project_{year}", "{product}_{year}"]` | [_lib.sh#L40](file:///data/Agent/xufa/workspace/.ws/bin/_lib.sh#L40) | 🔴 必配（不同实验室/团队项目目录层级不同） |
| `org.batch_id_regex` | — | `(?<![A-Za-z0-9])(SP20\d{9})(?![0-9])` | [ws_session_index.py#L37](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L37) | 🔴 必配（无批次号团队可设空禁用或换用课题编号正则） |
| `org.contract_id_regex` | — | `(?<![0-9])(9\d{10})(?![0-9])` + `derive_contract()` | [ws_session_index.py#L39](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L39), [_lib.sh#L74-L82](file:///data/Agent/xufa/workspace/.ws/bin/_lib.sh#L74-L82) | 🔴 必配（决定看板按合同/课题聚合的规则） |
| `org.contract_prefix_rules` | — | `SP[0-9]{5,}`、`XJYF-[A-Za-z0-9]+` 等 | [_lib.sh#L76-L81](file:///data/Agent/xufa/workspace/.ws/bin/_lib.sh#L76-L81) | 🟠 推荐（从 bash 硬编码正则转为配置规则列表） |
| `org.products_file` | — | `.ws/products.yaml` | 既有 `.ws/products.yaml` | 🟢 已独立，纳入配置索引说明即可 |
| `org.naming_domains_file` | — | `.ws/naming_domains.yaml` | [ws_naming_lint.py#L353](file:///data/Agent/xufa/workspace/.ws/bin/ws_naming_lint.py#L353) | 🟢 已独立，纳入配置索引说明即可 |
| `org.report_title` / `org.report_lang` | `WS_REPORT_LANG` | `"分析报告"` / `zh-CN` | [ws_report.sh#L188-L195](file:///data/Agent/xufa/workspace/.ws/bin/ws_report.sh#L188-L195) | 🟡 可选（跨团队/英文交付报告抬头定制） |

### 类别 3 · 运行时服务与侧边栏扩展（`board.*` & `extension.*`）

| 建议配置键 | 环境变量 / Setting | 当前硬编码值 | 实证落点（`file:line`） | 移植影响 |
|---|---|---|---|---|
| `board.host` | `WS_BOARD_HOST` | `127.0.0.1` | [ws_board.py#L30](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L30), [ws_board.sh#L12](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.sh#L12) | 🟡 可选（容器/远程转发场景有时需改） |
| `board.port` | `WS_BOARD_PORT` / `controltower.port` | `8792` | [ws_board.py#L29](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L29), [ws_board.sh#L8](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.sh#L8), [package.json#L55](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/package.json#L55) | 🟠 推荐（多人共用一台服务器时必须错开端口！） |
| `board.cmd_timeout_sec` | `WS_BOARD_TIMEOUT` | `600` | [ws_board.py#L36](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L36) | 🟡 可选 |
| `board.auto_start` | `controltower.autoStartBackend` | `true` | [package.json#L56](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/package.json#L56) | 🟢 已在 VS Code 配置中 |
| `extension.workspace_root` | `controltower.workspaceRoot` | `/data/Agent/xufa/workspace` | [serverManager.ts#L8](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/serverManager.ts#L8) 等 | 🔴 必配（移除硬编码个人目录，改设置项+自动发现） |

### 类别 4 · 解释器与外部生信工具链（`tools.*`）

| 建议配置键 | 环境变量覆盖 | 当前硬编码值 | 实证落点（`file:line`） | 移植影响 |
|---|---|---|---|---|
| `tools.python` | `WS_PYTHON` | `python3`（依赖 `PATH`） | 各 `.sh` 与 Hook 命令 | 🟠 推荐（新机多 conda 环境常需要显式指向含 `PyYAML` 的 Python） |
| `tools.rscript` | `WS_RSCRIPT` | `Rscript`（依赖 `PATH`） | [ws_manifest.py#L42](file:///data/Agent/xufa/workspace/.ws/bin/ws_manifest.py#L42), `ws_kb.sh`, `ws_script_lint.py` | 🟠 推荐（跨机器 R 版本如 `/opt/R/4.x/bin/Rscript` 常不在默认 `PATH`） |
| `tools.conda_env` | `WS_CONDA_ENV` | 无 | 生信项目内手工或 `env.R` 读取 | 🟡 可选（供新任务脚手架自动注入默认生信环境） |
| `tools.archive_format` | `WS_PACK_FORMAT` | `tar.gz` | [ws_pack.sh](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh) | 🟡 可选（部分客户只收 `zip` 时设为默认） |
| `tools.linters` | — | `["ruff", "shellcheck", "lintr"]` | [global-validation.md#L19](file:///data/Agent/xufa/workspace/.codebuddy/rules/global-validation.md#L19) | 🟡 可选（统一开关可选静态检查器） |

### 类别 5 · 知识库与容灾备份（`kb.*` & `backup.*`）

| 建议配置键 | 环境变量覆盖 | 当前硬编码值 | 实证落点（`file:line`） | 移植影响 |
|---|---|---|---|---|
| `kb.dir` | `WS_KB_DIR` | `.kb` | [ws_kb.sh#L17](file:///data/Agent/xufa/workspace/.ws/bin/ws_kb.sh#L17), [ws_manifest.py#L73](file:///data/Agent/xufa/workspace/.ws/bin/ws_manifest.py#L73) | 🟡 可选 |
| `kb.git_remote` | `WS_KB_REMOTE` | `git@github.com:BioLaoXu/growkb.git` | [ws_kb.sh#L18](file:///data/Agent/xufa/workspace/.ws/bin/ws_kb.sh#L18) | 🔴 **必配（当前硬编码个人私库！）** |
| `backup.dir` | `WS_BACKUP_DIR` | `.ws/backup` | [ws_backup.sh#L32](file:///data/Agent/xufa/workspace/.ws/bin/ws_backup.sh#L32) | 🟡 可选 |
| `backup.keep` | `WS_BACKUP_KEEP` | `10` | [ws_backup.sh#L19](file:///data/Agent/xufa/workspace/.ws/bin/ws_backup.sh#L19) | 🟡 可选 |

### 类别 6 · 宿主 IDE 与会话数据源（`host.*`——跨 CodeBuddy / Antigravity / 其他 IDE 的桥梁）

| 建议配置键 | 环境变量覆盖 | 当前硬编码值 | 实证落点（`file:line`） | 移植影响 |
|---|---|---|---|---|
| `host.ide_type` | `WS_HOST_IDE` | `codebuddy` | 散落多处宿主耦合代码 | 🟠 推荐（适配 CodeBuddy / Antigravity / Claude Code） |
| `host.project_dir_env` | — | `CODEBUDDY_PROJECT_DIR` | [ws_meta_guard.py#L233](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta_guard.py#L233), [_ws_ctx.py#L15](file:///data/Agent/xufa/workspace/.codebuddy/hooks/_ws_ctx.py#L15) | 🟡 可选 |
| `host.session_env_vars` | — | `["CODEBUDDY_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID"]` | [ws_meta.py#L390-L391](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L390-L391), [ws_new_task.sh#L129](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_task.sh#L129) | 🟠 推荐（新增宿主无需改源码即可自动烙印会话 ID） |
| `host.session_jsonl_globs` | `WS_SESSION_GLOBS` | `["~/.codebuddy/projects/*/*.jsonl"]` | [ws_session_index.py#L31](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L31), [ws_board.py#L212](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L212) | 🟠 推荐（不同账号/IDE 安装路径各异） |
| `host.ide_history_globs` | — | `["~/.local/share/CodeBuddyExtension/Data/*/CodeBuddyIDE/*/history/*"]` | [ws_session_map.py#L25-L26](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_map.py#L25-L26) | 🟠 推荐 |
| `host.user_agents_dir` | — | `~/.codebuddy/agents` | [ws_agents_sync.py#L137](file:///data/Agent/xufa/workspace/.ws/bin/ws_agents_sync.py#L137) | 🟡 可选 |
| `host.session_scan_max_mb` | — | `64` | [ws_session_index.py#L46](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L46) | 🟡 可选 |

### 类别 7 · Harness 治理门禁与运行时阈值（`harness.*`）

| 建议配置键 | 环境变量覆盖 | 当前硬编码值 | 实证落点（`file:line`） | 移植影响 |
|---|---|---|---|---|
| `harness.max_task_size_mb` | `WS_MAX_TASK_MB` | `200` | [ws_new_task.sh#L142](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_task.sh#L142), [workspace-convention.md#L13](file:///data/Agent/xufa/workspace/.codebuddy/rules/workspace-convention.md#L13) | 🟡 可选 |
| `harness.project_size_warn_gb` | `WS_PROJECT_WARN_GB` | `2.0` | [ws_check.sh#L29](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L29) | 🟡 可选 |
| `harness.min_seal_grade` | `WS_MIN_SEAL_GRADE` | `0.8` | [ws_meta.py#L277-L286](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L277-L286) | 🟡 可选 |
| `harness.loop_guard.max_failures` | `WS_LOOP_MAX_FAIL` | `3` | [ws_loop_guard.py#L116](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L116) | 🟡 可选 |
| `harness.loop_guard.max_script_edits` | `WS_LOOP_MAX_EDIT` | `4` | [ws_loop_guard.py#L123](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L123) | 🟡 可选 |
| `harness.contract_summary_max_lines` | — | `30` | [_ws_ctx.py#L57](file:///data/Agent/xufa/workspace/.codebuddy/hooks/_ws_ctx.py#L57) | 🟡 可选 |
| `harness.model_check_stale_days` | — | `7` | [ws_agents_sync.py#L49](file:///data/Agent/xufa/workspace/.ws/bin/ws_agents_sync.py#L49), [session_context.py#L64](file:///data/Agent/xufa/workspace/.codebuddy/hooks/session_context.py#L64) | 🟡 可选 |
| `harness.gate_sub_timeout_sec` | — | `120` | [ws_gate.py#L83](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L83) | 🟡 可选 |
| `harness.debug_hooks` | `KB_HOOK_DEBUG` | `false` | [session_context.py#L36](file:///data/Agent/xufa/workspace/.codebuddy/hooks/session_context.py#L36), [precompact_snapshot.py#L34](file:///data/Agent/xufa/workspace/.codebuddy/hooks/precompact_snapshot.py#L34) | 🟢 已用环境变量（统一补入文档） |

### 类别 8 · 多智能体编排配置（保持单一独立文件 `.codebuddy/agents.config.yaml`）

- 模型候选池、角色开关（`enabled`）、`permissionMode`、并发上限（`max_parallel_executors: 2`）、审稿轮次（`max_review_rounds: 3`）、自动升档阈值已独立在 [agents.config.yaml](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml)（对应示例模板 `.codebuddy/agents.config.example.yaml`），**不建议合并搬进 `.ws/config.yaml`**，避免两处配置互相覆盖、破坏单一事实源。

---

## 三、推荐的统一配置落地方案（供审阅确认）

### 1. 文件分工与 Git 策略
- **`.ws/config.example.yaml`**（入 Git）：存放完整结构模板、详尽中文注释与安全的通用默认值（不包含个人目录与个人 Git 私库地址）。
- **`.ws/config.yaml`**（加入 **`.gitignore`**）：每台机器 / 每位使用者各自覆盖本机值（支持**只写差量覆写字段**，未写字段自动继承默认值）。
- **优先级链（从高到低）**：`CLI 显式参数` > `环境变量 (WS_*)` > `.ws/config.yaml` > `.ws/config.example.yaml / 代码内建默认值`。

### 2. 统一配置加载层设计
- **Python**：新增 `.ws/bin/ws_config.py`（纯标准库实现 + 有 PyYAML 时优先；对外提供 `load_config()` 与 `get("paths.report_root", default=...)`；严禁因为缺少 `.ws/config.yaml` 报错崩溃，始终 fail-open 回落默认值）。
- **Bash**：`.ws/bin/ws_config.py` 同时提供 CLI（`python3 .ws/bin/ws_config.py get <key>` / `export-env`），由 [.ws/bin/_lib.sh](file:///data/Agent/xufa/workspace/.ws/bin/_lib.sh) 统一导出核心变量（`WS_REPORT_ROOT`、`WS_TMP_ROOT`、`WS_BOARD_PORT`、`WS_KB_REMOTE` 等），避免每个 `.sh` 都手写一遍解析逻辑。
- **新机初始化向导**：在迁移/初始化入口（如 `.ws/bin/ws_init.sh` 或增强 `ws_migrate.sh`）做到一条命令自动完成：
  1. 复制生成 `.ws/config.yaml`、`.codebuddy/settings.json`、`.codebuddy/agents.config.yaml`；
  2. 若检测到 `extension` 硬编码路径，提示写入 VS Code settings `controltower.workspaceRoot` 与 `controltower.port`；
  3. 自动运行 `ws_agents_sync.py` 与 `ws_check.sh` 验证本机可用。

### 3. `.ws/config.example.yaml` 建议草案（供逐键核对）

```yaml
# Workspace 统一环境与组织配置模板（复制为 .ws/config.yaml 后按本机修改；.ws/config.yaml 不入 Git）
schema_version: 1

paths:
  report_root: "/data/Report"            # 生产交付根目录（换机器/换团队按实际修改）
  rawdata_root: "/data/rawdata"          # 原始测序数据只读根目录
  database_root: "/data/database"        # 公共参考库只读根目录
  tmp_root: "/data/tmp"                  # 临时与日志根目录（优先级低于环境变量 WS_TMP_ROOT）
  deliver_subdir_tpl: "Analysis/{date}"  # ws_deliver.sh 写入生产目录的子路径格式
  readonly_prefixes:
    - "/data/Report"
    - "/data/rawdata"
    - "/data/database"

org:
  preset: "enterprise_batch"             # enterprise_batch | academic_lab | custom
  product_dir_templates:                 # resolve_source() 查找生产目录的模板顺序
    - "{product}_project_{year}"
    - "{product}_{year}"
  batch_id_regex: '(?<![A-Za-z0-9])(SP20\d{9})(?![0-9])'
  contract_id_regex: '(?<![0-9])(9\d{10})(?![0-9])'
  contract_extract_patterns:             # derive_contract() 提取合同号/课题号正则顺序
    - '(SP[0-9]{5,})'
    - '(XJYF-[A-Za-z0-9]+)'
    - '^[0-9]{8}_(.+)$'
  report_title: "分析报告"
  report_lang: "zh-CN"

board:
  host: "127.0.0.1"
  port: 8792                             # 多人同机部署时务必各自修改或设 WS_BOARD_PORT
  cmd_timeout_sec: 600

tools:
  python: "python3"                      # 可填 conda/venv 内完整路径，如 /opt/conda/envs/bio/bin/python3
  rscript: "Rscript"                     # 如 /opt/R/4.3.2/bin/Rscript
  archive_format: "tar.gz"               # tar.gz | zip

kb:
  dir: ".kb"
  git_remote: ""                         # 如 git@github.com:<your-org>/<your-kb>.git；留空则 sync 只做本地 commit

backup:
  dir: ".ws/backup"
  keep: 10

host:
  ide_type: "codebuddy"                  # codebuddy | antigravity | vscode
  project_dir_env: "CODEBUDDY_PROJECT_DIR"
  session_env_vars:
    - "CODEBUDDY_SESSION_ID"
    - "ANTIGRAVITY_CONVERSATION_ID"
  session_jsonl_globs:
    - "~/.codebuddy/projects/*/*.jsonl"
  ide_history_globs:
    - "~/.local/share/CodeBuddyExtension/Data/*/CodeBuddyIDE/*/history/*"
  user_agents_dir: "~/.codebuddy/agents"
  session_scan_max_mb: 64

harness:
  max_task_size_mb: 200
  project_size_warn_gb: 2.0
  min_seal_grade: 0.8
  loop_guard_max_failures: 3
  loop_guard_max_script_edits: 4
  contract_summary_max_lines: 30
  model_check_stale_days: 7
  gate_sub_timeout_sec: 120
```

---

## 四、核对决策点（请你与复查 Agent 共同确认后再施工配置化）

1. **Git 忽略策略**：`.ws/config.yaml` 进入 `.gitignore`，只把 `.ws/config.example.yaml` 纳入 Git；本机差异通过 `ws_init.sh` 初始化——是否确认？
2. **组织命名兼容面**：除 `SP20\d{9}`、`9\d{10}`、`XJYF-*` 外，你当前或合作方还有没有其他批次号/合同号格式（例如纯数字或课题缩写）？可一并列进 `org.contract_extract_patterns`。
3. **`kb.git_remote` 默认安全值**：`.ws/config.example.yaml` 中建议将 `kb.git_remote` 默认设为 `""`（空值时 `ws_kb.sh sync` 只本地 commit 并提示尚未配置远端仓库），本机 `.ws/config.yaml` 再保留你自己的 `growkb.git`，避免别人拷贝后误推你的仓库。
4. **`ws_deliver.sh` 回填原子化清理**：`1f01cb0` 已将 [ws_deliver.sh#L35-L66](file:///data/Agent/xufa/workspace/.ws/bin/ws_deliver.sh#L35-L66) 切换为 `.meta.yaml` 与 v3.6 排除清单，目前仅剩第 [104-128 行](file:///data/Agent/xufa/workspace/.ws/bin/ws_deliver.sh#L104-L128) 仍用内嵌 Python 正则直改 `.meta.yaml`，将在下方 Step 2 改造该脚本配置化时一并切换为 `ws_meta.py set-deliverable --synced-to` + `ws_meta.py patch --set status=delivered`。
5. **ControlTower 插件配置同步**：将 `extensions/controltower-sidebar/src/{extension,serverManager,boardHost}.ts` 里写死的 `/data/Agent/xufa/workspace` 彻底移除，改为优先当前打开的 `workspaceFolders[0]` + 兜底读取 VS Code 设置 `controltower.workspaceRoot` + 读取 `.ws/config.yaml` 的端口/日志路径，做到零硬编码即可打包 `.vsix` 给他人安装。

---

## 五、v3.7 推荐施工先后顺序（含 v3.6 遗留 4 项微调）

> 目标：**先垫安全回归护栏并修掉跨物种小坑，再铺统一配置底层，最后批量去硬编码与顺手收口**，避免大改期间把已签收的 v3.6 门禁改坏。

### Step 0 · 先修 3 行微瑕疵 + 建回归护栏（不动配置架构，最快可独立提交）
1. **修复 `ws_gate.py` `check_evidence()` 子路径匹配微瑕疵（[ws_gate.py#L290-L315](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L290-L315)）**：
   - 对 `results/` 下表格同时登记完整相对路径键与去前缀键 `rel[len("results/"):]`（使 `[rat/qc.tsv#rows=4]` 与 `[results/rat/qc.tsv#rows=4]` 均可精确命中）；
   - 当 `name != base`（报告显式指定了子路径）时**禁止回退 `tables.get(base)`**，彻底杜绝多物种同名表（`results/mouse/qc.tsv` vs `results/rat/qc.tsv`）错拿张冠李戴。
2. **固化一键回归测试 `.ws/tests/test_harness_v36.py`**：
   - 纯 `/tmp` 夹具、零改动 `projects/`；
   - 覆盖 `G-01`~`G-14`、`R-01`~`R-08` 与新增的多物种 `[rat/qc.tsv#rows=4]` 正反例；
   - 跑通全绿作为后续 v3.7 配置化重构的底线保护网。

### Step 1 · 核对第四节决策后，落地核心配置中心
1. 新增 `.ws/config.example.yaml`（入 Git）并将 `.ws/config.yaml` 加入 `.gitignore`；
2. 实现 `.ws/bin/ws_config.py`（纯标准库兜底 + 优先 PyYAML；同时提供 Python `load_config()`/`get()` 与 CLI `get`/`export-env` 供 Bash 复用）；
3. 严格贯彻 4 级优先级：`CLI 显式参数 > 环境变量 (WS_*) > .ws/config.yaml > 内置默认`，缺 `.ws/config.yaml` 时 fail-open。

### Step 2 · 全仓脚本/扩展去硬编码 + 顺手带走 2 项微调
1. 按类别 1~7 改造 `_lib.sh`、`ws_check.sh`、`ws_new_project.sh`、`ws_kb.sh`、`ws_board.py`/`ws_board.sh`、`ws_session_index.py`、`ws_session_map.py`、`ws_manifest.py`、`ws_loop_guard.py`、`ws_pack.sh`、`ws_backup.sh` 与 ControlTower 扩展，消除个人路径、`/data/Report`、`growkb.git` 与组织正则硬编码；
2. **顺手带走微调 A（`ws_meta.py` `.meta.rev` 迁移继承）**：在改造 [ws_meta.py#L241-L256](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L241-L256) 读取 `min_seal_grade` 等配置项时，补充若 `.ws_state/.meta.rev` 尚不存在但任务根旧 `.meta.rev` 存在，则继承根目录版本号，防止老任务新建 `.ws_state/` 后乐观锁计数归零；
3. **顺手带走微调 B（`ws_deliver.sh` 回填原子化）**：在改造 [ws_deliver.sh#L51-L128](file:///data/Agent/xufa/workspace/.ws/bin/ws_deliver.sh#L51-L128) 去硬编码 `/data/Report/*` 与 `Analysis/{date}` 时，把内嵌 Python 正则直改 `.meta.yaml` 替换为调用 `ws_meta.py set-deliverable --synced-to` + `ws_meta.py patch --set status=delivered`。

### Step 3 · 移植初始化向导 + 全量回归交验
1. 新增 `.ws/bin/ws_init.sh`（一键从示例模板初始化本机 `.ws/config.yaml`、`.codebuddy/settings.json`、`.codebuddy/agents.config.yaml`）；
2. 运行 `python3 .ws/tests/test_harness_v36.py` + 配置覆盖正反例（如临时 `WS_REPORT_ROOT` / `WS_BOARD_PORT` 覆盖）+ `ws_check.sh` + `ws_board.py --self-test` + `G-01` 封存 4 内核 `0` 字节改动核验后提交交验。
