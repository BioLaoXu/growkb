#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_naming_guard.py — PreToolUse write/edit path guard (workspace-convention 七C).

Hard-blocks only meaningless labels on NEW paths under task scripts/results/.kb/code.
Weak tokens (tmp/demo/output/fig...) are WARN-only and stay in ws_naming_lint.py.
Existing files and already sealed/delivered tasks are not renamed retroactively.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ws_naming_lint import is_label, split_tokens  # noqa: E402

WRITE_TOOLS = {
    "write_to_file", "write_file", "edit_file", "replace_in_file", "str_replace_editor",
    "Write", "Edit", "Bash",
}
PATH_KEYS = ("filePath", "target_file", "file_path", "filepath", "path")
SCRIPT_EXTS = {".sh", ".r", ".py"}
SEALED_STATUS_RE = re.compile(r"^status:\s*['\"]?(done|delivered)['\"]?\s*$", re.MULTILINE)


def _json_loads(text: str) -> Dict[str, Any]:
    if not text:
        return {}
    try:
        obj = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _extract_tool_input(args: argparse.Namespace) -> tuple:
    raw = ""
    if not args.tool_name or args.tool_input == "{}":
        raw = sys.stdin.read()
    stdin_obj = _json_loads(raw)
    tool_name = args.tool_name or str(
        stdin_obj.get("tool_name") or stdin_obj.get("toolName") or "")
    tool_input = args.tool_input
    if tool_input == "{}":
        for key in ("tool_input", "toolInput"):
            if stdin_obj.get(key) is not None:
                val = stdin_obj[key]
                tool_input = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
                break
    return tool_name, tool_input, _json_loads(tool_input)


def _target_path(params: Dict[str, Any]) -> Optional[Path]:
    for key in PATH_KEYS:
        value = params.get(key)
        if value:
            return Path(str(value)).expanduser().resolve()
    return None


def _find_task_root(target: Path) -> Optional[Path]:
    for parent in [target] + list(target.parents):
        for meta_name in (".meta.yaml", "META.yaml"):
            if (parent / meta_name).is_file():
                return parent
    return None


def _is_sealed_task(task_root: Path) -> bool:
    for meta_name in (".meta.yaml", "META.yaml"):
        meta = task_root / meta_name
        if not meta.is_file():
            continue
        try:
            text = meta.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if SEALED_STATUS_RE.search(text):
            return True
    return False


def _actionable_parts(task_root: Path, target: Path) -> List[str]:
    try:
        parts = list(target.relative_to(task_root).parts)
    except ValueError:
        return []

    start = -1
    if "results" in parts:
        start = parts.index("results") + 1
    elif "scripts" in parts:
        start = parts.index("scripts") + 1
    elif ".kb" in parts and "code" in parts:
        start = parts.index("code") + 1
    if start < 0:
        return []

    picked: List[str] = []
    for part in parts[start:]:
        if part == "logs":
            return []
        if part.startswith(".") or part == "__pycache__":
            continue
        picked.append(part)
    return picked


def _bad_label(component: str) -> bool:
    p = Path(component)
    suffix = p.suffix.lower()
    stem = p.stem if suffix else component
    tokens = split_tokens(stem, is_script=suffix in SCRIPT_EXTS)
    meaningful = [t for t in tokens if not re.match(r"^\d+$", t)]
    return not meaningful or all(is_label(t) for t in meaningful)


def check_target(target: Path) -> Optional[str]:
    if target.exists():
        return None
    task_root = _find_task_root(target)
    if task_root is None or _is_sealed_task(task_root):
        return None
    bad = [c for c in _actionable_parts(task_root, target) if _bad_label(c)]
    if not bad:
        return None
    joined = ", ".join(f"`{c}`" for c in bad)
    return (
        f"Naming Guard: meaningless label(s) {joined} in a new delivery path. "
        "Use a registered analysis domain plus scope/action, e.g. qc_fastq.A1.stats.txt. "
        "Weak tokens such as tmp/demo/output are WARN-only, not blocked here. "
        "(workspace-convention 七C; see docs/交付命名规范.md)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="PreToolUse naming guard for delivery paths")
    sub = parser.add_subparsers(dest="hook", required=True)
    p_pre = sub.add_parser("pre-tool-use")
    p_pre.add_argument("--tool-name", default="")
    p_pre.add_argument("--tool-input", default="{}")
    args = parser.parse_args()

    tool_name, tool_input, params = _extract_tool_input(args)
    if tool_name not in WRITE_TOOLS:
        print(json.dumps({"ok": True, "decision": "allow"}, ensure_ascii=False))
        return 0

    if "raw" in params and tool_input == "{}":
        params = _json_loads(str(params.get("raw")))
    target = _target_path(params)
    if target is None:
        print(json.dumps({"ok": True, "decision": "allow"}, ensure_ascii=False))
        return 0

    problem = check_target(target)
    if problem:
        print(json.dumps({"ok": False, "decision": "block", "reason": problem}, ensure_ascii=False))
        return 2

    print(json.dumps({"ok": True, "decision": "allow"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
