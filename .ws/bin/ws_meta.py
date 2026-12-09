#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工作空间元数据解析与扫描 —— 索引与任务受理共用同一份事实。

只依赖标准库（yaml 可用时用它，缺失时回退内置解析器），Python >= 3.8。
被 ws_index.py（生成 .index.md）与 ws_receipt.sh（回执）共同使用，
保证「看板数字」与「目录里的 .meta.yaml」永远一致。
"""

import os
import re
import datetime
from typing import Any, Dict, List  # noqa: E402

LISTS = ('methods', 'input', 'output', 'scripts')
STATUS_ORDER = {'wip': 0, 'blocked': 1, 'planned': 2, 'done': 3, 'delivered': 4}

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
    lock_path = os.path.join(tdir, '.meta.lock')
    rev_path = os.path.join(tdir, '.meta.rev')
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
            if expected_rev is not None and expected_rev != cur_rev:
                return {'ok': False, 'rev': cur_rev,
                        'error': 'rev 不一致（磁盘=%d，预期=%d），拒绝覆写' % (cur_rev, expected_rev)}
            for k, v in updates.items():
                text = _replace_meta_field(text, str(k), str(v),
                                           isinstance(v, (list, dict)))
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
    """P1-04：done/delivered 产物设为 OS 级只读（report.md + tables/ + figures/ 递归）。"""
    import stat
    locked = []
    targets = [os.path.join(task_dir, 'report.md'),
               os.path.join(task_dir, 'results', 'tables'),
               os.path.join(task_dir, 'results', 'figures')]
    for t in targets:
        if not os.path.exists(t):
            continue
        if os.path.isfile(t):
            mode = os.stat(t).st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
            os.chmod(t, mode)
            locked.append(os.path.relpath(t, task_dir))
        elif os.path.isdir(t):
            for root, dirs, files in os.walk(t):
                for f in files:
                    fp = os.path.join(root, f)
                    mode = os.stat(fp).st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
                    os.chmod(fp, mode)
                    locked.append(os.path.relpath(fp, task_dir))
    return locked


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
        loaded = load_simple_yaml(open(mp, encoding='utf-8').read()).get('sessions')
    except Exception:
        return []
    return [s for s in loaded if isinstance(s, dict)] if isinstance(loaded, list) else []


def stamp_session(task_dir, sid=None, date=None):
    """把会话 ID 烙进任务卡 sessions 字段（前向溯源，建卡/中途/封印均可调用）。

    与 seal_task 内的烙印逻辑同源：按 id 去重后追加，值以 Python 字面量列表
    单行写入（atomic_patch_meta 会 str() 化），保证 seal 侧能继续解析追加。
    """
    host = 'codebuddy'
    if not sid:
        sid = os.environ.get('CODEBUDDY_SESSION_ID')
    if not sid and os.environ.get('ANTIGRAVITY_CONVERSATION_ID'):
        # BUG-14：Antigravity 环境兼容（仅烙印记录层；其会话存储索引待格式确认后立项）
        sid = os.environ['ANTIGRAVITY_CONVERSATION_ID']
        host = 'antigravity'
    if not sid:
        return {'ok': False, 'skipped': True,
                'reason': '未提供会话 ID 且环境无 CODEBUDDY/ANTIGRAVITY 会话变量'}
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


def seal_task(task_dir, grade=None, no_memory=False):
    """收尾封印：status=done（原子）+ 产物只读 + 知识快照 + 回显阶段 SOP。
    grade<0.8 拒绝封印（评分协议）。附带记忆提炼检查（非阻断警告，P1-4.7b）。"""
    if grade is None or float(grade) < 0.8:
        return {'ok': False,
                'error': '评分协议：grade 缺失或 <0.8，不封印（先完成 report-scoring 自评）'}
    r = atomic_patch_meta(os.path.join(task_dir, '.meta.yaml'),
                          {'status': 'done', 'grade': grade, 'kb_snapshot': kb_snapshot()})
    if not r.get('ok'):
        return r
    # 会话烙印（前向溯源）：封印时把当次会话 ID 写入 sessions 字段（BUG-14：兼容 Antigravity）
    sess_stamp = None
    sid = os.environ.get('CODEBUDDY_SESSION_ID')
    host = 'codebuddy'
    if not sid and os.environ.get('ANTIGRAVITY_CONVERSATION_ID'):
        sid = os.environ['ANTIGRAVITY_CONVERSATION_ID']
        host = 'antigravity'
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
    # 记忆提炼检查：本任务是否已有溯源经验（.kb/memory 含 .staging 全域搜任务 id）
    tid = ''
    mp = os.path.join(task_dir, '.meta.yaml')
    if os.path.isfile(mp):
        m = re.search(r'^id:\s*(\S+)', open(mp, encoding='utf-8').read(), re.M)
        tid = m.group(1) if m else ''
    extracted = False
    if tid:
        mem_dir = os.path.join(ROOT, '.kb', 'memory')
        for p2 in glob.glob(os.path.join(mem_dir, '**', '*.yaml'), recursive=True):
            try:
                if tid in open(p2, encoding='utf-8').read():
                    extracted = True
                    break
            except Exception:
                pass
    r2 = {'ok': True, 'rev': r['rev'], 'locked_files': len(locked),
          'kb_snapshot': kb_snapshot(), 'stage_hint': prompt,
          'memory_check': {'source_task': tid, 'extracted': extracted}}
    if sess_stamp:
        r2['sessions'] = sess_stamp
    if not extracted and not no_memory:
        r2['memory_warning'] = ('本任务尚无提炼经验条目——请提炼 0-3 条（ws_memory.py add，'
                                '默认进 staging）或确认确无新经验后加 --no-memory 重跑')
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
    sl = sub.add_parser('seal', help='收尾封印：status=done + 产物只读 + 知识快照 + 记忆提炼检查')
    sl.add_argument('task')
    sl.add_argument('--grade', required=True, help='评分协议总分（>=0.8 才允许）')
    sl.add_argument('--no-memory', action='store_true', help='申报本任务确无新经验（跳过提炼警告）')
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
        r = seal_task(t, a.grade, no_memory=a.no_memory)
        r['stage_hint'] = r.pop('stage_hint', None)
        print(json.dumps(r, ensure_ascii=False))
    elif a.cmd == 'stage-prompt':
        print(load_stage_prompt(ROOT, a.status) or '（无对应阶段 SOP）')
    elif a.cmd == 'stamp-session':
        t = os.path.join(ROOT, a.task) if not os.path.isabs(a.task) else a.task
        print(json.dumps(stamp_session(t, a.session_id, a.date), ensure_ascii=False))
    elif a.cmd == 'summary':
        legacy_summary(a.root if hasattr(a, 'root') else None)
