# 工作空间系统复核与 Bug 汇总报告

> 复核日期：2026-12-09  
> 复核范围：`.ws/bin/`、`.ws/board/`、`.codebuddy/hooks/`、会话追踪脚本与根目录结构（已按要求完全跳过 `projects/` 业务数据目录）  
> 基线提交：`51640db`（`feat(ws): session reverse index by batch and session stamping on task creation`）

---

## 〇、运行环境与护栏约束（实施 Agent 必读）

在动手修改任何代码前，实施侧须先对齐以下服务器已验证基线与安全红线：

1. **运行环境基线（已实测）**
   - Python：`3.8.10` + `PyYAML 5.3.1`（`ws_meta.parse_meta()` 已优先使用 `yaml.safe_load`）；
   - Node.js：`v20.20.2` + `npm 10.8.2` + `npx`（位于 `/usr/bin/`）；
   - 看板端口：`8792`（当前未监听，实施测试前可用 `.ws/bin/ws_board.sh start/restart` 拉起验证）。
2. **PreToolUse 守卫约束（`.codebuddy/settings.json` → `ws_hooks_dispatch.py`）**
   - `ws_guard_hook.py` 永久封存以下内核文件，**严禁任何写入或修改**：`ws_bench.py`、`ws_bio_verifier.py`、`ws_guard_hook.py`、`ws_contract.py`；
   - 本报告涉及的目标文件（`ws_check.sh`、`ws_board.py`、`ws_meta.py`、`ws_session_index.py`、`ws_new_task.sh`、`check_inbox.py`、`.ws/board/*`）均允许正常编辑，但**禁止直接编辑业务任务下的 `.meta.yaml`**，写操作测试须通过 `ws_meta.py` 或看板 API 验证。
3. **审查与提交契约（`REVIEW.md`）**
   - 修改 `.ws/bin/` 属于 **High 风险变更**，须保持 commit 粒度清晰、不夹带业务数据改动，并在交付验收时附带对应自测命令及完整输出。

---

## 一、问题总览（按优先级排序）

