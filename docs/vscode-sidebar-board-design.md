# ControlTower VS Code 侧边栏插件设计骨架与开发指南

> 目标：将当前依赖浏览器访问的 `8792` 网页版看板，改造为原生嵌入 **VS Code / CodeBuddy 左侧边栏（Activity Bar）** 的插件（`.vsix`），同时规划向 **Antigravity 侧边栏** 的复用路径；重点打通 **「任务 ↔ 会话 Section/Session ID 展示、内容回溯预览与一键续接旧会话」** 闭环。

---

## 〇、环境基线与构建约束（实施 Agent 必读）

- **已验证服务器工具链**：`Node.js v20.20.2`、`npm 10.8.2`、`npx`（`/usr/bin/`）；`Python 3.8.10` + `PyYAML 5.3.1`。
- **禁止全局安装依赖**：遵守环境红线，**严禁执行 `npm install -g`**；所有前端/构建依赖（`typescript`、`esbuild`、`@types/vscode`、`@vscode/vsce`）必须安装在 `extensions/controltower-sidebar/package.json` 的 `devDependencies` 中，通过 `npx` 或 `npm run` 调用。
- **Git 忽略项**：初始化插件目录时，须同步在根目录 `.gitignore` 追加 `extensions/*/node_modules/`、`extensions/*/dist/`、`extensions/*/*.vsix`，严禁将构建产物或依赖包提交入库。
- **业务树与写守卫隔离**：插件作为视图宿主，不得直接读写 `projects/` / `scratch/` 下的 `.meta.yaml`，所有业务状态变更必须通过 `ws_board.py` API（底层走 `ws_meta.atomic_patch_meta` 与 `.ws/bin/ws_*.sh`）完成。

---

## 一、核心痛点与建设目标

1. **入口碎片化 → 侧边栏常驻入口**
   - 现状：需手动确认 `ws_board.sh` 启动状态、配置 SSH 端口转发并切出 IDE 打开浏览器。
   - 目标：打开工作空间后，左侧边栏直接常驻 **ControlTower** 图标；窄屏模式做快速浏览与操作，需要看全表或复杂表单时一键在编辑区 Tab 展开宽屏面板。
2. **Remote-SSH 免端口转发、零公网暴露**
   - 现状：为支持本地浏览器直连，`ws_board.py` 被迫改为 `0.0.0.0:8792` 无鉴权暴露。
   - 目标：将插件声明为 `extensionKind: ["workspace"]`（运行在远端服务器 Extension Host 上），插件直接通过远端 `127.0.0.1:8792` 与看板后端通信，彻底取消 `0.0.0.0` 监听与手工 SSH `-L` 隧道。
3. **任务与历史会话断层 → 点击 Session ID 预览与直达续接**
   - 现状：看板仅显示截断标题，点击只弹框复制 ID，无法直接调出旧对话内容或继续分析。
   - 目标：
     - 完整聚合展示每个任务关联的所有会话（精确 ID、来源 IDE、标题、日期、匹配来源）；
     - 点击 Session ID **立即在面板右侧/下方打印并渲染该旧会话的对话摘要（原始需求、关键参数、执行脚本、最终结论）**；
     - 提供 **「一键直达 / 续接此会话」** 按钮：优先尝试拉起原会话，若宿主 IDE 未开放内部 API，则自动降级为终端 CLI 续接或带入完整上下文开启新对话进行后续个性化分析。

---

## 二、总体架构设计

采用 **「后端业务单一事实源不变 + VS Code 远端插件轻量宿主 + 跨 IDE 会话桥接层」** 架构：

