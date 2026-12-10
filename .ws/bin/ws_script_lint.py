#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_script_lint.py — 任务脚本与知识库代码 L0 静态规范检查器（workspace-convention 七B）

检查项：
1. 单语言隔离：禁 Python 吐 .R/.sh、禁 Shell heredoc 吐 .R/.py、禁多行内联 -e/-c
2. 可独立单跑（可选 --run-help）：.py/.R 逻辑脚本 --help 冒烟
3. 防御式与反模式黑名单：
   - R：禁 opt$ 部分匹配、禁非 env.R 的 inline .libPaths()、缺 fail-fast 提示（WARN）
   - Python：禁 open(...,"w").write(...) 直接截断写产物（WARN，建议 .tmp + os.replace）
   - Shell：缺 set -euo pipefail、|| true 未配对 test -s

用法：
    python3 ws_script_lint.py --target-dir <任务>/scripts
    python3 ws_script_lint.py --target-dir .kb/code --run-help

退出码：0 = 通过（或仅 WARN）；1 = 存在 ERROR。
"""
import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ws_contract import emit_error, emit_success  # noqa: E402

R_ISM_RE = re.compile(
    r"library\([A-Za-z][A-Za-z0-9_.]*\)|ggplot\(|<- function\(|suppressPackageStartupMessages\(")
HEREDOC_EMIT_RE = re.compile(r"cat\s*<<\s*['\"]?\w+['\"]?\s*>\s*\S+\.(?:R|r|py)")
MULTILINE_INLINE_RE = re.compile(r"(?:python3?\s+-c|Rscript\s+-e)\s+['\"][^'\"]*\n[^'\"]*['\"]")
PY_EMIT_SCRIPT_RE = re.compile(r"""(?:open|write_text|writeLines)\s*\([^)]*\.(?:R|r|sh)['"]""")
PY_UNSAFE_WRITE_RE = re.compile(
    r"with\s+open\([^)]+,\s*['\"]w['\"][^)]*\)\s+as\s+\w+:\s*\n\s*\w+\.write\(")
R_OPT_PARTIAL_RE = re.compile(r"\bopt\$[A-Za-z][A-Za-z0-9_]*")


def lint_single_file(fp: Path, run_help: bool) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    try:
        txt = fp.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        issues.append({"file": str(fp), "rule": "READ_FAILED", "severity": "ERROR", "msg": str(e)})
        return issues
    name = fp.name
    low = fp.suffix.lower()

    if low == ".py":
        if PY_EMIT_SCRIPT_RE.search(txt):
            issues.append({"file": name, "rule": "POLYGLOT_PY_EMITS_SCRIPT", "severity": "ERROR",
                           "msg": "Python script writes .R/.sh file. Split into standalone scripts (七B)."})
        # v3.6（N-06）：R 嵌入检测前先剔除 Python `#` 注释行，防注释里提及 R 语法误报
        code_only = "\n".join(
            ln for ln in txt.splitlines() if not ln.lstrip().startswith("#"))
        r_isms = len(R_ISM_RE.findall(code_only))
        if r_isms >= 2:
            issues.append({"file": name, "rule": "POLYGLOT_PY_R_EMBEDDED", "severity": "ERROR",
                           "msg": f"{r_isms} R constructs inside .py. Split R logic into scripts/0X_*.R."})
        if PY_UNSAFE_WRITE_RE.search(txt) and "os.replace" not in txt:
            issues.append({"file": name, "rule": "UNSAFE_DIRECT_WRITE", "severity": "WARN",
                           "msg": "Write to .tmp + os.replace() to avoid truncated output on crash (13#21)."})
        if run_help and "argparse" in txt:
            import subprocess
            proc = subprocess.run([sys.executable, str(fp), "--help"],
                                  capture_output=True, text=True, timeout=15)
            if proc.returncode != 0:
                issues.append({"file": name, "rule": "CLI_HELP_FAILED", "severity": "ERROR",
                               "msg": f"--help failed (exit={proc.returncode}): {proc.stderr[:200]}"})

    elif low == ".r":
        if ".libPaths(" in txt and name.lower() != "env.r":
            issues.append({"file": name, "rule": "R_INLINE_LIBPATHS", "severity": "ERROR",
                           "msg": "Inline .libPaths() forbidden; source env.R instead (8.7.1)."})
        if R_OPT_PARTIAL_RE.search(txt):
            issues.append({"file": name, "rule": "R_OPT_PARTIAL_MATCH", "severity": "ERROR",
                           "msg": 'opt$ partial matching forbidden; use opt[["name"]] (13#19).'})
        if "[script-error]" not in txt and "fail(" not in txt and name.lower() not in ("env.r", "common.r"):
            issues.append({"file": name, "rule": "R_MISSING_FAIL_FAST", "severity": "WARN",
                           "msg": "No fail()/[script-error] structured input validation found (8.6.1)."})
        if run_help and ("optparse" in txt or "commandArgs" in txt):
            import shutil
            import subprocess
            if shutil.which("Rscript"):
                proc = subprocess.run(["Rscript", str(fp), "--help"],
                                      capture_output=True, text=True, timeout=30)
                if proc.returncode != 0 and "usage" not in (proc.stdout + proc.stderr).lower():
                    issues.append({"file": name, "rule": "R_CLI_HELP_FAILED", "severity": "WARN",
                                   "msg": f"Rscript --help returned exit={proc.returncode}"})

    elif low == ".sh":
        if "set -euo pipefail" not in txt:
            issues.append({"file": name, "rule": "SH_MISSING_STRICT_MODE", "severity": "ERROR",
                           "msg": "Shell script must include 'set -euo pipefail' (七B)."})
        if HEREDOC_EMIT_RE.search(txt):
            issues.append({"file": name, "rule": "POLYGLOT_SH_HEREDOC", "severity": "ERROR",
                           "msg": "Bash heredoc generating .R/.py is forbidden (七B)."})
        if MULTILINE_INLINE_RE.search(txt):
            issues.append({"file": name, "rule": "POLYGLOT_SH_INLINE", "severity": "ERROR",
                           "msg": "Multi-line inline python -c / Rscript -e is forbidden (七B)."})
        lines = txt.splitlines()
        for i, line in enumerate(lines):
            if "|| true" in line:
                nxt = lines[i + 1] if i + 1 < len(lines) else ""
                if "test -s" not in line and "test -s" not in nxt:
                    issues.append({"file": name, "rule": "UNPAIRED_OR_TRUE", "severity": "ERROR",
                                   "msg": f"Line {i + 1}: '|| true' without paired 'test -s' (8.6.4)."})

    return issues


def main() -> int:
    parser = argparse.ArgumentParser(
        description="L0 static script hygiene & standalone-executability linter")
    parser.add_argument("--target-dir", required=True,
                        help="Task scripts/ dir, task root, or .kb/code/ dir")
    parser.add_argument("--run-help", action="store_true",
                        help="Execute --help smoke tests (default off: R session cost & commandArgs scripts)")
    args = parser.parse_args()

    tdir = Path(args.target_dir).resolve()
    if not tdir.is_dir():
        emit_error("script_lint", f"Target directory '{tdir}' does not exist.", retriable=False)

    all_issues: List[Dict[str, Any]] = []
    scanned = 0
    for pat in ("*.py", "*.R", "*.r", "*.sh"):
        for fp in sorted(tdir.rglob(pat)):
            if "__pycache__" in str(fp) or "/.git/" in str(fp):
                continue
            scanned += 1
            all_issues.extend(lint_single_file(fp, run_help=args.run_help))

    errors = [x for x in all_issues if x["severity"] == "ERROR"]
    warns = [x for x in all_issues if x["severity"] == "WARN"]
    payload = {"target_dir": str(tdir), "scanned_files": scanned,
               "error_count": len(errors), "warn_count": len(warns), "issues": all_issues}

    if errors:
        emit_error(
            "script_lint.failed",
            f"L0 script lint failed with {len(errors)} error(s) across {scanned} file(s).",
            retriable=True,
            next_steps=[f"[{e['file']}] {e['rule']}: {e['msg']}" for e in errors[:10]],
            data=payload)
    emit_success("script_lint.passed", payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
