#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_meta_guard.py — PreToolUse 第三道守卫（H-01 补漏 + 契约自批拦截 + 封印/建卡硬护栏）。

挂在 ws_hooks_dispatch.py 链条（封存内核守卫 → ws_naming_guard → ws_meta_guard），
零修改封存内核文件。fail-open：任何自身异常一律放行并写 stderr。

拦截范围（仅限当前工作空间根目录 CODEBUDDY_PROJECT_DIR 之下，绝不误伤跨项目）：
1. Write/Edit 直写小写 `.meta.yaml`（封存内核只拦大写变体，此处补盲区）；
2. Bash 重定向 / sed -i / tee / truncate / perl -i / dd 直改 `.meta.yaml`
   （白名单放行 .ws/bin/{ws_meta.py, ws_new_task.sh, ws_board.py, ws_gate.py}）；
3. 契约自批（状态触发式，不误伤规划员建契约）：
   - 放行 contract.yaml 首次创建（内容不得含 approved: true）；
   - 拦截把 approved: 改为 true 的写入（批准仅能由 ws_gate.py approve 签发）；
   - 拦截已存在批准凭据 .ws_state/.contract_approved.json 后对 contract.yaml 的任何写改（批准后冻结）；
4. 拦截向已封印（status: done|delivered）任务目录下 scripts/ results/ report.md
   ACCEPTANCE.md contract.yaml 的写入；
5. 拦截在 projects/ 或 scratch/ 下向没有 .meta.yaml 的目录写 scripts/ 或 results/ 文件；
6. R-04（EAL-FIX-03）：拦截 Agent 对预授权台账的任何写改——
   Write/Edit 直写 `.ws/preapprove.yaml` / `.ws/preapprove_usage.jsonl`（精确相对路径）、
   Bash 写重定向/写动词与 python -c 写意图（ws_gate.py preapprove 子命令白名单不受影响）；
   contract.yaml 冻结判定同时检查 .contract_approved.json 与 .contract_preapproved.json。
"""
import argparse
import json
import os
import re
import sys

WRITE_TOOLS = ("write_to_file", "edit_file", "replace_in_file")
# v3.7 修复（BUG-4）：补齐 IDE 风格 Bash 别名 execute_command（旧版漏拦其写重定向）
BASH_TOOLS = ("execute_bash", "run_command", "bash", "execute_command")

# 直调时的 IDE 风格工具名别名（生产链路经 dispatcher 规范化，此处双端兼容）
TOOL_ALIASES = {"write": "write_to_file", "edit": "replace_in_file",
                "bash": "execute_bash", "run_command": "execute_bash",
                "execute_command": "execute_bash"}

# Bash 白名单工具（合法 .meta.yaml / contract.yaml 管理入口）
BASH_WHITELIST = (".ws/bin/ws_meta.py", ".ws/bin/ws_new_task.sh",
                  ".ws/bin/ws_board.py", ".ws/bin/ws_gate.py")
# v3.7（BUG-4）：白名单仅在"首条命令即合法管理入口"时生效，且命令不得携带链式写入
WHITELIST_CMD_RE = re.compile(
    r"^\s*(?:python3?\s+|bash\s+)?(?:\S*/)?"
    r"(?:ws_meta\.py|ws_new_task\.sh|ws_board\.py|ws_gate\.py)\b")
CHAIN_WRITE_RE = re.compile(
    r">>|[^>]>|tee\b|truncate\b|sed\s+(?:-[a-z]+\s+)*-i\b|"
    r"perl\s+(?:-[a-z]+\s+)*-i\b|dd\s+.*of=", re.I)
# python -c 内联脚本写意图（限定写模式，避免 open('r') 读取误报）
PYC_WRITE_INTENT_RE = re.compile(
    r"open\([^)]*['\"][wax+][b]?['\"]|\.write_text\(|\.write_bytes\(|\.write\(")

META_RE = re.compile(r"(?<![\w.])\.meta\.yaml", re.I)
CONTRACT_RE = re.compile(r"(?<![\w.])contract\.yaml", re.I)
# R-04（EAL-FIX-03）：预授权台账与用量回执账本——Agent 一律只读，写入仅能由
# 用户终端的 ws_gate.py preapprove 子命令完成（其自身写文件不经过 shell 重定向）
PREAPPROVE_TARGET_RE = re.compile(
    r"(?<![\w.-])(?:\.ws/)?preapprove(?:_usage)?\.(?:yaml|jsonl)(?![\w.-])", re.I)
BASH_WRITE_RE = re.compile(r"(?:>\s|>>\s|sed\s+(-[a-z]+\s+)*-i\b|\btee\b|\btruncate\b|"
                           r"perl\s+(-[a-z]+\s+)*-i\b|dd\s+.*of=)", re.I)
# v3.7 修复（BUG-4）：容忍行尾注释——旧版 ^approved:\s*true\s*$ 对
# "approved: true  # user said ok" 放行，绕过契约自批拦截
CONTRACT_APPROVED_TRUE_RE = re.compile(
    r"^approved:\s*(?:true|yes|1)(?:\s+#.*)?\s*$", re.I | re.M)

# 方案 D：引号段识别 + 引号感知注释剥离（只剥非引号段注释，防 "# ...' > .meta.yaml" 引号绕过）
QUOTED_RE = re.compile(r"'[^']*'|\"[^\"]*\"")
LINE_COMMENT_RE = re.compile(r"(?:^|(?<=\s))#.*$")


def _split_quoted(cmd):
    """把命令切成 (是否引号段, 文本) 交替序列；引号段保留原文。"""
    parts = []
    idx = 0
    for m in QUOTED_RE.finditer(cmd):
        parts.append((False, cmd[idx:m.start()]))
        parts.append((True, m.group(0)))
        idx = m.end()
    parts.append((False, cmd[idx:]))
    return parts


def _plan_d_strip(cmd):
    """方案 D 第一步：引号感知地剥离注释——仅非引号段的 # 注释被移除，
    引号段（含其中的 # 与重定向）原样保留，交由 _quoted_targets 单独覆盖。"""
    out = []
    for quoted, seg in _split_quoted(cmd):
        if quoted:
            out.append(seg)
        else:
            out.append("\n".join(LINE_COMMENT_RE.sub("", ln)
                                 for ln in seg.split("\n")))
    return "".join(out)