```mermaid
flowchart TD
    subgraph Client["用户本机 UI 层 (Windows / macOS)"]
        SB["左侧边栏 WebviewView<br/>(窄屏任务列表 / 待受理 / 会话入口)"]
        WP["编辑区 WebviewPanel<br/>(宽屏总表 / 会话上下文全文预览)"]
        ChatUI["CodeBuddy / VS Code Chat 面板"]
    end

    subgraph Remote["远端服务器 Extension Host (extensionKind: workspace)"]
        EXT["插件主入口 extension.ts"]
        SM["serverManager.ts<br/>(检测/拉起/保活 ws_board.py)"]
        BC["backendClient.ts<br/>(HTTP 127.0.0.1:8792)"]
        BR["sessionBridge.ts<br/>(三级会话唤醒与上下文续接)"]
    end

    subgraph Backend["远端看板服务 ws_board.py (127.0.0.1:8792)"]
        API_S["GET /api/state<br/>(任务+卡+回收站+三路会话聚合)"]
        API_D["GET /api/session/:id<br/>(流式读取 jsonl 提取对话摘要)"]
        API_W["POST /api/create|update|accept|deliver|bind"]
    end

    subgraph Disk["磁盘唯一事实源"]
        META["projects/*/*/*/.meta.yaml<br/>(含 sessions 烙印)"]
        INBOX[".inbox/ & .outbox/"]
        IDX[".ws/session_index.json<br/>& session_map.json"]
        JSONL["~/.codebuddy/projects/*/*.jsonl<br/>(会话正本)"]
    end

    SB <-->|"postMessage"| EXT
    WP <-->|"postMessage"| EXT
    EXT --> SM
    EXT --> BC
    EXT --> BR
    BR -->|"L1 内部命令 / L2 CLI / L3 剪贴板+Chat"| ChatUI
    BC <-->|"127.0.0.1:8792"| API_S
    BC <-->|"127.0.0.1:8792"| API_D
    BC <-->|"127.0.0.1:8792"| API_W
    API_S --> META
    API_S --> INBOX
    API_S --> IDX
    API_D --> JSONL
    API_W --> META
```

### 为什么选 `extensionKind: ["workspace"]`？
在 Remote-SSH 模式下，VS Code 扩展有两种运行位置：
- `ui`（跑在用户本地 Windows 上）：需要自己走 `ssh` 调远端命令，极易受本地环境与路径差异影响；
- **`workspace`（跑在远端 Linux Extension Host 上，推荐）**：
  1. 与 `/data/Agent/xufa/workspace` 处于同一台机器，可直接访问 `127.0.0.1:8792`、执行 `ws_board.sh start`、检查 `.meta.yaml` 与 `~/.codebuddy/projects/*.jsonl`；
  2. Webview 视图仍自动由 VS Code 透明投射到用户本地 UI，体验无感且无需任何 SSH 端口转发配置。

---

## 三、插件目录骨架与职责划分

建议将插件源码存放在工作空间内独立的 `extensions/controltower-sidebar/`（不侵入 `projects/` 业务树，打包后的 `.vsix` 可单独发布）：

```text
extensions/controltower-sidebar/
├── package.json                  # 扩展清单：贡献 ActivityBar、View、命令、配置项
├── tsconfig.json                 # TypeScript 编译配置
├── esbuild.mjs                   # 打包脚本（Extension Host + Webview 各自 bundle）
├── media/
│   └── tower.svg                 # 左侧边栏 Activity Bar 单色矢量图标
├── src/
│   ├── extension.ts              # 激活入口：注册 ViewProvider、命令、托管服务初始化
│   ├── types.ts                  # 任务、信息卡、会话摘要、前后端消息协议类型定义
│   ├── serverManager.ts          # 探测 127.0.0.1:8792；未启动时自动执行 ws_board.sh start
│   ├── backendClient.ts          # 封装对 ws_board.py REST API 的请求与错误处理
│   ├── boardViewProvider.ts      # 左侧边栏 WebviewViewProvider（窄屏紧凑视图）
│   ├── boardPanel.ts             # 编辑区 WebviewPanel（宽屏完整管理 + 会话全文抽屉）
│   └── sessionBridge.ts          # 核心：Session ID 点击后的详情打印与三级会话唤醒策略
└── webview/
    ├── common.css                # 复用 VS Code CSS 变量（--vscode-sideBar-background 等）适配明暗主题
    ├── state.js                  # 共享前端状态、筛选、分页、转义工具
    ├── sidebar.html / sidebar.js # 侧边栏视图（按状态分组/精简卡片/Session ID 入口）
    └── panel.html / panel.js     # 编辑区宽屏视图（含右侧 Session 对话上下文阅读器）
```