| ID | 优先级 | 所属模块 | 问题摘要 | 精确位置 | 影响 | 修复方向 |
|---|---|---|---|---|---|---|
| BUG-01 | **P0** | `ws_check.sh` | 年份/批次循环缩进错位导致体检漏检 | [ws_check.sh#L88-L100](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L88-L100), [#L144](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L144) | 每年仅检查最后一个批次；空年份目录直接崩溃 | 将 L93–L100 缩进回 `for b` 内，L144 改用 `pr['year']` |
| BUG-02 | **P0** | `ws_check.sh` | `du -s` 单位误按字节计算（少算 1024 倍） | [ws_check.sh#L70-L78](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L70-L78), [#L217-L223](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L217-L223) | 磁盘占用显示小 1024 倍，`SIZE_WARN_GB = 2.0` 永远不告警 | 改为除以 `1024 ** 2`（或改用 `du -sb`） |
| BUG-03 | **P1** | `ws_check.sh` | 自写 `parse()` 忽略嵌套 `deliverable` 字段 | [ws_check.sh#L47-L51](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L47-L51), [#L154-L155](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L154-L155) | `delivered` 任务缺 `synced_to` / `packed` 永远不触发检查 | 复用 `ws_meta.parse_meta()`，显式校验 `deliverable.synced_to` 与 `packed` |
| BUG-04 | **P0** | `ws_board.py` | `0.0.0.0:8792` 无鉴权暴露写接口 | [ws_board.py#L25](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L25), [ws_board.sh#L3](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.sh#L3) | 局域网任意主机可无认证调用 `/api/delete`、`/api/trash/purge` 等 | 回滚 `BIND = '127.0.0.1'` 或为写接口加 Token 鉴权 |
| BUG-05 | **P1** | `ws_board.py` | `api_update()` 绕过并发锁且破坏多行 YAML | [ws_board.py#L228-L249](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L228-L249) | 并发写覆盖丢更新、多行 `request: >-` 残留旧内容、不刷新 `updated` | 复用 `ws_meta.atomic_patch_meta()` 并同步刷新 `updated` |
| BUG-06 | **P1** | `ws_board.py` | 多个写接口缺少路径越界校验 | [ws_board.py#L228-L249](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L228-L249), [#L395-L404](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L395-L404), [#L451-L464](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L451-L464) | 仅有 `api_delete` 限制在 `projects/`/`scratch/`，其余接口存在 `..` 越界风险 | 抽出统一 `_safe_task_dir()` 做 `realpath` 前缀白名单校验 |
| BUG-07 | **P1** | `ws_board.py` / `check_inbox.py` | 看板受理信息卡未落地 `attachments` 软链 | [check_inbox.py#L35-L40](file:///data/Agent/xufa/workspace/.codebuddy/hooks/check_inbox.py#L35-L40), [ws_board.py#L307-L393](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L307-L393) | 含附件的信息卡经看板受理后不会生成 `input.<原文件名>` 软链 | `parse_card()` 保留 `attachments`，`api_accept()` 按规范建 `ln -s` |
| BUG-08 | **P2** | `ws_board.py` | 服务未启动、`TODAY` 启动期冻结、文件句柄未显式关闭 | [ws_board.py#L28](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L28), [#L39](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L39), [#L72](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L72) | 8792 当前未监听；长期运行进程 `TODAY` 跨天不变；句柄依赖 GC 释放 | 核查 cron 守护；移除全局 `TODAY`；改用 `with open(...)` |
| BUG-09 | **P1** | `app.js` | 前端未转义 `request` 且行内改需求未回填原值 | [app.js#L103-L115](file:///data/Agent/xufa/workspace/.ws/board/app.js#L103-L115), [#L199-L204](file:///data/Agent/xufa/workspace/.ws/board/app.js#L199-L204) | 需求文本含 `<0.05` / `"` / `\` 会破坏表格 DOM 或 `onclick` 语法；弹窗空白 | 统一使用 `esc()`、改用 `data-*` + 事件委托、回填 `cur` |
| BUG-10 | **P2** | `app.js` / `index.html` | 工作区存在未提交改动且删除确认强度被降低 | [app.js#L192-L208](file:///data/Agent/xufa/workspace/.ws/board/app.js#L192-L208), [index.html#L95-L99](file:///data/Agent/xufa/workspace/.ws/board/index.html#L95-L99) | 本地改动未入库；普通删除由输入 `DELETE` 降级为单次确认 | 复核确认交互意愿后正式提交或恢复强确认 |
| BUG-11 | **P1** | `ws_meta.py` | `atomic_patch_meta()` 正则替换不安全且不支持多行块 | [ws_meta.py#L206-L209](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L206-L209) | 新值含 `\` 易触发正则反向引用异常；覆写 `>-`/`|` 块会残留缩进行 | 改用纯字符串行替换，替换多行块时跳过后续缩进行 |
| BUG-12 | **P1** | `ws_meta.py` | `scan()` 未返回任务卡已烙印的 `sessions` 字段 | [ws_meta.py#L84-L141](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L84-L141) | `ws_new_task.sh` 与 `seal_task` 写入的会话 ID 无法被看板读取 | 在 `scan()` 返回字典中补充 `'sessions': meta.get('sessions') or []` |
| BUG-13 | **P1** | `ws_board.py` | 看板未接入 `ws_session_index.py` 与 `.meta.yaml` 会话 | [ws_board.py#L173-L174](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L173-L174) | 仍读停留在 12-01 的 `session_map.json`，新会话和批次索引全不可见 | 合并 `.meta.yaml.sessions` + `session_index.json` + `session_map.json` |
| BUG-14 | **P2** | 会话追踪层 | 仅支持 CodeBuddy，未适配 Antigravity 会话 ID | [ws_new_task.sh#L129](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_task.sh#L129), [ws_session_index.py#L31](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L31) | 在 Antigravity 中建卡或分析时无法自动烙印与反查会话 | 兼容 `ANTIGRAVITY_CONVERSATION_ID` 并标注 `host` 来源 |
| BUG-15 | **P3** | 根目录卫生 | 根目录散落运行日志与 JVM 崩溃日志 | `/data/Agent/xufa/workspace/` | 存在 `hcc_run.log`、`hs_err_pid3.log`、`hs_err_pid4.log`，违背目录规范 | 归档到对应任务目录或移入 `.trash/` 清理 |
| BUG-16 | **P3** | `.ws/board/` | 遗留未再使用的 `board.db` | [.ws/board/board.db](file:///data/Agent/xufa/workspace/.ws/board/board.db) | 10-29 留存的 P1 SQLite 缓存文件，现版后端不再读写，易误导维护者 | 删除死文件或更新 `BOARD-PLAN.md` 标注已废弃 |
| BUG-17 | **P2** | `ws_session_index.py` | 批次查询日期排序与注释相反（升序排成旧在前） | [ws_session_index.py#L227](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L227) | 同命中数下把最旧会话排在最前，`--limit` 截断时可能丢掉最新会话 | 改用 `-e['mtime']` 或两步稳定排序确保日期降序 |
| BUG-18 | **P2** | `ws_board.py` | `api_create()` 跨年任务定位硬编码当年年份 | [ws_board.py#L291](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L291) | 若传入跨年 `-d` 参数，新建后回填 `species`/`sample_batch` 找不到目录 | 从 `b.get('date')[:4]` 推导或从 `ws_dispatch.sh` 输出解析真实路径 |

---

## 二、问题详细排查说明

### 1. `ws_check.sh` 体检脚本逻辑缺陷

#### `[BUG-01]` 年份/批次循环缩进错误导致批量漏检（P0）
- **位置**：[ws_check.sh#L88-L100](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L88-L100) 与 [ws_check.sh#L144](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L144)
- **原因**：在 `for y in sorted(os.listdir(projects_dir)):` 下内嵌 `for b in sorted(os.listdir(ydir)):` 后，第 93–100 行（读取 `.project.yaml` 与 `projects.append(pr)`）的缩进少了一级，退到了 `for b` 循环之外：
  - 第 88–92 行每遍历一个批次只覆盖局部变量 `pr`，直到整个年份循环结束后才执行一次 `projects.append(pr)`；
  - 第 144 行拼任务相对路径时使用了外层循环遗留变量 `y`，而非当前项目自己的 `pr['year']`。
- **影响**：
  1. 每个年份目录下**只有排序最后的 1 个批次项目会被纳入体检**，其余项目在关联检查、元数据检查、磁盘占用统计中全部静默跳过；
  2. 如果某个年份目录为空（无合法子目录），`bdir` / `pr` 未定义会直接抛出 `NameError` 中断体检。
- **修复建议**：将第 93–100 行向右缩进 4 个空格放回 `for b` 循环内部；第 144 行改为使用 `pr['year']`（或记录目录年 `y_dir_name`）。

#### `[BUG-02]` `du -s` 单位按字节误算，空间阈值告警失效（P0）
- **位置**：[ws_check.sh#L70-L78](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L70-L78)、[ws_check.sh#L217](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L217)、[ws_check.sh#L223](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L223)
- **原因**：`du_bytes()` 调用 `du -s --exclude=*.tar.gz --exclude=*.zip <path>`，Linux `du -s` 默认输出单位为 **1024-byte blocks（即 KiB）**，而不是 bytes；但第 217 行与第 223 行按字节换算成 GB，除以了 `1024 ** 3`。
- **影响**：所有项目的磁盘占用被缩小了 **1024 倍**（例如实际 10 GB 会显示为 `0.0 GB`），导致 `SIZE_WARN_GB = 2.0` 防拷贝大文件告警形同虚设（只有超过 2 TB 才会触发）。
- **修复建议**：将 `du_bytes()` 改名为 `du_kb()` 并在第 217、223 行除以 `1024 ** 2`；或改用 `du -sb`（若确认排除软链行为一致，注意 `du -s` 默认也不跟随软链，与目标一致）。

#### `[BUG-03]` 自定义 `parse()` 忽略嵌套字段导致交付字段漏检（P1）
- **位置**：[ws_check.sh#L47-L51](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L47-L51) 与 [ws_check.sh#L154-L155](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L154-L155)
- **原因**：`ws_check.sh` 自带了极简 `parse()` 函数，遇到 `deliverable:`（冒号后为空）时直接初始化为 `[]`，且后续只匹配 `- xxx` 列表项，忽略缩进的 `synced_to:` 和 `packed:` 键值。第 154 行判断 `str(meta.get('deliverable', '')) in ('', 'TODO')`，实际拿到的是 `'[]'`，永远为 False。
- **影响**：状态已标为 `delivered` 但尚未回填 `synced_to` / `packed` 的任务不会被检查出来。
- **修复建议**：直接复用 `ws_meta.py` 的 `parse_meta()`，明确检查 `deliverable.get('synced_to')` 和 `deliverable.get('packed')`。

---

### 2. `ws_board.py` 看板后端安全与并发问题

#### `[BUG-04]` `0.0.0.0:8792` 无鉴权对外暴露破坏性写接口（P0）
- **位置**：[ws_board.py#L25](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L25)（对比 [ws_board.sh#L3](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.sh#L3) 与 [HANDOFF.md#L97](file:///data/Agent/xufa/workspace/HANDOFF.md#L97)）
- **原因**：`ws_board.py` 为 12-01 局域网直连测试将监听地址改为了 `BIND = '0.0.0.0'` 并保留至今，但服务端没有任何身份验证或 CSRF/Token 校验，且同时托管静态文件读取工作空间根路径。
- **影响**：同局域网任何主机都可以直接访问 `http://<服务器IP>:8792/`，并调用 `/api/delete`、`/api/trash/purge`（永久删除目录）、`/api/update`、`/api/deliver` 等写接口，同时静态服务可读取工作空间内未限制的敏感路径。
- **修复建议**：日常与插件化模式下统一改回 `BIND = '127.0.0.1'`（通过 VS Code Remote-SSH 或 SSH 隧道访问）；若确需局域网直连，必须强制开启随机启动 Token 校验写接口，并禁止直接暴露根文件系统静态遍历。

#### `[BUG-05]` `api_update()` 绕过并发锁且破坏多行 YAML（P1）
- **位置**：[ws_board.py#L228-L249](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L228-L249)
- **原因**：`api_update()` 直接读入 `.meta.yaml` 后用 `re.sub(r'^%s:.*$' % field, '%s: %s' % (field, value), s, flags=re.M)` 替换并覆盖写入，没有调用 `ws_meta.py` 已实现的 `atomic_patch_meta()`：
  1. 无 `flock` 排他锁与 `os.replace` 原子替换，与 Agent CLI 并发修改时可能互相覆盖；
  2. 如果原 `.meta.yaml` 的 `request` 或 `notes` 是多行块（`>-` 或 `|`），`re.sub` 只替换第一行标题行，旧的缩进正文行会残留在文件里导致 YAML 语法损坏；
  3. 若新值 `value` 含反斜杠 `\`（例如正则表达式、路径或 R 转义字符），`re.sub` 会将 `\1` / `\n` 等当成替换模板转义；
  4. 修改字段后没有同步更新 `updated` 日期。
- **修复建议**：统一委托给 `ws_meta.atomic_patch_meta(mp, {field: value, 'updated': datetime.date.today().isoformat()})`（并先修复 `atomic_patch_meta` 本身的多行块问题，见 BUG-11）。

#### `[BUG-06]` 写接口路径边界校验不一致（P1）
- **位置**：[ws_board.py#L228-L249](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L228-L249)、[ws_board.py#L395-L404](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L395-L404)、[ws_board.py#L451-L464](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L451-L464)
- **原因**：`api_delete()` 校验了 `tp.startswith('projects/') or tp.startswith('scratch/')`，但 `api_update()`、`api_receipt()`、`api_deliver()` 仅做了 `os.path.join(ROOT, tp)` 和存在性判断，未做 `realpath` 归一化及目录白名单检查。
- **影响**：构造含 `../` 的 `task` 参数可越过工作空间根目录或作用于非任务目录。
- **修复建议**：封装统一校验函数 `_resolve_task_dir(tp)`，要求 `os.path.realpath` 必须严格位于 `ROOT/projects/` 或 `ROOT/scratch/` 下且包含 `.meta.yaml`。

#### `[BUG-07]` 看板受理未处理信息卡 `attachments` 软链（P1）
- **位置**：[check_inbox.py#L35-L40](file:///data/Agent/xufa/workspace/.codebuddy/hooks/check_inbox.py#L35-L40) 与 [ws_board.py#L307-L393](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L307-L393)
- **原因**：[HANDOFF.md#L195-L205](file:///data/Agent/xufa/workspace/HANDOFF.md#L195-L205) 新增了附件投递协议（信息卡带 `attachments:` 清单，受理时应逐个软链到任务目录 `input.<原文件名>`）。但 `parse_card()` 第 36 行过滤掉了非标量类型（只保留 `str/int/float`），`api_accept()` 中也没有任何 `attachments` 软链逻辑。
- **影响**：通过看板点击 `[受理]` 接单带附件的信息卡时，不会在任务目录下生成 `input.<原文件名>` 软链，可能导致分析阶段漏掉客户附件。
- **修复建议**：在 `parse_card()` 保留 `attachments` 列表，并在 `api_accept()` 建好任务后按协议创建软链并校验目标文件存在。

#### `[BUG-08]` 服务未运行、全局 `TODAY` 冻结与句柄规范（P2）
- **位置**：[ws_board.py#L28](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L28)、[#L39](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L39)、[#L72](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L72) 等
- **原因**：
  1. 实测当前 `8792` 端口未监听，说明常驻服务或文档所述的 5 分钟 cron 守护当前未生效；
  2. 模块顶层 `TODAY = datetime.date.today().strftime('%Y%m%d')` 在进程启动时求值一次（目前虽未被使用，若后续引用会跨天失效）；
  3. 文件多处采用 `open(...).read()` / `json.load(open(...))` 而未使用 `with` 上下文管理器。
- **修复建议**：排查用户级 crontab 状态；删除顶层静态 `TODAY`；统一改为 `with open(...)` 防止长期运行服务文件描述符泄漏。

---

### 3. 看板前端 `app.js` / `index.html` 缺陷

#### `[BUG-09]` 前端渲染未转义且行内编辑缺少回填（P1）
- **位置**：[app.js#L103-L115](file:///data/Agent/xufa/workspace/.ws/board/app.js#L103-L115) 与 [app.js#L199-L204](file:///data/Agent/xufa/workspace/.ws/board/app.js#L199-L204)
- **原因**：
  1. 第 106 行 `<td><div class="clamp" title="${esc(t.request)}">${t.request||'—'}</div></td>` 中，`title` 属性调用了 `esc()`，但 `div` 正文直接拼接 `t.request`。生信需求常见 `<0.05`、`p<0.01` 或 `<gene>` 标签，会导致 HTML 解析截断甚至引发 XSS；
  2. 第 113 行内联 `onclick="editField('${t.rel_path}','request','${(t.request||'').replace(/'/g,'')}')"` 仅去掉了单引号，需求中一旦出现双引号 `"`、反斜杠 `\` 或换行，会直接打断 HTML 属性或 JS 字符串；
  3. 第 199 行 `editField(task, field, cur)` 接收了 `cur` 参数，却未在 `mOpen()` 中把 `cur` 填入 `mInput.value`，用户改需求只能从空白重写。
- **修复建议**：对所有文本节点先做 `esc()`；废弃内联拼接字符串传参，改为 `data-task` 属性 + 事件委托从 `STATE.tasks` 取原文；`mOpen()` 支持传入 `defaultValue` 预填输入框。

#### `[BUG-10]` 未提交工作树改动与删除确认强度变化（P2）
- **位置**：[app.js#L192-L208](file:///data/Agent/xufa/workspace/.ws/board/app.js#L192-L208) 与 [index.html#L95-L99](file:///data/Agent/xufa/workspace/.ws/board/index.html#L95-L99)
- **原因**：当前 `git status` 显示这两个文件有未提交改动：将「修改状态」升级为了下拉框选择（正向优化），同时将普通删除任务从「输入 `DELETE` 确认」简化为了「仅点击确认删除」（且缓存版本从 `v=6` 跳到了 `v=8`）。
- **影响**：存在未入库代码漂移；移入回收站虽可找回，但单点确认误触风险升高。
- **修复建议**：确认是否保留简化删除确认，随后与其他看板修复一并提交。

---

### 4. 元数据层 `ws_meta.py` 隐患

#### `[BUG-11]` `atomic_patch_meta()` 正则替换存在转义与多行块破坏隐患（P1）
- **位置**：[ws_meta.py#L206-L209](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L206-L209)
- **原因**：与 BUG-05 同源，`atomic_patch_meta()` 内部使用 `re.sub(r'^%s:.*$' % re.escape(k), '%s: %s' % (k, v), text, flags=re.M)`：
  1. 替换字符串 `'%s: %s' % (k, v)` 会被 `re.sub` 解析反向引用/转义符；
  2. 无法清理被覆盖字段下方原有的 YAML 多行缩进内容（`>-` / `|` 或列表 `- item`）。
- **修复建议**：若无 PyYAML 写回（为保留注释/顺序），应编写逐行状态机：匹配顶层 `^key:` 时替换整块（消耗其后所有缩进续行与 `- ` 子行），并使用字面量拼接而非 `re.sub` 替换模板。

#### `[BUG-12]` `scan()` 未透出 `.meta.yaml` 中的 `sessions` 字段（P1）
- **位置**：[ws_meta.py#L84-L141](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L84-L141)
- **原因**：`51640db` 提交新增了 `stamp_session()`，会在 `.meta.yaml` 写入 `sessions: [{'id': ..., 'date': ...}]`，但 `scan()` 组装任务字典时没有读取和返回 `sessions` 字段。
- **影响**：下游工具（如 `ws_board.py`）无法直接从 `scan()` 获取建卡/封印时已精确绑定的会话 ID。
- **修复建议**：在 `scan()` 的 `tasks.append({...})` 中增加 `'sessions': meta.get('sessions') or []`。

---

### 5. 会话追踪与看板联动断层

#### `[BUG-13]` 看板仍读取过期缓存，未接入新会话索引（P1）
- **位置**：[ws_board.py#L173-L174](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L173-L174)
- **原因**：
  - `ws_board.py` 的 `/api/state` 只读取 `.ws/session_map.json`（由 `ws_session_map.py` 扫描 IDE 展示层生成，文件修改时间停留在 **12-01**，且看板请求时不会触发增量更新）；
  - 最新的 [ws_session_index.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py) 已能从 `~/.codebuddy/projects/*/*.jsonl` 按 `mtime + size` 毫秒级增量建立 `.ws/session_index.json`（记录 `batches` / `contracts` / `tasks` / `sources`），但目前只有 `ws_session_find.py --batch` 在使用它，看板后端完全未接入。
- **影响**：看板页面大量任务“会话”列显示 `—` 或缺漏近期会话，且不支持按批次号聚合关联会话。
- **修复建议**：在 `ws_board.py` 中统一聚合三路数据源（优先级：`.meta.yaml` 烙印 `sessions` > `ws_session_index.json` 按任务/批次匹配 > `session_map.json` 兜底），并在每次 `/api/state` 前按需执行低成本 `ws_session_index.ensure(auto=True)`（仅 `os.stat` 检测）。

#### `[BUG-14]` 会话烙印与索引仅覆盖 CodeBuddy，未兼容 Antigravity（P2）
- **位置**：[ws_new_task.sh#L129](file:///data/Agent/xufa/workspace/.ws/bin/ws_new_task.sh#L129) 与 [ws_session_index.py#L31](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L31)
- **原因**：目前仅读取 `CODEBUDDY_SESSION_ID` 并扫描 `~/.codebuddy/projects/*/*.jsonl`。在 Antigravity 环境下会话 ID 环境变量为 `ANTIGRAVITY_CONVERSATION_ID`，其本地交互通过 `ConversationService` 或 `~/.gemini/antigravity/conversations/` 存储。
- **影响**：跨 IDE 使用时，Antigravity 会话建卡或完成分析后无法在看板上自动关联与溯源。
- **修复建议**：`ws_meta.py stamp-session` 识别 `CODEBUDDY_SESSION_ID` 与 `ANTIGRAVITY_CONVERSATION_ID`，在记录条目中增加 `host: 'codebuddy' | 'antigravity'` 字段，供后续插件侧路由跳转。

---

### 6. 目录卫生与文档一致性

#### `[BUG-15]` 根目录存在未清理的运行与崩溃日志（P3）
- **位置**：`/data/Agent/xufa/workspace/hcc_run.log`、`hs_err_pid3.log`、`hs_err_pid4.log`
- **影响**：虽已在 `.gitignore` 中排除，但违背 `README.md`“根目录只有 `projects/`、`scratch/`、`README.md`”的整洁约束。
- **修复建议**：移入对应任务目录的 `results/logs/` 或移至 `.trash/` 清理。

#### `[BUG-16]` 遗留废弃数据库文件 `board.db`（P3）
- **位置**：[.ws/board/board.db](file:///data/Agent/xufa/workspace/.ws/board/board.db)（10-29 生成，28 KB）
- **影响**：现版 `ws_board.py` 已采用直接内存扫描，不再读写 `board.db`；文件与 `BOARD-PLAN.md` 第五A节的描述会给后续维护或插件开发造成数据源误判。
- **修复建议**：清理 `board.db` 并同步更新 `BOARD-PLAN.md` 标记 P1 SQLite 缓存方案已由实时扫描取代。

#### `[BUG-17]` `ws_session_index.py` 批次检索排序逻辑与注释相反（P2）
- **位置**：[ws_session_index.py#L227](file:///data/Agent/xufa/workspace/.ws/bin/ws_session_index.py#L227)
- **原因**：第 224 行注释写明 `# 再按日期新的在前`，但第 227 行 `out.sort(key=lambda x: (-x[0], -x[1], x[2]['date']))` 对字符串 `date` 使用了正序，导致同权重会话中**日期最老的排在最前面**。
- **影响**：当看板或 CLI 截断展示前 N 条会话（如 `--limit 20` 或列表首条展示）时，会把老会话顶在最前面，掩盖最新分析会话。
- **修复建议**：改为 `-e.get('mtime', 0)` 作为第三排序键（或先按 `date` 降序再稳定排序）。

#### `[BUG-18]` `ws_board.py` `api_create()` 跨年任务定位硬编码当年年份（P2）
- **位置**：[ws_board.py#L291](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L291)
- **原因**：`api_create()` 在调用 `ws_dispatch.sh` 建任务后，硬编码 `proj_rel = 'projects/%s/%s' % (datetime.date.today().year, b['batch'])` 去定位刚新建的任务目录并回填 `species`/`sample_batch`。
- **影响**：当创建表单指定跨年 `date`（或未来支持传入 `year`）时，回填 `species` / `sample_batch` 会静默跳过，返回的 `taskPath` 也为 `None`。
- **修复建议**：优先解析 `b.get('date')[:4]`（若为合法 4 位年份）或直接从 `ws_dispatch.sh` 标准输出 `[完成] <rel_path>` 中提取真实任务路径。

---

## 三、建议修复顺序

1. **第一批（立即修复 · 30 分钟内）**：修复 `BUG-01`（`ws_check.sh` 缩进）、`BUG-02`（`du` 单位）、`BUG-04`（`ws_board.py` 切回 `127.0.0.1` 或加 Token）与 `BUG-06`（路径边界校验）。
2. **第二批（看板地基 · 半天）**：修复 `BUG-11` / `BUG-05`（安全修改 `.meta.yaml`）、`BUG-09`（前端转义与回填）、`BUG-12` / `BUG-13`（打通三路会话索引），以及 `BUG-17` / `BUG-18`，为 VS Code 插件直接提供干净稳定的 API。
3. **第三批（收口卫生 · 随手清理）**：补齐 `BUG-03` / `BUG-07` / `BUG-08` / `BUG-14` / `BUG-15` / `BUG-16`，并确认提交 `BUG-10` 改动。

---

## 四、Phase 0 验收检查清单（实施 Agent 提交验收必附）

实施侧完成本阶段修复后，须跑通以下检查并附上实际终端输出，交由总设计师逐条验收：

| 验收项 | 覆盖 Bug | 验证方式与命令 | 必须满足的通过标准 |
|---|---|---|---|
| **1. 体检脚本准确性** | BUG-01/02/03 | `bash -n .ws/bin/ws_check.sh` 与 `bash .ws/bin/ws_check.sh` | 报告中 `[1]` 统计的项目数与 `ws_index.sh` 一致（不再每年仅 1 个）；`[4]` 磁盘占用单位正常（非全 `0.0 GB`）；`delivered` 缺失字段能被检出 |
| **2. 端口绑定与边界防护** | BUG-04/06 | `ss -ltnp \| grep 8792`；用 `curl -s -X POST` 对 `/api/update`、`/api/deliver`、`/api/receipt` 发送 `{"task":"../../etc"}` | 仅监听 `127.0.0.1:8792`（或写接口强制 Token 鉴权）；越界路径全部返回 `ok: false` 且无文件写入 |
| **3. 原子修改与多行块安全** | BUG-05/11/18 | 对临时测试卡（含多行 `request: >-` 与含 `\`、`"` 字符的文本）调用 `ws_meta.py patch` 与 `/api/update` | `.meta.yaml` 仍可通过 `yaml.safe_load` 解析、无残留缩进旧行、`updated` 已刷新、`.meta.rev` 严格递增 `+1` |
| **4. 附件受理与前端安全** | BUG-07/09/10 | 检查 `parse_card` 单元测试输出；验证前端对含 `<0.05`、`"`、`\` 的 `request` 渲染及改需求回填 | `attachments` 在看板受理后生成 `input.<原文件名>` 软链；页面 DOM 不截断且弹出编辑框已回填原需求文本 |
| **5. 三路会话索引打通** | BUG-12/13/17 | `curl -s http://127.0.0.1:8792/api/state \| python3 -m json.tool`；验证 `ws_session_index.py --batch <批次号>` | `scan()` 任务含 `sessions`；`/api/state` 返回 `.meta.yaml` + `session_index.json` + `session_map.json` 聚合后的完整会话列表且最新日期排前 |
| **6. 目录卫生与代码规范** | BUG-08/15/16 | `git status -s`、`python3 .ws/bin/ws_board.py --self-test` | 根目录无散落临时日志；`--self-test` 返回 `ok: true`；无未解释的脏工作区改动 |

