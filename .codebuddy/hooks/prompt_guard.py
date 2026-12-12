#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""UserPromptSubmit Hook — 合并单脚本（原 suggest_title.py + 压缩后契约重注入）。

① 压缩后单次重注入：仅当最近 wip 任务的 .last_compact 新于 .last_injected 时，
   通过 additionalContext 注入一次 contract_snapshot.md 内容并刷新 .last_injected
   ——平时零额外 token 开销，压缩后首轮自动恢复契约上下文；
② 保留原 suggest_title.py 的会话命名建议（每会话仅一次，$WS_TMP_ROOT 标记去重，默认 /data/tmp）。

stdout 必须保持纯 JSON；fail-open。
"""
import datetime
import glob
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _ws_ctx import project_root, find_active_task, snapshot_paths, emit, _cfg

ROOT = project_root()


def _mtime(p):
    try:
        return os.path.getmtime(p)
    except OSError:
        return 0.0


def _stamp(p):
    """标记文件的 ISO 时间戳；旧版无内容标记时返回 None（回退 mtime 比较）。"""
    try:
        return datetime.datetime.fromisoformat(open(p, encoding='utf-8').read().strip())
    except Exception:
        return None


def reinject_context():
    """压缩后首轮单次重注入；无快照 / 已注入 / 无活跃任务时返回 ''。"""
    task_dir, _ = find_active_task(ROOT)
    if not task_dir:
        return ''
    snap, last_compact, last_injected = snapshot_paths(task_dir)
    if not os.path.isfile(snap) or not os.path.isfile(last_compact):
        return ''
    # v3.7 修复（BUG-6.6）：优先比较文件内 ISO 时间戳，避免同秒/粗粒度 mtime 碰撞漏判
    c, i = _stamp(last_compact), _stamp(last_injected)
    if c is not None and i is not None:
        if c <= i:
            return ''
    elif _mtime(last_compact) <= _mtime(last_injected):
        return ''
    try:
        with open(last_injected, 'w') as fh:
            fh.write(datetime.datetime.now().isoformat())
        text = open(snap, encoding='utf-8').read().strip()
        return '[上下文压缩后契约重注入]\n' + text if text else ''
    except Exception:
        return ''


def contract_of(batch):
    for pj in glob.glob(os.path.join(ROOT, 'projects', '*', batch, '.project.yaml')):
        try:
            m = re.search(r'^contract:\s*(.+)$', open(pj, encoding='utf-8').read(), re.M)
            if m:
                return m.group(1).split('#')[0].strip().strip("'\"")
        except Exception:
            pass
    return batch


def title_suggestion(prompt, conv):
    """原 suggest_title.py 逻辑：从首条任务相关消息提取 批次/合同/日期 给命名建议。"""
    batch = date = None
    m = re.search(r'projects/\d{4}/([\w\-.]+?)/', prompt)
    if m:
        batch = m.group(1)
        dm = re.search(r'(\d{8})', prompt)
        if dm:
            date = dm.group(1)
    else:
        m2 = re.search(r'受理\s+([\w\-.]+)', prompt)
        if m2:
            batch = m2.group(1)
    if not batch:
        return ''
    # v3.7 Step2：tmp 根目录 env > config paths.tmp_root > /data/tmp（fail-open）
    tmp_root = os.environ.get('WS_TMP_ROOT') or _cfg('paths.tmp_root', '/data/tmp') or '/data/tmp'
    marker = os.path.join(tmp_root,
                          'ws-title-' + re.sub(r'[^\w-]', '', conv or prompt[:40]))
    if os.path.exists(marker):
        return ''
    try:
        # v3.7 修复（BUG-6.6）：自定义 WS_TMP_ROOT 目录不存在时先建，避免标记写失败
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        open(marker, 'w').write('1')
    except Exception:
        pass
    contract = contract_of(batch)
    date = date or datetime.date.today().strftime('%Y%m%d')
    name = ('%s_%s_%s' % (batch, contract, date)) if contract != batch \
        else ('%s_%s' % (batch, date))
    return '会话命名建议（历史记录中重命名时复制）：%s' % name


def fuse_on_user_prompt(conv):
    """Fuse v3（§6.3）：用户发言即恢复单轮预算——turn_calls 归零、软暂停解除；
    未硬锁时跨轮 trip_count 衰减。子进程调 ws_fuse CLI，fail-open（5s 超时）。"""
    try:
        script = os.path.join(ROOT, '.ws', 'bin', 'ws_fuse.py')
        if not os.path.isfile(script):
            return
        sid = re.sub(r'[^\w-]', '', str(conv or ''))
        cmd = [sys.executable, script, 'on-user-prompt']
        if sid:
            cmd += ['--session', sid]
        subprocess.run(cmd, input='', capture_output=True, timeout=5)
    except Exception:
        pass


def main():
    ctx_parts = []
    try:
        data = {}
        try:
            raw = sys.stdin.read()
            data = json.loads(raw) if raw.strip() else {}
        except Exception:
            data = {}
        prompt = data.get('prompt') or ''
        conv = (data.get('conversation_id') or data.get('sessionId')
                or data.get('session_id') or '')
        fuse_on_user_prompt(conv)
        r = reinject_context()
        if r:
            ctx_parts.append(r)
        t = title_suggestion(prompt, conv)
        if t:
            ctx_parts.append(t)
    except Exception as e:
        sys.stderr.write('[prompt_guard] fail-open: %s\n' % e)
    if ctx_parts:
        emit({'continue': True,
              'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit',
                                     'additionalContext': '\n\n'.join(ctx_parts)}})
    else:
        emit({'continue': True})
    return 0


if __name__ == '__main__':
    sys.exit(main())