---

## 四、核心模块详细设计

### 4.1 `package.json` 关键贡献点设计

```json
{
  "name": "controltower-sidebar",
  "displayName": "ControlTower 工作空间看板",
  "version": "0.1.0",
  "publisher": "xufa-bioinfo",
  "engines": { "vscode": "^1.85.0" },
  "extensionKind": ["workspace"],
  "activationEvents": [
    "onView:controltower.sidebarBoard",
    "onCommand:controltower.openFullBoard"
  ],
  "main": "./dist/extension.js",
  "contributes": {
    "viewsContainers": {
      "activitybar": [
        {
          "id": "controltower-container",
          "title": "ControlTower",
          "icon": "media/tower.svg"
        }
      ]
    },
    "views": {
      "controltower-container": [
        {
          "type": "webview",
          "id": "controltower.sidebarBoard",
          "name": "任务与会话看板"
        }
      ]
    },
    "commands": [
      { "command": "controltower.refresh", "title": "刷新看板", "icon": "$(refresh)" },
      { "command": "controltower.openFullBoard", "title": "在编辑区打开宽屏看板", "icon": "$(open-preview)" },
      { "command": "controltower.restartServer", "title": "重启后端服务 (8792)" },
      { "command": "controltower.probeCommands", "title": "探测当前 IDE 会话命令 (调试)" }
    ],
    "menus": {
      "view/title": [
        { "command": "controltower.refresh", "when": "view == controltower.sidebarBoard", "group": "navigation" },
        { "command": "controltower.openFullBoard", "when": "view == controltower.sidebarBoard", "group": "navigation" }
      ]
    },
    "configuration": {
      "title": "ControlTower",
      "properties": {
        "controltower.port": { "type": "number", "default": 8792 },
        "controltower.autoStartBackend": { "type": "boolean", "default": true }
      }
    }
  }
}
```

### 4.2 后端服务扩展与 API 契约（改造 `ws_board.py`）

插件不另写 Python 解析逻辑，继续由 `ws_board.py` 承担数据聚合。**兼容性铁律**：原有 `/` 静态网页看板与既有接口保持向后兼容，新增/增强能力通过向后兼容字段与新路由暴露。

#### 1. 已有索引契约（已实测）
`.ws/session_index.json`（由 `.ws/bin/ws_session_index.py` 生成，当前已索引 80 个会话）真实结构如下：
- 顶层键：`built`、`source`、`sessions`
- 单条 `sessions[id]` 键：`id`、`file`、`cwd`、`title`、`date`、`batches`（命中计数字典）、`contracts`、`tasks`、`sources`、`mtime`、`size`、`truncated`

#### 2. 增强 `GET /api/state`（统一三路会话聚合）
`ws_board.py` 直接 `import ws_session_index`，在 `/api/state` 内调用 `ws_session_index.ensure(auto=True)`（内部仅做 `os.stat` 增量比对，无变化时几毫秒返回，避免起子进程），再按以下优先级合并并按 `id` 去重：
- **来源 A（最高优 `stamped`）**：`ws_meta.scan()` 透出的 `.meta.yaml` 内 `sessions` 字段；
- **来源 B（`task_hit` / `batch_hit`）**：`session_index.json` 中 `tasks` 命中 `task_id` 或 `batches` 命中 `batch` 的会话（按命中次数与 `mtime` 降序）；
- **来源 C（`legacy_map`）**：`.ws/session_map.json` 历史兜底。

响应中 `sessions` 字段（`{ [task_id]: SessionSummary[] }`）每条结构固定为：
```json
{
  "id": "a1b2c3d4-...",
  "host": "codebuddy",
  "title": "SP20260929002 peak overlap 分析",
  "date": "2026-12-08",
  "match_type": "stamped",
  "hits": 12
}
```

