#!/usr/bin/env python3
"""ControlTower P2 动态看板服务（单进程双职能，绑定 127.0.0.1）。

  GET  /                看板页（每次请求实时渲染，无生成步骤）
  GET  /api/state       任务/卡片/概览 JSON
  GET  /<静态路径>       工作空间内静态文件（README、.ws/docs…）
  POST /api/create      新建任务（等价 ws_dispatch：建项目如缺 + 建任务 + 回执）
  POST /api/delete      删除任务（仅 planned；移入 .trash/ 回收站，非真删）
  POST /api/accept      受理信息卡
  POST /api/ignore      忽略信息卡
  POST /api/deliver     打包 + 交付回执
  GET  /api/health      轻量探活（零磁盘扫描，插件 ServerManager 判活用）
  GET  /api/session/<id>   流式解析会话正本 jsonl → 对话轮次 + resume_prompt（插件用）
  GET  /api/sessions/by-batch?batch=…  按批次号反查历史会话（含未建卡批次，专注度排序）
  POST /api/session/bind   把 Session ID 烙进任务卡 sessions 字段（ws_meta.stamp_session）
写操作仅调用既有 ws_* 脚本（复用全部保护），不引入第二事实源。
"""
import collections
import json, os, glob, re, shutil, subprocess, sys, datetime
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, '.ws/bin'))
sys.path.insert(0, os.path.join(ROOT, '.codebuddy/hooks'))
from ws_meta import scan, atomic_patch_meta, stamp_session
from check_inbox import parse_card

# v3.7 Step2：端口/超时走统一配置（env WS_BOARD_PORT 优先，可起并行测试实例如 8793）
try:
    import ws_config as _wscfg
    PORT = int(os.environ.get('WS_BOARD_PORT')
               or _wscfg.get('board.port', default=8792) or 8792)
    _board_timeout = int(_wscfg.get('board.cmd_timeout_sec', default=600) or 600)
except Exception:
    PORT = int(os.environ.get('WS_BOARD_PORT') or '8792')
    _board_timeout = 600

# BUG-V37-5.4：绑定地址接配置 board.host（含 BUG-04 安全护栏——仅回环白名单放行，
# 非回环告警并强制回落；写接口无鉴权，如需局域网直连须先做 Token 鉴权再放开）
def resolve_bind(host_cfg):
    loopback = {'127.0.0.1', 'localhost', '::1'}
    if host_cfg in loopback:
        return host_cfg
    if host_cfg:
        print('[ws_board] board.host=%s 为非回环地址：写接口无鉴权（BUG-04），'
              '强制回落 127.0.0.1' % host_cfg, file=sys.stderr)
    return '127.0.0.1'

try:
    BIND = resolve_bind(_wscfg.get('board.host', default='127.0.0.1') or '127.0.0.1')
except Exception:
    BIND = '127.0.0.1'
INBOX = os.path.join(ROOT, '.inbox')
TRASH = os.path.join(ROOT, '.trash')
# BUG-V37-5.4：日志根 env > config paths.tmp_root > /data/tmp（与 ws_board.sh 同源）
try:
    _tmp_root = (os.environ.get('WS_TMP_ROOT')
                 or _wscfg.get('paths.tmp_root', default='/data/tmp') or '/data/tmp')
except Exception:
    _tmp_root = os.environ.get('WS_TMP_ROOT', '/data/tmp')
BOARD_LOG = os.path.join(_tmp_root, 'ws_board.log')

def run(args):
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                       timeout=_board_timeout)
    tail = (r.stdout + '\n' + r.stderr).strip().splitlines()[-6:]
    return r.returncode, '\n'.join(tail)

def accepted_receipts():
    """从 .outbox 回执反查：哪些任务已写过 accepted 回执。"""
    done = set()
    for p in glob.glob(os.path.join(ROOT, '.outbox', '*_accepted.yaml')):
        with open(p, encoding='utf-8') as fh:
            m = re.search(r'^taskPath:\s*(.+)$', fh.read(), re.M)
        if m:
            done.add(m.group(1).strip())
    return done

def scan_tasks():
    _, tasks = scan(ROOT)
    keys = ('task_id','rel_path','project_rel','contract','batch','status',
            'packed','updated','product','species','request','methods','sessions',
            'site')   # v2 3.1：补 site（生产目录名/样本批次），供搜索与会话批次级关联
    out = []
    accepted = accepted_receipts()
    for t in tasks:
        # 后端兜底加固：PyYAML 会把纯数字合同号解析成 int，统一转 str 防前端 esc() 崩溃
        d = {k: str(t.get(k)) if t.get(k) is not None else None for k in keys}
        d['request'] = (d.get('request') or '').replace('\n',' ')[:70]
        d['receipt_accepted'] = (t.get('rel_path') or '') in accepted
        # P2（20261212_p2-snap-halt）：熔断红标——探测任务级 .executor_halted.json 存在性
        hlock = os.path.join(ROOT, t.get('rel_path') or '', '.ws_state',
                             '.executor_halted.json')
        if os.path.isfile(hlock):
            try:
                with open(hlock, encoding='utf-8') as _fh:
                    _hj = json.load(_fh)
                d['halted'], d['halted_reason'] = True, str(_hj.get('reason') or '')
            except Exception:
                d['halted'], d['halted_reason'] = True, ''
        else:
            d['halted'], d['halted_reason'] = False, ''
        out.append(d)
    return out

RANK_ORDER = {'stamped': 3, 'task_hit': 2, 'batch_hit': 1, 'legacy_map': 0}
NOISE_TASKS, NOISE_BATCHES, NOISE_MIN_HITS = 8, 6, 5   # v2 3.2：超级传播阈值

