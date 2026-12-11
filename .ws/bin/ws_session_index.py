#!/usr/bin/env python3
"""ws_session_index.py — 从 Agent 会话正本层建立 批次号/合同号/任务卡 ↔ 会话 反向索引。

与既有脚本的分工：
  ws_session_map.py   扫 IDE 展示层（A 层），键 = task_id，值 = 会话列表
  ws_session_find.py  扫 Agent 正本层（B 层），全文子串查（每次全量重扫，秒级）
  本脚本              扫 Agent 正本层（B 层），键 = 批次号/合同号/任务卡，
                      落盘为索引文件，使按批次号查会话变成查表（毫秒级）

为什么需要：会话正本里其实普遍含批次号（实测 40 个会话中 33 个含 SP 批次号、
36 个含 /data/Report 生产路径），缺的不是记录而是索引。本脚本把该关系固化落盘。

数据源（只读）：~/.codebuddy/projects/<工作区路径转义>/<sessionId>.jsonl
产物：.ws/session_index.json（可随时删除重建，不影响任何会话与任务卡）

用法：
  python3 ws_session_index.py                 # 增量刷新（按 mtime+size 判断）
  python3 ws_session_index.py --rescan        # 强制全量重建
  python3 ws_session_index.py --batch SP20261030001    # 查某批次号的会话
  python3 ws_session_index.py --query 关键词            # 查标题/任务卡/生产路径
  python3 ws_session_index.py --json          # 查询结果以 JSON 输出（供看板等消费）
  --limit N  查询时最多输出 N 个会话（默认 20）
  --no-auto  查询时跳过过期检查，直接用现有索引（最快，可能略旧）

查询时默认自动检查过期：磁盘上有会话新增/变化/消失就增量刷新（只重解析变化部分），
检查仅做 os.stat，不读文件内容。
"""
import argparse, glob, json, os, re, sys, time

HOME = os.path.expanduser('~')

# v3.7 Step2：统一配置接线（org 正则 / 会话 glob / 报告根；fail-open 回落内建默认）
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ws_config as _wscfg
    _sess_globs = _wscfg.get('host.session_jsonl_globs', default=None) or \
        ['~/.codebuddy/projects/*/*.jsonl']
    ROOT_GLOBS = [os.path.expanduser(g) for g in _sess_globs]
    _batch_rx = _wscfg.get('org.batch_id_regex', default=None)
    _contract_rx = _wscfg.get('org.contract_id_regex', default=None)
    REPORT_ROOT = _wscfg.get('paths.report_root', default='/data/Report') or '/data/Report'
    _scan_mb = int(_wscfg.get('host.session_scan_max_mb', default=64) or 64)
except Exception:
    ROOT_GLOBS = [os.path.join(HOME, '.codebuddy', 'projects', '*', '*.jsonl')]
    _batch_rx = None
    _contract_rx = None
    REPORT_ROOT = '/data/Report'
    _scan_mb = 64
ROOT_GLOB = ROOT_GLOBS[0]   # 兼容别名（BUG-V37-4.3：实际扫描遍历全量 ROOT_GLOBS）


def _rx(pat, fallback, label):
    """编译 org 正则（BUG-V37-4.2）：None/缺省→内建默认；""→显式禁用（永不匹配）；
    非法正则→fail-open 写 stderr 并回落默认（禁止炸 import）。"""
    if pat is None:
        pat = fallback
    if pat == "":
        return re.compile(r"(?!x)x")
    try:
        return re.compile(pat)
    except re.error as e:
        sys.stderr.write("[ws_session_index] 配置 %s 非法正则（%s），回落内建默认\n"
                         % (label, e))
        return re.compile(fallback)


# 批次号：SP + 11 位数字（实测形如 SP20261030001；旧写法 SP+8 位不存在）
# 6 位的 SP202611 等只是生产目录路径片段（20261125_SP202611xxxx），不作为批次号
BATCH_RE = _rx(_batch_rx, r'(?<![A-Za-z0-9])(SP20\d{9})(?![0-9])', 'org.batch_id_regex')
# 合同号：11 位数字（实测形如 92610309301）；限定上下文以压低误命中
CONTRACT_RE = _rx(_contract_rx, r'(?<![0-9])(9\d{10})(?![0-9])', 'org.contract_id_regex')

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INDEX = os.path.join(WS_ROOT, '.ws', 'session_index.json')
# 任务卡目录：projects/<年>/<批次>/<YYYYMMDD>_<slug> 或 scratch/<YYYYMM>/<YYYYMMDD>_<slug>
TASK_RE = re.compile(
    r'(?:projects/20\d{2}/[^/\s"\\]+|scratch/20\d{4})/([0-9]{8}_[a-z0-9.\-]+)')
# 生产目录：<paths.report_root>/<产品线>/<日期>_<批次>
SOURCE_RE = re.compile(
    r'(' + re.escape(REPORT_ROOT) + r'/[^/\s"\\]+/[0-9]{8}_[A-Za-z0-9_\-]+)')

