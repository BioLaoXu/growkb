#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_hooks_dispatch.py — chain the sealed guard and naming guard for CodeBuddy hooks.

The sealed kernel file ws_guard_hook.py is never modified; this dispatcher only
runs it as a subprocess and then applies ws_naming_guard.py on write/edit paths.

v3（Fuse v3，熔断备忘 §6 权威规格，任务卡 20261212_fuse-v3-st1 实施）：
- 步数预算接入 ws_fuse 单一状态文件（ws_fuse_<sid>.json，flock）：
  · 单轮预算 turn_calls：>=turn_warn 经 additionalContext 温和提醒；
    >=turn_max 触发 Turn Pause（exit 2 软暂停，不写任何硬锁、不计连撞）；
    用户下轮发言由 prompt_guard.py 自动恢复；
  · 跨轮 session_calls 仅软提醒 /compact，永不硬锁；
  · 旧 executor_max_tool_calls 不再作为硬锁主键；
- 连撞计数（consec_blocks）接入 ws_fuse：>=3 升 Level 2 Hard Halt
  （reason_type=pretool_wall），任务级 .executor_halted.json 双落盘 + 幂等事件；
- 物理熔断锁检查：任务级 <task>/.ws_state/.executor_halted.json +
  会话级 ws_executor_halted_<sid>.json（兼容旧锁）+ ws_fuse hard_halted 状态。
- 会话 id：宿主传入 > CODEBUDDY_SESSION_ID > pid_<ppid()>（不再共用 anonymous）。
- 解锁：python3 ws_loop_guard.py reset --task-dir <任务目录>。
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

BIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN_DIR))

import ws_fuse  # noqa: E402

TOOL_NAME_ALIASES = {
    "Write": "write_to_file",
    "Edit": "replace_in_file",
    "Bash": "execute_bash",
    "execute_command": "execute_bash",   # v3.7（BUG-4）：IDE 风格 Bash 别名补漏
    "write_to_file": "write_to_file",
    "replace_in_file": "replace_in_file",
}

TURN_PAUSE_PAYLOAD = {
    "ok": False,
    "decision": "block",
    "reason": "turn_paused",
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "block",
        "permissionDecisionReason": ws_fuse.TURN_PAUSE_MSG,
    },
}

HALT_BLOCK_PAYLOAD = {
    "ok": False,
    "decision": "block",
    "reason": "executor_halted",
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "block",
        "permissionDecisionReason": (
            "🛑 执行已被物理熔断（Level 2，.executor_halted.json 已落盘）。"
            "仅主控升档（bio-executor-pro 接管）或人工确认后执行"
            "「python3 .ws/bin/ws_loop_guard.py reset --task-dir <任务目录>」解锁。"
        ),
    },
}


def _session_id(stdin_obj):
    return ws_fuse.session_id(stdin_obj or {})


def _infer_task_dir(text):
    return ws_fuse.infer_task_dir(text)


def _infer_task_dir_ex(text):
    """R-17 provenance：返回 (task_dir, src)，src∈path|fallback|""。"""
    return ws_fuse.infer_task_dir_ex(text)


def _check_halt(sid, tool_input):
    """防线 1：见物理熔断锁即 block。任务级锁由工具输入路径推断任务目录；
    会话级兼容旧命名锁；另查 ws_fuse hard_halted 状态。
    R-17 事故单（2026-12-13 实录）：硬锁后连 reset 都被本防线拦截 → 永续自锁闭环，
    且连续被拦会触发 pretool_wall 二次硬锁，Agent 侧永远无法自救。
    修复：唯一豁免=合法自助解锁入口 ws_loop_guard.py reset（强度不减）。"""
    try:
        cmd = ""
        if isinstance(tool_input, dict):
            cmd = str(tool_input.get("command") or tool_input.get("cmd") or "")
        elif isinstance(tool_input, str):
            cmd = tool_input
        if re.search(r"ws_loop_guard\.py\s+reset\b", cmd or ""):
            return False
    except Exception:
        pass
    task_dir = _infer_task_dir(tool_input)
    if task_dir:
        tlock = os.path.join(task_dir, ".ws_state", ".executor_halted.json")
        if os.path.isfile(tlock):
            sys.stderr.write("[ws_hooks_dispatch] halt lock hit: %s\n" % tlock)
            return True
    if os.path.isfile(os.path.join(str(ws_fuse.WS_TMP_ROOT),
                                   "ws_executor_halted_%s.json" % sid)):
        sys.stderr.write("[ws_hooks_dispatch] session halt lock hit for %s\n" % sid)
        return True
    st = ws_fuse.read_state(sid)
    if st and st.get("hard_halted"):
        sys.stderr.write("[ws_hooks_dispatch] ws_fuse hard_halted for %s\n" % sid)
        return True
    return False


