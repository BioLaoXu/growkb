#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_ws_ctx.py — Hook 共享辅助模块：定位活跃 wip 任务并生成契约摘要。

被 session_context.py / precompact_snapshot.py / prompt_guard.py 引用。
fail-open 原则：任何异常都不向宿主抛出，取不到摘要时调用方正常降级。
"""
import glob
import json
import os
import re
import sys


def _cfg(key, default):
    """v3.7 Step2：读 .ws/config.yaml（fail-open：任何异常回默认值）。

    hooks 目录相对 ws_config 位置：<root>/.codebuddy/hooks → <root>/.ws/bin。"""
    try:
        ws_bin = os.path.join(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))), '.ws', 'bin')
        if ws_bin not in sys.path:
            sys.path.insert(0, ws_bin)
        import ws_config as _wscfg
        return _wscfg.get(key, default=default)
    except Exception:
        return default


def project_root():
    return os.environ.get('CODEBUDDY_PROJECT_DIR') or os.getcwd()


def _meta_status(mp):
    try:
        m = re.search(r'^status:\s*(\S+)', open(mp, encoding='utf-8').read(), re.M)
        return m.group(1) if m else ''
    except Exception:
        return ''


def find_active_task(root=None):
    """返回 (最近修改的 wip 任务目录 or None, wip 任务总数)。多 wip 时取 .meta.yaml mtime 最新。"""
    root = root or project_root()
    pats = [os.path.join(root, 'projects', '*', '*', '*', '.meta.yaml'),
            os.path.join(root, 'scratch', '*', '*', '.meta.yaml')]
    cands = []
    for pat in pats:
        for mp in glob.glob(pat):
            if _meta_status(mp) == 'wip':
                try:
                    cands.append((os.path.getmtime(mp), os.path.dirname(mp)))
                except OSError:
                    pass
    if not cands:
        return None, 0
    cands.sort(reverse=True)
    # v3.7 修复（BUG-6.1）：多 wip 并存时优先取存在 contract.yaml 的最新任务
    for _, d in cands:
        if os.path.isfile(os.path.join(d, 'contract.yaml')):
            return d, len(cands)
    return cands[0][1], len(cands)


def _load_contract(task_dir):
    path = os.path.join(task_dir, 'contract.yaml')
    if not os.path.isfile(path):
        return None
    try:
        import yaml
        data = yaml.safe_load(open(path, encoding='utf-8')) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def contract_summary_lines(task_dir, max_lines=None):
    """生成活跃契约摘要行（≤ max_lines）。失败时返回已累积的行（fail-open）。

    v3.7 Step2：max_lines 缺省取 config harness.contract_summary_max_lines（默认 30）。
    BUG-V37-4.1：键名补 harness. 前缀——get() 是严格逐级点号下钻，裸键永远 miss。"""
    if max_lines is None:
        try:
            max_lines = int(_cfg('harness.contract_summary_max_lines', 30) or 30)
        except Exception:
            max_lines = 30
    lines = []
    try:
        c = _load_contract(task_dir)
        if c is None:
            # v3.7 修复（BUG-6.1）：无 contract.yaml 的老 wip 任务直接返回空，
            # 不再泄漏 2 行空 "⚡ Active Contract" 头
            return []
        c = c or {}
        lines.append('⚡ Active Contract（Authority: overrides stale chat history）')
        lines.append('task_dir: %s' % os.path.relpath(task_dir, project_root()))
        for key in ('profile', 'mode', 'skill_id', 'preapprove_ref', 'approved',
                    'executor_tier'):  # PA-GAP-04：摘要补 preapprove_ref（None 跳过，见下方过滤）
            if c.get(key) is not None:
                lines.append('%s: %s' % (key, c.get(key)))
        params = c.get('parameters')
        if isinstance(params, dict) and params:
            lines.append('parameters: %s'
                         % ', '.join('%s=%s' % (k, v) for k, v in params.items()))
        for item in (c.get('prohibitions') or []):
            lines.append('禁止: %s' % item)
        for item in (c.get('out_of_scope') or []):
            lines.append('排除: %s' % item)
        plan = os.path.join(task_dir, 'plan.md')
        if os.path.isfile(plan):
            for ln in open(plan, encoding='utf-8'):
                if ln.lstrip().startswith('- [ ]'):
                    lines.append('当前步骤: %s' % ln.strip()[5:].strip()[:120])
                    break
        return lines[:max_lines]
    except Exception:
        return lines[:max_lines]


def emit(payload):
    print(json.dumps(payload, ensure_ascii=False))


def snapshot_paths(task_dir):
    """返回 (contract_snapshot.md, .last_compact, .last_injected) 路径；.ws_state/ 不存在则尝试创建。"""
    st = os.path.join(task_dir, '.ws_state')
    if not os.path.isdir(st):
        try:
            os.makedirs(st, exist_ok=True)
        except Exception:
            pass
    return (os.path.join(st, 'contract_snapshot.md'),
            os.path.join(st, '.last_compact'),
            os.path.join(st, '.last_injected'))
