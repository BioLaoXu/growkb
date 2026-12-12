#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_hooks_dispatch.py — chain the sealed guard and naming guard for CodeBuddy hooks.

The sealed kernel file ws_guard_hook.py is never modified; this dispatcher only
runs it as a subprocess and then applies ws_naming_guard.py on write/edit paths.

v2（蓝图 Part III 防线 1/4，2026-12-11，任务卡 20261211_bio-agents-p0 实施）：
- PreToolUse 入口先查物理熔断锁（任务级 <task>/.ws_state/.executor_halted.json +
  会话级 $WS_TMP_ROOT/ws_executor_halted_<sid>.json），见锁即 exit 2 强制逼停；
- 写类工具步数天花板（harness.executor_max_tool_calls，默认 50；40 预警）；
- PreToolUse 连续被守卫拦截 >=3 次 → 自动写熔断锁（修复 EX-4 撞墙无上限）；
- 解锁：python3 ws_loop_guard.py reset --task-dir <任务目录>。
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Tuple

BIN_DIR = Path(__file__).resolve().parent
TOOL_NAME_ALIASES = {
    "Write": "write_to_file",
    "Edit": "replace_in_file",
    "Bash": "execute_bash",
    "execute_command": "execute_bash",   # v3.7（BUG-4）：IDE 风格 Bash 别名补漏
    "write_to_file": "write_to_file",
    "replace_in_file": "replace_in_file",
}

# ---- v2 常量：阈值接配置（harness.* > 内建默认），fail-open 回落 ----
try:
    import ws_config as _cfg  # noqa: F401  (# type: ignore)
    WS_TMP_ROOT = os.environ.get("WS_TMP_ROOT") or _cfg.get("paths.tmp_root",
                                                            default="/data/tmp")
    _MAX_TOOL_CALLS = int(_cfg.get("harness.executor_max_tool_calls", default=50) or 50)
    _WARN_TOOL_CALLS = int(_cfg.get("harness.executor_warn_tool_calls", default=40)
                           or max(1, int(_MAX_TOOL_CALLS * 0.8)))
    _MAX_CONSEC_BLOCKS = int(_cfg.get("harness.pretool_max_consecutive_blocks",
                                      default=3) or 3)
except Exception:
    WS_TMP_ROOT = os.environ.get("WS_TMP_ROOT", "/data/tmp")
    _MAX_TOOL_CALLS, _WARN_TOOL_CALLS, _MAX_CONSEC_BLOCKS = 50, 40, 3

HALT_BLOCK_PAYLOAD = {
    "ok": False,
    "decision": "block",
    "reason": "executor_halted",
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "block",
        "permissionDecisionReason": (
            "执行已被物理熔断（Level 2，.executor_halted.json 已落盘）。"
            "仅主控升档（bio-executor-pro 接管）或人工确认后执行"
            "「python3 .ws/bin/ws_loop_guard.py reset --task-dir <任务目录>」解锁。"
        ),
    },
}


def _session_id(stdin_obj: Dict[str, Any]) -> str:
    sid = str(stdin_obj.get("session_id") or stdin_obj.get("sessionId")
              or stdin_obj.get("conversation_id")
              or os.environ.get("CODEBUDDY_SESSION_ID") or "anonymous")
    return re.sub(r"[^\w-]", "", sid)[:80] or "anonymous"


def _infer_task_dir(text: str) -> str:
    """从工具输入文本推断任务目录：找含 .meta.yaml 的祖先目录（最多上溯 8 层）。"""
    if not text:
        return ""
    ws_root = str(BIN_DIR.parent.parent)
    cand = re.findall(r"(?:/[\w.-]+){2,}", text)
    cand.extend(re.findall(r"[\w.-]+/[\w.-]+(?:/[\w.-]+)*", text))
    for p in cand:
        p = p.rstrip("/")
        probes = [p] if p.startswith("/") else [os.path.join(ws_root, p)]
        for base in probes:
            # 逐级上溯到最近的已存在祖先（路径可能尚未创建），再继续找 .meta.yaml
            cur = base
            while cur and not os.path.exists(cur):
                parent = os.path.dirname(cur)
                if parent == cur:
                    cur = None
                    break
                cur = parent
            if not cur:
                continue
            cur = cur if os.path.isdir(cur) else os.path.dirname(cur)
            for _ in range(8):
                if os.path.isfile(os.path.join(cur, ".meta.yaml")):
                    return cur
                parent = os.path.dirname(cur)
                if parent == cur:
                    break
                cur = parent
    return ""


def _read_json(path: str) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json(path: str, data: Dict[str, Any]) -> None:
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


def _write_session_halt(sid: str, reason: str) -> None:
    _write_json(os.path.join(str(WS_TMP_ROOT), "ws_executor_halted_%s.json" % sid),
                {"halted": True, "reason": reason,
                 "ts": datetime.datetime.now().isoformat(timespec="seconds"),
                 "session": sid})


