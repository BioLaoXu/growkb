#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PreCompact(manual|auto) Hook — 压缩前把活跃任务契约锚点落盘。

CodeBuddy 5.0 的 SessionStart 不支持 compact/clear 触发；防压缩失忆采用
「PreCompact 落盘快照 + UserPromptSubmit 检测时间戳单次重注入」两步接力：
① 本脚本：把最近 wip 任务的 ≤30 行契约摘要写入 <task>/.ws_state/contract_snapshot.md，
   并刷新时间戳 <task>/.ws_state/.last_compact；
② prompt_guard.py（UserPromptSubmit）：检测 .last_compact 新于 .last_injected 时
   通过 additionalContext 注入一次快照并刷新 .last_injected。

落盘即状态——快照存任务目录，不怕被压缩冲掉。fail-open。
"""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _ws_ctx import project_root, find_active_task, contract_summary_lines, snapshot_paths, emit, _cfg


def main():
    try:
        root = project_root()
        task_dir, _ = find_active_task(root)
        if task_dir:
            lines = contract_summary_lines(task_dir)
            if lines:
                snap, last_compact, _ = snapshot_paths(task_dir)
                with open(snap, 'w', encoding='utf-8') as fh:
                    fh.write('\n'.join(lines) + '\n')
                with open(last_compact, 'w') as fh:
                    fh.write(datetime.datetime.now().isoformat())
                # BUG-V37-5.5：debug 开关接配置 harness.debug_hooks（env KB_HOOK_DEBUG 仍最高优先）
                if os.environ.get('KB_HOOK_DEBUG') or _cfg('harness.debug_hooks', False):
                    sys.stderr.write('[precompact_snapshot] wrote %s\n' % snap)
    except Exception as e:
        sys.stderr.write('[precompact_snapshot] fail-open: %s\n' % e)
    emit({'continue': True})
    return 0


if __name__ == '__main__':
    sys.exit(main())