def build_sessions(tasks):
    """三路会话聚合 v2（3.2）：stamped > task_hit > batch_hit > legacy_map 字段级合并；
    记录扩散度（n_tasks/n_batches）与命中数，超级传播巡检会话标 is_noise；
    额外做批次级关联（会话未点名 task_id 但命中任务生产批次 site）；
    排序 = 烙印 > 非噪声 > 本任务命中数 > 涉及任务越少越专一 > 来源级别 > 日期。"""
    merged = {}   # tid -> {sid: entry}

    def _merge(tid, sid, date='', title='', host='codebuddy', match_type='legacy_map',
               hits=0, n_tasks=0, n_batches=0):
        if not tid or not sid:
            return
        cur = merged.setdefault(tid, {}).setdefault(sid, {
            'id': sid, 'date': '', 'title': '', 'host': host, 'match_type': match_type,
            'hits': 0, 'n_tasks': 0, 'n_batches': 0})
        cur['hits'] = max(cur['hits'], int(hits or 0))
        cur['n_tasks'] = max(cur['n_tasks'], int(n_tasks or 0))
        cur['n_batches'] = max(cur['n_batches'], int(n_batches or 0))
        if date and not cur['date']:
            cur['date'] = str(date)
        if title and not cur['title']:
            cur['title'] = str(title)
        if host:
            cur['host'] = str(host)
        if RANK_ORDER.get(match_type, 0) >= RANK_ORDER.get(cur['match_type'], 0):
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
                            _merge(tid, s.get('id'), s.get('date'), s.get('title'),
                                   'codebuddy', 'legacy_map')
        except Exception:
            pass

    # 2. 中优先级：session_index.json（task_hit）+ 批次级关联（batch_hit）
    site_tasks = {}   # 生产目录名/批次号 -> [task_id,...]
    for t in tasks:
        site = str(t.get('site') or '').strip()
        if site:
            site_tasks.setdefault(site, []).append(t.get('task_id'))
    try:
        import ws_session_index as wsi
        data = wsi.ensure(auto=True) or {}
        for e in (data.get('sessions') or {}).values():
            sid = e.get('id') or ''
            n_tasks = len(e.get('tasks') or {})
            n_batches = len(e.get('batches') or {})
            noisy = n_tasks >= NOISE_TASKS or n_batches >= NOISE_BATCHES
            for tid, hits in (e.get('tasks') or {}).items():
                _merge(tid, sid, e.get('date'), e.get('title'),
                       e.get('host') or 'codebuddy', 'task_hit',
                       hits=hits, n_tasks=n_tasks, n_batches=n_batches)
            # batch_hit：任务卡未被会话点名，但会话命中了任务的生产批次 site；
            # 非噪声会话直接关联，噪声会话须命中 ≥ NOISE_MIN_HITS 次才关联（v2 3.2 第 3 条）
            if sid:
                for b, bhits in (e.get('batches') or {}).items():
                    for tid in site_tasks.get(b, []):
                        if tid in (e.get('tasks') or {}):
                            continue   # 已有 task_hit，不降级覆盖
                        if not noisy or int(bhits or 0) >= NOISE_MIN_HITS:
                            _merge(tid, sid, e.get('date'), e.get('title'),
                                   e.get('host') or 'codebuddy', 'batch_hit',
                                   hits=bhits, n_tasks=n_tasks, n_batches=n_batches)
    except Exception:
        pass

    # 3. 最高优：.meta.yaml 精确烙印
    for t in tasks:
        tid = t.get('task_id') or ''
        for s in (t.get('sessions') or []):
            if isinstance(s, dict):
                _merge(tid, s.get('id'), s.get('date'), s.get('title'),
                       s.get('host') or 'codebuddy', 'stamped')

    # 4. 收尾：噪声标记（烙印永不标噪）+ 专注度排序
    out = {}
    for tid, ids in merged.items():
        lst = list(ids.values())
        for s in lst:
            s['is_noise'] = (s['match_type'] != 'stamped'
                             and (s['n_tasks'] >= NOISE_TASKS or s['n_batches'] >= NOISE_BATCHES))
        lst.sort(key=lambda s: (
            1 if s['match_type'] == 'stamped' else 0,
            0 if s['is_noise'] else 1,   # v2 3.2：非噪声在前（reverse=True 下 1 优先于 0）
            s['hits'],
            -s['n_tasks'],
            RANK_ORDER.get(s['match_type'], 0),
            s.get('date') or '',
        ), reverse=True)
        out[tid] = lst
    return out

def sessions_by_batch(keyword, limit=30):
    """v2 3.3：按批次号/关键词反查历史会话（含未建卡批次），专注度排序。
    匹配范围：session_index 条目的 batches 键（精确/子串）、title、sources 路径。"""
    kw = str(keyword or '').strip()
    if len(kw) < 2:
        return None
    kw_low = kw.lower()
    try:
        import ws_session_index as wsi
        data = wsi.ensure(auto=True) or {}
    except Exception:
        data = {'sessions': {}}
    out = []
    for e in (data.get('sessions') or {}).values():
        batches = e.get('batches') or {}
        n_tasks = len(e.get('tasks') or {})
        n_batches = len(batches)
        exact = int(batches.get(kw) or 0)
        sub = 0 if exact else sum(int(v or 0) for k, v in batches.items()
                                  if kw_low in str(k).lower())
        title_hit = kw_low in str(e.get('title') or '').lower()
        src_hit = any(kw_low in str(x).lower()
                      for x in (e.get('sources') or []) if isinstance(x, str))
        if not (exact or sub or title_hit or src_hit):
            continue
        out.append({'id': e.get('id') or '', 'title': str(e.get('title') or ''),
                    'date': str(e.get('date') or ''), 'host': e.get('host') or 'codebuddy',
                    'batch_hits': exact or sub, 'n_tasks': n_tasks, 'n_batches': n_batches,
                    'is_noise': n_tasks >= NOISE_TASKS or n_batches >= NOISE_BATCHES,
                    'tasks': sorted((e.get('tasks') or {}).keys())[:5]})
    out.sort(key=lambda s: (0 if s['is_noise'] else 1, s['batch_hits'],
                            -s['n_tasks'], s.get('date') or ''), reverse=True)
    return {'batch': kw, 'total': len(out), 'sessions': out[:limit]}

# ---------- 会话正本解析（供 /api/session/<id>） ----------

SID_RE = re.compile(r'^[a-zA-Z0-9_-]{8,128}$')   # ID 白名单：杜绝路径遍历
# BUG-V37-5.4：单会话扫描上限接配置 host.session_scan_max_mb（防 OOM；fail-open 64MB）
try:
    SESSION_SCAN_CAP = int(_wscfg.get('host.session_scan_max_mb', default=64) or 64) \
        * 1024 * 1024
except Exception:
    SESSION_SCAN_CAP = 64 * 1024 * 1024
SESSION_TURNS_CAP = 60                # 最多保留最近 60 轮有效对话
TURN_TEXT_MAX = 1200                  # 单轮文本截断
TOOL_ARGS_MAX = 160                   # 工具参数预览截断
TOOL_LIST_MAX = 8                     # 单轮最多记录的工具调用数
SCRIPT_EXT_RE = re.compile(r'/(?:[\w.\-]+/)+[\w.\-]+\.(?:R|py|sh|md)')   # 带目录段的脚本/文档绝对路径