def fail_open(msg):
    sys.stderr.write("[ws_meta_guard] fail-open: %s\n" % msg)
    print(json.dumps({"ok": True, "decision": "allow"}, ensure_ascii=False))
    return 0


def emit_block(reason):
    print(json.dumps({"ok": False, "decision": "block", "reason": reason},
                     ensure_ascii=False))
    return 2


def _extract_path(params):
    for key in ("file_path", "filePath", "path", "file_name", "target_file"):
        v = params.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _extract_content(params):
    for key in ("content", "new_string", "new_str", "content_str"):
        v = params.get(key)
        if isinstance(v, str):
            yield v
    for key in ("edits", "edit"):
        v = params.get(key)
        if isinstance(v, list):
            for e in v:
                if isinstance(e, dict):
                    for key2 in ("new_string", "new_str", "content"):
                        if isinstance(e.get(key2), str):
                            yield e[key2]


def _is_below(path, root):
    try:
        return os.path.realpath(path).startswith(os.path.realpath(root) + os.sep)
    except Exception:
        return False


def _task_status(task_dir):
    """读任务 .meta.yaml 的 status；目录无卡返回 None。"""
    mp = os.path.join(task_dir, ".meta.yaml")
    if not os.path.isfile(mp):
        return None
    try:
        m = None
        with open(mp, encoding="utf-8") as _fh:
            m = re.search(r"^status:\s*(\S+)", _fh.read(), re.M)
        return m.group(1) if m else ""
    except Exception:
        return None


def _task_root(path, root):
    """按工作空间布局解析路径所属任务根目录：
    projects/<年>/<批次>/<任务>/... 或 scratch/<月>/<任务>/...；
    不在任务区返回 None。"""
    try:
        rel = os.path.relpath(os.path.abspath(path), os.path.realpath(root))
    except Exception:
        return None
    parts = rel.replace("\\", "/").split("/")
    if parts[0] == "projects" and len(parts) >= 4:
        depth = 4
    elif parts[0] == "scratch" and len(parts) >= 3:
        depth = 3
    else:
        return None
    return os.path.join(root, *parts[:depth])


