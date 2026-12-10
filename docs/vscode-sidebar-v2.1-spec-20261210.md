# ControlTower 插件 v2.1 整改与体验升级规格书（2026-12-10）

> 制定角色：总设计师 & 项目验收官  
> 升级路线：`0.2.0` → **`0.2.1`**  
> 核心目标：
> 1. 修复 v2 验收查出的 **4 项代码缺陷**（彻底解决编辑区宽屏看板空白与 CSP 拦截问题）；
> 2. **左侧边栏 100% 完整复刻原 Web 看板**（表格展示、改状态、改需求、删除、打包交付、新建任务、待受理卡、回收站、分页、统计全保留，同时支持一键弹到编辑区宽屏）；
> 3. **任务行 & 批次直查直接配备一键「进入会话」按钮**（不用先弹二级弹窗，点一下直接拉起最精准的旧会话）。

---

## 一、必须修复的 4 项 v2 验收缺陷（精确到行）

### `[V2-01]` 宽屏看板白屏根因：`boardPanel.ts` 未注入 `index.html` 的 CSS 与 DOM 结构
- **精确位置**：[boardPanel.ts#L75-L157](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardPanel.ts#L75-L157)
- **问题机制**：`html()` 只做了 `fs.existsSync(idxPath)` 检查，**从未 `readFileSync` 读取 `.ws/board/index.html`**。返回给 Webview 的 HTML 没有 `<style>`，也没有 `#tasks`、`#cards`、`#fSize`、`#fStatus`、`#trash` 等任何 DOM 节点；`app.js` 启动执行 `document.getElementById('fSize').innerHTML = ...` 立即抛出 `TypeError` 导致全黑空白页。
- **修复要求**：抽离共用渲染器 `renderBoardHtml(webview, boardDir)`：
  1. 用 `fs.readFileSync(path.join(boardDir, 'index.html'), 'utf-8')` 读取原网页；
  2. 提取 `<style>...</style>` 注入到新 `<head>`；
  3. 提取 `<body>...</body>` 内部正文并剔除原有的 `<script src="/.ws/board/app.js..."></script>`；
  4. 按严格顺序拼装输出：`<head>(CSP + 原 <style> + 响应式覆盖样式)</head><body>(原 index.html 全部 DOM) + <script>(shim 注入)</script> + <script src="${appUri}"></script></body>`，确保 `app.js` 运行时全部 DOM 节点与 `window.fetch` / `window.ctBridge` shim 已就绪。

### `[V2-02]` CSP 写法冲突：`script-src` 同时含 `'nonce-...'` 与 `'unsafe-inline'` 会导致按钮全失效
- **精确位置**：[boardPanel.ts#L84](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardPanel.ts#L84)
- **问题机制**：第 84 行写了 `script-src 'nonce-${nonce}' 'unsafe-inline'`。按 CSP 规范，**只要指令里存在 `'nonce-...'`，`'unsafe-inline'` 就会被浏览器强制忽略**；而 `.ws/board/index.html` 与 `app.js` 中包含大量 `onclick="load()"`、`onclick="openSess(...)"`、`onsubmit="return create(this)"` 内联事件，白屏修好后这些按钮会被 CSP 静默拦截。
- **修复要求**：页面代码与脚本 100% 来自受控本地磁盘 `.ws/board/`，因此**去掉 `'nonce-${nonce}'`**，将 CSP 的 `script-src` 改写为：
  ```text
  default-src 'none'; style-src 'unsafe-inline'; script-src ${webview.cspSource} 'unsafe-inline'; img-src ${webview.cspSource} data:;
  ```
  注入的 shim `<script>` 标签也同步去掉 `nonce` 属性。

### `[V2-03]` 手动绑定 Session ID 必报「路径越界」：`bindSess(tid)` 传了短 ID 而非 `rel_path`
- **精确位置**：[.ws/board/app.js#L184-L189](file:///data/Agent/xufa/workspace/.ws/board/app.js#L184-L189)
- **问题机制**：`bindSess(tid)` 把任务短名 `tid`（如 `20261204_atac-timeseries`）直接当 `task` 字段传给了 `POST /api/session/bind`，而后端 `_resolve_task_dir()` 严格要求相对路径 `projects/2026/.../20261204_atac-timeseries`，导致手动绑定必失败。
- **修复要求**：在 `bindSess(tid)` 中先反查任务完整相对路径再提交：
  ```js
  const tObj = (STATE && STATE.tasks || []).find(x => x.task_id === tid);
  const taskPath = tObj ? tObj.rel_path : tid;
  post('/api/session/bind', { task: taskPath, session_id: sid });
  ```

### `[V2-04]` 批次直查弹窗命中数显示为 `0`：`sessRow()` 漏读 `batch_hits`
- **精确位置**：[.ws/board/app.js#L164](file:///data/Agent/xufa/workspace/.ws/board/app.js#L164)
- **问题机制**：`sessRow(s)` 硬编码读取 `s.hits || 0`，而 `/api/sessions/by-batch` 接口返回的命中计数字段名为 `batch_hits`。
- **修复要求**：改为 `s.hits || s.batch_hits || 0`。

---

## 二、体验升级 1：左侧边栏 100% 完整复刻 Web 看板（单一事实源架构）

按照用户要求：**不在侧边栏另搞“精简摘要版”**，直接让左侧边栏与编辑区宽屏共享同一套完整 Web 看板（表、状态修改、需求修改、删除、打包交付、新建表单、待受理、回收站、分页、帮助全部一模一样）：

1. **抽离共享宿主模块 `extensions/controltower-sidebar/src/boardHost.ts`**
   - 统一封装：
     - `renderBoardHtml(webview: vscode.Webview, boardDir: string): string`（包含 `[V2-01]` + `[V2-02]` 修复，并注入轻量侧边栏响应式适配样式）；
     - `handleBoardMessage(msg, webview, server, bridge, out)`（统一处理 `fetch` 代理、`openTaskFile`、`copyText`、`session` 跳转与 `openFullBoard`）。
   - **`BoardViewProvider`（左侧边栏）与 `BoardPanel`（编辑区宽屏）共同调用 `boardHost.ts`**，两处逻辑零重复。
   - `BoardViewProvider.resolveWebviewView()` 须设置 `localResourceRoots: [vscode.Uri.file(this.boardDir)]` 以允许加载 `.ws/board/app.js`。

2. **窄屏（侧边栏）+ 宽屏（编辑区）无损适配样式**
   - 在 [.ws/board/index.html](file:///data/Agent/xufa/workspace/.ws/board/index.html) 中给 `#cards`、`#tasks`、`#trash` 外层包一层 `.tbl-wrap { overflow-x: auto; width: 100%; }`；
   - 保留全部 8 列及所有操作按钮（`受理` / `改状态` / `改需求` / `删除` / `打包+交付`），在左侧边栏拖动宽度或横向滚动即可完整操作；
   - 侧边栏右上角 `view/title` 依然保留「放大到编辑区宽屏 (`controltower.openFullBoard`)」图标（可在工具条顺便放一个按钮），方便需要全屏看多列时 1 键弹到右侧主编辑区。
   - **重要兼容细节**：在纯浏览器打开（非插件环境）或侧边栏默认状态下，[app.js](file:///data/Agent/xufa/workspace/.ws/board/app.js) 顶部的 `fSize` 仍保持原有分页记忆与筛选体验；当 `.wrap` 在窄屏下展示时，把 `padding` 从 `20px` 自适应收紧到 `@media (max-width: 720px){ body{padding:8px} .bar input{width:100%} }`，避免浪费侧边栏横向空间。

3. **列表清晰展示样本批次号 `SP2026...`**
   - 位置：[.ws/board/app.js#L104](file:///data/Agent/xufa/workspace/.ws/board/app.js#L104)
   - 目前第 104 行只渲染 `${t.batch||'—'}`（显示为 `b01`、`b17`），用户肉眼很难分辨属于哪个 `SP2026...` 样本批次。
   - **修改**：优先展示 `t.site` 与 `t.batch`：
     ```js
     <td><b>${esc(t.site || t.batch || '—')}</b>${t.site && t.batch ? ` <small class="mut">${esc(t.batch)}</small>` : ''}<br><small>${esc(t.contract || '—')}</small></td>
     ```

---

## 三、体验升级 2：任务行与批次直查「一键直达进入会话」

按照用户要求：**点击或查看匹配结果时，不用必须先点进二级弹窗才能点“打开”，直接把「进入会话」按钮放到列表行上**；同时保留「更多/详情」入口用于预览对话、查看其它命中会话或手动绑定。

1. **任务总表「会话」列直接提供一键「进入会话」按钮（`app.js` `sessCell(tid)`）**
   - 位置：[.ws/board/app.js#L142-L148](file:///data/Agent/xufa/workspace/.ws/board/app.js#L142-L148)
   - 逻辑：
     - 从 `(STATE.sessions || {})[tid] || []` 中挑选首选会话 `s0`（因为后端已排序，优先取第一条非噪声会话 `list.find(s => !s.is_noise) || list[0]`）；
     - **当在 IDE 插件内（`window.ctBridge` 存在）时**，直接在单元格渲染：
       1. 主按钮：**`<button class="primary" onclick="ctOpen('${esc(s0.id)}')" title="${esc((s0.title||'') + ' | ' + (s0.date||'') + ' | ' + s0.id)}">进入会话</button>`** —— 点一下直接调用原生命令切回该会话；
       2. 次按钮：**`<button onclick="openSess('${esc(tid)}')" title="查看全部会话、对话预览与绑定">详情${list.length > 1 ? ' (' + list.length + ')' : ''}</button>`** —— 点开弹窗可预览历史问答、切换其他会话或绑定新 ID；
       3. 下方附一行小字摘要（`<small class="mut">${esc(s0.date.slice(5))} ${esc((s0.title||'').slice(0,12))}${s0.is_noise?' [巡检]':''}</small>`），让用户点之前就知道会进入哪个对话。
     - **当在纯网页版（无 `window.ctBridge`）时**：保留原样点击标题打开弹窗 + 复制 ID，并支持预览对话内容。

2. **「🔎 批次直查」结果同步降噪 + 第一按钮即为「进入会话」**
   - 位置：[.ws/board/app.js#L218-L231](file:///data/Agent/xufa/workspace/.ws/board/app.js#L218-L231)（`openBatchSearch()`）与 `sessRow(s)`
   - 修改：
     - `sessRow(s)` 内第一个主按钮文案统一为 **`进入会话`**（调用 `ctOpen`）；
     - `openBatchSearch()` 渲染结果时与 `openSess()` 保持一致：**将 `!s.is_noise` 专一业务会话排在主列表，将 `s.is_noise` 全局巡检会话折叠在 `<details>显示全局巡检会话（+N）</details>` 中**，避免查批次号时又被巡检会话刷屏。

---

## 四、版本打包与验收清单（v0.2.1 Pass Gate）

### 构建与部署步骤
1. 修改 `extensions/controltower-sidebar/package.json` 版本号为 **`0.2.1`**；
2. 完成 `src/boardHost.ts` 抽离、`src/boardViewProvider.ts` 与 `src/boardPanel.ts` 接入、`.ws/board/index.html` 与 `app.js` 升级；
3. 在 `extensions/controltower-sidebar/` 运行 `npm run compile && npm run package`，确认产出 `controltower-sidebar-0.2.1.vsix`；
4. 确认 `.ws/bin/ws_board.py` 运行在 `127.0.0.1:8792`，将 `controltower-sidebar-0.2.1.vsix` 重新安装到 **Remote-SSH 远端**并重载窗口；
5. 实机点击一次 **`进入会话`**（或在 `Ctrl+Shift+P` 跑一次 `ControlTower: 测试直达指定旧会话 (调试)`），收集 OutputChannel `ControlTower` 里的真实命令执行结果（确认是否直接切回旧会话或走了 L2/L3 降级）。

### 验收 Pass Gate（全部通过后统一提交 Git）

| 序号 | 验收项 | 硬性通过标准 |
|---|---|---|
| **1** | **侧边栏 100% 复刻 Web 看板** | 打开左侧边栏直接展示完整看板：状态筛选、全文搜索（含 `SP2026...`）、每页条数+分页、➕ 新建任务、📥 待受理卡、📋 8 列总表（改状态下拉、改需求回填、输入 `DELETE` 删除、打包+交付）、🗑 回收站、📖 帮助、底部汇总 |
| **2** | **宽屏 Tab 彻底可用** | 点击右上角「打开完整看板（编辑区宽屏）」图标，右侧编辑器 Tab 正常加载完整看板，**无黑屏/白屏**，所有按钮点击有响应 |
| **3** | **一键「进入会话」直达体验** | 任务总表每行有会话的任务直接显示 **`进入会话`** 按钮 + `详情 (N)` 按钮；`🔎 批次直查` 输入 `SP20260810013` 后第 1 名为 `4b1e90fe`（显示 `命中 287`）且直接带 **`进入会话`** 按钮，噪声会话折叠 |
| **4** | **手动绑定修复** | 在任务会话弹窗里输入合法 Session ID 点击绑定，`POST /api/session/bind` 返回 `ok: true` 并写入 `.meta.yaml` |
| **5** | **会话桥实机核验** | OutputChannel `ControlTower` 记录 `coding-copilot.webviews.chat.focus` 与 `tencentcloud.codingcopilot.chat.revealConversation` 调用结果，无 `command not found` 报错 |
| **6** | **仓库卫生** | `git status -s` 仅含干净源码/文档改动，`.ws/board/`、`.ws/bin/`、`extensions/controltower-sidebar/`、`docs/` 分批或规范提交，无 `node_modules`/`dist`/`*.vsix` 入库 |
