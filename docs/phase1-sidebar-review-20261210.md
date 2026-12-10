# Phase 1 侧边栏插件代码审查与整改升级方案（2026-12-10）

> 审查范围：`extensions/controltower-sidebar/`（未追踪代码与 `.vsix` 包）及 `.ws/bin/ws_board.py`（未提交的 `/api/session/<id>` 与 `/api/session/bind`）  
> 审查角色：总设计师 & 项目验收官  
> 审查结论：**🟡 退回整改** —— 后端会话接口设计合理可保留，但插件前端与探活层存在 **3 项 🔴 阻断级 Bug**（直接导致「打开侧边栏页面空白 + 反复报错后端未运行 + 历史会话药丸丢失」）以及 **5 项 🟡 交互与工程改造项**。

---

## 〇、开发与构建红线（接手 Agent 必读）

1. **禁止全局装包**：严禁执行 `npm install -g`，在 `extensions/controltower-sidebar/` 内继续使用局部 `npm run compile` 与 `npm run package`。
2. **禁止触碰业务数据与封存内核**：严禁修改 `projects/` 下任何目录，严禁触碰 `ws_guard_hook.py` 封存文件（`ws_bench.py`、`ws_bio_verifier.py`、`ws_guard_hook.py`、`ws_contract.py`）。
3. **构建产物不入库**：保持 `.gitignore` 中的 `extensions/*/node_modules/`、`extensions/*/dist/`、`extensions/*/*.vsix`。

---

## 一、🔴 阻断级 Bug 详细机制与修复方案（3 项）

### `[SB-01]` Webview 接收状态时丢弃 `serverOnline`，导致页面必现空白并报错「后端未运行」