def check_write_tool(tool_name, params, root):
    """Write/Edit 类工具的拦截判定；返回 block 原因或 None。"""
    path = _extract_path(params)
    if not path:
        return None
    # v3.7 修复（BUG-4）：统一以 root 锚定绝对路径——旧版 L121 用 root 拼接、
    # L103/124/152 用 os.path.abspath（依赖进程 cwd），cwd != root 时 rel 计算错位
    abs_path = os.path.abspath(path if os.path.isabs(path) else os.path.join(root, path))
    if not _is_below(abs_path, root):
        return None
    base = os.path.basename(abs_path).lower()
    # R-04：预授权台账保护——置于 real_task_dir 判定之前，台账不在任务区内也会命中；
    # 精确匹配工作区相对路径，避免误伤其他位置同名文件
    try:
        rel_root = os.path.relpath(abs_path, os.path.realpath(root)).replace("\\", "/")
    except Exception:
        rel_root = ""
    if rel_root in (".ws/preapprove.yaml", ".ws/preapprove_usage.jsonl"):
        return ("'%s' 是预授权台账（仅用户可维护，Agent 只读）。登记/撤销请由用户终端执行 "
                "'.ws/bin/ws_gate.py preapprove ...'。" % rel_root)
    # v3.7 修复（BUG-4）：独立 real_task_dir 判定"是否任务区"——非任务区直接跳过 4/5，
    # 消除旧版 task_dir 被 os.path.dirname 兜底赋值导致的死代码
    real_task_dir = _task_root(abs_path, root)
    task_dir = real_task_dir or os.path.dirname(abs_path)

    # 1. 小写 .meta.yaml 直写（封存内核只查大写变体）
    if base == ".meta.yaml":
        return ("Direct file write to '.meta.yaml' is forbidden by Harness guardrail "
                "(v3.6 补漏：大小写不敏感). Use '.ws/bin/ws_meta.py patch' instead.")

    # 3. contract.yaml 状态触发式拦截
    if base == "contract.yaml" and real_task_dir and _is_below(real_task_dir, root):
        status = _task_status(real_task_dir)
        # R-04：契约冻结同时检查常规批准凭据与预授权凭据（任一存在即只读）
        state_dir = os.path.join(real_task_dir, ".ws_state")
        receipts = ((".contract_approved.json", "批准凭据"),
                    (".contract_preapproved.json", "预授权凭据"))
        for receipt_name, receipt_tag in receipts:
            if os.path.isfile(os.path.join(state_dir, receipt_name)):
                return ("contract.yaml 已冻结（%s %s 存在）。修订流程：用户终端执行 "
                        "ws_gate.py approve --revoke 作废凭据 → 修改契约 → 重跑 approve 重批。"
                        % (receipt_tag, receipt_name))
        # 任何写入含 approved: true → 自批拦截（批准仅能由 ws_gate.py approve 签发）
        for content in _extract_content(params):
            if CONTRACT_APPROVED_TRUE_RE.search(content):
                return ("Forbidden: Agent 不得将 contract.yaml 的 approved 置 true（契约自批拦截）。"
                        "批准仅能由用户执行 '.ws/bin/ws_gate.py approve --task-dir <任务>' 签发。")
        # 首次创建（approved: false）放行；已封印任务拒绝
        if status in ("done", "delivered"):
            return "Task is sealed (status=%s); contract.yaml is read-only." % status
        return None

    # 4/5 仅对任务目录生效（projects/ 或 scratch/ 之下）
    if real_task_dir is None or not _is_below(os.path.join(real_task_dir, "x"), root):
        return None
    rel = os.path.relpath(abs_path, real_task_dir).replace("\\", "/")
    status = _task_status(real_task_dir)

    # 4. 已封印任务产物只读（蓝图 2.3 补丁 2 / CHK-6：封版后 delivery/ 与三份
    #    声明式文件一并锁定只读）
    if status in ("done", "delivered") and (
            rel.startswith("scripts/") or rel.startswith("results/")
            or rel.startswith("delivery/")
            or rel in ("report.md", "ACCEPTANCE.md", "contract.yaml",
                       "delivery_manifest.yaml", "delivery_outline.yaml",
                       "report_spec.yaml")):
        return ("Task is sealed (status=%s); writing '%s' is forbidden. "
                "重做请建 <日期>_<slug>-v2 新任务。" % (status, rel))

    # 5. 未建卡禁止写 scripts/ / results/
    if status is None:
        if rel.startswith("scripts/") or rel.startswith("results/") or \
                "/scripts/" in rel or "/results/" in rel:
            return ("No task card (.meta.yaml) found in '%s'. 建卡门禁：先 "
                    "ws_new_task.sh 建卡并经 ws_gate.py approve 批准，再写 scripts/ 或 results/。"
                    % task_dir)
    return None