def find_session_file(sid):
    """按 ID 定位会话正本 jsonl：先查 session_index.json，未命中再扫 ~/.codebuddy/projects/*/。
    sid 已过 SID_RE 白名单（不含 / 与 ..），无路径遍历风险。返回 (文件路径, 索引条目)。"""
    entry = None
    try:
        import ws_session_index as wsi
        entry = (wsi.ensure(auto=True) or {}).get('sessions', {}).get(sid)
        if entry and entry.get('file') and os.path.isfile(entry['file']):
            return entry['file'], entry
    except Exception:
        pass
    # BUG-V37-5.4：兜底扫描接配置 host.session_jsonl_globs（多 glob；末段 *.jsonl 换成 sid 定位）
    hits = []
    try:
        _globs = _wscfg.get('host.session_jsonl_globs', default=None) or \
            ['~/.codebuddy/projects/*/*.jsonl']
    except Exception:
        _globs = ['~/.codebuddy/projects/*/*.jsonl']
    for g in _globs:
        base = os.path.expanduser(g)
        if base.endswith('*.jsonl'):
            pat = os.path.join(os.path.dirname(base), sid + '.jsonl')
        else:
            pat = base
        hits.extend(p for p in glob.glob(pat) if p not in hits)
    return (hits[0], None) if hits else (None, None)

def _fmt_ts(ms):
    try:
        return datetime.datetime.fromtimestamp(int(ms) / 1000).strftime('%Y-%m-%d %H:%M')
    except Exception:
        return ''

def parse_session_jsonl(sid):
    """流式解析会话正本（B 层 typed 行），输出对话轮次与 resume_prompt。

    防御性约定：未知事件类型安全跳过；单行解析失败静默计数；扫描超 64MB 截断；
    只保留最近 60 轮 message（user/assistant）；工具参数与超长文本均截断预览。
    真实事件结构（2026-12-09 抽样 13MB 正本确认）：
      type=ai-title      → aiTitle 字段
      type=message       → 顶层 role(user/assistant) + content[{type: input_text|output_text, text}]
      type=function_call → name + arguments(JSON 字符串)
    返回 session dict 或 None（未找到）。"""
    fp, entry = find_session_file(sid)
    if not fp:
        return None
    turns = collections.deque(maxlen=SESSION_TURNS_CAP)
    pending_tools = []          # 已发生但尚未归属到 assistant 轮的工具调用
    title, cwd = '', ''
    total_turns, bytes_scanned, over_cap = 0, 0, False
    first_ts = last_ts = ''
    script_files = set()

    def flush_tools(turn):
        if pending_tools and turn.get('role') == 'assistant' and len(turn.get('tools', [])) < TOOL_LIST_MAX:
            turn.setdefault('tools', []).extend(pending_tools[:TOOL_LIST_MAX - len(turn['tools'])])
            del pending_tools[:]

    with open(fp, 'rb') as fh:
        for raw in fh:
            bytes_scanned += len(raw)
            if bytes_scanned > SESSION_SCAN_CAP:
                over_cap = True
                break
            if not raw.strip():
                continue
            try:
                ev = json.loads(raw)
            except Exception:
                continue
            if not isinstance(ev, dict):
                continue
            t = ev.get('type') or ''
            ts = _fmt_ts(ev.get('timestamp'))
            if ts:
                first_ts = first_ts or ts
                last_ts = ts
            if not cwd and ev.get('cwd'):
                cwd = str(ev['cwd'])
            if t == 'ai-title' and not title:
                title = str(ev.get('aiTitle') or '')
            elif t == 'message':
                role = ev.get('role') or ''
                if role not in ('user', 'assistant'):
                    continue
                texts = []
                c = ev.get('content')
                if isinstance(c, list):
                    for it in c:
                        if isinstance(it, dict) and it.get('type') in ('input_text', 'output_text', 'text'):
                            txt = str(it.get('text') or '').strip()
                            if role == 'user':
                                # 剥离系统注入噪声（system-reminder 块 + user_query 包裹标签），
                                # 避免规则上下文污染 resume_prompt 的"原需求"
                                txt = re.sub(r'<system-reminder[\s\S]*?</system-reminder>', '', txt)
                                txt = txt.replace('<user_query>', '').replace('</user_query>', '').strip()
                            if txt:
                                texts.append(txt)
                if not texts:
                    continue
                total_turns += 1
                turn = {'role': role, 'ts': ts, 'text': '\n'.join(texts)[:TURN_TEXT_MAX]}
                if role == 'assistant':
                    turn['tools'] = []
                turns.append(turn)
                if role == 'assistant':
                    flush_tools(turn)
                else:
                    flush_tools(turns[-2]) if len(turns) >= 2 and turns[-2]['role'] == 'assistant' else None
            elif t == 'function_call':
                name = str(ev.get('name') or '?')
                args = str(ev.get('arguments') or '')
                for m2 in SCRIPT_EXT_RE.findall(args):
                    if m2.count('/') >= 2:          # 去掉截断产生的无目录段伪路径
                        script_files.add(m2)
                preview = ('%s: %s' % (name, args[:TOOL_ARGS_MAX])) if args else name
                pending_tools.append(preview)
                del pending_tools[TOOL_LIST_MAX:]   # 缓冲上限防失控
            # function_call_result / reasoning / session-meta / file-history-snapshot
            # / context-usage / acp-terminal-state 等噪声事件：不消费（防御性跳过）

    # 收尾：悬空工具调用挂到最后一轮 assistant
    if pending_tools and turns and turns[-1]['role'] == 'assistant':
        flush_tools(turns[-1])

    drops = total_turns - len(turns)
    hit_batches = sorted((entry.get('batches') or {}).keys()) if entry else []
    hit_tasks = sorted((entry.get('tasks') or {}).keys()) if entry else []
    turns_list = list(turns)
    first_user = next((x for x in turns_list if x['role'] == 'user'), None)
    lines = ['【续接历史会话 %s】' % sid,
             '会话标题：%s' % (title or '(无标题)'),
             '日期：%s' % (first_ts or '(未知)')]
    if hit_batches:
        lines.append('命中批次：%s' % ', '.join(hit_batches[:5]))
    if hit_tasks:
        lines.append('命中任务卡：%s' % ', '.join(hit_tasks[:5]))
    if first_user:
        lines.append('原需求（%s轮会话的首轮提问节选）：%s'
                     % (total_turns, first_user['text'][:800]))
    if script_files:
        lines.append('涉及脚本/文档：' + '\n  '.join(sorted(script_files)[:10]))
    lines.append('最后 3 轮问答：')
    for x in turns_list[-3:]:
        lines.append('[%s] %s：%s' % (x['ts'], x['role'], x['text'][:400]))
    lines.append('请基于上述上下文继续进行以下新需求：')
    return {'id': sid, 'host': 'codebuddy', 'title': title or '(无标题)',
            'cwd': cwd, 'date': first_ts, 'file': fp,
            'total_turns': total_turns, 'truncated': bool(over_cap or drops > 0),
            'turns_dropped': drops, 'batches': hit_batches, 'tasks': hit_tasks,
            'scripts': sorted(script_files)[:20],
            'turns': turns_list, 'resume_prompt': '\n'.join(lines)}


