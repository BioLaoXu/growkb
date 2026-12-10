#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_hooks_dispatch.py — chain the sealed guard and naming guard for CodeBuddy hooks.

The sealed kernel file ws_guard_hook.py is never modified; this dispatcher only
runs it as a subprocess and then applies ws_naming_guard.py on write/edit paths.
"""
import argparse
import json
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
    hook_args = ["pre-tool-use", "--tool-name", canonical_tool, "--tool-input", tool_input]

    rc, out, payload = _run("ws_guard_hook.py", hook_args, raw)
    if _blocked(rc, payload):
        if out:
            sys.stdout.write(out)
            return rc if rc else 2
        return _emit({"ok": False, "decision": "block", "reason": "sealed_guard_blocked"}, rc)

    rc, out, payload = _run("ws_naming_guard.py", hook_args, raw)
    if _blocked(rc, payload):
        if out:
            sys.stdout.write(out)
            return rc if rc else 2
        return _emit({"ok": False, "decision": "block", "reason": "naming_guard_blocked"}, rc)

    # v3.6：第三道守卫——小写 .meta.yaml 补漏 / 契约自批拦截 / 封印与建卡硬护栏
    rc, out, payload = _run("ws_meta_guard.py", hook_args, raw)
    if _blocked(rc, payload):
        if out:
            sys.stdout.write(out)
            return rc if rc else 2
        return _emit({"ok": False, "decision": "block", "reason": "meta_guard_blocked"}, rc)

    sys.stdout.write(json.dumps({"ok": True, "decision": "allow"}, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
