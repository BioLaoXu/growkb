#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工作空间元数据解析与扫描 —— 索引与任务受理共用同一份事实。

只依赖标准库（yaml 可用时用它，缺失时回退内置解析器），Python >= 3.8。
被 ws_index.py（生成 .index.md）与 ws_receipt.sh（回执）共同使用，
保证「看板数字」与「目录里的 .meta.yaml」永远一致。
"""

import os
import re
import json
import glob
import sys
import datetime
from typing import Any, Dict, List  # noqa: E402

LISTS = ('methods', 'input', 'output', 'scripts')
STATUS_ORDER = {'wip': 0, 'blocked': 1, 'planned': 2, 'done': 3, 'delivered': 4}


def _cfg_get(key, default=None):
    """v3.7 Step2：统一配置读取（fail-open——ws_config 缺失/异常时回落 default）。"""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ws_config
        return ws_config.get(key, default=default)
    except Exception:
        return default

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


def _minimal_parse(path):
    """YAML 库缺失时的兜底解析：标量 + 块列表 + `>-` / `|` 文本块。"""
    data, cur, block = {}, None, None
    with open(path, encoding='utf-8') as fh:
        for raw in fh:
            line = raw.rstrip('\n')
            if not line.strip():
                continue
            if block is not None:
                if line[:1] in (' ', '\t'):
                    data[block] = (data.get(block, '') + ' ' + line.strip()).strip()
                    continue
                block = None
            m = re.match(r'^([A-Za-z_]\w*):\s*(.*)$', line)
            if m and not line[:1].isspace():
                key, val = m.group(1), m.group(2).strip()
                cur = None
                if val in ('>-', '|', '>', '|-'):
                    data[key] = ''
                    block = key
                elif val == '':
                    data[key] = []
                    cur = key
                else:
                    data[key] = val
                continue
            m2 = re.match(r'^\s*-\s+(.*)$', line)
            if m2 and cur and isinstance(data.get(cur), list):
                data[cur].append(m2.group(1).strip())
    return data


def parse_meta(path):
    """解析单个 .meta.yaml，列表字段（methods/output/scripts/input）统一成 list[str]。"""
    if yaml is not None:
        with open(path, encoding='utf-8') as fh:
            data = yaml.safe_load(fh) or {}
    else:
        data = _minimal_parse(path)
    for key in LISTS:
        val = data.get(key)
        if val is None:
            data[key] = []
        elif isinstance(val, str):
            data[key] = [val] if val != 'TODO' else []
        else:
            data[key] = [str(x) for x in val if str(x) != 'TODO']
    return data


def cut(text, n=60):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return text if len(text) <= n else text[:n - 1] + '…'


def methods_of(task):
    ms = [m for m in task.get('methods') or [] if m]
    return '；'.join(cut(m, 40) for m in ms) if ms else '—'


def scan(root):
    """扫描工作空间。

    返回 (projects, tasks)：
      projects: {project_rel: {project_rel, product, year, site_dir, source_dir,
                               contract, task_count, created_at, updated_at}}
      tasks:    [{task_id, project_rel(无合同为 None), group, rel_path, abs_path,
                  product, year, site, contract, batch, status, request, methods,
                  scripts, output, notes, source_dir, created, updated,
                  packed, synced_to}]
    """
    projects, tasks = {}, []
    for base_name in ('projects', 'scratch'):
        base = os.path.join(root, base_name)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if not d.startswith('.')]
            if '.meta.yaml' not in filenames:
                continue
            meta = parse_meta(os.path.join(dirpath, '.meta.yaml'))
            rel_path = os.path.relpath(dirpath, root)
            group = os.path.relpath(os.path.dirname(dirpath), root)
            # 两级结构：projects/<批次号>/<YYYYMMDD>_<slug>/
            parts = group.split(os.sep)
            is_proj = parts[0] == 'projects' and len(parts) == 3   # projects/<年>/<批次号>
            project_rel = group if is_proj else None
            site = parts[2] if is_proj else None                  # 批次号
            product = meta.get('product') or None                 # 受理时从 .project.yaml 带入
            year = meta.get('year') or None
            deliver = meta.get('deliverable') or {}
            if not isinstance(deliver, dict):
                deliver = {}
            tasks.append({
                'task_id': os.path.basename(dirpath),
                'project_rel': project_rel,
                'group': group,
                'rel_path': rel_path,
                'abs_path': dirpath,
                'product': product,
                'year': year,
                'site': site,
                'contract': meta.get('contract'),
                'batch': meta.get('batch'),
                'sample_batch': meta.get('sample_batch'),
                'species': meta.get('species'),
                'status': meta.get('status') or 'planned',
                'request': meta.get('request') or '',
                'methods': meta.get('methods'),
                'scripts': meta.get('scripts'),
                'output': meta.get('output'),
                'notes': meta.get('notes') or '',
                'source_dir': meta.get('source_dir') or '',
                'created': meta.get('created') or '',
                'updated': meta.get('updated') or '',
                'packed': deliver.get('packed') or '',
                'synced_to': deliver.get('synced_to') or '',
                'sessions': meta.get('sessions') or [],
            })
            if project_rel:
                proj = projects.setdefault(project_rel, {
                    'project_rel': project_rel,
                    'product': product,
                    'year': year,
                    'site_dir': meta.get('source_dir') and os.path.basename(str(meta['source_dir']).rstrip('/')) or site,
                    'source_dir': meta.get('source_dir') or '',
                    'contract': meta.get('contract'),
                    'task_count': 0,
                    'created_at': meta.get('created') or '',
                    'updated_at': meta.get('updated') or '',
                })
                proj['task_count'] += 1
                if (meta.get('updated') or '') > (proj['updated_at'] or ''):
                    proj['updated_at'] = meta.get('updated')
                if meta.get('created') and (not proj['created_at'] or meta['created'] < proj['created_at']):
                    proj['created_at'] = meta['created']
    tasks.sort(key=lambda t: (t['group'], STATUS_ORDER.get(t['status'], 9), t['task_id']))
    return projects, tasks


def groups_of(tasks):
    """按 group（项目目录 / scratch 月份）聚合任务。"""
    out = {}
    for task in tasks:
        out.setdefault(task['group'], []).append(task)
    return out


def legacy_summary(root=None):
    import json as _json
    root = root or os.getcwd()
    projs, tks = scan(root)
    print(_json.dumps({'projects': projs, 'tasks': tks}, ensure_ascii=False, indent=2,
                      default=str)[:2000])

# ================= P1-03 并发安全层（flock + 原子替换 + rev 乐观锁，移植自专家方案） =================
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_UNSAFE_YAML_START = ('"', "'", '|', '>', '[', ']', '{', '}', '*', '&', '!', '%', '@', '`', '#', ',')

def _format_meta_value(v, is_collection=False):
    """把标量值格式化为安全 YAML 行内写法（BUG-11）：
    多行 -> '|-' 块；集合调用值 -> 原样写 repr（单引号流式语法合法）；
    空/首尾空白/特殊字符开头/含 ': ' 或 ' #' -> 双引号转义；其余原样。"""
    if '\n' in v:
        body = v.splitlines() or ['']
        return '|-\n' + '\n'.join('  ' + ln for ln in body)
    if is_collection:
        return v
    if (v == '' or v != v.strip() or v.startswith('- ') or v.startswith('? ')
            or ': ' in v or ' #' in v or v[0] in _UNSAFE_YAML_START):
        return '"' + v.replace('\\', '\\\\').replace('"', '\\"') + '"'
    return v

def _replace_meta_field(text, k, v, is_collection=False):
    """行级整块替换（BUG-11）：匹配顶格 '^k:' 行，写入新值并消费其下所有缩进续行
    （块标量 >-/|、嵌套键、'- ' 列表项，含列 0 列表项）；只用字面量拼接，
    不经 re.sub 替换模板，杜绝反斜杠反向引用与多行旧值残留。"""
    pat = re.compile(r'^%s:' % re.escape(k))
    lines = text.split('\n')
    out = []
    i, n, replaced = 0, len(lines), False
    while i < n:
        if not replaced and pat.match(lines[i]):
            out.append('%s: %s' % (k, _format_meta_value(v, is_collection)))
            replaced = True
            i += 1
            while i < n:
                ln = lines[i]
                if ln[:1] in (' ', '\t') or ln.startswith('- '):
                    i += 1
                    continue
                if ln.strip() == '':
                    j = i
                    while j < n and lines[j].strip() == '':
                        j += 1
                    if j < n and (lines[j][:1] in (' ', '\t') or lines[j].startswith('- ')):
                        i = j
                        continue
                break
            continue
        out.append(lines[i])
        i += 1
    if not replaced:
        body = text.rstrip('\n')
        return body + '\n%s: %s\n' % (k, _format_meta_value(v, is_collection))
    return '\n'.join(out)

def atomic_patch_meta(task_meta_path, updates, expected_rev=None):
    """并发安全的 META 增量修改：flock 排他 + rev 乐观锁 + os.replace 原子落盘。
    updates: {字段: 新值}；expected_rev 不一致时拒绝（返回磁盘最新 rev）。
    rev 计数存 <task>/.meta.rev（首次自动为 0）。"""
    import fcntl
    import tempfile
    task_meta_path = os.path.abspath(task_meta_path)
    tdir = os.path.dirname(task_meta_path)
    # v3.6：锁/rev 优先放 .ws_state/（已存在时），兼容旧任务根布局
    state_dir = os.path.join(tdir, '.ws_state')
    lock_base = state_dir if os.path.isdir(state_dir) else tdir
    lock_path = os.path.join(lock_base, '.meta.lock')
    rev_path = os.path.join(lock_base, '.meta.rev')
    with open(lock_path, 'w') as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            with open(task_meta_path, encoding='utf-8') as fh:
                text = fh.read()
            cur_rev = 0
            if os.path.exists(rev_path):
                try:
                    cur_rev = int(open(rev_path).read().strip())
                except Exception:
                    cur_rev = 0
            elif lock_base != tdir:
                # v3.7（Step2 微调 A）：.ws_state/.meta.rev 尚不存在但任务根旧 .meta.rev
                # 存在 → 继承旧计数，防止老任务新建 .ws_state/ 后乐观锁归零
                legacy_rev = os.path.join(tdir, '.meta.rev')
                if os.path.exists(legacy_rev):
                    try:
                        cur_rev = int(open(legacy_rev).read().strip())
                    except Exception:
                        cur_rev = 0
            if expected_rev is not None and expected_rev != cur_rev:
                return {'ok': False, 'rev': cur_rev,
                        'error': 'rev 不一致（磁盘=%d，预期=%d），拒绝覆写' % (cur_rev, expected_rev)}
            for k, v in updates.items():
                # v3.7 修复（BUG-3）：list/dict 禁止 str(v)（Python repr 的 None/True 不是
                # YAML 关键字，读回变 'None' 字符串污染）。json.dumps 是合法 YAML 1.2
                # 流式子集：None→null、True→true，且保持单行，与既有解析完全兼容。
                if isinstance(v, (list, dict)):
                    text = _replace_meta_field(text, str(k),
                                               json.dumps(v, ensure_ascii=False), True)
                else:
                    text = _replace_meta_field(text, str(k), str(v))
            fd, tmp = tempfile.mkstemp(dir=tdir, suffix='.tmp')
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                fh.write(text)
            os.replace(tmp, task_meta_path)
            with open(rev_path, 'w') as fh:
                fh.write(str(cur_rev + 1))
            return {'ok': True, 'rev': cur_rev + 1, 'updated': sorted(updates)}
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def lock_artifacts_readonly(task_dir):
    """P1-04 + v3.6：done/delivered 产物设为 OS 级只读——
    report.md、ACCEPTANCE.md 与整个 results/ 递归（排除 logs/），兼容主题子目录。"""
    import stat
    locked = []

    def _lock_file(fp):
        mode = os.stat(fp).st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
        os.chmod(fp, mode)
        locked.append(os.path.relpath(fp, task_dir))

    for name in ('report.md', 'ACCEPTANCE.md'):
        fp = os.path.join(task_dir, name)
        if os.path.isfile(fp):
            _lock_file(fp)
    results_dir = os.path.join(task_dir, 'results')
    if os.path.isdir(results_dir):
        for root, dirs, files in os.walk(results_dir):
            dirs[:] = [d for d in dirs if d != 'logs']
            for f in files:
                _lock_file(os.path.join(root, f))
    return locked


def scripts_fingerprint(task_dir):
    """v3.6：scripts/ 内容指纹——排序后对 (相对路径, 文件字节) 串联做 sha256。
    ws_gate.py 终检与 seal 防审后偷改共用同一实现（单一事实源）。"""
    import hashlib
    h = hashlib.sha256()
    sdir = os.path.join(task_dir, 'scripts')
    items = []
    if os.path.isdir(sdir):
        for root, dirs, fs in os.walk(sdir):
            dirs[:] = [d for d in dirs if not d.startswith('.')]
            for f in fs:
                fp = os.path.join(root, f)
                items.append((os.path.relpath(fp, task_dir).replace(os.sep, '/'), fp))
    for rel, fp in sorted(items):
        h.update(rel.encode('utf-8'))
        with open(fp, 'rb') as fh:
            h.update(fh.read())
    return h.hexdigest()


def find_gate_receipt(task_dir):
    """v3.6：定位门禁回执——优先 .ws_state/.gate_receipt.json，兼容旧任务根布局。"""
    import json as _json
    for p in (os.path.join(task_dir, '.ws_state', '.gate_receipt.json'),
              os.path.join(task_dir, '.gate_receipt.json')):
        if os.path.isfile(p):
            try:
                with open(p, encoding='utf-8') as fh:
                    d = _json.load(fh)
                if isinstance(d, dict):
                    return d, p
            except Exception:
                pass
    return None, None


def set_deliverable(task_dir, packed=None, synced_to=None, synced_at=None):
    """v3.6：并发安全更新嵌套 deliverable.packed / deliverable.synced_to / synced_at
    （atomic_patch_meta 仅支持顶层键，此处读-并-改-整块原子写回）。"""
    mp = os.path.join(task_dir, '.meta.yaml')
    if not os.path.isfile(mp):
        return {'ok': False, 'error': '任务卡不存在：%s' % mp}
    deliver = parse_meta(mp).get('deliverable')
    if not isinstance(deliver, dict):
        deliver = {}
    if packed is not None:
        deliver['packed'] = packed
    if synced_to is not None:
        deliver['synced_to'] = synced_to
    if synced_at is not None:
        deliver['synced_at'] = synced_at
    r = atomic_patch_meta(mp, {'deliverable': deliver})
    if r.get('ok'):
        r['deliverable'] = deliver
    return r


def load_stage_prompt(ws_root, new_status):
    """P1-01 阶段门控：按新状态回显对应 SOP（stage_accept/wip/report）。"""
    mapping = {'planned': 'stage_accept.md', 'wip': 'stage_wip.md', 'done': 'stage_report.md'}
    rel = mapping.get(new_status)
    p = os.path.join(ws_root, '.ws', 'prompts', rel) if rel else None
    return open(p, encoding='utf-8').read().strip() if p and os.path.isfile(p) else None


def kb_snapshot():
    """P1-12 知识快照：当前 .kb 的 git HEAD（溯源烙印）。"""
    import subprocess
    kb = os.path.join(ROOT, '.kb')
    try:
        r = subprocess.run(['git', '-C', kb, 'rev-parse', '--short', 'HEAD'],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or 'unknown'
    except Exception:
        return 'unknown'


def _read_sessions(mp):
    """读取 META 里的 sessions 列表；不存在/解析失败返回空列表。"""
    try:
        loaded = None
        with open(mp, encoding='utf-8') as _fh:
            loaded = load_simple_yaml(_fh.read()).get('sessions')
    except Exception:
        return []
    return [s for s in loaded if isinstance(s, dict)] if isinstance(loaded, list) else []


def stamp_session(task_dir, sid=None, date=None):
    """把会话 ID 烙进任务卡 sessions 字段（前向溯源，建卡/中途/封印均可调用）。

    与 seal_task 内的烙印逻辑同源：按 id 去重后追加，值以 Python 字面量列表
    单行写入（atomic_patch_meta 会 str() 化），保证 seal 侧能继续解析追加。
    """
    host = 'codebuddy'
    session_envs = _cfg_get('host.session_env_vars',
                            ['CODEBUDDY_SESSION_ID', 'ANTIGRAVITY_CONVERSATION_ID'])
    if not isinstance(session_envs, list) or not session_envs:
        session_envs = ['CODEBUDDY_SESSION_ID', 'ANTIGRAVITY_CONVERSATION_ID']
    if not sid:
        for env_name in session_envs:
            v = os.environ.get(str(env_name))
            if v:
                sid = v
                if 'ANTIGRAVITY' in str(env_name):
                    # BUG-14：Antigravity 环境兼容（仅烙印记录层；其会话存储索引待格式确认后立项）
                    host = 'antigravity'
                break
    if not sid:
        return {'ok': False, 'skipped': True,
                'reason': '未提供会话 ID 且环境无宿主会话变量（host.session_env_vars）'}
    mp = os.path.join(task_dir, '.meta.yaml')
    if not os.path.isfile(mp):
        return {'ok': False, 'error': '任务卡不存在：%s' % mp}
    prev = _read_sessions(mp)
    if any(s.get('id') == sid for s in prev):
        return {'ok': True, 'skipped': True, 'reason': '会话已在卡内',
                'sessions': prev}
    prev.append({'id': sid, 'date': date or datetime.date.today().isoformat(),
                 'host': host})
    r = atomic_patch_meta(mp, {'sessions': prev})
    if r.get('ok'):
        r['sessions'] = prev
    return r


def seal_task(task_dir, grade=None, no_memory=False, force_reason=None):
    """收尾封印（v3.6 硬门禁）：强制校验 ws_gate.py 签发的 .gate_receipt.json
    （存在、ok==True 且 scripts_sha256 与实时指纹一致）才允许 status=done。
    grade 缺省取回执 gate_score（<0.8 拒绝）；显式传入仍须 >=0.8。
    仅显式 --force-reason（人工批准豁免）可跳过回执校验，原因记入 notes 留痕。
    附带记忆提炼检查（非阻断警告，P1-4.7b）。"""
    receipt, rpath = find_gate_receipt(task_dir)
    if receipt is None:
        if not force_reason:
            return {'ok': False,
                    'error': ('收尾门禁：未找到 ws_gate.py 签发的 .gate_receipt.json'
                              '（.ws_state/ 或任务根）。先跑 '
                              'python3 .ws/bin/ws_gate.py --task-dir <任务> 终检，'
                              '或加 --force-reason "人工批准原因" 审计豁免。')}
    else:
        if not receipt.get('ok') and not force_reason:
            return {'ok': False,
                    'error': ('收尾门禁：.gate_receipt.json ok=False（终检未过），拒绝封印。'
                              'failed=%s；修正后重跑 ws_gate.py。'
                              % (receipt.get('failed_reasons') or []))}
        cur_fp = scripts_fingerprint(task_dir)
        # v3.7 修复（BUG-6.4）：指纹强制比对——回执缺失 scripts_sha256 或被改成 ""/null
        # 也一律拒绝（旧版空值短路会绕过审后偷改拦截）；--force-reason 仍可显式声明原因
        if receipt.get('scripts_sha256') != cur_fp and not force_reason:
            return {'ok': False,
                    'error': ('收尾门禁：scripts/ 指纹与门禁回执不一致（审后偷改拦截，'
                              '回执缺指纹同样拒绝）。修改脚本后必须重跑 ws_gate.py 重新签发回执。')}
    # grade：缺省取回执 gate_score；显式传入必须 >= harness.min_seal_grade（v3.7 Step2 配置化）
    try:
        min_grade = float(_cfg_get('harness.min_seal_grade', 0.8))
    except Exception:
        min_grade = 0.8
    if grade is not None:
        try:
            score = float(grade)
        except Exception:
            return {'ok': False, 'error': 'grade 非数值：%r' % (grade,)}
        if score < min_grade:
            return {'ok': False, 'error': '评分协议：grade <%.1f，不封印' % min_grade}
    elif receipt:
        try:
            score = float(receipt.get('gate_score') or 0.0)
        except Exception:
            score = 0.0
        if score < min_grade:
            return {'ok': False,
                    'error': '收尾门禁：回执 gate_score=%.2f <%.1f，拒绝封印' % (score, min_grade)}
    else:
        score = 0.0
    updates = {'status': 'done', 'grade': round(score, 2), 'kb_snapshot': kb_snapshot()}
    if force_reason:
        prev_notes = ''
        try:
            prev_notes = str(parse_meta(os.path.join(task_dir, '.meta.yaml'))
                             .get('notes') or '')
        except Exception:
            prev_notes = ''
        updates['notes'] = ((prev_notes + ' | ') if prev_notes else '') + \
            ('[seal 豁免 %s] %s' % (datetime.date.today().isoformat(), force_reason))
    r = atomic_patch_meta(os.path.join(task_dir, '.meta.yaml'), updates)
    if not r.get('ok'):
        return r
    # 会话烙印（前向溯源）：封印时把当次会话 ID 写入 sessions 字段（BUG-14：兼容 Antigravity）
    sess_stamp = None
    sid = None
    host = 'codebuddy'
    for _env in _cfg_get('host.session_env_vars',
                         ['CODEBUDDY_SESSION_ID', 'ANTIGRAVITY_CONVERSATION_ID']):
        _v = os.environ.get(str(_env))
        if _v:
            sid = _v
            if 'ANTIGRAVITY' in str(_env):
                host = 'antigravity'
            break
    if sid:
        mp = os.path.join(task_dir, '.meta.yaml')
        prev = _read_sessions(mp)
        if not any(s.get('id') == sid for s in prev):
            prev.append({'id': sid, 'date': datetime.date.today().isoformat(),
                         'host': host})
        sess_stamp = prev
        atomic_patch_meta(mp, {'sessions': prev})
    locked = lock_artifacts_readonly(task_dir)
    prompt = load_stage_prompt(ROOT, 'done')
    # ---- EAL Step3：先抽离 Recipe / 记账 pass，再做 memory_check（严格 fail-open，永不阻塞 seal）----
    # R-01（EAL v2）：解释器 shutil.which 回落 sys.executable——本机 tools.python 指向失效路径时
    # 旧实现抛 FileNotFoundError 被 fail-open 吞掉，导致 EAL 全链静默失活（.eal_extract.json 零生成）。
    # eal_status ∈ extracted|reused|skipped|failed 消除 skipped 不落回执时的观测盲区。
    # R-06（EAL v2）：归因隔离——物理熔断（fast_fail/OOM/env_fatal）只进 non_recipe_incidents
    # （env_oom/unknown，不扣配方分）；配方负反馈扣分严格交由 bio-reviewer block_category。
    eal_receipt = None
    eal_status, eal_reason, eal_error = 'skipped', '', ''
    try:
        import subprocess as _sp
        import shutil as _shutil
        _learn = os.path.join(ROOT, '.ws', 'bin', 'ws_learn.py')
        if os.path.isfile(_learn):
            _py = _shutil.which(str(_cfg_get('tools.python', 'python3') or 'python3')) or sys.executable
            _tmo = int(_cfg_get('harness.gate_sub_timeout_sec', 120) or 120)
            # GAP-02（EAL v2 复核 2026-12-13）：夹具污染生产 .kb 双保险防呆——
            # A) WS_SKIP_EAL_EXTRACT=1：回归夹具显式退出沉淀通道；
            # B) 任务目录不在本工作区 ROOT 之下（如 /data/tmp 下的 harness 夹具）：
            #    外部任务不得经 extract/record-usage 把夹具配方/记账写进生产 .kb。
            # 两者均只跳过 EAL 沉淀（eal_status=skipped 且标注原因），seal 本体与
            # 测试断言强度不变；test_eal 沙箱副本 ROOT 自洽，不受影响。
            _eal_skip, _eal_skip_reason = False, ''
            if str(os.environ.get('WS_SKIP_EAL_EXTRACT', '') or '').strip() == '1':
                _eal_skip, _eal_skip_reason = True, 'env-skip(WS_SKIP_EAL_EXTRACT=1)'
            else:
                try:
                    if os.path.commonpath([os.path.abspath(task_dir), ROOT]) != ROOT:
                        _eal_skip, _eal_skip_reason = True, 'task-outside-ws'
                except ValueError:
                    _eal_skip, _eal_skip_reason = True, 'task-outside-ws'
            if not _eal_skip:
                _p1 = _sp.run([_py, _learn, 'extract', '--task-dir', task_dir],
                              capture_output=True, text=True, timeout=_tmo)
                try:
                    _x = json.loads(_p1.stdout or '{}')
                except Exception:
                    _x = {}
                if _p1.returncode != 0:
                    eal_status, eal_reason = 'failed', (_p1.stderr or '')[-200:]
                elif _x.get('reused'):
                    eal_status, eal_reason = 'reused', str(_x.get('recipe') or '')
                elif _x.get('ok') and not _x.get('skipped'):
                    eal_status = 'extracted'
                else:
                    eal_status, eal_reason = 'skipped', str(_x.get('reason') or 'no-output')
                _sp.run([_py, _learn, 'record-usage', '--task-dir', task_dir,
                         '--outcome', 'pass'], capture_output=True, text=True, timeout=_tmo)
                # EAL Step5.6：loop_trip 记账（守卫侧 loop_guard v3 落 loop_events，seal 时点补记；
                # (task_id, outcome) 去重防重复；R-06 归因：fast_fail/OOM/env_fatal → env_oom，其余 → unknown）
                _st = os.path.join(task_dir, '.ws_state')
                if os.path.isfile(os.path.join(_st, 'loop_events.jsonl')) or \
                        os.path.isfile(os.path.join(_st, '.executor_halted.json')):
                    _halt_blob = ''
                    _hf = os.path.join(_st, '.executor_halted.json')
                    if os.path.isfile(_hf):
                        # OPT-01（EAL v2 终验）：with 化消除 ResourceWarning
                        with open(_hf, encoding='utf-8', errors='ignore') as _hfh:
                            _halt_blob = _hfh.read().lower()
                    _le = os.path.join(_st, 'loop_events.jsonl')
                    if os.path.isfile(_le):
                        try:
                            with open(_le, encoding='utf-8', errors='ignore') as _fh:
                                _halt_blob += _fh.read()[-4000:].lower()
                        except Exception:
                            pass
                    if 'oom' in _halt_blob or 'fast_fail' in _halt_blob or 'env_fatal' in _halt_blob:
                        _lc = 'env_oom'
                    else:
                        _lc = 'unknown'
                    _sp.run([_py, _learn, 'record-usage', '--task-dir', task_dir,
                             '--outcome', 'loop_trip', '--reason-code', _lc],
                            capture_output=True, text=True, timeout=_tmo)
            else:
                eal_status, eal_reason = 'skipped', _eal_skip_reason
    except Exception as _e:
        eal_status, eal_error = 'failed', str(_e)[:200]
        sys.stderr.write('[ws_meta] EAL extract/record-usage fail-open: %s\n' % _e)
    try:
        _rp = os.path.join(task_dir, '.ws_state', '.eal_extract.json')
        if os.path.isfile(_rp):
            # OPT-01（EAL v2 终验）：with 化消除 ResourceWarning
            with open(_rp, encoding='utf-8') as _rpf:
                eal_receipt = json.load(_rpf)
    except Exception:
        eal_receipt = None
    # 记忆提炼检查：本任务是否已有溯源经验（os.walk 全域含 .staging/.superseded，
    # 修复旧 glob '**' 不匹配隐藏目录导致 .staging 漏扫的盲区）
    tid = ''
    mp = os.path.join(task_dir, '.meta.yaml')
    if os.path.isfile(mp):
        m = None
        with open(mp, encoding='utf-8') as _fh:
            m = re.search(r'^id:\s*(\S+)', _fh.read(), re.M)
        tid = m.group(1) if m else ''
    extracted = False
    mem_yaml_paths = []
    if tid:
        mem_dir = os.path.join(ROOT, '.kb', 'memory')
        if os.path.isdir(mem_dir):
            for _root_d, _dirs, _files in os.walk(mem_dir):
                # R-14（EAL-FIX-09）：.superseded/ 是删除归档，不得计入溯源判定
                _dirs[:] = [d for d in _dirs if d != '.superseded']
                for _fn in _files:
                    if _fn.endswith('.yaml'):
                        mem_yaml_paths.append(os.path.join(_root_d, _fn))
        for p2 in mem_yaml_paths:
            try:
                if tid in open(p2, encoding='utf-8').read():
                    extracted = True
                    break
            except Exception:
                pass
    # EAL：本任务刚抽离 Recipe / 自动起草了避坑记忆，同样视为满足沉淀要求
    eal_recipe = bool(eal_receipt and eal_receipt.get('ok')
                      and (eal_receipt.get('recipe') or eal_receipt.get('memory_draft')))
    mem_via_yaml = extracted
    extracted = extracted or eal_recipe
    # 阻力信号任务（熔断/冷审打回/-v2 返工）：必须存在 .staging 避坑草稿
    resistance = False
    if tid:
        _st = os.path.join(task_dir, '.ws_state')
        if os.path.isfile(os.path.join(_st, 'loop_events.jsonl')) or \
                os.path.isfile(os.path.join(_st, '.executor_halted.json')):
            resistance = True
        elif os.path.isfile(os.path.join(_st, 'REVIEW_VERDICT.json')):
            try:
                _rv = json.load(open(os.path.join(_st, 'REVIEW_VERDICT.json'),
                                     encoding='utf-8'))
                resistance = (int(_rv.get('round') or 1) > 1
                              or str(_rv.get('verdict')) == 'block')
            except Exception:
                pass
        if not resistance and re.search(r'-v[2-9]$', os.path.basename(task_dir.rstrip('/'))):
            resistance = True
    r2 = {'ok': True, 'rev': r['rev'], 'locked_files': len(locked),
          'kb_snapshot': kb_snapshot(), 'stage_hint': prompt,
          'eal_status': eal_status,
          'memory_check': {'source_task': tid, 'extracted': extracted,
                           'eal_recipe': eal_recipe, 'resistance': resistance}}
    if eal_reason:
        r2['eal_reason'] = eal_reason
    if eal_error:
        r2['eal_error'] = eal_error
    if sess_stamp:
        r2['sessions'] = sess_stamp
    if not extracted and not no_memory:
        r2['memory_warning'] = ('本任务尚无提炼经验条目——请提炼 0-3 条（ws_memory.py add，'
                                '默认进 staging）或确认确无新经验后加 --no-memory 重跑；'
                                '或由 seal 自动触发的 EAL extract 抽离 Recipe 满足沉淀要求')
    if resistance and not no_memory:
        # GAP-05（EAL v2 复核 2026-12-13）：与 extracted 语义对齐——
        # ①完全无沉淀（not extracted）才触发 required 硬提醒；
        # ②已抽离 Recipe 但无 .staging 草稿（eal_recipe 且 not mem_via_yaml）
        #   降级为 hint，消除"extracted=True 却提示无沉淀"的同屏矛盾。
        if not extracted:
            r2['resistance_memory_required'] = ('本任务存在阻力信号（熔断/打回/返工），但尚无关联的'
                                                '.staging 避坑草稿——EAL extract 应已自动起草，'
                                                '请人工补充完善后 promote')
        elif not mem_via_yaml:
            r2['resistance_memory_hint'] = ('本次阻力经验已抽离 EAL Recipe；建议补充一条'
                                            '.kb/memory/.staging 避坑草稿（ws_memory.py add）'
                                            '并人工 promote，形成 Recipe+Memory 双沉淀')
    return r2



def dump_simple_yaml(data: Dict[str, Any]) -> str:
    """零第三方依赖的标准 YAML 序列化器（兼容 PyYAML，若无 PyYAML 则使用内置确定性格式）。"""
    try:
        import yaml  # type: ignore
        return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    except ImportError:
        lines: List[str] = []
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                lines.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
            elif v is None:
                lines.append(f"{k}: null")
            elif isinstance(v, bool):
                lines.append(f"{k}: {'true' if v else 'false'}")
            elif isinstance(v, (int, float)):
                lines.append(f"{k}: {v}")
            else:
                lines.append(f"{k}: {json.dumps(str(v), ensure_ascii=False)}")
        return "\n".join(lines) + "\n"


def load_simple_yaml(text: str) -> Dict[str, Any]:
    try:
        import yaml  # type: ignore
        res = yaml.safe_load(text)
        return res if isinstance(res, dict) else {}
    except ImportError:
        out: Dict[str, Any] = {}
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            k, v = line.split(":", 1)
            k = k.strip()
            v = v.strip()
            if not v or v == "null":
                out[k] = None
            elif v in ("true", "false"):
                out[k] = (v == "true")
            else:
                try:
                    out[k] = json.loads(v)
                except Exception:
                    out[k] = v.strip("'\"")
        return out

if __name__ == '__main__':
    import glob
    import argparse
    ap = argparse.ArgumentParser(description='META 并发安全管理（flock+rev+原子替换）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    pp = sub.add_parser('patch', help='原子增量修改 META 字段')
    pp.add_argument('task')
    pp.add_argument('--set', action='append', default=[], help='KEY=VALUE')
    pp.add_argument('--expected-rev', type=int, default=None)
    sl = sub.add_parser('seal', help='收尾封印：硬验 ws_gate.py 门禁回执 + 脚本指纹，status=done + 产物只读')
    sl.add_argument('task')
    sl.add_argument('--grade', default=None, help='评分协议总分（缺省取门禁回执 gate_score；显式传入须 >=0.8）')
    sl.add_argument('--force-reason', default=None,
                    help='人工批准豁免原因（跳过回执/指纹校验，原因记入 notes 留痕）')
    sl.add_argument('--no-memory', action='store_true', help='申报本任务确无新经验（跳过提炼警告）')
    sd = sub.add_parser('set-deliverable', help='并发安全更新嵌套 deliverable.packed / synced_to / synced_at')
    sd.add_argument('task')
    sd.add_argument('--packed', default=None, help='交付包相对路径')
    sd.add_argument('--synced-to', default=None, help='已同步的生产目录路径')
    sd.add_argument('--synced-at', default=None, help='同步时间（YYYY-MM-DD HH:MM）')
    sp = sub.add_parser('stage-prompt', help='回显指定状态的阶段 SOP')
    sp.add_argument('status')
    st = sub.add_parser('stamp-session', help='把会话 ID 烙进任务卡 sessions 字段（前向溯源）')
    st.add_argument('task')
    st.add_argument('--session-id', default=None,
                    help='会话 ID（缺省取环境变量 CODEBUDDY_SESSION_ID）')
    st.add_argument('--date', default=None, help='日期 YYYY-MM-DD（缺省今天）')
    sm = sub.add_parser('summary', help='旧版：输出全空间扫描 JSON')
    sm.add_argument('--root', default=None)
    import json
    a = ap.parse_args()
    if a.cmd == 'patch':
        t = os.path.join(ROOT, a.task) if not os.path.isabs(a.task) else a.task
        upd = dict(x.split('=', 1) for x in a.set)
        print(json.dumps(atomic_patch_meta(t, upd, a.expected_rev), ensure_ascii=False))
    elif a.cmd == 'seal':
        t = os.path.join(ROOT, a.task) if not os.path.isabs(a.task) else a.task
        r = seal_task(t, a.grade, no_memory=a.no_memory, force_reason=a.force_reason)
        r['stage_hint'] = r.pop('stage_hint', None)
        print(json.dumps(r, ensure_ascii=False))
    elif a.cmd == 'set-deliverable':
        t = os.path.join(ROOT, a.task) if not os.path.isabs(a.task) else a.task
        print(json.dumps(set_deliverable(t, a.packed, a.synced_to, a.synced_at),
                         ensure_ascii=False))
    elif a.cmd == 'stage-prompt':
        print(load_stage_prompt(ROOT, a.status) or '（无对应阶段 SOP）')
    elif a.cmd == 'stamp-session':
        t = os.path.join(ROOT, a.task) if not os.path.isabs(a.task) else a.task
        print(json.dumps(stamp_session(t, a.session_id, a.date), ensure_ascii=False))
    elif a.cmd == 'summary':
        legacy_summary(a.root if hasattr(a, 'root') else None)
