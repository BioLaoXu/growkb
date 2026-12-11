#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SessionStart(startup) Hook — 合并单脚本防并行竞态。

① 保留原 check_inbox.py 的收件箱哨兵（单行计数，不展开卡内容）；
② 新增：注入当前最近 wip 任务的 contract.yaml/plan.md 锚点摘要（≤30 行），
   标注 Authority: overrides stale chat history，防止开场规则漂移。

stdout 必须保持纯 JSON，调试信息走 stderr；fail-open。
"""
import datetime
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _ws_ctx import project_root, find_active_task, contract_summary_lines, emit, _cfg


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

        # BUG-V37-5.5：debug 开关接配置 harness.debug_hooks（env KB_HOOK_DEBUG 仍最高优先）
        if os.environ.get('KB_HOOK_DEBUG') or _cfg('harness.debug_hooks', False):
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

        # v3.7：候选模型巡检提醒（>7 天未巡检或存在 missing 模型时一行提示；fail-open 零噪声）
        try:
            ms_path = os.path.join(root, '.codebuddy', 'agents.model_state.json')
            ms = json.load(open(ms_path, encoding='utf-8')) if os.path.isfile(ms_path) else None
            if isinstance(ms, dict):
                chk = ms.get('model_check') or {}
                missing = [m for m in (chk.get('missing') or []) if str(m).strip()]
                stale_txt = ''
                checked_at = chk.get('checked_at')
                # BUG-V37-5.5：过期阈值接配置 harness.model_check_stale_days
                stale_days = int(_cfg('harness.model_check_stale_days', 7) or 7)
                if checked_at:
                    age = (datetime.datetime.now()
                           - datetime.datetime.fromisoformat(str(checked_at))).days
                    if age > stale_days:
                        stale_txt = '候选模型巡检已 %d 天未更新(阈值 %d 天)' % (age, stale_days)
                else:
                    stale_txt = '候选模型尚未巡检'
                if missing:
                    stale_txt = (stale_txt + '；' if stale_txt else '') \
                        + '存在不可用模型待人工重配: %s' % ', '.join(missing)
                if stale_txt:
                    ctx += ('\n$$ Model Check $$ ' + stale_txt
                            + ' —— 建议主控用 ListModels 做差集巡检后 '
                              'ws_agents_sync.py --record-check 落盘。')
        except Exception:
            pass

        # EAL Step5.4：待审积压非零即显、双零静默（记忆 .staging 积压 + promote_ready 配方）
        try:
            n_stg = len(glob.glob(os.path.join(root, '.kb', 'memory', '.staging', '*.yaml')))
            n_ready = 0
            ledger_p = os.path.join(root, '.kb', '.eal_usage.json')
            if os.path.isfile(ledger_p):
                led = json.load(open(ledger_p, encoding='utf-8'))
                if isinstance(led, dict):
                    n_ready = sum(1 for v in (led.get('recipes') or {}).values()
                                  if isinstance(v, dict) and v.get('status') == 'promote_ready')
            if n_stg > 0 or n_ready > 0:
                ctx += ('\n$$ EAL Status $$ Memory staging: %d | EAL promote-ready: %d —— '
                        '待审记忆用 ws_memory.py promote/audit 处理；'
                        'promote-ready 配方达 3 次复用可 ws_learn.py promote-skill 升华。'
                        % (n_stg, n_ready))
        except Exception:
            pass

        emit({'continue': True,
              'hookSpecificOutput': {'hookEventName': 'SessionStart',
                                     'additionalContext': ctx}})
    except Exception as e:
        sys.stderr.write('[session_context] fail-open: %s\n' % e)
        emit({'continue': True})
    return 0


if __name__ == '__main__':
    sys.exit(main())