def _consec_block_bump(sid, tool_input):
    """防线 4：PreToolUse 连续被守卫拦截计数；达阈值自动 Hard Halt（pretool_wall）。
    R-17 provenance：fallback 推断任务不写任务级硬锁（只留会话级锁 + loop_events）。"""
    task_dir, task_src = _infer_task_dir_ex(tool_input)
    return ws_fuse.block_bump(sid, task_dir, task_src) == "halt"


def _consec_block_reset(sid):
    ws_fuse.block_reset(sid)


def _load_payload(text):
    if not text:
        return {}
    try:
        obj = json.loads(text.strip())
    except (TypeError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _run(script, args, stdin_text=""):
    proc = subprocess.run(
        [sys.executable, str(BIN_DIR / script), *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    return proc.returncode, proc.stdout, _load_payload(proc.stdout)


def _blocked(returncode, payload):
    return returncode != 0 or payload.get("ok") is False or payload.get("decision") == "block"


def _emit(payload, returncode):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return returncode if returncode else 2


def _allow(hints):
    payload = {"ok": True, "decision": "allow"}
    hints = [h for h in hints if h]
    if hints:
        payload["hookSpecificOutput"] = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "additionalContext": " | ".join(hints),
        }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Dispatch workspace CodeBuddy hooks in order")
    sub = parser.add_subparsers(dest="hook", required=True)

    p_ss = sub.add_parser("session-start")
    p_ss.add_argument("--ws-root", required=True)

    p_pre = sub.add_parser("pre-tool-use")
    p_pre.add_argument("--tool-name", default="")
    p_pre.add_argument("--tool-input", default="{}")

    args = parser.parse_args()

    if args.hook == "session-start":
        rc, out, payload = _run("ws_guard_hook.py", ["session-start", "--ws-root", args.ws_root])
        if out:
            sys.stdout.write(out)
        return rc

    raw = ""
    if not args.tool_name or args.tool_input == "{}":
        raw = sys.stdin.read()
    stdin_obj = _load_payload(raw)
    tool_name = args.tool_name or str(
        stdin_obj.get("tool_name") or stdin_obj.get("toolName") or "")
    tool_input = args.tool_input
    if tool_input == "{}":
        for key in ("tool_input", "toolInput"):
            if stdin_obj.get(key) is not None:
                val = stdin_obj[key]
                tool_input = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
                break

    canonical_tool = TOOL_NAME_ALIASES.get(tool_name, tool_name)
    sid = _session_id(stdin_obj)

    # v3 防线 1：物理熔断锁先行——见锁即 exit 2 强制逼停
    if _check_halt(sid, tool_input):
        return _emit(HALT_BLOCK_PAYLOAD, 2)

    # v3 Track 1：单轮预算（Turn Pause 软暂停不写硬锁、不计连撞；永不物理熔断）
    hints = []
    try:
        action, hint = ws_fuse.turn_bump(sid)
        if hint:
            hints.append(hint)
        if action == "pause":
            return _emit(TURN_PAUSE_PAYLOAD, 2)
        if action == "warn":
            sys.stderr.write("[ws_hooks_dispatch] %s\n" % hint)
    except Exception as exc:                              # noqa: BLE001 — fail-open
        sys.stderr.write("[ws_hooks_dispatch] turn budget fail-open: %s\n" % exc)

    hook_args = ["pre-tool-use", "--tool-name", canonical_tool, "--tool-input", tool_input]

    rc, out, payload = _run("ws_guard_hook.py", hook_args, raw)
    if _blocked(rc, payload):
        if _consec_block_bump(sid, tool_input):
            return _emit(HALT_BLOCK_PAYLOAD, 2)
        if out:
            sys.stdout.write(out)
            return rc if rc else 2
        return _emit({"ok": False, "decision": "block", "reason": "sealed_guard_blocked"}, rc)

    rc, out, payload = _run("ws_naming_guard.py", hook_args, raw)
    if _blocked(rc, payload):
        if _consec_block_bump(sid, tool_input):
            return _emit(HALT_BLOCK_PAYLOAD, 2)
        if out:
            sys.stdout.write(out)
            return rc if rc else 2
        return _emit({"ok": False, "decision": "block", "reason": "naming_guard_blocked"}, rc)

    # v3.6：第三道守卫——小写 .meta.yaml 补漏 / 契约自批拦截 / 封印与建卡硬护栏
    rc, out, payload = _run("ws_meta_guard.py", hook_args, raw)
    if _blocked(rc, payload):
        if _consec_block_bump(sid, tool_input):
            return _emit(HALT_BLOCK_PAYLOAD, 2)
        if out:
            sys.stdout.write(out)
            return rc if rc else 2
        return _emit({"ok": False, "decision": "block", "reason": "meta_guard_blocked"}, rc)

    # P2（任务卡 20261212_p2-snap-halt）：放行前脚本覆写快照——只读+复制，
    # 零拦截语义（内部全捕获恒 exit 0），失败不阻断守卫链放行。
    _run("ws_script_snapshot.py", hook_args, raw)

    _consec_block_reset(sid)
    return _allow(hints)


if __name__ == "__main__":
    sys.exit(main())