MAX_SCAN_BYTES = _scan_mb * 1024 * 1024   # 单会话扫描上限（host.session_scan_max_mb），超限只取前段并标记 truncated


def parse_session(path):
    """流式解析一个会话正本，返回索引条目。单文件只读一次，不整体载入。"""
    sid = os.path.splitext(os.path.basename(path))[0]
    try:
        st = os.stat(path)
    except OSError:
        return None
    entry = {
        'id': sid, 'file': path, 'cwd': '', 'title': '', 'date': '',
        'batches': {}, 'contracts': {}, 'tasks': {}, 'sources': {},
        'mtime': int(st.st_mtime), 'size': st.st_size, 'truncated': False,
    }
    ts_first = None
    scanned = 0
    try:
        with open(path, encoding='utf-8', errors='ignore') as fh:
            for line in fh:
                scanned += len(line)
                if scanned > MAX_SCAN_BYTES:
                    entry['truncated'] = True
                    break
                if not line.strip():
                    continue
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                if not isinstance(d, dict):
                    continue
                c = d.get('cwd')
                if not entry['cwd'] and isinstance(c, str) and c:
                    entry['cwd'] = c
                ts = d.get('timestamp')
                if isinstance(ts, (int, float)) and ts > 0:
                    if ts < 1e12:
                        ts *= 1000
                    if ts_first is None or ts < ts_first:
                        ts_first = ts
                t = d.get('type')
                if t == 'ai-title':
                    ti = d.get('aiTitle') or d.get('title')
                    if isinstance(ti, str) and ti:
                        entry['title'] = ti
                elif t == 'session-meta':
                    for sub in (d.get('meta') or {}).get('codebuddy.ai/sessionTitle') or []:
                        if isinstance(sub, dict) and sub.get('aiTitle'):
                            entry['title'] = sub['aiTitle']
                # 标识抽取：整行文本（含工具结果/参数），按出现次数计数
                for rx, key in ((BATCH_RE, 'batches'), (CONTRACT_RE, 'contracts'),
                                (TASK_RE, 'tasks'), (SOURCE_RE, 'sources')):
                    for m in rx.finditer(line):
                        v = m.group(1)
                        entry[key][v] = entry[key].get(v, 0) + 1
    except Exception:
        return entry if (entry['batches'] or entry['tasks']) else None
    if ts_first:
        entry['date'] = time.strftime('%Y-%m-%d', time.localtime(ts_first / 1000))
    else:
        entry['date'] = time.strftime('%Y-%m-%d', time.localtime(st.st_mtime))
    return entry


def load_index():
    if not os.path.isfile(INDEX):
        return {'sessions': {}, 'built': ''}
    try:
        data = json.load(open(INDEX, encoding='utf-8'))
    except Exception:
        return {'sessions': {}, 'built': ''}
    if not isinstance(data, dict) or not isinstance(data.get('sessions'), dict):
        return {'sessions': {}, 'built': ''}
    return data


def build(rescan=False):
    """增量：仅重解析 mtime/size 变化的会话；删除已消失的会话。"""
    t0 = time.time()
    old = {} if rescan else load_index().get('sessions', {})
    sessions = {}
    n_new = n_keep = 0
    # BUG-V37-4.3：遍历全部配置的 glob 模式（多路径生效），去重
    seen = set()
    paths_all = []
    for g in ROOT_GLOBS:
        for p in sorted(glob.glob(g)):
            if p not in seen:
                seen.add(p)
                paths_all.append(p)
    for p in paths_all:
        sid = os.path.splitext(os.path.basename(p))[0]
        prev = old.get(sid)
        try:
            st = os.stat(p)
        except OSError:
            continue
        if (prev and not rescan and prev.get('mtime') == int(st.st_mtime)
                and prev.get('size') == st.st_size):
            sessions[sid] = prev
            n_keep += 1
            continue
        e = parse_session(p)
        if e:
            sessions[sid] = e
            n_new += 1
    # 清理已删除的会话
    dropped = [k for k in old if k not in sessions]
    data = {
        'built': time.strftime('%Y-%m-%d %H:%M:%S'),
        'source': '~/.codebuddy/projects/*/*.jsonl',
        'sessions': sessions,
    }
    tmp = INDEX + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, INDEX)
    print('[session_index] 会话 %d 个（重解析 %d，沿用 %d，移除 %d），用时 %.1fs → %s'
          % (len(sessions), n_new, n_keep, len(dropped), time.time() - t0, INDEX))
    return data