def link_card_attachments(atts, tp):
    """BUG-07：按 HANDOFF 附件投递协议，把 attachments 软链进任务目录（input.<原名>）。
    返回 (linked, skipped)；目标存在性由调用方预先校验（fail-fast）。"""
    linked, skipped = [], []
    for a in atts or []:
        nm = os.path.basename(str(a.get('name') or ''))
        if not nm:
            continue
        dst = os.path.join(ROOT, tp, 'input.' + nm)
        if os.path.lexists(dst):
            skipped.append('input.' + nm)
            continue
        os.symlink(str(a.get('path')), dst)
        linked.append('input.' + nm)
    return linked, skipped

def list_cards():
    """收件箱对账：卡对应的任务已存在（任意状态）→ 自动归档到 .inbox/accepted/。

    归档的两种来源：看板 [受理]（即时归档）与 Agent 会话受理（靠本对账补归档）。
    """
    _, tasks = scan(ROOT)
    out, archived = [], []
    for p in sorted(glob.glob(os.path.join(INBOX,'*_dispatch.yaml')), reverse=True):
        c = parse_card(p); c['file'] = os.path.basename(p)
        tp = c.get('taskPath') or ''
        tdir = os.path.join(ROOT, tp) if tp else ''
        st = None
        if tp and os.path.isdir(tdir):
            mp = os.path.join(tdir, '.meta.yaml')
            if os.path.isfile(mp):
                with open(mp, encoding='utf-8') as fh:
                    m = re.search(r'^status:\s*(\S+)', fh.read(), re.M)
                st = m.group(1) if m else None
        c['task_status'] = st
        # 对账：卡无 taskPath 时按 slug 匹配已有任务（会话受理未归档的情况）
        if not st and c.get('slug') and c.get('batch'):
            # 双匹配：slug 相同 且 卡的批次出现在任务路径里（防同名 slug 的不同批次误归档）
            ms = sorted([t for t in tasks
                         if c['slug'] in (t['task_id'] or '')
                         and c['batch'] in (t['rel_path'] or '')],
                        key=lambda t: t.get('updated') or '', reverse=True)
            if ms:
                tp = ms[0]['rel_path']; st = ms[0]['status']
                c['taskPath'] = tp; c['task_status'] = st
        c['state'] = ('in-progress' if st in ('wip','done','delivered')
                      else 'created' if st == 'planned' else 'new')
        if c['state'] in ('created', 'in-progress'):
            os.makedirs(os.path.join(INBOX,'accepted'), exist_ok=True)
            dst = os.path.join(INBOX,'accepted', c['file'])
            if not os.path.exists(dst):
                os.replace(p, dst); archived.append(c['file'])
            continue   # 已受理的卡不再出现在待受理列表
        out.append(c)
    return out, archived

def overview(tasks, cards):
    st = {}
    for t in tasks: st[t['status']] = st.get(t['status'],0)+1
    new = [c for c in cards if c['state']=='new']
    return {'projects': len({t['project_rel'] for t in tasks if t['project_rel']}),
            'tasks': len(tasks), 'by_status': st,
            'pending_cards': len(new),
            'duplicates': [c['file'] for c in new
                           if sum(1 for x in new if x.get('batch')==c.get('batch')
                                  and x.get('slug')==c.get('slug')) > 1]}

