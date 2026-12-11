#!/usr/bin/env python3
"""ws_session_map.py — 扫描 CodeBuddy IDE 历史会话档案，建立 任务 ↔ 会话 映射。

数据源（只读）：
  ~/.local/share/CodeBuddyExtension/Data/<profile>/CodeBuddyIDE/<profile>/history/<ws哈希>/<会话ID>/
    ├── index.json   # {"conversations":[{id,name,createdAt,lastMessageAt}]}
    └── messages/*.json  # 逐条消息，正文含出现过的任务路径

任务识别：正则提取消息原文中的
  /data/Agent/xufa/workspace/projects/<年>/<批次>/<YYYYMMDD>_<slug>
  /data/Agent/xufa/workspace/scratch/<YYYYMM>/<YYYYMMDD>_<slug>
task_id = 目录名（与看板 .meta.yaml 的 task_id 一致）。

用法：
  python3 ws_session_map.py            # 增量：缓存比最新消息旧才重扫
  python3 ws_session_map.py --rescan   # 强制全量重扫
  python3 ws_session_map.py --task <task_id> [--detail]   # 查某任务的会话

输出缓存：.ws/session_map.json  {task_id: [{id,title,date,n_hits}]}（按 n_hits 降序）
"""
import argparse, glob, json, os, re, sys, time

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE = os.path.join(WS_ROOT, '.ws', 'session_map.json')
# v3.7 Step2：IDE 历史根接配置（host.ide_history_globs；BUG-V37-4.3：列表化全量生效）
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ws_config as _wscfg
    _hist_globs = _wscfg.get('host.ide_history_globs', default=None) or \
        ['~/.local/share/CodeBuddyExtension/Data/*/CodeBuddyIDE/*/history/*']
    HIST_GLOBS = [os.path.expanduser(g) for g in _hist_globs]
except Exception:
    HIST_GLOBS = [os.path.expanduser(
        '~/.local/share/CodeBuddyExtension/Data/*/CodeBuddyIDE/*/history/*')]
HIST_GLOB = HIST_GLOBS[0]   # 兼容别名


def iter_hist_dirs():
    """枚举全部历史根目录（多 glob 全量生效，去重排序）。"""
    out, seen = [], set()
    for g in HIST_GLOBS:
        for d in sorted(glob.glob(g)):
            if d not in seen:
                seen.add(d)
                out.append(d)
    return out
WS_PREFIX = os.path.realpath(WS_ROOT)
TASK_RE = re.compile(
    re.escape(WS_PREFIX) +
    r'/(?:projects/20\d{2}/[^/"\s\\]+|scratch/20\d{4})/([0-9]{8}_[a-z0-9.\-]+)')
# 兜底：会话里只提了裸任务 ID（如反引号里的 `20261110_xxx`）而非完整路径
BARE_RE = re.compile(r'(?<![0-9A-Za-z_-])(20\d{6}_[a-z0-9]+(?:[-.][a-z0-9]{2,})*)(?![0-9A-Za-z_-])')

def convs():
    """枚举全部 (ws_dir, conv_id, title, date)。

    结构：history/<ws哈希>/index.json 列会话元数据；
          history/<ws哈希>/<会话ID>/messages/*.json 为消息体。
    """
    out = []
    for ws in iter_hist_dirs():   # BUG-V37-4.3：多 glob 全量生效
        idx = os.path.join(ws, 'index.json')
        if not os.path.isfile(idx):
            continue
        try:
            meta = json.load(open(idx, encoding='utf-8'))
        except Exception:
            continue
        cur = meta.get('current')
        seen = set()
        for c in meta.get('conversations', []):
            cid = c.get('id') or ''
            if not cid: continue
            seen.add(cid)
            out.append((ws, cid, c.get('name') or '',
                        (c.get('lastMessageAt') or c.get('createdAt') or '')[:10]))
        if cur and cur not in seen:
            out.append((ws, cur, '', ''))
    return out

def scan_conv(ws, cid):
    """返回 {task_id: n_hits}；只扫文本，单文件全读（消息文件平均 ~17KB）。"""
    hits = {}
    for mf in glob.glob(os.path.join(ws, cid, 'messages', '*.json')):
        try:
            txt = open(mf, encoding='utf-8', errors='ignore').read()
        except Exception:
            continue
        for m in TASK_RE.finditer(txt):
            hits[m.group(1)] = hits.get(m.group(1), 0) + 10  # 全路径命中权重更高
        for m in BARE_RE.finditer(txt):
            hits[m.group(1)] = hits.get(m.group(1), 0) + 1
    return hits

def build(rescan=False):
    t0 = time.time()
    if not rescan and os.path.isfile(CACHE):
        newest = 0
        for ws in iter_hist_dirs():   # BUG-V37-4.3：多 glob 全量生效
            for mf in glob.glob(os.path.join(ws, '*', 'messages', '*.json')):
                st = os.path.getmtime(mf)
                if st > newest: newest = st
        if newest and newest < os.path.getmtime(CACHE):
            print('[session_map] 缓存仍为最新，跳过（--rescan 强制）')
            return json.load(open(CACHE, encoding='utf-8'))
    mapping = {}
    n_conv = n_msg = 0
    for ws, cid, title, date in convs():
        if not cid: continue
        if not os.path.isdir(os.path.join(ws, cid, 'messages')):
            continue
        n_conv += 1
        for task_id, n in scan_conv(ws, cid).items():
            mapping.setdefault(task_id, []).append(
                {'id': cid, 'title': title, 'date': date or '?', 'n': n})
    for lst in mapping.values():
        lst.sort(key=lambda x: -x['n'])
    n_msg = sum(len(glob.glob(os.path.join(w, i, 'messages', '*.json')))
                for w, i, *_ in convs() if i)
    json.dump(mapping, open(CACHE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('[session_map] 会话 %d 个，命中任务 %d 个，用时 %.1fs → %s'
          % (n_conv, len(mapping), time.time() - t0, CACHE))
    return mapping

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rescan', action='store_true', help='忽略缓存强制全量重扫')
    ap.add_argument('--task', help='只查看某任务的会话列表')
    ap.add_argument('--detail', action='store_true', help='配合 --task 显示命中次数')
    a = ap.parse_args()
    mapping = build(a.rescan)
    if a.task:
        lst = mapping.get(a.task, [])
        if not lst:
            print('未找到 %s 的历史会话' % a.task); return
        for s in lst:
            print('%s  %s  conv=%s%s' % (s['date'], (s['title'] or '(无标题)')[:50],
                                         s['id'], '  hits=%d' % s['n'] if a.detail else ''))
    else:
        for t in sorted(mapping):
            print('%-46s %d 个会话' % (t, len(mapping[t])))

if __name__ == '__main__':
    main()
