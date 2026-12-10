#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SessionStart(startup) Hook — 合并单脚本防并行竞态。

① 保留原 check_inbox.py 的收件箱哨兵（单行计数，不展开卡内容）；
② 新增：注入当前最近 wip 任务的 contract.yaml/plan.md 锚点摘要（≤30 行），
   标注 Authority: overrides stale chat history，防止开场规则漂移。

stdout 必须保持纯 JSON，调试信息走 stderr；fail-open。
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _ws_ctx import project_root, find_active_task, contract_summary_lines, emit


def main():
    try:
        root = project_root()
        inbox = os.path.join(root, '.inbox')
        pending = len(glob.glob(os.path.join(inbox, '*_dispatch.yaml')))
        wip = 0
        for pat in ('projects/*/*/*/.meta.yaml', 'scratch/*/*/.meta.yaml'):
            for mp in glob.glob(os.path.join(root, pat)):
                try:
                    if re.search(r'^status:\s*wip', open(mp, encoding='utf-8').read(), re.M):
                        wip += 1
                except Exception:
                    pass

        if os.environ.get('KB_HOOK_DEBUG'):
            sys.stderr.write('[session_context] project=%s pending=%d wip=%d\n'
                             % (root, pending, wip))

        # P1-02 单行计数哨兵：只报数，不展开卡内容（保留原 check_inbox 语义）
        ctx = ('$$ Workspace Sentinel $$  Inbox pending: %d | Active WIP: %d —— '
               '如需接单请说「查看收件箱」或「受理 <卡文件名>」；'
               '与本任务无关的会话禁止主动展开收件箱详情。' % (pending, wip))

        # v3.6：活跃任务契约摘要（无 wip 或无 contract.yaml 时不追加，保持零噪声）
        task_dir, _ = find_active_task(root)
        if task_dir:
            lines = contract_summary_lines(task_dir)
            if lines:
                ctx += '\n' + '\n'.join(lines)

        emit({'continue': True,
              'hookSpecificOutput': {'hookEventName': 'SessionStart',
                                     'additionalContext': ctx}})
    except Exception as e:
        sys.stderr.write('[session_context] fail-open: %s\n' % e)
        emit({'continue': True})
    return 0


if __name__ == '__main__':
    sys.exit(main())