def md2html(md):
    """极简 Markdown→HTML：标题/表格/代码块/列表/引用/粗体/行内码。"""
    import html as H
    def inline(t):
        t = H.escape(t)
        t = re.sub(r'`([^`]+)`', r'<code>\1</code>', t)
        t = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', t)
        return t
    out, i, lines = [], 0, md.split('\n')
    while i < len(lines):
        ln = lines[i]
        if ln.startswith('```'):
            i += 1; buf = []
            while i < len(lines) and not lines[i].startswith('```'):
                buf.append(lines[i]); i += 1
            i += 1
            out.append('<pre>' + H.escape('\n'.join(buf)) + '</pre>')
            continue
        m = re.match(r'^(#{1,4})\s+(.*)$', ln)
        if m:
            lv = len(m.group(1))
            out.append('<h%d>%s</h%d>' % (lv+1, inline(m.group(2)), lv+1)); i += 1; continue
        if ln.strip().startswith('|'):
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                if not re.match(r'^\s*\|?[\s:\-|]+\|?\s*$', lines[i]):
                    rows.append([c.strip() for c in lines[i].strip().strip('|').split('|')])
                i += 1
            out.append('<table>')
            for j, cells in enumerate(rows):
                tag = 'th' if j == 0 else 'td'
                out.append('<tr>' + ''.join('<%s>%s</%s>' % (tag, inline(c), tag) for c in cells) + '</tr>')
            out.append('</table>')
            continue
        if re.match(r'^\s*[-*]\s+', ln):
            items = []
            while i < len(lines) and re.match(r'^\s*[-*]\s+', lines[i]):
                items.append(re.sub(r'^\s*[-*]\s+', '', lines[i])); i += 1
            out.append('<ul>' + ''.join('<li>%s</li>' % inline(x) for x in items) + '</ul>')
            continue
        if ln.strip() == '---':
            out.append('<hr>'); i += 1; continue
        if ln.strip():
            out.append('<p>%s</p>' % inline(ln))
        i += 1
    return '\n'.join(out)

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        if self.command == 'POST':
            self.send_header('Cache-Control','no-store')   # P1-6.8：写响应禁缓存
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/api/health':
            # SB-02：轻量探活（零磁盘扫描/零子进程），插件 ServerManager 用它替代 /api/state 判活
            return self._json({'ok': True, 'port': PORT, 'pid': os.getpid(),
                               'time': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
        if path == '/api/state':
            tasks = scan_tasks(); cards, auto_archived = list_cards()
            ov = overview(tasks, cards); ov['auto_archived'] = auto_archived
            sessions = build_sessions(tasks)
            return self._json({'root': ROOT,  # UI 批次：前端拼任务绝对路径（点击复制）
                               'tasks':tasks,'cards':cards,'trash':self.trash_list(),
                               'overview':ov, 'sessions':sessions,
                               'server_time':datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
        if path == '/api/sessions/by-batch':
            # v2 3.3：未建卡批次直查（query: ?batch=SP20260810013）
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            r = sessions_by_batch((qs.get('batch') or [''])[0])
            if r is None:
                return self._json({'ok': False, 'error': {
                    'message': 'batch 参数缺失或过短（至少 2 个字符）', 'retriable': False,
                    'next_steps': ['输入完整批次号，如 SP20260810013']}}, 400)
            return self._json({'ok': True, **r})
        if path.startswith('/api/session/'):
            return self.api_session_detail(path[len('/api/session/'):])
        if path == '/api/help':
            hp = os.path.join(ROOT, '.ws/board/help.md')
            if os.path.isfile(hp):
                with open(hp, encoding='utf-8') as fh:
                    md = fh.read()
            else:
                md = '# 帮助文档缺失'
            return self._json({'html': md2html(md)})
        if path == '/api/report-preview':
            # FIX-P2-01：报告预览路由——优先 delivery/report.html，回落 results/report.html
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            task = self._resolve_task((qs.get('task') or [''])[0])
            if task is None:
                return self._json({'ok': False, 'error': '任务目录非法或不存在'}, 400)
            for sub in ('delivery', 'results'):
                cand = os.path.join(task, sub, 'report.html')
                if os.path.isfile(cand) and os.path.getsize(cand) > 0:
                    with open(cand, 'rb') as fh:
                        body = fh.read()
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(body)))
                    self.send_header('X-Report-View', sub + '/report.html')
                    self.end_headers()
                    self.wfile.write(body)
                    return
            return self._json({'ok': False, 'error': {
                'message': 'delivery/report.html 与 results/report.html 均不存在',
                'retriable': False,
                'next_steps': ['先由 bio-reporter 产出声明式清单并跑 ws_delivery_build.py']}}, 404)
        if path == '/api/report-status':
            # FIX-P2-01：前端按钮状态——报告视图存在性 + 大纲批准状态
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            task = self._resolve_task((qs.get('task') or [''])[0])
            if task is None:
                return self._json({'ok': False, 'error': '任务目录非法或不存在'}, 400)
            def _has(rel):
                fp = os.path.join(task, rel)
                return os.path.isfile(fp) and os.path.getsize(fp) > 0
            outline = os.path.join(task, 'delivery_outline.yaml')
            outline_approved = None
            if os.path.isfile(outline):
                try:
                    with open(outline, encoding='utf-8') as fh:
                        import yaml as _y
                        ol = _y.safe_load(fh) or {}
                    outline_approved = ol.get('approved') is True
                except Exception:
                    outline_approved = None
            return self._json({'ok': True,
                               'delivery_report': _has('delivery/report.html'),
                               'results_report': _has('results/report.html'),
                               'outline_exists': os.path.isfile(outline),
                               'outline_approved': outline_approved})
        if path == '/':
            self.path = '/.ws/board/index.html'
        return SimpleHTTPRequestHandler.do_GET(self)

    def do_POST(self):
        path = self.path.split('?')[0]
        table = {'/api/create':self.api_create,'/api/update':self.api_update,
                 '/api/delete':self.api_delete,'/api/accept':self.api_accept,
                 '/api/ignore':self.api_ignore,'/api/deliver':self.api_deliver,'/api/receipt':self.api_receipt,
                 '/api/trash/restore':self.api_trash_restore,
                 '/api/trash/purge':self.api_trash_purge,
                 '/api/unhalt':self.api_unhalt,
                 '/api/approve-outline':self.api_approve_outline,
                 '/api/session/bind':self.api_session_bind}
        fn = table.get(path)
        if not fn: return self._json({'ok':False,'error':'未知接口 '+path},404)
        try:
            n = int(self.headers.get('Content-Length',0))
            body = json.loads(self.rfile.read(n) or b'{}')
        except Exception:
            return self._json({'ok':False,'error':'请求体不是合法 JSON'},400)
        try:
            result = fn(body)
        except Exception as e:
            return self._json({'ok':False,'error':{'message':'服务器异常：%s' % e,
                               'retriable':True,
                               'next_steps':['稍后重试','查看 ' + BOARD_LOG]}}, 500)
        if isinstance(result, dict) and not result.get('ok'):
            err = result.get('error')
            if isinstance(err, str):
                err = {'message': err, 'retriable': False}
                result['error'] = err
            if isinstance(err, dict) and 'next_steps' not in err:
                common = {'/api/accept': ['确认卡内 site/source_dir 可用',
                          '手工受理：会话说「受理 <卡>」'],
                          '/api/deliver': ['检查 results/ 是否有产出',
                          '同名包已存在时用 -v2 重做目录'],
                          '/api/delete': ['仅 planned 可删；wip/done 请人工确认'],
                          '/api/update': ['检查字段名与取值（status 白名单）'],
                          '/api/create': ['检查批次号/生产目录/需求必填'],
                          '/api/trash/restore': ['原路径被占用则先移走占用者'],
                          '/api/trash/purge': ['输入 DELETE 确认才会执行']}
                err['retriable'] = err.get('retriable', path in ('/api/accept',))
                err['next_steps'] = common.get(path, ['查看 ' + BOARD_LOG])
        return self._json(result)

    EDITABLE = ('status','request','notes','species','sample_batch')
    STATUS = ('planned','wip','blocked','done','delivered')

    def _resolve_task(self, rel):
        """FIX-P2-01：任务相对路径安全解析——realpath 必须落在 ROOT 之下。"""
        root = os.path.realpath(ROOT)
        task = os.path.realpath(os.path.join(ROOT, str(rel or '')))
        if not task.startswith(root + os.sep) or not os.path.isdir(task):
            return None
        return task

    def api_approve_outline(self, b):
        """FIX-P2-01 / FIX-P1-06：看板直览批准 delivery_outline.yaml（Option A --by board）。
        状态机逻辑零重复：子进程调 ws_flow.py approve-outline，含 strict 契约判定
        与 flow.json await_outline_approve → report_draft 自动推进。"""
        rel = str(b.get('task') or '')
        task = self._resolve_task(rel)
        if task is None:
            return {'ok': False, 'error': '任务目录非法或不存在'}
        note = str(b.get('note') or '')[:200]
        cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                'ws_flow.py'), 'approve-outline', '--task-dir', task,
                '--by', 'board']
        if note:
            cmd += ['--note', note]
        try:
            proc = subprocess.run(cmd, text=True, capture_output=True, timeout=30)
        except Exception as e:
            return {'ok': False, 'error': 'ws_flow.py 调用失败: %s' % e}
        try:
            out = json.loads(proc.stdout or '{}')
        except Exception:
            out = {'ok': False, 'error': (proc.stderr or 'ws_flow 输出不可解析')[-300:]}
        if proc.returncode != 0 and out.get('ok') is not False:
            out = {'ok': False, 'error': (proc.stderr or proc.stdout or '未知失败')[-300:]}
        if out.get('ok'):
            try:
                with open(BOARD_LOG, 'a', encoding='utf-8') as fh:
                    fh.write('%s [approve-outline] task=%s by=board note=%s\n'
                             % (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                                rel, note))
            except Exception:
                pass
        return out

    def api_session_detail(self, sid):
        """GET /api/session/<id>：流式解析旧会话 → 对话轮次 + resume_prompt。
        统一错误结构 {ok,error:{message,retriable,next_steps}}；越界/非法 ID 400，未找到 404。"""
        sid = str(sid or '').strip().strip('/')
        if not SID_RE.match(sid):
            return self._json({'ok': False, 'error': {
                'message': '非法会话 ID（只允许字母数字-_，8-128 位）：' + sid[:64],
                'retriable': False,
                'next_steps': ['检查 Session ID 是否完整', '从看板会话列表复制完整 ID']}}, 400)
        try:
            sess = parse_session_jsonl(sid)
        except Exception as e:
            return self._json({'ok': False, 'error': {
                'message': '会话解析失败：%s' % e, 'retriable': False,
                'next_steps': ['查看 ' + BOARD_LOG]}}, 500)
        if sess is None:
            return self._json({'ok': False, 'error': {
                'message': '未找到会话正本：' + sid, 'retriable': False,
                'next_steps': ['确认会话产生于本服务器（~/.codebuddy/projects/）',
                               'python3 .ws/bin/ws_session_index.py --rescan 重建索引后重试']}}, 404)
        return self._json({'ok': True, 'session': sess})

    def api_session_bind(self, b):
        """POST /api/session/bind：把 Session ID 烙进任务卡 sessions 字段（手工补录/纠偏）。
        写操作统一走 ws_meta.stamp_session（flock+rev+原子落盘），不引入第二事实源。"""
        sid = str(b.get('session_id') or '').strip()
        if not SID_RE.match(sid):
            return {'ok': False, 'error': '非法会话 ID：' + sid[:64]}
        tp = self._resolve_task_dir(b.get('task'))
        if not tp:
            return {'ok': False, 'error': '任务不存在或路径越界：' + str(b.get('task'))}
        date = b.get('date') or None
        if date and not re.match(r'^\d{4}-\d{2}-\d{2}$', str(date)):
            date = None
        r = stamp_session(os.path.join(ROOT, tp), sid=sid, date=date)
        if not r.get('ok'):
            return {'ok': False, 'error': r.get('error') or r.get('reason') or '烙印失败'}
        return {'ok': True,
                'note': '会话已烙进任务卡' + ('（已存在，跳过）' if r.get('skipped') else ''),
                'task': tp, 'sessions': r.get('sessions') or []}


    def _resolve_task_dir(self, tp):
        """BUG-06：写接口任务目录统一解析——realpath 归一化 +
        projects/scratch 前缀白名单 + 必含元数据文件；返回归一化相对路径或 None。"""
        tp = str(tp or '').strip('/')
        if not tp:
            return None
        root = os.path.realpath(ROOT)
        real = os.path.realpath(os.path.join(root, tp))
        allowed = (os.path.join(root, 'projects') + os.sep,
                   os.path.join(root, 'scratch') + os.sep)
        if not real.startswith(allowed):
            return None
        if not os.path.isfile(os.path.join(real, '.meta.yaml')):
            return None
        return os.path.relpath(real, root)

    def api_update(self, b):
        """行内编辑：只允许白名单字段；改 META.yaml（唯一事实）后刷新索引。"""
        field = b.get('field'); value = str(b.get('value') or '').strip()
        if field not in self.EDITABLE:
            return {'ok':False,'error':'字段不可编辑：'+str(field)}
        tp = self._resolve_task_dir(b.get('task'))
        if not tp:
            return {'ok':False,'error':'任务不存在或路径越界：'+str(b.get('task'))}
        if field == 'status' and value not in self.STATUS:
            return {'ok':False,'error':'非法状态：'+value}
        if not value:
            return {'ok':False,'error':'值不能为空'}
        mp = os.path.join(ROOT, tp, '.meta.yaml')
        # BUG-05：委托 ws_meta.atomic_patch_meta（flock+rev+原子落盘），并同步刷新 updated
        r = atomic_patch_meta(mp, {field: value,
                                   'updated': datetime.date.today().isoformat()})
        if not r.get('ok'):
            return {'ok':False,'error':r.get('error') or 'META 更新失败','retriable':True}
        subprocess.run(['bash',ROOT+'/.ws/bin/ws_index.sh'], cwd=ROOT, capture_output=True)
        return {'ok':True,'note':'%s 已更新为 %s' % (field, value)}

    def api_delete(self, b):
        if b.get('confirm') != 'DELETE':
            return {'ok':False,'error':'安全确认失败：confirm 必须为 DELETE'}
        tp = self._resolve_task_dir(b.get('task'))
        if not tp:
            return {'ok':False,'error':'任务不存在或路径越界：'+str(b.get('task'))}
        tdir = os.path.join(ROOT, tp)
        mp = os.path.join(tdir,'.meta.yaml')
        with open(mp, encoding='utf-8') as fh:
            m = re.search(r'^status:\s*(\S+)', fh.read(), re.M)
        st = m.group(1) if m else '?'
        if st != 'planned':
            return {'ok':False,'error':'任务状态为 %s（已开工/已交付），不允许删除；'
                    '如需弃用请先人工确认' % st}
        os.makedirs(TRASH, exist_ok=True)
        dst = os.path.join(TRASH, datetime.datetime.now().strftime('%Y%m%d_%H%M%S_') + os.path.basename(tp))
        shutil.move(tdir, dst)
        with open(os.path.join(dst, '.origin'), 'w', encoding='utf-8') as fh:
            fh.write(tp)
        subprocess.run(['bash',ROOT+'/.ws/bin/ws_index.sh'], cwd=ROOT, capture_output=True)
        return {'ok':True,'note':'已移入回收站 %s（未真删）' % dst}

    def api_create(self, b):
        for k in ('batch','product'):
            if not b.get(k): return {'ok':False,'error':'缺少 %s' % k}
        if not b.get('site') and not b.get('source_dir'):
            return {'ok':False,'error':'site 与 source_dir 至少一个'}
        args = ['bash', ROOT+'/.ws/bin/ws_dispatch.sh','-b',b['batch'],'-p',b['product']]
        if b.get('site'): args += ['-s',b['site']]
        if b.get('source_dir'): args += ['-f',b['source_dir']]
        if b.get('request'): args += ['-r',b['request']]
        if b.get('slug'): args += ['-t',b['slug']]
        if b.get('date'): args += ['-d',b['date']]
        if b.get('contract'): args += ['-c',b['contract']]
        if b.get('notes'): args += ['-m',b['notes']]
        rc, out = run(args)
        if rc: return {'ok':False,'error':'发起失败','log':out}
        # 补可选字段 species / sample_batch 到新任务 META
        # 跨年任务按卡片 date 推导年份（BUG-18），无/非法时回退当年
        d = str(b.get('date') or '')
        year = d[:4] if re.match(r'^\d{4}', d) else datetime.date.today().year
        proj_rel = 'projects/%s/%s' % (year, b['batch'])
        created = None
        for tdir in sorted(glob.glob(os.path.join(ROOT,proj_rel,'*'+(b.get('slug') or '*'))),
                           key=os.path.getmtime)[-1:]:
            mp = os.path.join(tdir,'.meta.yaml')
            updates = {k: b[k] for k in ('species','sample_batch') if b.get(k)}
            if updates and os.path.isfile(mp):
                # OPT-02：回填统一走 atomic_patch_meta（flock+rev+原子落盘）
                atomic_patch_meta(mp, updates)
            created = tdir
        subprocess.run(['bash',ROOT+'/.ws/bin/ws_index.sh'], cwd=ROOT, capture_output=True)
        return {'ok':True,'taskPath':created.replace(ROOT+'/', '') if created else None,
                'note':'任务已创建并生成信息卡'}

    def api_accept(self, b):
        name = os.path.basename(b.get('card') or '')
        card = os.path.join(INBOX, name)
        if not name or not os.path.isfile(card):
            return {'ok':False,'error':'卡文件不存在：'+str(b.get('card'))}
        info = parse_card(card)
        if info.get('task_status') in ('wip','done','delivered'):
            return {'ok':False,'error':'对应任务已 %s，拒绝重复受理' % info['task_status']}
        # OPT-01：附件存在性校验前置——建项目/建任务之前 fail-fast，避免遗留孤儿目录
        atts = info.get('attachments') or []
        for a in atts:
            src = str(a.get('path') or '')
            if not src or not os.path.isfile(src):
                return {'ok':False,'error':'附件不存在或 path 为空：'+src}
        logs = []
        if not info.get('taskPath') or not os.path.isdir(os.path.join(ROOT, info['taskPath'])):
            for k in ('batch','product'):
                if not info.get(k): return {'ok':False,'error':'卡缺少 %s' % k}
            if not info.get('site') and not info.get('source_dir'):
                return {'ok':False,'error':'卡缺少 site/source_dir'}
            args = ['bash',ROOT+'/.ws/bin/ws_new_project.sh','-b',info['batch'],'-p',info['product']]
            if info.get('year'): args += ['-y',info['year']]
            if info.get('site'): args += ['-s',info['site']]
            if info.get('source_dir'): args += ['-f',info['source_dir']]
            if info.get('contract'): args += ['-c',info['contract']]
            rc,out = run(args); logs.append(out)
            if rc: return {'ok':False,'error':'建项目失败','log':logs}
            args = ['bash',ROOT+'/.ws/bin/ws_new_task.sh','-P','projects/%s/%s' % (info.get('year') or datetime.date.today().year, info['batch'])]
            if info.get('slug'): args += ['-t',info['slug']]
            if info.get('date'): args += ['-d',info['date']]
            args += ['-r', info.get('request') or '（卡内无需求原文，请人工补充）']
            rc,out = run(args); logs.append(out)
            if rc: return {'ok':False,'error':'建任务失败','log':logs}
        tp = info.get('taskPath') or ''
        if not tp:
            # 卡-only：按 建任务输出 定位刚创建的任务（项目目录下 slug 最新匹配）
            proj_rel = 'projects/%s/%s' % (info.get('year') or datetime.date.today().year, info['batch'])
            cand = sorted(glob.glob(os.path.join(ROOT, proj_rel, '*' + (info.get('slug') or ''))),
                          key=os.path.getmtime)
            if cand:
                tp = cand[-1].replace(ROOT + '/', '')
        rc,out = run(['bash',ROOT+'/.ws/bin/ws_receipt.sh','-T',tp,'-s','accepted','-m','看板受理'])
        logs.append(out)
        if rc or not tp:
            return {'ok':False,'error':'受理回执失败'+('（未定位到新任务）' if not tp else ''),'log':logs}
        linked, skipped = link_card_attachments(atts, tp)
        if linked or skipped:
            logs.append('【附件软链】已建 %d 个%s' % (len(linked),
                        ('；已存在跳过：%s' % ', '.join(skipped)) if skipped else ''))
        # 环境预核验（P0-1.2）：结果落盘任务目录，开工提示词直接引用
        try:
            sd = info.get('source_dir') or ''
            if not sd:
                pp = os.path.join(ROOT, os.path.dirname(tp), '.project.yaml')
                if os.path.isfile(pp):
                    with open(pp, encoding='utf-8') as fh:
                        mm = re.search(r'^source_dir:\s*(.+?)\s*(?:#.*)?$', fh.read(), re.M)
                    sd = mm.group(1).strip().strip(chr(39)).strip(chr(34)) if mm else ''
            env = {'source_dir': sd or None, 'source_dir_exists': bool(sd and os.path.isdir(sd))}
            for rel in ('sample.txt', 'group.txt', 'config.yaml'):
                fp = os.path.join(sd, rel) if sd else ''
                env[rel] = bool(fp and os.path.isfile(fp) and os.path.getsize(fp) > 0)
            if sd and env['source_dir_exists']:
                try:
                    env['top_entries'] = sorted(os.listdir(sd))[:12]
                except Exception:
                    env['top_entries'] = []
                # P1-06 深度探针：broken symlink / 0-byte 文件 / 上游指纹（记录不阻断）
                broken, zero = [], []
                for root, dirs, files in os.walk(sd):
                    for f in files:
                        fp = os.path.join(root, f)
                        if os.path.islink(fp) and not os.path.exists(fp):
                            broken.append(fp.replace(sd + '/', '', 1))
                        elif os.path.getsize(fp) == 0:
                            zero.append(fp.replace(sd + '/', '', 1))
                    if len(broken) > 20 or len(zero) > 20:
                        break
                env['broken_symlinks'] = len(broken)
                env['zero_byte_files'] = len(zero)
                if broken:
                    env['broken_examples'] = broken[:5]
                import hashlib as _h
                key = os.path.join(sd, 'sample.txt')
                if os.path.isfile(key):
                    with open(key, 'rb') as fh:
                        env['sample_txt_sha256_head64'] = _h.sha256(fh.read(65536)).hexdigest()[:64]
            import datetime as _dt
            env['checked_at'] = _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            # v3.6（N-02）：环境核验写入 .ws_state/（隐藏状态子目录），保持任务根整洁
            _st = os.path.join(ROOT, tp, '.ws_state')
            os.makedirs(_st, exist_ok=True)
            with open(os.path.join(_st, '.env_check.yaml'), 'w', encoding='utf-8') as fh:
                fh.write('# 环境预核验（受理时生成；开工提示词引用）\n')
                for k, v in env.items():
                    fh.write('%s: %s\n' % (k, v))
        except Exception:
            pass
        os.makedirs(os.path.join(INBOX,'accepted'), exist_ok=True)
        os.replace(card, os.path.join(INBOX,'accepted',name))
        return {'ok':True,'taskPath':tp,'note':'受理完成，已写回执与环境预核验','log':logs}

    def api_receipt(self, b):
        """总表 [受理]：对已建任务写 accepted 回执（接单确认，不改状态）。"""
        tp = self._resolve_task_dir(b.get('task'))
        if not tp:
            return {'ok': False, 'error': '任务不存在或路径越界：' + str(b.get('task'))}
        rc, out = run(['bash', ROOT + '/.ws/bin/ws_receipt.sh', '-T', tp,
                       '-s', 'accepted', '-m', '看板受理'])
        if rc:
            return {'ok': False, 'error': '回执写入失败', 'log': out}
        return {'ok': True, 'note': '受理回执已写（' + tp + '）'}

    def api_ignore(self, b):
        name = os.path.basename(b.get('card') or '')
        card = os.path.join(INBOX, name)
        if not name or not os.path.isfile(card):
            return {'ok':False,'error':'卡文件不存在'}
        os.makedirs(os.path.join(INBOX,'ignored'), exist_ok=True)
        os.replace(card, os.path.join(INBOX,'ignored',name))
        return {'ok':True,'note':'已忽略'}

    def trash_list(self):
        out = []
        for d in sorted(glob.glob(os.path.join(TRASH, '*')), reverse=True):
            if not os.path.isdir(d):
                continue
            of = os.path.join(d, '.origin')
            origin = ''
            if os.path.isfile(of):
                with open(of, encoding='utf-8') as fh:
                    origin = fh.read().strip()
            out.append({'name': os.path.basename(d), 'origin': origin})
        return out

    def api_trash_restore(self, b):
        name = os.path.basename(b.get('name') or '')
        src = os.path.join(TRASH, name)
        of = os.path.join(src, '.origin')
        if not name or not os.path.isdir(src) or not os.path.isfile(of):
            return {'ok': False, 'error': '回收站条目不存在或缺 .origin：' + name}
        with open(of, encoding='utf-8') as fh:
            origin = fh.read().strip()
        target = os.path.join(ROOT, origin)
        if os.path.exists(target):
            return {'ok': False, 'error': '原位置已被占用：' + origin}
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.move(src, target)
        os.remove(of)
        subprocess.run(['bash', ROOT + '/.ws/bin/ws_index.sh'], cwd=ROOT, capture_output=True)
        return {'ok': True, 'note': '已找回至 ' + origin}

    def api_trash_purge(self, b):
        name = os.path.basename(b.get('name') or '')
        src = os.path.join(TRASH, name)
        if not name or not os.path.isdir(src):
            return {'ok': False, 'error': '回收站条目不存在：' + name}
        if b.get('confirm') != 'DELETE':
            return {'ok': False, 'error': '彻底删除不可恢复，confirm 必须为 DELETE'}
        shutil.rmtree(src)
        return {'ok': True, 'note': '已彻底删除 ' + name}

    def api_unhalt(self, b):
        """POST /api/unhalt（P2）：人工一键解锁熔断任务。后端唯一动作 =
        ws_loop_guard.py reset --task-dir <卡>（同时清会话计数器）。
        该端点由浏览器人工点击触发（armConfirm 二次确认 + confirm=UNHALT 双保险）；
        Agent 会话不得调用本端点绕过物理熔断——熔断后的自锁闭环仍由人工决策解除。"""
        tp = self._resolve_task_dir(b.get('task'))
        if not tp:
            return {'ok': False, 'error': '任务不存在或路径越界：' + str(b.get('task'))}
        if b.get('confirm') != 'UNHALT':
            return {'ok': False, 'error': '解锁须二次确认（confirm 必须为 UNHALT）'}
        if not os.path.isfile(os.path.join(tp, '.ws_state', '.executor_halted.json')):
            return {'ok': False, 'error': '该任务没有任务级熔断锁，无需解锁'
                    '（会话级锁请用终端执行 ws_loop_guard.py reset）'}
        rc, out = run(['python3', ROOT + '/.ws/bin/ws_loop_guard.py',
                       'reset', '--task-dir', tp])
        if rc:
            return {'ok': False, 'error': 'reset 执行失败（rc=%s）' % rc, 'log': out or ''}
        return {'ok': True, 'note': '已解锁 ' + str(b.get('task')) +
                '（任务级熔断锁已清除，计数器已重置）'}

    def api_deliver(self, b):
        tp = self._resolve_task_dir(b.get('task'))
        if not tp:
            return {'ok':False,'error':'任务不存在或路径越界：'+str(b.get('task'))}
        logs = []
        rc,out = run(['bash',ROOT+'/.ws/bin/ws_pack.sh','-T',tp])
        logs.append('【打包阶段 rc=%s】\n%s' % (rc, out or '（无输出）'))
        if rc:
            return {'ok':False,'error':'打包失败（同名包已存在或无文件）','log':'\n\n'.join(logs)}
        rc,out = run(['bash',ROOT+'/.ws/bin/ws_receipt.sh','-T',tp,'-s','delivered','-m','看板交付'])
        logs.append('【回执阶段 rc=%s】\n%s' % (rc, out or '（无输出）'))
        if rc:
            return {'ok':False,'error':'打包成功但回执失败','log':'\n\n'.join(logs)}
        return {'ok':True,'note':'已打包并写交付回执','log':'\n\n'.join(logs)}

    def log_message(self, fmt, *args):
        sys.stderr.write('[board] %s\n' % (fmt % args))

class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True  # 借鉴 v5：快速重启时不再被端口 TIME_WAIT 卡住（看板打不开假死）

if __name__ == '__main__':
    os.chdir(ROOT)
    if '--self-test' in sys.argv:  # 借鉴 v5：一次性自检（状态聚合无误即退出，供部署后验证）
        tasks = scan_tasks()
        cards, archived = list_cards()  # 单次调用：本函数自带对账归档副作用，不可重复调用
        print(json.dumps({'ok': True, 'action': 'board.self_test',
                          'tasks': len(tasks), 'inbox_cards': len(cards),
                          'auto_archived': archived,
                          'overview': overview(tasks, cards)}, ensure_ascii=False))
        sys.exit(0)
    print('[ControlTower] http://%s:%d  (root=%s)' % (BIND, PORT, ROOT))
    ReusableThreadingHTTPServer((BIND, PORT), Handler).serve_forever()