def stale_ids(old):
    """比对磁盘 jsonl 的 mtime/size 与索引记录，返回 (需重解析的会话ID, 已消失的会话ID)。

    只做 os.stat，不读文件内容，代价可忽略（80 个会话约几毫秒）。
    """
    changed, seen = [], set()
    seen_paths = set()
    for g in ROOT_GLOBS:   # BUG-V37-4.3：遍历全部配置 glob
        for p in sorted(glob.glob(g)):
            if p in seen_paths:
                continue
            seen_paths.add(p)
            sid = os.path.splitext(os.path.basename(p))[0]
            seen.add(sid)
            prev = old.get(sid)
            if not prev:
                changed.append(sid)          # 新增会话
                continue
            try:
                st = os.stat(p)
            except OSError:
                changed.append(sid)
                continue
            if (prev.get('mtime') != int(st.st_mtime)
                    or prev.get('size') != st.st_size):
                changed.append(sid)          # 内容有追加/改写
    gone = [k for k in old if k not in seen]
    return changed, gone


def ensure(rescan=False, auto=True):
    """查询前保证索引可用。

    auto=True（默认）：索引缺失、或磁盘上有会话新增/变化/消失时自动增量刷新；
    auto=False：只要索引文件存在就直接用，不做任何检查（最快）。
    """
    if rescan or not os.path.isfile(INDEX):
        return build(rescan=rescan)
    data = load_index()
    if not auto:
        return data
    # SB-08 防呆：宿主机目录不可见（沙箱/临时容器未挂载 ~/.codebuddy/projects）时，
    # glob 必为空会把"全部会话"误判为消失而清空已有索引——此时直接返回现有索引。
    if not os.path.isdir(os.path.join(HOME, '.codebuddy', 'projects')):
        if data.get('sessions'):
            print('[session_index] 警告：~/.codebuddy/projects 不可见，'
                  '跳过变化检测并保留现有索引（%d 条）' % len(data['sessions']),
                  file=sys.stderr)
            return data
    changed, gone = stale_ids(data.get('sessions', {}))
    if not changed and not gone:
        return data
    print('[session_index] 检测到变化：新增/变化 %d 个，消失 %d 个 → 自动增量刷新'
          % (len(changed), len(gone)), file=sys.stderr)
    return build(rescan=False)


def match(entry, batch=None, query=None):
    if batch:
        if batch not in entry['batches']:
            return False
    if query:
        q = query.lower()
        hay = [entry['title'], entry['id'], entry['cwd']]
        hay += list(entry['tasks']) + list(entry['sources']) + list(entry['batches'])
        if not any(q in str(h).lower() for h in hay if h):
            return False
    return True


def search(data, batch=None, query=None, limit=20):
    out = []
    for e in data.get('sessions', {}).values():
        if not match(e, batch, query):
            continue
        # 排序主键 = 目标批次命中数（真正做该批次的会话会远高于"顺带提到"的）；
        # 次键 = 任务卡命中总数；三键 = 日期新的在前（BUG-17，两步稳定排序）
        score = (e['batches'].get(batch, 0) if batch else 0)
        out.append((score, sum(e['tasks'].values()), e))
    out.sort(key=lambda x: x[2]['date'], reverse=True)
    out.sort(key=lambda x: (-x[0], -x[1]))
    return [e for _, _, e in out[:limit]]


def show(entries, as_json=False):
    if as_json:
        slim = [{k: v for k, v in e.items() if k != 'file'} for e in entries]
        print(json.dumps(slim, ensure_ascii=False, indent=1))
        return
    if not entries:
        print('未命中会话')
        return
    for e in entries:
        print('%s  %s  %s' % (e['id'], e['date'] or '?', (e['title'] or '(无标题)')[:50]))
        print('  cwd:', e['cwd'] or '(未知)')
        if e['batches']:
            print('  批次:', ', '.join('%s(%d)' % kv for kv in
                  sorted(e['batches'].items(), key=lambda x: -x[1])[:6]))
        if e['contracts']:
            print('  合同:', ', '.join('%s(%d)' % kv for kv in
                  sorted(e['contracts'].items(), key=lambda x: -x[1])[:4]))
        if e['tasks']:
            print('  任务卡:', ', '.join('%s(%d)' % kv for kv in
                  sorted(e['tasks'].items(), key=lambda x: -x[1])[:6]))
        if e['sources']:
            print('  生产目录:', ', '.join(sorted(e['sources'])[:3]))
        if e.get('truncated'):
            print('  [warn] 会话超 %d MB，仅索引前段内容' % (MAX_SCAN_BYTES // 1048576))
    print('\n命中会话 %d' % len(entries))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rescan', action='store_true', help='强制全量重建索引')
    ap.add_argument('--batch', help='按批次号查（如 SP20261030001）')
    ap.add_argument('--query', help='按标题/任务卡/生产路径/批次号子串查')
    ap.add_argument('--json', action='store_true', help='查询结果以 JSON 输出')
    ap.add_argument('--limit', type=int, default=20, help='最多输出 N 个会话（默认 20）')
    ap.add_argument('--no-auto', action='store_true',
                    help='查询时跳过过期检查，直接用现有索引（最快，可能略旧）')
    a = ap.parse_args()
    if not a.batch and not a.query:
        build(rescan=a.rescan)
        return
    data = ensure(rescan=a.rescan, auto=not a.no_auto)
    show(search(data, a.batch, a.query, a.limit), as_json=a.json)


if __name__ == '__main__':
    main()