def _check_halt(sid: str, tool_input: str) -> bool:
    """防线 1：见物理熔断锁即 block。任务级锁由工具输入路径推断任务目录。"""
    task_dir = _infer_task_dir(tool_input)
    if task_dir:
        tlock = os.path.join(task_dir, ".ws_state", ".executor_halted.json")
        if os.path.isfile(tlock):
            sys.stderr.write("[ws_hooks_dispatch] halt lock hit: %s\n" % tlock)
            return True
    if os.path.isfile(os.path.join(str(WS_TMP_ROOT),
                                   "ws_executor_halted_%s.json" % sid)):
        sys.stderr.write("[ws_hooks_dispatch] session halt lock hit for %s\n" % sid)
        return True
    return False


def _step_budget(sid: str) -> bool:
    """防线 1：写类工具步数计数；达 WARN 预警（stderr）、达 MAX 写熔断锁并 block。"""
    spath = os.path.join(str(WS_TMP_ROOT), "ws_toolcalls_%s.json" % sid)
    st = _read_json(spath)
    calls = int(st.get("calls", 0)) + 1
    _write_json(spath, {"calls": calls,
                        "ts": datetime.datetime.now().isoformat(timespec="seconds")})
    if calls >= _MAX_TOOL_CALLS:
        _write_session_halt(sid, "tool_calls>=%d" % _MAX_TOOL_CALLS)
        return True
    if calls >= _WARN_TOOL_CALLS:
        sys.stderr.write("[ws_hooks_dispatch] 步数预警 %d/%d：接近执行步数天花板，"
                         "请收束试错、汇报进展。\n" % (calls, _MAX_TOOL_CALLS))
    return False


def _consec_block_bump(sid: str) -> bool:
    """防线 4：PreToolUse 连续被守卫拦截计数；达阈值自动写熔断锁。"""
    bpath = os.path.join(str(WS_TMP_ROOT), "ws_blocks_%s.json" % sid)
    st = _read_json(bpath)
    blocks = int(st.get("consec_blocks", 0)) + 1
    _write_json(bpath, {"consec_blocks": blocks})
    if blocks >= _MAX_CONSEC_BLOCKS:
        _write_session_halt(sid, "pretool_consecutive_blocks>=%d" % _MAX_CONSEC_BLOCKS)
        return True
    return False


def _consec_block_reset(sid: str) -> None:
    _write_json(os.path.join(str(WS_TMP_ROOT), "ws_blocks_%s.json" % sid),
                {"consec_blocks": 0})


def _load_payload(text: str) -> Dict[str, Any]:
    if not text:
        return {}
    try:
        obj = json.loads(text.strip())
    except (TypeError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _run(script: str, args: list, stdin_text: str = "") -> Tuple[int, str, Dict[str, Any]]:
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


def _blocked(returncode: int, payload: Dict[str, Any]) -> bool:
    return returncode != 0 or payload.get("ok") is False or payload.get("decision") == "block"


def _emit(payload: Dict[str, Any], returncode: int) -> int:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return returncode if returncode else 2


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

    # v2 防线 1：物理熔断锁先行——见锁即 exit 2 强制逼停
    if _check_halt(sid, tool_input):
        return _emit(HALT_BLOCK_PAYLOAD, 2)

    # v2 防线 1：步数天花板（写类工具计数；达上限写锁并 block）
    if _step_budget(sid):
        return _emit(HALT_BLOCK_PAYLOAD, 2)

    hook_args = ["pre-tool-use", "--tool-name", canonical_tool, "--tool-input", tool_input]

    rc, out, payload = _run("ws_guard_hook.py", hook_args, raw)
    if _blocked(rc, payload):
        if _consec_block_bump(sid):
            return _emit(HALT_BLOCK_PAYLOAD, 2)
        if out:
            sys.stdout.write(out)
            return rc if rc else 2
        return _emit({"ok": False, "decision": "block", "reason": "sealed_guard_blocked"}, rc)

    rc, out, payload = _run("ws_naming_guard.py", hook_args, raw)
    if _blocked(rc, payload):
        if _consec_block_bump(sid):
            return _emit(HALT_BLOCK_PAYLOAD, 2)
        if out:
            sys.stdout.write(out)
            return rc if rc else 2
        return _emit({"ok": False, "decision": "block", "reason": "naming_guard_blocked"}, rc)

    # v3.6：第三道守卫——小写 .meta.yaml 补漏 / 契约自批拦截 / 封印与建卡硬护栏
    rc, out, payload = _run("ws_meta_guard.py", hook_args, raw)
    if _blocked(rc, payload):
        if _consec_block_bump(sid):
            return _emit(HALT_BLOCK_PAYLOAD, 2)
        if out:
            sys.stdout.write(out)
            return rc if rc else 2
        return _emit({"ok": False, "decision": "block", "reason": "meta_guard_blocked"}, rc)

    # P2（任务卡 20261212_p2-snap-halt）：放行前脚本覆写快照——只读+复制，
    # 零拦截语义（内部全捕获恒 exit 0），失败不阻断守卫链放行。
    _run("ws_script_snapshot.py", hook_args, raw)

    _consec_block_reset(sid)
    sys.stdout.write(json.dumps({"ok": True, "decision": "allow"}, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
