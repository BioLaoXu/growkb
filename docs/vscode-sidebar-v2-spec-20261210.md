# ControlTower VS Code 插件 v2 架构与改造规格书（2026-12-10）

> 制定角色：总设计师 & 项目验收官  
> 适用范围：`.ws/bin/ws_board.py` 与 `extensions/controltower-sidebar/`（从 v0.1.0 最小侧边栏升级为 **v0.2.0 完整复刻 Web 看板 + 会话精准降噪 + 原生打开旧会话**）  
> 核心依据：用户实测反馈 + `.ws/session_index.json` 真实命中核查 + CodeBuddy 实机 `probeCommands`（共 3,127 条命令、538 条会话候选）

---

## 一、v1 实测问题复盘与实机探测重大突破

### 1.1 v1 为什么达不到预期（4 个根因）
1. **形态缩水，未复刻完整 Web 看板**：v1 只做了窄屏卡片列表，缺少原 Web 版（[.ws/board/index.html](file:///data/Agent/xufa/workspace/.ws/board/index.html) / [app.js](file:///data/Agent/xufa/workspace/.ws/board/app.js)）的新建任务表单、待受理信息卡、8 列总表、回收站、分页、统计汇总和帮助文档。
2. **「超级传播」巡检会话污染导致张冠李戴**：实测 `.ws/session_index.json`（82 个会话）中，`SP20260810013` 真正干活的会话是 `4b1e90fe-a8cc-4fed-9266-927f56fe96a6`（2026-12-04，标题 `审阅 Analysis.R 脚本并撰写 readme`，命中该批次 **287 次**且仅涉及 1 个批次 1 个任务）；但因为 `build_sessions()` 只按 `date` 倒序、不做扩散度降噪，诸如 `c8a9d27a`（命中 14 个任务）、`4ea2b5a1`（25 批次 20 任务）、`c98b7f75`（20 批次 50 任务）等全局盘点/Git 清理会话全部压在所有任务最前面。
3. **未建卡批次查不到，且 `t.batch` 是 `b01` 而非 `SP2026...`**：搜索仅匹配已建任务的 `task_id`/`batch`，导致 `t.batch`（如 `b01`）掩盖了 `project_rel` 里的真正样本批次号 `SP2026...`，而且尚未在工作空间建卡的批次号完全搜不到历史会话。
4. **旧会话跳转命令写错了**：CodeBuddy 宿主并没有 `workbench.action.chat.open` 命令，导致点击「续接此会话」连续报错 `command 'workbench.action.chat.open' not found`。

### 1.2 实机探测到的 CodeBuddy 真实可用命令（来自 Output `ControlTower`）
从用户实机 `probeCommands` 输出（3,127 条命令）中已明确锁定以下真实 API：

| 能力层级 | 真实宿主命令 ID | 用途 |
|---|---|---|
| **L1 · 原生直达指定旧会话** | `tencentcloud.codingcopilot.chat.revealConversation` | **首选**：直接按会话 ID 切换到/展开指定历史会话 |
| **L1 · 备选原生直达** | `codebuddy.conversation.revealFromLink`<br/>`codebuddyTerminal.revealConversation` | 若主命令入参不兼容时依次尝试 |
| **聚焦/打开 Chat 视图** | `coding-copilot.webviews.chat.focus`<br/>`coding-copilot.webviews.chat.open` | 替代不存在的 `workbench.action.chat.open`，唤起右侧对话面板 |
| **L2 · 预填续接 Prompt** | `tencentcloud.codingcopilot.deeplink.prefillPrompt`<br/>`CodeBuddy.deeplink.prefillPrompt` | 当旧会话无法直切时，把 `resume_prompt` 直接预填进新对话输入框 |
| **辅助查询（可选）** | `genie.chat.getActiveConversationId`<br/>`codebuddy.sessionBusV2.list` | 调试或读取当前活跃会话 ID |

---

## 二、产品形态重定：完整复刻 Web 看板 + 侧边栏双入口

遵守用户明确预期：**「完全复刻之前 Web 版本看板的整个页面，并把直接打开旧会话 + 未建卡按批次查会话做进去」**。

### 2.1 编辑器宽屏主看板（`src/boardPanel.ts` — 100% 复刻 Web 版）
通过 VS Code 编辑区 `WebviewPanel`（Tab 页）完整承载原 Web 版 ControlTower 全部功能，**不删减任何列与按钮**：
1. **顶栏工具条**：状态筛选下拉框、全文搜索（必须同时匹配 `task_id`、`site` 样本批次号 `SP2026...`、`batch` 序号 `b01`、`contract`、`product`、`request`、`rel_path`）、每页条数选择器（`10/15/20/30/50/100/全部`，持久化到 `vscode.setState`）、刷新按钮、📖 帮助文档、➕ **「按批次直查会话」快捷按钮**。
2. **➕ 新建任务折叠表单**：完整保留 `batch`、`product`、`site`、`source_dir`、`contract`、`request`、`slug`、`date`、`species`、`sample_batch`、`notes`，提交走 `POST /api/create`。
3. **📥 待受理信息卡（`.inbox/`）**：完整保留批次、疑似重复警示、合同/产品、需求摘要、[受理] / [忽略] / [查看]（点击 [查看] 改为通知 Extension Host 用 `vscode.open` 直接在编辑器打开 `.inbox/<file>`）。
4. **📋 完整 8 列任务总表**：
   - 状态徽标（5 态色标）
   - 任务 ID + 相对路径
   - **批次 / 合同**：同时展示样本批次（`site`，如 `SP20260810013`）与任务序号（`batch`，如 `b01`）+ 合同号
   - 产品
   - 更新时间
   - 需求摘要（2 行截断 + hover 全文，严格 `esc()` 转义）
   - 会话列（展示优先级最高的专一会话；点击弹出「会话详情与打开面板」）
   - 操作列：[受理]（写回执） / [改状态]（下拉选择） / [改需求]（弹窗预填原值） / [删除]（输入 `DELETE` 确认移入回收站） / [打包+交付]
5. **🗑 回收站折叠区**：[找回] / [彻底删除]（输入 `DELETE` 确认）。
6. **分页器 + 底部动态汇总条** + **📖 帮助文档弹窗**（调 `/api/help`）。
7. **升级版「会话详情与跳转面板」**（点击任务行「会话」列或「按批次直查」弹出）：
   - 会话列表区：默认优先显示 **精准烙印 + 专一业务会话**，全局巡检噪声会话（`is_noise: true`）默认折叠在底部「显示全局巡检会话 (+N)」开关后；
   - 每条会话卡片展示：`title`、完整 `id`、`date`、`match_type` 徽章（`精确烙印` / `专一命中` / `批次命中` / `全局巡检`）、命中次数 `hits`、扩散度（`涉及 X 个任务 / Y 个批次`）；
   - 每条会话配备 4 个动作按钮：
     1. **`打开此会话`**（主按钮 → 走 `sessionBridge` Level 1 原生直接打开该旧会话）；
     2. **`预览对话`**（调 `GET /api/session/<id>` 在右侧/下方实时打印历史问答、脚本与结论）；
     3. **`续接上下文`**（带 `resume_prompt` 到 Chat）；
     4. **`复制 ID`**（走 Extension Host 写剪贴板）。
   - 底部提供 **「绑定其他 Session ID 到此任务」** 输入框（调 `POST /api/session/bind`）。

### 2.2 左侧边栏（`src/boardViewProvider.ts` — 快捷控制塔 + 未建卡批次直查）
侧边栏宽度有限（260–400px），定位为**「ControlTower 快捷启动器 & 未建卡批次直查入口」**：
1. **顶部主操作区**：
   - 醒目大按钮：**「🚀 打开完整看板（编辑区宽屏）」**（触发 `controltower.openFullBoard`）；
   - 快捷概览统计条（待受理卡数 / 进行中 / 已建未开工 / 已完成 / 后端在线状态）。
2. **「🔍 按批次号直查历史会话（含未建卡）」专有模块**：
   - 输入任意批次号（如 `SP20260810013`）点击查询或回车 → 调用 `GET /api/sessions/by-batch?batch=...`；
   - **即使该批次从未在 `projects/` 下建过任务卡**，也能立刻列出所有讨论过该批次的会话（按专注度与命中次数排序，`4b1e90fe` 排第 1，噪声会话自动折叠），支持直接点 **`打开此会话`** 或 **`预览对话`**。
3. **精简活跃任务快捷列表**（仅显示最近 `wip` / `planned` / `blocked` 任务摘要，点击任意任务可直接跳转打开宽屏看板定位）。
4. **配置项**：新增 `controltower.autoOpenFullBoard`（默认 `false` 或按需开启；建议侧边栏提供一键打开，同时命令面板和视图标题栏图标均一键打开宽屏面板）。

---

## 三、后端核心升级（`.ws/bin/ws_board.py`）

### 3.1 `scan_tasks()` 补全真实样本批次字段 `site`
- 位置：[.ws/bin/ws_board.py#L44-L55](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L44-L55)
- `ws_meta.scan(ROOT)` 已经返回了 `site`（即 `projects/<年>/<批次号>` 的目录名，如 `SP20260810013`），但 `scan_tasks()` 的 `keys` 元组漏掉了 `'site'`。
- **修改**：将 `'site'` 加入 `scan_tasks()` 的 `keys` 白名单，使任务对象同时具备 `site`（样本批次号）和 `batch`（任务序号 `b01`）。

### 3.2 `build_sessions()` 超级传播降噪与专注度排序（核心！）
- 位置：[.ws/bin/ws_board.py#L57-L117](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L57-L117)
- **降噪与打分规则**：
  1. 在合并 `session_index.json` 时，记录每条会话的全局扩散指标与本任务命中数：
     - `n_tasks = len(e.get('tasks') or {})`
     - `n_batches = len(e.get('batches') or {})`
     - `hits = int((e.get('tasks') or {}).get(tid) or 0)`
  2. 定义噪声标记 **`is_noise`**：
     ```python
     # 未被人工/建卡精确烙印，且一次触及大量任务或批次的全局盘点/巡检会话
     is_noise = (match_type != 'stamped') and (n_tasks >= 8 or n_batches >= 6)
     ```
  3. **额外补充批次级关联**：如果某任务有 `site`（如 `SP20260810013`），即使该会话里没提完整 `task_id` 目录名，只要 `e['batches']` 命中了 `site` 且不是 `is_noise`（或命中 ≥ 5 次），也可按 `match_type = 'batch_hit'` 关联进来（权重低于 `task_hit`），解决「建了卡但会话里只提了批次号」的问题。
  4. **严格排序键**（替代原来的仅按 `date` 排序）：
     ```python
     # 1. stamped 最高优；2. 非噪声(专一业务)优先于全局噪声；
     # 3. 本任务/批次命中次数 hits 降序；4. 涉及任务越少越专一；5. date 降序
     RANK_ORDER = {'stamped': 3, 'task_hit': 2, 'batch_hit': 1, 'legacy_map': 0}
     key=lambda s: (
         1 if s['match_type'] == 'stamped' else 0,
         0 if s.get('is_noise') else 1,
         s.get('hits', 0),
         -s.get('n_tasks', 0),
         RANK_ORDER.get(s['match_type'], 0),
         s.get('date') or '',
     )
     ```
  5. **输出结构**：每条会话对象包含 `id, date, title, host, match_type, hits, n_tasks, n_batches, is_noise`。

### 3.3 新增接口：`GET /api/sessions/by-batch?batch=<关键词>`
- **作用**：支持**未建卡的批次号**（以及模糊批次关键词）直接从 `.ws/session_index.json` 反查历史会话。
- **实现逻辑**：
  1. 解析 URL query 参数 `batch`（去首尾空白，长度 `< 2` 返回 400 错误）；
  2. 调用 `ws_session_index.ensure(auto=True)` 获取最新全量会话索引；
  3. 遍历 `sessions`：匹配条件为 `batch`（不区分大小写）出现在 `e['batches']` 键、`e['sources']` 路径或 `e['title']` 中；
  4. 计算 `batch_hits`（精确命中 `e['batches'][batch]` 优先，子串匹配次之）、`n_tasks = len(e['tasks'])`、`n_batches = len(e['batches'])`、`is_noise = (n_tasks >= 8 or n_batches >= 6)`；
  5. 按 `(0 if is_noise else 1, batch_hits, -n_tasks, e.get('date') or '')` 降序排列，返回前 30 条；
  6. 响应体：
     ```json
     {
       "ok": true,
       "batch": "SP20260810013",
       "sessions": [
         {
           "id": "4b1e90fe-a8cc-4fed-9266-927f56fe96a6",
           "title": "审阅 Analysis.R 脚本并撰写 readme",
           "date": "2026-12-04",
           "host": "codebuddy",
           "batch_hits": 287,
           "n_batches": 1,
           "n_tasks": 1,
           "is_noise": false,
           "tasks": ["20261204_atac-timeseries"]
         }
       ]
     }
     ```

### 3.4 同步修复 `ws_board.py` 小安全细节
- `GET /api/help` 与静态托管继续保留；注意 `do_GET` 解析路径时对 `/api/sessions/by-batch?...` 正确拆分 `path` 与 `query`（使用 `urllib.parse.urlparse` + `parse_qs`）。

---

## 四、核心突破：`sessionBridge.ts` 接入 CodeBuddy 原生命令

> **严禁再调用 `workbench.action.chat.open`**（已实测 CodeBuddy 中不存在该命令）。

### 4.1 级联唤醒逻辑（`openOrResumeSession(sid, detail, mode)`）

```ts
// mode: 'open' (点击打开旧会话) | 'resume' (带摘要续接) | 'copy' (仅复制上下文)
```

1. **当 `mode === 'copy'`**：
   - 若有 `detail.resume_prompt` → `vscode.env.clipboard.writeText(detail.resume_prompt)` + 提示已复制，不触碰 Chat 面板。
2. **当 `mode === 'open'`（用户主诉求：直接打开之前那个旧会话）**：
   - 先执行聚焦 Chat 视图命令确保侧边面板唤醒：
     ```ts
     await tryExec('coding-copilot.webviews.chat.focus')
       || await tryExec('coding-copilot.webviews.chat.open');
     ```
   - **Level 1：原生切换/展示指定历史会话**（在 OutputChannel 详细记录每次尝试的命令与参数，供实机确认精确入参签名）：
     依次尝试以下已探测存在的宿主命令及常见参数形状（一旦某个命令不抛错且有效，可记录日志；若均抛错则提示并平滑降级）：
     - `tencentcloud.codingcopilot.chat.revealConversation`：尝试传参 `sid`、`{ conversationId: sid }`、`{ sessionId: sid }`
     - `codebuddy.conversation.revealFromLink`：尝试传参 `sid`、`{ conversationId: sid }`
     - `codebuddyTerminal.revealConversation`（若用户在终端会话模式下）
   - **关于入参不确定的实机验证机制**：由于 `getCommands` 只返回命令 ID 不返回 TypeScript 参数签名，**必须同时新增一个调试命令 `controltower.testRevealSession`**（弹出输入框让用户输入一个真实 `sessionId`，逐个试跑上述候选入参并把每次成功/异常信息打印到 `ControlTower` OutputChannel），确保 1 分钟内就能锁定 CodeBuddy 唯一正确的入参格式。
3. **当 `mode === 'resume'` 或 Level 1 内部命令全部抛出异常时（Level 2/3 降级）**：
   - 先把 `detail.resume_prompt` 写入剪贴板（保证 100% 不丢数据）；
   - 聚焦 Chat 视图：`coding-copilot.webviews.chat.focus`；
   - **Level 2**：尝试调用已探测到的预填命令：
     - `tencentcloud.codingcopilot.deeplink.prefillPrompt`（传 `{ prompt: detail.resume_prompt }` 或 `detail.resume_prompt`）
     - `CodeBuddy.deeplink.prefillPrompt`
   - **Level 3**：若预填命令不接受直接调用，弹窗提示：`已复制旧会话 <sid> 上下文，请在右侧 Chat 输入框按 Ctrl+V 粘贴发送`（同时支持点击「查看上下文」）。

### 4.2 同步完善 `package.json` 命令与激活配置
- 为 `contributes.commands` 中每条命令补齐 `"category": "ControlTower"`，使 `Ctrl+Shift+P` 搜 `ControlTower` 能直接列出全部命令；
- 新增命令：`controltower.testRevealSession`（`title: "测试直达指定旧会话 (调试)"`）、`controltower.searchByBatch`（`title: "按批次号直查历史会话"`）；
- `activationEvents` 补齐 `onCommand:controltower.probeCommands`、`onCommand:controltower.refresh`、`onCommand:controltower.restartServer`、`onCommand:controltower.searchByBatch`、`onCommand:controltower.testRevealSession` 与 `onView:controltower.sidebarBoard`。

---

## 五、分步实施顺序与 v2 验收标准（Pass Gate）

### 实施顺序
1. **Step 1（后端升级 & 自测）**：修改 `.ws/bin/ws_board.py`（`scan_tasks` 加 `site`、`build_sessions` 降噪+专注度排序、`GET /api/sessions/by-batch`），重启 8792 并用 `curl` 验证 `SP20260810013` 返回排名第 1 为 `4b1e90fe-a8cc-4fed-9266-927f56fe96a6`；
2. **Step 2（插件宽屏全功能复刻 + 侧边栏入口 + 原生会话桥）**：新增 `src/boardPanel.ts`（完整复刻 Web 看板全部功能与样式，建议抽离或复用 `.ws/board/` 的样式与逻辑并走 `postMessage` 代理）、改造 `src/boardViewProvider.ts`（宽屏入口 + 未建卡批次直查）、更新 `src/sessionBridge.ts`（去掉 `workbench.action.chat.open`，接入 `tencentcloud.codingcopilot.chat.revealConversation` + `deeplink.prefillPrompt` + `coding-copilot.webviews.chat.focus`）、更新 `src/extension.ts` 与 `package.json`；
3. **Step 3（编译打包 & 规范提交）**：升级 `package.json` 版本号至 `0.2.0`，运行 `npm run compile` + `npm run package` 验证 `.vsix` 产物；清理并提交 `.gitignore`、`.ws/bin/ws_board.py`、`extensions/controltower-sidebar/`（不含 `node_modules`/`dist`/`*.vsix`）。

### v2 验收 Pass Gate（提交验收必须全部满足）

| 序号 | 验收项 | 硬性通过标准 |
|---|---|---|
| **1** | **100% Web 看板功能复刻** | 编辑区宽屏面板完整具备：状态筛选、含 `SP2026...` 的全文搜索、每页行数+分页、➕ 新建任务、📥 待受理（含查看原文）、📋 8 列总表（含全部 5 个操作按钮与 `DELETE` 确认）、🗑 回收站、📖 帮助文档、底部汇总 |
| **2** | **会话精准度（消灭张冠李戴）** | `GET /api/sessions/by-batch?batch=SP20260810013` 第 1 条必须为 `4b1e90fe-a8cc-4fed-9266-927f56fe96a6`（`batch_hits: 287`, `is_noise: false`）；`4ea2b5a1` 与 `c98b7f75` 必须标为 `is_noise: true` 且默认折叠不污染主列表 |
| **3** | **未建卡批次直查可用** | 在侧边栏或宽屏看板输入一个尚未建任务卡的批次号，能直接查出历史会话并支持预览对话内容与打开会话 |
| **4** | **移除错误命令 & 接入 CodeBuddy 原生命令** | 代码中零出现 `workbench.action.chat.open`；点击打开旧会话会依次触发 `coding-copilot.webviews.chat.focus` 与 `tencentcloud.codingcopilot.chat.revealConversation` / `codebuddy.conversation.revealFromLink`，并输出完整调用日志供实机核验 |
| **5** | **命令面板可用性** | `package.json` 所有命令带 `"category": "ControlTower"` 与完整 `activationEvents`，在未打开侧边栏时直接 `Ctrl+Shift+P` 执行命令不报错 |
| **6** | **构建与仓库卫生** | `npm run compile` + `npm run package` 零报错产出 `0.2.0` `.vsix`（不含 `src/` 与 `.map`）；`git status -s` 无未追踪构建垃圾 |