def _write_targets(cmd):
    """提取命令中带写入意图的 .meta.yaml / contract.yaml / 预授权台账目标 token。"""
    targets = []
    # GAP-15d（EAL v2 复核 2026-12-13）：交替必须 ">>" 在前——原 "(?:>\s*|>>\s*)"
    # 对 ">>" 命中第一个 ">" 且捕获组只拿到 ">"，追加重定向目标全漏（绕过 R-04）。
    for m in re.finditer(r"(?:>>\s*|>\s*)([^\s;|&]+)", cmd):
        tgt = m.group(1).strip("'\"")
        if META_RE.search(tgt) or CONTRACT_RE.search(tgt) or PREAPPROVE_TARGET_RE.search(tgt):
            targets.append(tgt)
    if re.search(r"sed\s+(?:-[a-z]+\s+)*-i|perl\s+(?:-[a-z]+\s+)*-i|\btee\b|\btruncate\b|dd\s+.*of=",
                 cmd, re.I):
        for m in re.finditer(r"([^\s;|&]*\.(?:meta\.yaml|yaml))", cmd, re.I):
            tgt = m.group(1).strip("'\"")
            if (META_RE.search(tgt) or CONTRACT_RE.search(tgt)
                    or PREAPPROVE_TARGET_RE.search(tgt)):
                targets.append(tgt)
        # R-04：写动词 + .jsonl 账本（yaml 通配覆盖不到 preapprove_usage.jsonl）
        for m in re.finditer(r"([^\s;|&]*preapprove_usage\.jsonl)", cmd, re.I):
            targets.append(m.group(1).strip("'\""))
    return targets


def _target_in_workspace(tgt, root):
    """启发式判断写入目标是否归属当前工作空间：
    相对路径 → 大概率在 cwd（工作空间）内 → 视为命中；
    绝对路径 → 仅当位于 root 之下才命中；
    含 shell 变量（$ 开头）无法解析 → fail-open 放行（返回 False）。"""
    tgt = tgt.strip("'\"")
    if tgt.startswith("$"):
        return False
    if tgt.startswith("/"):
        return _is_below(tgt, root)
    return True


def _quoted_targets(clean):
    """方案 D 补充覆盖（在已剥注释文本上运行）：
    (a) 引号段直接作为重定向 / 写动词（tee/truncate/dd of=）的目标；
    (b) 引号段内部嵌套的写目标（如 bash -c 'echo x > .meta.yaml'）。"""
    targets = []
    for m in re.finditer(r"(?:>>\s*|[^>]>\s*)('[^']*'|\"[^\"]*\")", clean):
        targets.append(m.group(1))
    for m in re.finditer(
            r"(?:\btee\s+|\btruncate\s+(?:\S+\s+){0,4}|of=\s*)('[^']*'|\"[^\"]*\")",
            clean, re.I):
        targets.append(m.group(1))
    for m in QUOTED_RE.finditer(clean):
        targets.extend(_write_targets(m.group(0)))
    return targets


def _meta_contract_block_reason(tgt):
    """按目标 token 判定应拦截的文件类型；返回 block 原因或 None。"""
    if PREAPPROVE_TARGET_RE.search(tgt):
        return ("Shell redirection/write into the preapprove ledger is forbidden "
                "(R-04: 仅用户可维护). Use '.ws/bin/ws_gate.py preapprove ...' in a user terminal.")
    if META_RE.search(tgt):
        return ("Shell redirection/sed -i into '.meta.yaml' is forbidden (v3.6 大小写不敏感). "
                "Use '.ws/bin/ws_meta.py patch' instead.")
    if CONTRACT_RE.search(tgt):
        return ("Writing contract.yaml via shell is forbidden. 契约批准仅能由 "
                "'.ws/bin/ws_gate.py approve' 签发；修改请用 Write/Edit（未批准前允许）。")
    return None


