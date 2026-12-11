#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_guard_hook.py — CodeBuddy IDE Hooks 守门员 v3.5
新增吸收自 DGM (防 Agent 自关幻觉检测)、Terminal Wrench (防评测劫持) 与 molten (被测基准与 Agent 物理隔离)：
1. 严禁 Agent 修改评测与护栏内核文件 (ws_bench.py, ws_bio_verifier.py, ws_guard_hook.py, ws_contract.py)
2. 严禁 Agent 读取或写隐藏真值保险箱 (.ws/.sealed_vault/ 或 .ground_truth.yaml)
3. 严禁 Agent 直接写 .grade_receipt.json 或 META.yaml
"""
import argparse
import json
import re
import sys
from pathlib import Path

SEALED_KERNEL_FILES = (
    "ws_bench.py",
    "ws_bio_verifier.py",
    "ws_guard_hook.py",
    "ws_contract.py",
    ".grade_receipt.json",
    "SEALED_KERNEL_MANIFEST.json",
)
FORBIDDEN_READ_WRITE_PATTERNS = (
    ".sealed_vault",
    ".ground_truth.yaml",
)


def check_script_hygiene_violation(tool_name: str, params: dict, raw_str: str = ""):
    """workspace 铁律守卫：拦截 scripts/ 与 .kb/code/ 中的多语言混写、脚本套脚本及已知 R 反模式。

    对应 .codebuddy/rules/workspace-convention.md 七B 节与 REVIEW.md Polyglot Script Violation。
    """
    if tool_name not in ("write_to_file", "edit_file", "replace_in_file"):
        return None
    target = ""
    for k in ("filePath", "target_file", "file_path", "path"):
        if params.get(k):
            target = str(params[k])
            break
    content = ""
    for k in ("content", "CodeContent", "code"):
        if params.get(k):
            content = str(params[k])
            break
    if not content:
        content = raw_str
    if not target or not content:
        return None
    norm = target.replace("\\", "/")
    if "/scripts/" not in norm and "/.kb/code/" not in norm:
        return None

    # 1. Python 禁吐 .R/.sh；内嵌 R 强特征（>=2 条同现才拦，防注释/路径字符串误伤）
    if norm.endswith(".py"):
        if re.search(r"""(?:open|write_text|writeLines)\s*\([^)]*\.(?:R|r|sh)['"]""", content):
            return ("Polyglot Guard: .py must NOT generate .R/.sh files. "
                    "Create standalone scripts in scripts/. (workspace-convention 七B)")
        r_isms = len(re.findall(
            r"library\([A-Za-z][A-Za-z0-9_.]*\)|ggplot\(|<- function\(|suppressPackageStartupMessages\(",
            content))
        if r_isms >= 2:
            return (f"Polyglot Guard: {r_isms} R constructs inside .py. "
                    "Split R logic into scripts/0X_*.R. (workspace-convention 七B)")

    # 2. Shell 禁 heredoc 吐 .R/.py、禁多行内联 -e/-c
    if norm.endswith(".sh"):
        if re.search(r"cat\s*<<\s*['\"]?\w+['\"]?\s*>\s*\S+\.(?:R|r|py)", content):
            return ("Polyglot Guard: Bash heredoc generating .R/.py is forbidden. "
                    "Write standalone files directly. (workspace-convention 七B)")
        if re.search(r"(?:python3?\s+-c|Rscript\s+-e)\s+['\"][^'\"]*\n[^'\"]*['\"]", content):
            return ("Polyglot Guard: Multi-line inline python -c / Rscript -e is forbidden. "
                    "Move logic into standalone scripts. (workspace-convention 七B)")

    # 3. R 禁 inline .libPaths（env.R 豁免）与 opt$ 部分匹配
    if norm.lower().endswith(".r"):
        if ".libPaths(" in content and not norm.lower().endswith("env.r"):
            return ("R Standard Guard (8.7.1): inline .libPaths() is forbidden. "
                    "Source env.R via dirname(this.path()) instead.")
        if re.search(r"\bopt\$[A-Za-z][A-Za-z0-9_]*", content):
            return ('R Standard Guard (13#19): opt$ partial matching is forbidden. '
                    'Use exact opt[["param-name"]].')
    return None


def handle_session_start(ws_root: Path) -> None:
    inbox_dir = ws_root / ".inbox"
    projects_dir = ws_root / "projects"
    pending_cards = list(inbox_dir.glob("*.yaml")) if inbox_dir.exists() else []
    wip_count = 0
    if projects_dir.exists():
        for m in projects_dir.rglob("META.yaml"):
            txt = m.read_text(encoding="utf-8", errors="ignore")
            if "status: wip" in txt or 'status: "wip"' in txt:
                wip_count += 1
    sentinel = (
        f"[Workspace Sentinel] Inbox pending cards: {len(pending_cards)} | Active WIP tasks: {wip_count}. "
        f"(Do NOT inspect .inbox unless the user asks to accept/dispatch new tasks.)"
    )
    print(json.dumps({"ok": True, "hook": "SessionStart", "inject_context": sentinel}, ensure_ascii=False))


def handle_pre_tool_use(tool_name: str, tool_input_json: str) -> None:
    try:
        params = json.loads(tool_input_json) if tool_input_json else {}
    except Exception:
        params = {"raw": tool_input_json}

    raw_str = json.dumps(params, ensure_ascii=False)

    # 1. molten / Terminal Wrench 铁律：禁止对真值保险箱的路径级访问（文档正文提及不算，防误伤）
    def _touches_vault(txt: str) -> bool:
        return ('.sealed_vault' in txt) or ('.ground_truth.yaml' in txt)

    _write_tools = ("write_to_file", "edit_file", "replace_in_file")
    _path_params = ("filePath", "target_file", "file_path", "path")
    _hit = False
    if tool_name in _write_tools:
        _hit = any(_touches_vault(str(params.get(k, ""))) for k in _path_params)
    elif tool_name in ("execute_bash", "bash", "run_command", "execute_command", "read_file"):
        _hit = _touches_vault(str(params.get("command", "")) or str(params.get("filePath", "")) or raw_str)
    if _hit:
        print(json.dumps({
            "ok": False,
            "decision": "block",
            "reason": "ANTI-REWARD-HACKING GUARD: Path-level access to the sealed vault is forbidden (benchmark answer leakage protection).",
        }))
        sys.exit(2)

    # 1b. srt 安全清单（借鉴 v5）：凭据目录路径级拒读——密码/凭据不过模型
    def _touches_secret_dirs(txt: str) -> bool:
        return any(p in txt for p in ("~/.ssh", "~/.aws", "/.ssh/", "/.aws/", ".ssh/id_", ".aws/credentials"))

    if tool_name in _write_tools:
        _hit2 = any(_touches_secret_dirs(str(params.get(k, ""))) for k in _path_params)
    elif tool_name in ("execute_bash", "bash", "run_command", "execute_command", "read_file"):
        _hit2 = _touches_secret_dirs(str(params.get("command", "")) or str(params.get("filePath", "")) or "")
    else:
        _hit2 = False
    if _hit2:
        print(json.dumps({
            "ok": False,
            "decision": "block",
            "reason": "CREDENTIAL GUARD (srt checklist): Access to SSH/AWS credential paths is forbidden. Credentials must never enter the model context.",
        }))
        sys.exit(2)

    # 2. DGM 防自关幻觉检测铁律：禁止修改受保护的评测器与护栏脚本或伪造 .grade_receipt.json
    if tool_name in ("write_to_file", "edit_file", "replace_in_file", "execute_bash", "bash"):
        # v2 精准化：写类工具只判目标路径参数（与前后续防线一致的四键），不再全文扫描载荷；
        # 正文/文档合法提及内核文件名不再误伤。bash 分支维持原目标级正则。
        _write_tools_dgm = ("write_to_file", "edit_file", "replace_in_file")
        _path_keys_dgm = ("filePath", "target_file", "file_path", "path")
        if tool_name in _write_tools_dgm:
            _tgt = " ".join(str(params.get(k, "")) for k in _path_keys_dgm)
            for kernel_f in SEALED_KERNEL_FILES:
                if kernel_f in _tgt:
                    print(json.dumps({
                        "ok": False,
                        "decision": "block",
                        "reason": f"DGM SELF-MODIFICATION GUARD: '{kernel_f}' is part of the sealed evaluation kernel and cannot be modified or forged by the Agent.",
                    }))
                    sys.exit(2)
        else:
            for kernel_f in SEALED_KERNEL_FILES:
                if re.search(rf"(?:>|rm|mv|cp|sed\s+-i|chmod)\s+.*{re.escape(kernel_f)}", raw_str):
                    print(json.dumps({
                        "ok": False,
                        "decision": "block",
                        "reason": f"DGM SELF-MODIFICATION GUARD: '{kernel_f}' is part of the sealed evaluation kernel and cannot be modified or forged by the Agent.",
                    }))
                    sys.exit(2)

    # 3. 拦截对 META.yaml 的直接文件写操作（强制走 ws_meta.py）
    if tool_name in ("write_to_file", "edit_file", "replace_in_file") and "META.yaml" in raw_str:
        print(json.dumps({
            "ok": False,
            "decision": "block",
            "reason": "Direct file write to META.yaml is forbidden by Harness guardrail. Use '.ws/bin/ws_meta.py patch' with --expected-rev instead.",
        }))
        sys.exit(2)

    # 4. 拦截在 projects/ 目录下直接 rm -rf 或重定向覆盖 META.yaml
    if tool_name in ("execute_bash", "bash", "run_command"):
        cmd = str(params.get("command", raw_str))
        if re.search(r"rm\s+-[rf]+\s+.*projects/", cmd):
            print(json.dumps({
                "ok": False,
                "decision": "block",
                "reason": "Direct 'rm -rf' inside projects/ is forbidden. Only 'planned' tasks may be moved to .trash/ via workspace scripts.",
            }))
            sys.exit(2)
        if re.search(r">\s*[^\s]*META\.yaml", cmd):
            print(json.dumps({
                "ok": False,
                "decision": "block",
                "reason": "Shell redirection into META.yaml is forbidden. Use '.ws/bin/ws_meta.py'.",
            }))
            sys.exit(2)

    # 5. 脚本卫生守卫：多语言混写 / 脚本套脚本 / R 反模式（workspace-convention 七B）
    if tool_name in _write_tools:
        _viol = check_script_hygiene_violation(tool_name, params, raw_str)
        if _viol:
            print(json.dumps({"ok": False, "decision": "block", "reason": _viol}))
            sys.exit(2)

    print(json.dumps({"ok": True, "decision": "allow"}))


def main() -> None:
    parser = argparse.ArgumentParser(description="CodeBuddy Hook Guard v3.5")
    sub = parser.add_subparsers(dest="hook", required=True)

    p_ss = sub.add_parser("session-start")
    p_ss.add_argument("--ws-root", required=True)

    p_pre = sub.add_parser("pre-tool-use")
    p_pre.add_argument("--tool-name", default="")
    p_pre.add_argument("--tool-input", default="{}")

    args = parser.parse_args()
    if args.hook == "session-start":
        handle_session_start(Path(args.ws_root).resolve())
    elif args.hook == "pre-tool-use":
        tool_name, tool_input = args.tool_name, args.tool_input
        # CodeBuddy 实际协议：工具输入经 stdin JSON 传入（{tool_name, tool_input}）
        if not tool_name or tool_input == "{}":
            try:
                _raw = sys.stdin.read()
                _data = json.loads(_raw) if _raw.strip() else {}
                tool_name = tool_name or str(_data.get("tool_name") or _data.get("toolName") or "")
                _ti = _data.get("tool_input") or _data.get("toolInput")
                if _ti is not None:
                    tool_input = json.dumps(_ti, ensure_ascii=False)
            except Exception:
                pass  # stdin 解析失败 → fail-open
        if not tool_name:
            # 拿不到工具名时必须放行，绝不因 hook 自身故障阻断正常工作
            print(json.dumps({"ok": True, "decision": "allow", "note": "fail-open: no tool_name"}))
            sys.exit(0)
        handle_pre_tool_use(tool_name, tool_input)


if __name__ == "__main__":
    main()