#### 3. 新增 `GET /api/session/<session_id>`（流式解析旧会话内容）
- **路径白名单查找（杜绝路径遍历）**：先用正则校验 `^[a-zA-Z0-9_-]{8,128}$`，再通过 `ws_session_index.ensure(auto=True)['sessions'].get(session_id)` 取已登记的 `entry['file']`；若未命中索引再只读查找 `~/.codebuddy/projects/*/<session_id>.jsonl` 并校验 `os.path.realpath`。
- **Schema 防御性解析（实施前先抽查真实文件）**：当前容器未必挂载运行中的 `~/.codebuddy/projects/`，**实施 Agent 在编码本接口前，须先在真实服务器环境抽取 1 个最新 `.jsonl` 的前 50 行事件键名**确认 `message` / `content` / `tool_use` / `tool_result` 的实际字段路径，再编写容错解析器：
  - 逐行流式读取，总扫描字节上限设为 `64 MB`（或最多保留最近 60 轮有效对话），防止 OOM；
  - 忽略纯心跳/元数据噪声事件，遇到未知事件类型安全跳过；
  - 对超长 `tool_result`（如 TSV 表输出）截断为前 300 字符预览，仅提取工具名与涉及脚本/产物路径。
- **标准响应体**：
  ```json
  {
    "ok": true,
    "session": {
      "id": "a1b2c3d4-...",
      "host": "codebuddy",
      "title": "...",
      "cwd": "/data/Agent/xufa/workspace",
      "date": "2026-12-08",
      "total_turns": 14,
      "truncated": false,
      "batches": ["SP20260929002"],
      "tasks": ["20261208_peak-overlap"],
      "turns": [
        {"role": "user", "ts": "2026-12-08 10:12", "text": "客户原始需求..."},
        {"role": "assistant", "ts": "2026-12-08 10:15", "text": "已完成脚本...", "tools": ["Write: scripts/01_overlap.R"]}
      ],
      "resume_prompt": "【续接历史会话 a1b2c3d4-...】\n原任务目录：...\n原需求：...\n已完成脚本与结论：...\n请基于上述上下文继续进行以下新需求："
    }
  }
  ```
  - 会话不存在或解析失败时统一返回现有错误处理结构：`{"ok": false, "error": {"message": "...", "retriable": false, "next_steps": [...]}}`（HTTP 404/400）。

#### 4. 新增 `POST /api/session/bind`（手工补录/纠偏绑定）
- **请求体**：`{"task": "projects/2026/.../20261208_...", "session_id": "<id>", "date": "2026-12-08"}`
- **行为**：校验 `task` 位于 `projects/` 或 `scratch/`（防越界）及 `session_id` 格式合法后，调用 `ws_meta.stamp_session()` 写入 `.meta.yaml` 的 `sessions` 字段，返回 `{"ok": true, "sessions": [...]}`。

### 4.3 双形态 Webview、CSP 策略与 `postMessage` 通信协议

#### Webview 安全与状态保活硬性约定
1. **严格 CSP 模板**（`boardViewProvider.ts` 与 `boardPanel.ts` 共用同一份 `getHtml()` 构造器）：
   ```html
   <meta http-equiv="Content-Security-Policy"
     content="default-src 'none'; style-src ${webview.cspSource} 'unsafe-inline'; script-src 'nonce-${nonce}'; img-src ${webview.cspSource} data:;">
   ```
   禁止加载任何外网 CDN，所有本地脚本通过 `webview.asWebviewUri(...)` 加载并附带每次渲染随机生成的 `nonce`。
2. **侧边栏状态保活**：注册 `WebviewViewProvider` 时设置 `webviewOptions: { retainContextWhenHidden: true }`，避免用户在侧边栏切到资源管理器或搜索后再切回时丢失筛选词、页码与展开的会话抽屉。

#### 双形态界面布局
- **侧边栏视图 (`sidebar.html`)**（适配 260–400px 窄屏）：
  - 顶部：状态筛选下拉 + 搜索框 + 刷新 / 「在编辑区展开宽屏」按钮；
  - 折叠区 1：待受理信息卡（高亮徽标提示数量）；
  - 主列表：**卡片式紧凑列表**，每张卡展示：状态色条 + `task_id` + `batch` + 需求 2 行截断 + **Session ID 药丸标签** + 常用操作按钮；
  - 点击 Session ID 药丸：在侧边栏内展开**「会话详情抽屉」**，直接打印该会话的用户提问序列、助手关键结论、涉及文件列表，并提供「打开/续接此会话」「复制恢复上下文」「复制 ID」三个按钮。