def check_bash(cmd, root):
    """Bash 类工具的拦截判定；返回 block 原因或 None。"""
    if not cmd or not isinstance(cmd, str):
        return None

    # 方案 D：先引号感知剥注释 → 再剥引号纯文本（plain）做邻接判定；
    # 引号段作为写目标 / 引号内嵌套写入由 _quoted_targets 单独覆盖，
    # 避免 grep "contract.yaml" / echo "…" 等纯引用文本误伤，同时不放过引号绕过。
    clean = _plan_d_strip(cmd)
    plain = QUOTED_RE.sub(" ", clean)

    # v3.7 修复（BUG-4）：白名单收紧——旧版 any(w in cmd) 全局子串匹配，
    # "echo x > .meta.yaml # .ws/bin/ws_meta.py" 这类尾注即可绕过。
    # 现要求：首条命令即合法管理入口，且剥离注释/引号后无链式写入。
    if WHITELIST_CMD_RE.match(plain) and not CHAIN_WRITE_RE.search(plain):
        return None

    # 2. Bash 直改 .meta.yaml / contract.yaml（v3.6：按目标路径归属判定，
    #    工作区内相对路径与工作区内绝对路径拦截；变量路径与外部绝对路径 fail-open 放行）
    for tgt in _write_targets(plain):
        if not _target_in_workspace(tgt, root):
            continue
        reason = _meta_contract_block_reason(tgt)
        if reason:
            return reason
    for tgt in _quoted_targets(clean):
        if not _target_in_workspace(tgt, root):
            continue
        reason = _meta_contract_block_reason(tgt)
        if reason:
            return reason

    # v3.7（BUG-4）：启发式拦截 python -c 内联脚本写 .meta.yaml / contract.yaml
    # （限定写模式 'w' 等，读取 open 不误伤；在剥注释文本上扫描防尾注绕过）
    for m in re.finditer(r"python3?\s+(?:-\S+\s+)*-c\s+(?:'[^']*'|\"[^\"]*\")",
                         clean, re.I):
        inline = m.group(0)
        hit = (META_RE.search(inline) or CONTRACT_RE.search(inline)
               or PREAPPROVE_TARGET_RE.search(inline))
        if hit and PYC_WRITE_INTENT_RE.search(inline):
            if PREAPPROVE_TARGET_RE.search(inline):
                kind = "the preapprove ledger"
            elif META_RE.search(inline):
                kind = ".meta.yaml"
            else:
                kind = "contract.yaml"
            return ("Inline python writing %s is forbidden by Harness guardrail "
                    "(BUG-4/R-04 补漏). Use '.ws/bin/ws_meta.py patch' / "
                    "'ws_gate.py approve' / user-terminal 'ws_gate.py preapprove' instead."
                    % kind)
    return None


def main():
    parser = argparse.ArgumentParser(description="Workspace meta/contract guard (v3.6)")
    parser.add_argument("hook", choices=["pre-tool-use"])
    parser.add_argument("--tool-name", default="")
    parser.add_argument("--tool-input", default="{}")
    args = parser.parse_args()

    root = os.environ.get("CODEBUDDY_PROJECT_DIR") or os.getcwd()

    # stdin JSON 优先（宿主协议），CLI 参数兜底
    raw = ""
    if not args.tool_name or args.tool_input == "{}":
        raw = sys.stdin.read() or ""
    try:
        obj = json.loads(raw) if raw.strip() else {}
    except Exception:
        obj = {}
    if not isinstance(obj, dict):
        obj = {}
    tool_name = (args.tool_name or str(obj.get("tool_name") or obj.get("toolName") or "")).lower()
    tool_name = TOOL_ALIASES.get(tool_name, tool_name)
    params = obj.get("tool_input") or obj.get("toolInput") or {}
    if not params:
        # dispatcher 以 CLI 参数透传 tool_input（stdin 优先、CLI 兜底）
        try:
            params = json.loads(args.tool_input) if args.tool_input and args.tool_input != "{}" else {}
        except Exception:
            params = {}
    if isinstance(params, str):
        try:
            params = json.loads(params)
        except Exception:
            params = {}
    if not isinstance(params, dict):
        params = {}

    try:
        if tool_name in WRITE_TOOLS:
            reason = check_write_tool(tool_name, params, root)
            if reason:
                return emit_block(reason)
        elif tool_name in BASH_TOOLS:
            cmd = params.get("command") or args.tool_input
            reason = check_bash(str(cmd), root)
            if reason:
                return emit_block(reason)
        print(json.dumps({"ok": True, "decision": "allow"}, ensure_ascii=False))
        return 0
    except Exception as e:
        return fail_open(e)


if __name__ == "__main__":
    sys.exit(main())
