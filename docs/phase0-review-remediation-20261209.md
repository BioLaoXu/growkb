# Phase 0 验收退回整改清单（2026-12-09 复核）

> 复核提交区间：`547fd3ee..195bbe1e`（对照基线文档 [workspace-bug-audit-20261209.md](file:///data/Agent/xufa/workspace/docs/workspace-bug-audit-20261209.md)）  
> 验收角色：总设计师 & 项目验收官  
> 整改结论：**🟡 有条件退回** —— 需先修复以下 **3 项 🔴 阻断缺陷**（附带 **2 项 🟡 建议优化**）并拉起 `127.0.0.1:8792` 跑通复验后，方可通过 Phase 0 验收并进入后端会话预览接口及 VS Code 侧边栏开发。

---

## 〇、实施约束提醒（接手 Agent 必读）

1. **禁止触碰内核封存文件**：`ws_guard_hook.py` 封存 `ws_bench.py`、`ws_bio_verifier.py`、`ws_guard_hook.py`、`ws_contract.py`，严禁写入或修改；
2. **禁止直接手改业务目录**：测试过程中严禁修改 `projects/` 下的真实业务 `.meta.yaml`，单元测试请在内存或 `/tmp/` 临时文件上构造；
3. **High 风险提交要求**：涉及 `.ws/bin/` 的修复保持 commit 清晰独立，并在提交验收时附带文末「三、验收复验命令清单」的实际完整输出。

---

## 一、🔴 必须修复项（阻断 Phase 0 放行）

### `[FIX-01]` `ws_meta.py` 新增字段分支漏传 `is_collection`，导致新任务首次会话烙印退化为字符串

- **精确位置**：[.ws/bin/ws_meta.py#L227-L229](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L227-L229)（对比 [#L207-L208](file:///data/Agent/xufa/workspace/.ws/bin/ws_meta.py#L207-L208)）
- **漏洞与回归机制详解**：
  1. `ws_new_task.sh` 基于 `META.yaml.tmpl` 渲染出的全新 `.meta.yaml` 初始**不含** `sessions:` 字段；
  2. 建卡末端的 `ws_meta.py stamp-session` 调用 `atomic_patch_meta(mp, {'sessions': prev})`，第 257 行将 `is_collection=True` 传入 `_replace_meta_field(text, 'sessions', str(prev), True)`；
  3. 由于文件里尚无 `sessions:` 行，循环结束时 `replaced` 为 `False`，执行第 227–229 行的新增分支；
  4. **第 229 行漏传了 `is_collection`**，调成了 `_format_meta_value(v)`（默认 `is_collection=False`）。因为 `str(prev)` 以 `'['` 开头（命中 `_UNSAFE_YAML_START`），`_format_meta_value` 把整个列表用双引号包成了普通字符串：
     ```yaml
     sessions: "[{'id': 'abc', 'date': '2026-12-09', 'host': 'codebuddy'}]"
     ```
  5. 后续 `parse_meta()` / `load_simple_yaml()` 用 `yaml.safe_load` 读回时，`sessions` 的类型变成 **`<class 'str'>` 而不是 `<class 'list'>`**；`_read_sessions()` 第 302 行判断 `isinstance(loaded, list)` 为假并直接丢弃返回 `[]`，`ws_board.py` 的 `build_sessions()` 遍历 `t.get('sessions')` 也会对字符串逐字符迭代并跳过，导致**所有新任务的首次会话烙印全部失效**。
- **当前问题代码**（`ws_meta.py` 第 227–230 行）：
  ```python
  if not replaced:
      body = text.rstrip('\n')
      return body + '\n%s: %s\n' % (k, _format_meta_value(v))
  return '\n'.join(out)
  ```
- **修复要求**：
  将第 229 行改为透传 `is_collection`：
  ```python
  if not replaced:
      body = text.rstrip('\n')
      return body + '\n%s: %s\n' % (k, _format_meta_value(v, is_collection))
  ```
- **自测验证**：
  ```python
  import sys, yaml
  sys.path.insert(0, '.ws/bin')
  import ws_meta
  sample = "id: 20261209_test\nstatus: planned\nupdated: 2026-12-09\n"
  out = ws_meta._replace_meta_field(
      sample, 'sessions', str([{'id': 'abc', 'date': '2026-12-09', 'host': 'codebuddy'}]), True
  )
  parsed = yaml.safe_load(out)
  assert isinstance(parsed['sessions'], list) and parsed['sessions'][0]['id'] == 'abc', out
  ```

---

### `[FIX-02]` `ws_board.py` `build_sessions()` 三路聚合存在优先级倒挂且清空会话标题

- **精确位置**：[.ws/bin/ws_board.py#L57-L96](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L57-L96)
- **漏洞与回归机制详解**（两重叠加缺陷）：
  1. **旧缓存压过新索引（优先级倒挂）**：
     第 63–75 行先读取已经过时的 `session_map.json` 写入 `merged[tid][sid]`；随后第 85 行读取按 `mtime+size` 增量更新的 `ws_session_index.json` 时使用了 `.setdefault(item['id'], item)`。这意味着**只要某个 `session_id` 在旧 `session_map.json` 中存在过，`session_index.json` 里更新的 `title` 和 `date` 就会被 `.setdefault` 直接丢弃**。
  2. **任务卡烙印清空已查到的 `title` 并丢失 `host`**：
     `.meta.yaml` 的 `sessions` 条目仅记录 `id`、`date`、`host`（**没有 `title` 字段**）。但第 88–93 行在合并 `.meta.yaml` 烙印时用了整字典赋值：
     ```python
     merged.setdefault(t.get('task_id') or '', {})[s['id']] = {
         'id': s['id'], 'date': s.get('date') or '',
         'title': s.get('title') or ''}
     ```
     一旦任务卡正确烙印了会话 ID，就会把前面好不容易从 `session_index.json` / `session_map.json` 关联出来的 `title` **覆盖清空成 `''`**（看板界面将只显示 `(无标题)`），同时也把已记录的 `host` 字段丢弃，使后续插件无法区分 `codebuddy` 与 `antigravity`。
- **修复要求**：
  采用**按优先级从低到高的字段级合并**（低优先级先写入，高优先级仅在字段非空时覆盖，绝不用空 `title` 擦除已有标题），并保留 `host` 与 `match_type` 字段（向后兼容 `app.js` 所需的 `id`、`date`、`title`）：
  ```python
  def build_sessions(tasks):
      """三路会话聚合（字段级合并）：
      优先级 .meta.yaml 烙印 (stamped) > session_index.json (task_hit) > session_map.json (legacy_map)。
      低优先级先入，高优先级仅以非空字段增量覆盖，绝不用空 title 覆盖已有标题。"""
      merged = {}

      def _merge(tid, sid, date='', title='', host='', match_type=''):
          if not tid or not sid:
              return
          cur = merged.setdefault(tid, {}).setdefault(
              sid, {'id': sid, 'date': '', 'title': '', 'host': 'codebuddy', 'match_type': ''}
          )
          if date:
              cur['date'] = str(date)
          if title:
              cur['title'] = str(title)
          if host:
              cur['host'] = str(host)
          if match_type:
              cur['match_type'] = match_type

      # 1. 最低优：历史 session_map.json 兜底
      smap = os.path.join(ROOT, '.ws', 'session_map.json')
      if os.path.isfile(smap):
          try:
              with open(smap, encoding='utf-8') as fh:
                  for tid, lst in (json.load(fh) or {}).items():
                      if not isinstance(lst, list):
                          continue
                      for s in lst:
                          if isinstance(s, dict):
                              _merge(tid, s.get('id'), s.get('date'), s.get('title'), 'codebuddy', 'legacy_map')
          except Exception:
              pass

      # 2. 中优先级：增量维护的 session_index.json
      try:
          import ws_session_index as wsi
          data = wsi.ensure(auto=True) or {}
          for e in (data.get('sessions') or {}).values():
              sid = e.get('id') or ''
              for tid in (e.get('tasks') or {}):
                  _merge(tid, sid, e.get('date'), e.get('title'), e.get('host') or 'codebuddy', 'task_hit')
      except Exception:
          pass

      # 3. 最高优：.meta.yaml 精确烙印（注意：不覆盖已有非空 title）
      for t in tasks:
          tid = t.get('task_id') or ''
          for s in (t.get('sessions') or []):
              if isinstance(s, dict):
                  _merge(tid, s.get('id'), s.get('date'), s.get('title'), s.get('host') or 'codebuddy', 'stamped')

      return {
          tid: sorted(ids.values(), key=lambda s: s.get('date') or '', reverse=True)
          for tid, ids in merged.items()
      }
  ```
- **自测验证**：
  构造单元测试：同一 `task_id` 下，`session_map.json` 含旧标题、`session_index.json` 含新标题、任务 `sessions` 含 `{id, date, host: 'antigravity'}`（无 `title`），调用 `build_sessions()` 后断言：
  - `title` 取自 `session_index.json` 的最新标题（未被清空，也未被旧缓存覆盖）；
  - `host == 'antigravity'`；
  - `match_type == 'stamped'`。

---

### `[FIX-03]` `ws_check.sh` `delivered` 状态字段校验误用 `or`，引发常规交付误报

- **精确位置**：[.ws/bin/ws_check.sh#L161-L165](file:///data/Agent/xufa/workspace/.ws/bin/ws_check.sh#L161-L165)
- **漏洞与回归机制详解**：
  1. 当前代码第 164 行为：
     ```python
     if status == 'delivered':
         dv = meta.get('deliverable')
         dv = dv if isinstance(dv, dict) else {}
         if not dv.get('synced_to') or not dv.get('packed'):
             issues['todo'].append('%s：状态 delivered 但 deliverable 未回填（synced_to/packed）' % rel)
     ```
  2. 按工作空间规范 [README.md#L142](file:///data/Agent/xufa/workspace/README.md#L142) 与 [README.md#L160](file:///data/Agent/xufa/workspace/README.md#L160)：“**已打包/已同步，回填 `packed` 或 `synced_to`**；客户要压缩包就打包，要求并入生产目录就同步，两者都做也行”。
  3. 绝大多数任务只会执行打包（填了 `packed`，`synced_to` 为空/`null`）或只执行同步（填了 `synced_to`，`packed` 为空/`null`）。使用 `or` 要求两项**同时非空**，会导致所有正常交付的任务在体检时全被错报为“应填未填”。
- **修复要求**：
  将 `or` 改为 `and`（仅当两者同时为空/`None`/`'null'`/`'TODO'` 时报错）：
  ```python
  def _filled(val):
      return bool(val) and str(val).strip() not in ('', 'null', 'None', 'TODO')

  if status == 'delivered':
      dv = meta.get('deliverable')
      dv = dv if isinstance(dv, dict) else {}
      if not _filled(dv.get('synced_to')) and not _filled(dv.get('packed')):
          issues['todo'].append('%s：状态 delivered 但 deliverable 未回填（synced_to/packed 至少填一项）' % rel)
  ```

---

## 二、🟡 建议顺手优化项（非阻断，建议同批收口）

### `[OPT-01]` `api_accept()` 附件存在性校验应前置到建项目/建任务之前
- **精确位置**：[.ws/bin/ws_board.py#L394-L425](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L394-L425)
- **机制说明**：当前先执行 `ws_new_project.sh` 和 `ws_new_task.sh` 在磁盘创建目录，第 421–425 行才检查 `attachments` 源文件是否存在。若客户附件尚未上传或路径错误，接口会返回失败，但磁盘上已遗留出未写回执的空任务目录（甚至新项目目录）。
- **改法**：把第 421–425 行的 `atts` 存在性 fail-fast 校验提前到第 393 行（`parse_card` 与重复受理校验之后、`ws_new_project.sh` 之前）。

### `[OPT-02]` `api_create()` 回填 `species`/`sample_batch` 统一改用 `atomic_patch_meta()`
- **精确位置**：[.ws/bin/ws_board.py#L373-L379](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py#L373-L379)
- **机制说明**：`api_create()` 在调用 `ws_dispatch.sh` 建任务后，回填 `species` 与 `sample_batch` 仍保留了原来的正则替换加 `open(..., 'w')` 直写，未走 `atomic_patch_meta()`（缺 `flock` 与 `.meta.rev` 计数，也受反斜杠转义边界问题影响）。
- **改法**：收集非空字段 `updates = {k: b[k] for k in ('species', 'sample_batch') if b.get(k)}`，非空时直接调用 `atomic_patch_meta(mp, updates)`。

---

## 三、验收复验命令清单（整改完成后附输出提交验收）

请实施 Agent 在完成上述修复与提交后，**按顺序执行以下全部命令**并将完整结果发回验收：

```bash
# 1. 语法与静态检查
bash -n .ws/bin/ws_check.sh && bash -n .ws/bin/ws_new_task.sh
python3 -m py_compile .ws/bin/ws_meta.py .ws/bin/ws_board.py .ws/bin/ws_session_index.py .codebuddy/hooks/check_inbox.py

# 2. FIX-01 & FIX-02 内存自测（不碰 projects/ 业务数据）
python3 - <<'PY'
import sys, yaml
sys.path.insert(0, '.ws/bin')
import ws_meta, ws_board

# 验证 FIX-01：新增 sessions 字段应解析为 list 而非 str
sample = "id: 20261209_test\nstatus: planned\nupdated: 2026-12-09\n"
out = ws_meta._replace_meta_field(
    sample, 'sessions', str([{'id': 's-001', 'date': '2026-12-09', 'host': 'antigravity'}]), True
)
parsed = yaml.safe_load(out)
assert isinstance(parsed['sessions'], list) and parsed['sessions'][0]['id'] == 's-001', out

# 验证 FIX-02：带烙印的任务不得清空已有 title 且保留 host/match_type
res = ws_board.build_sessions([{'task_id': 'nonexistent_task', 'sessions': [{'id': 'x1', 'date': '2026-12-09', 'host': 'antigravity'}]}])
assert res['nonexistent_task'][0]['host'] == 'antigravity', res
assert res['nonexistent_task'][0]['match_type'] == 'stamped', res
print("FIX-01 & FIX-02 PASS")
PY

# 3. FIX-03 体检脚本全量执行（核对无意外报错）
bash .ws/bin/ws_check.sh

# 4. 启动看板服务并确认仅监听 127.0.0.1:8792 + 自检 + 越界防护
bash .ws/bin/ws_board.sh start
ss -ltnp | grep 8792
python3 .ws/bin/ws_board.py --self-test
curl -s -X POST http://127.0.0.1:8792/api/update \
  -H 'Content-Type: application/json' \
  -d '{"task":"../../etc","field":"status","value":"wip"}'
echo ""
git log -n 5 --oneline
git status -s
```

### 验收通过标准
1. 语法检查与 Python 内存自测全绿输出 `FIX-01 & FIX-02 PASS`；
2. `ws_check.sh` 正常完成且对仅填写 `packed` 或仅填写 `synced_to` 的 `delivered` 任务不再误报；
3. `ss -ltnp | grep 8792` 确认监听 `127.0.0.1:8792`（非 `0.0.0.0`），`--self-test` 返回 `ok: true`；
4. 越界 `curl` 请求返回 `ok: false`；
5. `git status -s` 干净无未提交临时改动。