- **宽屏面板 (`panel.html`)**：在编辑区 Tab 打开完整 8 列总表 + 左表右抽屉分栏阅读旧会话完整记录，支持「新建任务」「回收站」全功能。

**Extension ↔ Webview 消息协议**：

| 方向 | `type` | 载荷 `payload` | 用途 |
|---|---|---|---|
| Webview → Ext | `ready` | — | 页面加载完成，请求首次 `/api/state` |
| Webview → Ext | `apiRequest` | `{ method, path, body, reqId }` | 代理转发增删改 API 到 `ws_board.py` |
| Webview → Ext | `inspectSession` | `{ sessionId, taskRelPath }` | 拉取 `/api/session/<id>` 并渲染对话内容 |
| Webview → Ext | `resumeSession` | `{ sessionId, taskRelPath, mode }` | 触发 `sessionBridge` 唤起/续接旧会话 |
| Webview → Ext | `openTaskFile` | `{ relPath }` | 在编辑器中直接打开 `report.md` 或 `.meta.yaml` |
| Ext → Webview | `stateUpdate` | `{ state, serverOnline }` | 推送最新任务/卡/会话数据 |
| Ext → Webview | `sessionDetail` | `{ session, error }` | 回传解析后的旧会话对话与 `resume_prompt` |
| Ext → Webview | `notify` | `{ level, message }` | 提示成功/失败/降级引导信息 |

### 4.4 核心难点：`sessionBridge.ts` 点击 Session ID 续接旧会话的三级策略

由于不同版本 CodeBuddy / VS Code 分叉对扩展内部命令的开放程度不同，必须设计**三级优雅降级**机制（保证在任何环境下点击都有确定可用的结果）：

1. **Level 1：原生内部命令直达（最优，需在 Phase 1 实机探测后绑定）**
   - 在插件中预置调试命令 `controltower.probeCommands`，在真实 CodeBuddy IDE 中执行以下探测逻辑并将结果输出到专属 OutputChannel：
     ```ts
     const all = await vscode.commands.getCommands(true);
     const hits = all.filter(c => /codebuddy|chat|session|history|conversation/i.test(c)).sort();
     outputChannel.appendLine(hits.join('\n'));
     ```
   - 若探测结果中存在类似按 `sessionId` 打开/恢复会话的命令，将命令名写入配置表并优先通过 `try { await vscode.commands.executeCommand(cmd, sessionId); } catch { ... }` 触发直达跳转。
2. **Level 2：CLI / 终端拉起旧会话（备选）**
   - 若内部命令未开放或参数不兼容，检查是否存在支持 `--resume <sessionId>` 或会话恢复参数的 CLI（如 `codebuddy` / `buddycn` CLI）。
   - 若支持 → 由扩展创建/复用 VS Code 集成终端自动执行恢复命令，免去手工拼命令。
3. **Level 3：自动提取结构化历史摘要注入新会话（100% 兜底可用）**
   - 当宿主 IDE 完全封闭历史会话跳转 API 时，这是最稳定实用的方案：
     1. 后端 `GET /api/session/<id>` 已流式提取出该会话的**原任务路径、客户需求、关键脚本、最终结论与最后 3 轮问答**，并拼装为标准 `resume_prompt`；
     2. 插件先在抽屉内清晰打印完整对话内容供用户过目确认（支持一键导出为该任务下的临时参考或复制）；
     3. 点击 **「带上下文继续分析」** 时：
        - 先尝试 `vscode.commands.executeCommand('workbench.action.chat.open', { query: resume_prompt })` 直接打开 Chat 面板并预填上下文；
        - 若宿主不支持 `query` 参数或报错，则自动执行 `vscode.env.clipboard.writeText(resume_prompt)` 并打开 Chat 输入框，右下角弹出提示：`已复制旧会话 <id> 完整上下文，按 Ctrl+V 发送即可无缝续接`。

### 4.5 双端兼顾：Antigravity 侧边栏复用路线