- **精确位置**：[boardViewProvider.ts#L179](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardViewProvider.ts#L179) 与 [#L141-L143](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardViewProvider.ts#L141-L143)
- **故障触发链（100% 必现）**：
  1. 扩展侧 `pushState()` 成功请求 `/api/state` 后向 Webview 发送：
     ```ts
     this.post({ type: 'stateUpdate', state: st, serverOnline: true });
     ```
     其中 `st` 是后端 `/api/state` 返回的业务字典（含 `tasks`、`cards`、`trash`、`overview`、`sessions`、`server_time`），**并不包含 `serverOnline` 字段**。
  2. Webview 第 179 行写成了逻辑或赋值：
     ```js
     if (m.type === 'stateUpdate') {
       STATE = m.state || { serverOnline: m.serverOnline, error: m.error };
       render();
     }
     ```
     只要后端正常返回了 `m.state`，右侧的 `{ serverOnline: m.serverOnline, error: m.error }` 就被短路跳过，结果 **`STATE.serverOnline` 恒为 `undefined`**。
  3. 紧接着 `render()` 第 141–143 行判定：
     ```js
     off.classList.toggle('hidden', STATE && STATE.serverOnline);
     if (!STATE.serverOnline) {
       off.textContent = '看板后端未运行：' + (STATE.error || '');
       box.innerHTML = '';
       return;
     }
     ```
     `!STATE.serverOnline` 恒为 `true`，于是**任务卡片区被清空（页面一片空白），错误提示区被显示为「看板后端未运行：」**（连 `error` 也是空的）。
- **修复方案**：
  1. 第 179 行改为把外层控制字段与业务数据合并，确保无论 `m.state` 是否存在都能正确读到 `serverOnline` 与 `error`：
     ```js
     if (m.type === 'stateUpdate') {
       STATE = Object.assign(
         { serverOnline: Boolean(m.serverOnline), error: m.error || '' },
         m.state || {}
       );
       render();
     }
     ```
  2. 同时加强 `render()` 第 140–143 行：如果 `STATE.serverOnline && STATE.error`（后端在线但 `/api/state` 返回异常），也要把 `STATE.error` 明确渲染出来，而不是静默空白。

---

### `[SB-02]` 探活误用重接口 `/api/state` 且 3 秒超时，触发「杀进程重启死循环」并吞掉启动日志

- **精确位置**：
  - [backendClient.ts#L67-L77](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/backendClient.ts#L67-L77)
  - [serverManager.ts#L36-L57](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/serverManager.ts#L36-L57)
  - [.ws/bin/ws_board.py#L228-L246](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L228-L246)（见第 403–420 行 `do_GET`）
- **故障触发链**：
  1. **重接口探活误判**：`BoardClient.probe()` 目前请求 `GET /api/state` 并把超时设为 `3000ms`。而 `/api/state` 每次都会全量扫描 `projects/` 下所有 `.meta.yaml`、扫描 `.outbox/`、对账归档 `.inbox/`，还会触发 `ws_session_index.ensure(auto=True)` 重解析新增 `.jsonl`。一旦服务器 IO 略慢或会话文件刚更新超过 3 秒，`probe()` 就返回 `false`。
  2. **误判后自杀重启**：`probe()` 返回 `false` 后，`ServerManager.ensureOnline()` 会执行 `ws_board.sh start`；而 `ws_board.sh start` 内部一旦发现 8792 被占用就会 **`kill "$PID"` 强杀正在处理的后端进程再重拉**，导致后续正在进行或刚发的请求断连报错。
  3. **吞掉异常且未对齐端口/环境**：
     - `serverManager.ts` 第 42 行 `spawn('bash', [script, 'start'], { ..., stdio: 'ignore' })` 彻底丢弃了 stdout/stderr，拉起失败只能看到笼统超时提示；
     - 拉起前未用 `fs.existsSync(script)` 校验脚本存在（若用户误把扩展装在本地 Windows 而非 Remote-SSH 远端，报错信息不够直观）；
     - 配置文件支持用户修改 `controltower.port`，但拉起 `ws_board.sh` 时没有把 `WS_BOARD_PORT: String(this.port)` 注入环境变量。
- **修复方案**：
  1. **后端新增轻量探活路由（`ws_board.py` `do_GET`）**：
     ```python
     if path == '/api/health':
         return self._json({'ok': True, 'port': PORT, 'pid': os.getpid()})
     ```
     要求零磁盘扫描、零子进程，耗时 < 1 ms。
  2. **前端探活切到 `/api/health`（`backendClient.ts`）**：
     将 `probe()` 的 `path` 从 `/api/state` 改为 `/api/health`，超时设为 `2000ms`。
  3. **完善 `ServerManager` 日志与环境诊断（`serverManager.ts`）**：
     - 构造函数接收 `out: vscode.OutputChannel`；
     - `startBackend()` 开始前检查 `fs.existsSync(script)`，若不存在立即往 `out` 输出清晰报错（提示确认工作区路径或是否误装在本地而非 Remote-SSH 远端）并直接返回 `false`，不再空等 10 秒；
     - 改为带 `env: { ...process.env, WS_BOARD_PORT: String(this.port) }` 启动，使用 `stdio: ['ignore', 'pipe', 'pipe']` 把启动脚本的前几秒输出写入 `out`（在退出或超时时清理监听，保持 `detached: true` 与 `unref()` 以免随 Extension Host 退出被杀）。

---

### `[SB-03]` 侧边栏读取了错误的会话字段，导致老任务 Session ID 药丸全部丢失

- **精确位置**：[boardViewProvider.ts#L146](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardViewProvider.ts#L146) 与 [#L150](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardViewProvider.ts#L150)
- **问题机制**：
  - 后端 `/api/state` 返回的数据结构中，**三路聚合（`.meta.yaml` 烙印 + `session_index.json` + `session_map.json`）后的完整会话字典在顶层 `STATE.sessions[t.task_id]`**；
  - 而每条任务对象 `t.sessions` 里**只有 `.meta.yaml` 自身静态烙印的那几条**（大量历史任务卡的 `t.sessions` 为空数组 `[]`）。
  - 当前 Webview 第 146 行（搜索过滤）与第 150 行（渲染药丸）只读了 `t.sessions || []`，直接忽略了 `STATE.sessions[t.task_id]`，导致页面恢复渲染后，绝大部分历史任务依然看不到 Session ID 入口。
- **修复方案**：
  统一抽一个辅助函数，同时适配筛选、渲染与提示信息：
  ```js
  const sessOf = (t) => (STATE && STATE.sessions && STATE.sessions[t.task_id]) || t.sessions || [];
  ```
  并在药丸 `title` 悬停提示中展示完整上下文：`[match_type | host] title (id)`，方便用户区分是精确烙印还是索引命中。

---

## 二、🟡 交互与工程细节改造项（5 项，建议同批完成）

### `[SB-04]` 修复「复制恢复上下文」按钮 `mode: 'copy'` 被忽略的问题
- **位置**：[boardViewProvider.ts#L64-L68](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardViewProvider.ts#L64-L68) 与 [sessionBridge.ts#L20-L42](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/sessionBridge.ts#L20-L42)
- **问题**：前端点击「复制恢复上下文」发出 `{ type: 'resumeSession', sessionId, mode: 'copy' }`，但 `onMessage` 未传递 `msg.mode` 到 `bridge.resume(...)`，导致也会弹出并打开 Chat 面板。
- **改法**：`bridge.resume(sid, detail, msg.mode)` 中当 `mode === 'copy'` 时，仅写入剪贴板并弹轻提示 `已复制会话 <id> 的恢复上下文`，不触发 `workbench.action.chat.open`。

### `[SB-05]` 修复 Webview 内直接调用 `navigator.clipboard` 易被沙箱拦截的问题
- **位置**：[boardViewProvider.ts#L192-L194](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardViewProvider.ts#L192-L194)
- **问题**：VS Code Webview iframe 内 `navigator.clipboard.writeText` 在非聚焦或远程策略下常静默失败，且没有任何成功提示。
- **改法**：新增 `WebToExt` 消息 `{ type: 'copyText', text: string }`，交给 Extension Host 调 `vscode.env.clipboard.writeText(msg.text)` 并弹提示。

### `[SB-06]` 完善点击委托、加载中提示与 `onMessage` 异常兜底
- **位置**：[boardViewProvider.ts#L44-L75](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardViewProvider.ts#L44-L75)、[#L160-L195](file:///data/Agent/xufa/workspace/extensions/controltower-sidebar/src/boardViewProvider.ts#L160-L195)
- **改法**：
  1. 第 185 行改为 `const el = ev.target instanceof Element ? ev.target.closest('[data-sid],[data-resume],[data-copy],[data-copyid]') : null;`，避免点到子节点（如图标/文字）时读不到 `dataset`；
  2. 点击 Session ID 发起 `inspectSession` 时，先在 `#drawer` 显示 `正在流式解析会话 <id>…`（因为大 `.jsonl` 可能需要几百毫秒），避免用户以为没点中；
  3. `renderDrawer(sess, err)` 增加 `if (!sess)` 空指针保护；
  4. `onMessage` 的 `inspectSession`、`resumeSession`、`openTaskFile` 外层包 `try/catch`，异常时向 Webview 回发错误消息并写 `this.out.appendLine(...)`，避免未捕获 Promise rejection 静默失败。

### `[SB-07]` 新增 `.vscodeignore` 瘦身 `.vsix` 打包产物
- **位置**：新建 `extensions/controltower-sidebar/.vscodeignore`
- **问题**：当前打包的 `.vsix` 把 `src/**`、`tsconfig.json`、`esbuild.mjs` 和 `30KB` 的 `dist/extension.js.map` 一并打进了安装包。
- **改法**：添加 `.vscodeignore` 排除 `src/**`、`tsconfig.json`、`esbuild.mjs`、`package-lock.json`、`dist/*.map`、`*.vsix`、`.gitignore`，只保留 `dist/extension.js`、`media/**`、`package.json`。

### `[SB-08]` `ws_session_index.py` 防呆保护：宿主机目录不可见时不清空已有索引
- **位置**：[.ws/bin/ws_session_index.py#L186-L202](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L186-L202)
- **问题**：在沙箱或临时容器等未挂载 `~/.codebuddy/projects/` 的环境下调用 `ensure(auto=True)` 时，`glob(ROOT_GLOB)` 为空，会把已建立好的 `.ws/session_index.json` 误判定为“会话全部消失”并清空覆写。
- **改法**：在 `ensure()` 判断 `stale_ids` 前增加保护：若 `not os.path.isdir(os.path.join(HOME, '.codebuddy', 'projects'))` 且已有索引存在，直接返回现有 `data` 并打一条 stderr 提示，不做清空重写。

---

## 三、后端新增接口复核结论（✅ 确认保留）

已逐行复核未提交的 [.ws/bin/ws_board.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py) 改动：
- `GET /api/session/<id>`：真实抽样了 13MB 正本确认 `ai-title` / `message` / `function_call` 结构，带 `SID_RE` 白名单、`64MB` 扫描上限、`60` 轮滑窗及 `resume_prompt` 拼接，**质量达标，直接保留**；
- `POST /api/session/bind`：复用 `_resolve_task_dir` + `stamp_session`，**质量达标，直接保留**；
- 待完成上述 `[SB-02]`（补 `/api/health`）与全部插件修复并验证通过后，请将 `.gitignore`、`.ws/bin/ws_board.py`、`.ws/bin/ws_session_index.py` 与 `extensions/controltower-sidebar/`（不含被忽略目录）整理成清晰 commit。

---

## 四、整改后构建、部署与 Phase 1 验收交接清单

实施 Agent 完成整改后，须逐项跑通以下检查并附上实际输出：

```bash
# 1. 后端健康检查与会话预览接口实测
python3 -m py_compile .ws/bin/ws_board.py .ws/bin/ws_session_index.py
bash .ws/bin/ws_board.sh restart
curl -s http://127.0.0.1:8792/api/health
echo ""
# 抽查任意一个真实存在的 Session ID（替换为实际 ID）
curl -s http://127.0.0.1:8792/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); print('tasks:', len(d['tasks']), 'session_keys:', len(d['sessions']))"

# 2. 插件重新编译与打包（检查 vsix 不再包含 src/ 和 .map）
cd extensions/controltower-sidebar
npm run compile
npm run package
python3 -m zipfile -l controltower-sidebar-0.1.0.vsix
```

### 用户侧（CodeBuddy Remote-SSH 实机）安装与验证步骤
1. **确认安装目标位置**：若通过 **Remote-SSH** 连接服务器工作空间，必须确保 `.vsix` 安装在 **SSH 远端扩展目录**（例如在远端终端运行 `code --install-extension /data/Agent/xufa/workspace/extensions/controltower-sidebar/controltower-sidebar-0.1.0.vsix --force` 或通过扩展视图「从 VSIX 安装…」且选择远端安装），使 `extensionKind: ["workspace"]` 真正跑在服务器上。
2. **重载窗口并验证现象**：
   - 点开左侧 **ControlTower** 图标，3 秒内应渲染出全部任务卡片，不再出现页面空白或“后端未运行”误报；
   - 历史任务卡片下方应显示 Session ID 药丸；点击任意 Session ID 药丸，底部抽屉能完整打印历史问答并支持「复制恢复上下文」「复制 ID」；
3. **必交关键输出（解锁 Phase 2）**：
   - 打开命令面板（`Ctrl+Shift+P`）运行 **`ControlTower: 探测当前 IDE 会话命令 (调试)`**，把输出面板 `ControlTower` 里打印出的 `会话/历史相关候选` 命令列表发回给我，我将据此拍板 `sessionBridge.ts` 的 **Level 1 原生直达旧会话** 实现方案并放行进入 Phase 2（宽屏管理面板 + 完整增删改操作）。
