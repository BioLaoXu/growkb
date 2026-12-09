#!/usr/bin/env python3
"""ws_session_find.py — 只读查询 CodeBuddy Agent 会话正本（~/.codebuddy/projects/*.jsonl）。

与 ws_session_map.py（扫 IDE history 展示层）互补：本脚本扫 Agent 事件正本层，
按 工作区 cwd / 会话 ID / 标题 / 正文关键词 反查会话，输出 id、标题、cwd、命中片段。

用法：
  python3 ws_session_find.py --list [--ws workspace]              # 列全部会话
  python3 ws_session_find.py --task <task_id> [--detail]          # 按任务 ID 查（正文匹配）
  python3 ws_session_find.py --id <会话ID片段>                    # 按会话 ID 查
  python3 ws_session_find.py --text <关键词> [--ws workspace]     # 正文关键词查
  python3 ws_session_find.py --batch <批次号>                     # 按批次号查（走索引，毫秒级）
  --limit N  每个会话最多输出 N 条命中片段（默认 3）

批次号查询委托给 ws_session_index.py（索引文件 .ws/session_index.json）；
索引不存在时会自动构建一次。
"""
import argparse, glob, json, os, subprocess, sys, time

HOME = os.path.expanduser('~')
ROOT_GLOB = os.path.join(HOME, '.codebuddy', 'projects', '*', '*.jsonl')
HIST_GLOB = os.path.join(HOME, '.local', 'share', 'CodeBuddyExtension', 'Data',
                         '*', 'CodeBuddyIDE', '*', 'history', '*', 'index.json')


def load_titles():
    """从 IDE history 元数据补标题（正本 ai-title 缺失时用）。"""
    titles = {}
    for p in glob.glob(HIST_GLOB):
        try:
            meta = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        for c in meta.get('conversations', []):
            if c.get('id') and c.get('name'):
                titles[c['id']] = c['name']
    return titles


def sessions():
    """逐文件流式解析，单文件只读一次。不做无界载入。"""
    for p in sorted(glob.glob(ROOT_GLOB)):
        sid = os.path.splitext(os.path.basename(p))[0]
        cwd = title = host = ''
        ts_first = None
        try:
            with open(p, encoding='utf-8', errors='ignore') as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    try:
                        d = json.loads(line)
                    except Exception:
                        continue
                    t = d.get('type')
                    # cwd 在多数事件的顶层（message/text/reasoning/ai-title…），
                    # session-meta 里反而没有；逐行兜底取第一个非空值
                    c = d.get('cwd')
                    if not cwd and isinstance(c, str) and c:
                        cwd = c
                    # 顶层 timestamp 为毫秒 epoch（嵌套的秒级 timestamp 取不到）
                    ts = d.get('timestamp')
                    if isinstance(ts, (int, float)) and ts > 0:
                        if ts < 1e12:          # 兼容秒级
                            ts *= 1000
                        if ts_first is None or ts < ts_first:
                            ts_first = ts
                    if t == 'session-meta':
                        meta = d.get('meta') or {}
                        host = meta.get('codebuddy.ai/hostKind') or host
                        for st in meta.get('codebuddy.ai/sessionTitle') or []:
                            if isinstance(st, dict) and st.get('aiTitle'):
                                title = st['aiTitle']
                    elif t == 'ai-title':
                        # 正本字段名是 aiTitle，不是 title
                        title = d.get('aiTitle') or d.get('title') or title
        except Exception:
            continue
        # 会话真实开始时间取自事件 timestamp；取不到才退回文件 mtime
        if ts_first:
            date = time.strftime('%Y-%m-%d', time.localtime(ts_first / 1000))
        else:
            date = time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(p)))
        yield {'id': sid, 'file': p, 'cwd': cwd, 'title': title,
               'host': host, 'date': date}


def hits_in(sess, needle, limit=3):
    """返回命中片段 [(type, snippet)]，流式逐行，命中够数即停。"""
    out = []
    with open(sess['file'], encoding='utf-8', errors='ignore') as fh:
        for line in fh:
            if needle in line:
                try:
                    t = json.loads(line).get('type', '?')
                except Exception:
                    t = '?'
                k = line.find(needle)
                out.append((t, line[max(0, k - 60):k + len(needle) + 60].replace('\n', ' ')))
                if len(out) >= limit:
                    break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--list', action='store_true', help='列出全部会话')
    ap.add_argument('--task', help='按任务 ID 查正文')
    ap.add_argument('--id', dest='sid', help='按会话 ID / 文件名片段查')
    ap.add_argument('--text', help='正文关键词（子串）查')
    ap.add_argument('--batch', help='按批次号查（走 ws_session_index.py 索引，毫秒级）')
    ap.add_argument('--no-auto', action='store_true',
                    help='配合 --batch：跳过索引过期检查，直接用现有索引')
    ap.add_argument('--ws', help='按 cwd 子串过滤（如 ATAC_V3）')
    ap.add_argument('--detail', action='store_true', help='显示命中正文片段')
    ap.add_argument('--limit', type=int, default=3, help='每会话命中片段上限（默认 3）')
    a = ap.parse_args()
    if a.batch:
        # 批次号查询走索引，避免全量重扫 jsonl；索引过期时自动增量刷新
        idx = os.path.join(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))), '.ws', 'bin', 'ws_session_index.py')
        cmd = [sys.executable, idx, '--batch', a.batch, '--limit', str(a.limit)]
        if a.no_auto:
            cmd.append('--no-auto')
        sys.exit(subprocess.call(cmd))
    titles = load_titles()
    need = a.task or a.text
    ss = [s for s in sessions()
          if (not a.ws or a.ws in s['cwd'])
          and (not a.sid or a.sid in s['id'])]
    n = 0
    for s in ss:
        s['title'] = s['title'] or titles.get(s['id'], '')
        if not need:
            print('%s  %-10s %-50s %s' % (s['id'], s['date'],
                  (s['title'] or '(无标题)')[:50], s['cwd']))
            n += 1
            continue
        h = hits_in(s, need, a.limit)
        if h:
            print('%s  %s  %s' % (s['id'], s['date'], s['title'] or '(无标题)'))
            print('  cwd:', s['cwd'])
            for t, snip in h:
                print('  [%s] ...%s...' % (t, snip[:160]))
            n += 1
    print('\n命中会话 %d / 总会话 %d' % (n, len(ss)))


if __name__ == '__main__':
    main()