虽然 VS Code 插件（`.vsix`）若兼容 VS Code 引擎 API 理论上也可在支持扩展的 IDE 中运行，但在 **Antigravity** 中更推荐用其原生 **MCP App** 能力复用同一套后端：
- **为什么更优**：Antigravity 原生支持 MCP App 的 `aux_pane`（辅助侧边栏）与 `global`（左侧边栏全页入口），无需维护两套扩展打包管线，且 Antigravity 原生提供 `ConversationService` 本地 API 与 `conversation://<id>` 深链，对 Antigravity 自身历史会话的跳转更直接；
- **复用方式**：
  1. **逻辑零重复**：所有任务扫描、`.meta.yaml` 读写、三路会话索引和 `.jsonl` 对话提取全部保留在 `.ws/bin/ws_board.py`（或抽成共享 Python 模块 `ws_board_core.py`）；
  2. **双壳共享**：VS Code `.vsix` 壳通过 HTTP `127.0.0.1:8792` 调 `ws_board_core`；Antigravity MCP Server 壳通过 Python `import ws_board_core` 直接渲染同款单文件 HTML UI 到左侧边栏。

---

## 五、详细开发流程与分阶段里程碑

### Phase 0：后端地基与历史 Bug 清理（前置条件 · 约 0.5 天）
1. 修复 [workspace-bug-audit-20261209.md](file:///data/Agent/xufa/workspace/docs/workspace-bug-audit-20261209.md) 中的 P0/P1 问题：`ws_board.py` 切回 `127.0.0.1`、路径越界校验、`atomic_patch_meta` 修复与复用。
2. 在 `ws_meta.py` 的 `scan()` 中透出 `sessions` 字段；在 `ws_board.py` 接入 `ws_session_index.ensure(auto=True)`，完成三路会话聚合。
3. 在 `ws_board.py` 新增 `GET /api/session/<id>`（流式解析 `.jsonl` 输出对话轮次与 `resume_prompt`）和 `POST /api/session/bind`，并用 `curl` 验证返回 JSON 正确、大文件不超内存。

### Phase 1：IDE 命令探测与插件最小骨架（约 0.5 天）
1. 确认服务器/构建机 Node.js（≥ 18）与 `npx` / `@vscode/vsce` 可用。
2. 初始化 `extensions/controltower-sidebar/`：配置 `package.json`、`tsconfig.json`、`esbuild.mjs`。
3. 编写 `serverManager.ts` + 空壳 `boardViewProvider.ts` + 调试命令 `controltower.probeCommands`。
4. 构建安装最小 `.vsix` 到 CodeBuddy，点击侧边栏图标验证：
   - 侧边栏能正常拉起本地 `8792` 看板后端并展示任务列表；
   - 运行 `probeCommands` 获取 CodeBuddy 实际暴露的命令清单，**据实确定 `sessionBridge.ts` Level 1/2 可用的真实命令名**。

### Phase 2：完整侧边栏看板 + 会话打印与续接（约 1–1.5 天）
1. 移植并重构 `webview/sidebar.html|js`：适配 VS Code 明暗主题 CSS 变量，修复原有 XSS 转义与行内回填缺陷。
2. 实现 **Session ID 点击 → 对话回溯阅读器**：点击任务上的 Session ID 后，侧边栏/宽屏抽屉实时渲染该历史会话的完整问答轨迹、提及脚本与产物路径，支持一键打印/导出 Markdown 摘要或复制。
3. 实现 `sessionBridge.ts` 三级续接逻辑与 `boardPanel.ts` 宽屏管理视图（含待受理卡、回收站、打包交付全操作）。

### Phase 3：Remote-SSH 联调、打包与日常使用（约 0.5 天）
1. 在真实 Remote-SSH 环境下（Windows 本地 CodeBuddy 连远端 `/data/Agent/xufa/workspace`）验证：
   - 无手工端口转发情况下侧边栏正常读写；
   - `ws_board.py` 未启动时，点开侧边栏 3 秒内自动拉起服务并加载数据；
   - 触发一次真实任务的「点击 Session ID → 打印旧会话 → 续接发起个性化分析」端到端闭环。
2. 使用 `npx @vscode/vsce package` 打包生成 `controltower-sidebar-0.1.0.vsix`，记录安装与升级脚本到 `.ws/bin/`（例如 `code --install-extension` / `buddycn --install-extension`）。
3. （可选扩展）基于抽离的 `ws_board_core.py` 封装 Antigravity MCP App 入口，实现双 IDE 侧边栏体验统一。

---

## 六、关键风险与避坑清单

1. **Webview CSP 与脚本加载限制**：VS Code Webview 默认禁止内联 `<script>` 和外部 CDN，必须为每个脚本标签生成随机 `nonce` 并通过 `webview.asWebviewUri(...)` 加载本地 JS/CSS。
2. **大 `.jsonl` 会话文件导致后端卡顿或 OOM**：单个长分析会话的 `.jsonl` 可能达数十 MB（多为工具大表输出），`/api/session/<id>` 必须严格逐行流式读取、截断单条超长 `tool_result`（如超过 1000 字符只保留头尾摘要）并设置扫描字节上限，绝不可一次性 `json.loads` 整文件。
3. **CodeBuddy 内部命令无公开契约风险**：未公开命令可能随 IDE 升级改名或变更入参，因此 `sessionBridge.ts` 在调用 Level 1 命令时必须包在 `try/catch` 中并校验返回值，失败时自动无感降级到 Level 3（上下文摘要注入），确保主流程永不报错卡死。
4. **多窗口同时拉起 8792 端口冲突**：若同时打开多个 IDE 窗口，`serverManager.ts` 必须先 `GET http://127.0.0.1:8792/api/state` 探活，确认已运行即直接复用，避免重复 `start` 杀掉正在执行打包/交付的子进程。
5. **与 Workspace 规范红线保持一致**：插件作为「视图与交互壳」，**绝不绕过 `.ws/bin/` 脚本直接写 `.meta.yaml` 或操作 `projects/`**；所有写操作仍统一走 `ws_board.py` → `ws_meta.atomic_patch_meta` / `ws_new_task.sh` / `ws_pack.sh` 链路，确保钩子守卫、并发锁与回执对账完整生效。

---

## 七、分阶段验收清单（交给总设计师验收的交付标准）

实施侧每推进完一个 Phase，须提交对应交付物与验证证据，未通过前不进入下一 Phase：

| Phase | 必交交付物 | 必跑验证与通过标准（Pass Gate） |
|---|---|---|
| **Phase 0**<br/>后端地基 | Bug 清零提交 + `GET /api/session/<id>` + `POST /api/session/bind` | 通过 [workspace-bug-audit-20261209.md](file:///data/Agent/xufa/workspace/docs/workspace-bug-audit-20261209.md) 第四节全部 6 条验收项；`curl` 实测真实 Session ID 返回合法 `turns` 与 `resume_prompt`，越界 ID 拦截返回 400/404 |
| **Phase 1**<br/>插件骨架 | `extensions/controltower-sidebar/` 源码、`esbuild` 构建配置、最小 `.vsix`、`probeCommands` 输出清单 | `npm run build` 与 `npx @vscode/vsce package` 零报错产出 `.vsix`；安装进 CodeBuddy 后左侧边栏图标正常显示并拉起 `127.0.0.1:8792`；提交真实 `probeCommands` 命令清单以拍板 L1/L2 跳转方案 |
| **Phase 2**<br/>核心功能 | 侧边栏紧凑视图 + 宽屏面板 + 会话详情抽屉 + `sessionBridge.ts` 三级续接 | 在测试任务卡上完成：`状态筛选/修改`、`点击 Session ID 完整打印历史问答`、`点击续接旧会话成功唤起原会话或自动注入 resume_prompt`、`手工绑定 sessionId 写回 .meta.yaml` |
| **Phase 3**<br/>联调打包 | 最终 `.vsix` 产物、更新后的 `.gitignore`、安装/升级说明（及可选 Antigravity MCP App 复用评估） | 在 Remote-SSH（无手工 `-L` 端口转发）环境下端到端跑通：`关闭 8792 服务 → 打开侧边栏自动拉起 → 受理/查看会话/续接分析` 全闭环无报错 |

