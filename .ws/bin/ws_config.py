#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_config.py — v3.7 统一配置加载层（Step1 · 单一事实源）。

优先级（高→低）：CLI 显式参数 > 环境变量 (WS_*) > .ws/config.yaml > 代码内建默认。
- .ws/config.yaml 不存在或损坏 → fail-open 回落默认（stderr 提示，不崩溃）；
- Python API：load_config() / get("paths.report_root", default=...)；
- Bash 复用：python3 .ws/bin/ws_config.py get <key> ｜ export-env（供 _lib.sh eval）；
- 纯标准库实现；有 PyYAML 时优先（兜底解析器支持本配置的嵌套 dict/list/标量子集）。

用法：
    python3 .ws/bin/ws_config.py get paths.report_root
    python3 .ws/bin/ws_config.py export-env          # 输出 export WS_*=... 供 shell eval
    python3 .ws/bin/ws_config.py self-test           # 内建自检（优先级链/缺文件 fail-open）
"""
import json
import os
import re
import sys

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(WS_ROOT, ".ws", "config.yaml")
EXAMPLE_PATH = os.path.join(WS_ROOT, ".ws", "config.example.yaml")

# 代码内建默认（与 .ws/config.example.yaml 保持同值；单一事实源以本 dict 为锚）
DEFAULTS = {
    "paths": {
        "report_root": "/data/Report",
        "rawdata_root": "/data/rawdata",
        "database_root": "/data/database",
        "tmp_root": "/data/tmp",
        "reporter_pkg_dir": "/data/InHousePackages/reporter",
        "deliver_subdir_tpl": "Analysis/{date}",
        "readonly_prefixes": ["/data/Report", "/data/rawdata", "/data/database"],
    },
    "org": {
        "preset": "enterprise_batch",
        "product_dir_templates": ["{product}_project_{year}", "{product}_{year}"],
        "batch_id_regex": r"(?<![A-Za-z0-9])(SP20\d{9})(?![0-9])",
        "contract_id_regex": r"(?<![0-9])(9\d{10})(?![0-9])",
        "contract_extract_patterns": [r"(SP[0-9]{5,})", r"(XJYF-[A-Za-z0-9]+)",
                                      r"^[0-9]{8}_(.+)$"],
        # EAL Step1：记忆/配方脱敏额外正则（批号/合同号主正则之外的补充，如 HT 系合同号）
        "sanitize_extra_patterns": [r"\bHT\d{4,}\b"],
        "report_title": "分析报告",
        "report_lang": "zh-CN",
    },
    "board": {"host": "127.0.0.1", "port": 8792, "cmd_timeout_sec": 600},
    "tools": {"python": "python3", "rscript": "Rscript", "archive_format": "tar.gz"},
    "kb": {"dir": ".kb", "git_remote": "",
           # EAL Step1：scope 归一化别名（add/search/list 自动映射，消除碎片）
           # R-10：别名与实盘 .meta.yaml 既有规范码对齐（chip/atac/rnaseq/scatac/cut_tag）
           "scope_aliases": {"cuttag": "cut_tag", "cut-tag": "cut_tag", "cut&tag": "cut_tag",
                             "atac-seq": "atac", "atacseq": "atac",
                             "chip-seq": "chip", "chipseq": "chip", "chip_seq": "chip",
                             "rna-seq": "rnaseq", "sc-atac": "scatac",
                             "workspace-harness": "harness", "data-report": "report"}},
    "backup": {"dir": ".ws/backup", "keep": 10},
    "host": {
        "ide_type": "codebuddy",
        "project_dir_env": "CODEBUDDY_PROJECT_DIR",
        "session_env_vars": ["CODEBUDDY_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID"],
        "session_jsonl_globs": ["~/.codebuddy/projects/*/*.jsonl"],
        "ide_history_globs": ["~/.local/share/CodeBuddyExtension/Data/*/CodeBuddyIDE/*/history/*"],
        "user_agents_dir": "~/.codebuddy/agents",
        "session_scan_max_mb": 64,
    },
    "harness": {
        "max_task_size_mb": 200,
        "project_size_warn_gb": 2.0,
        "min_seal_grade": 0.8,
        "loop_guard_max_failures": 3,
        "loop_guard_max_script_edits": 4,
        # Fuse v3（§6.4）：单轮预算软暂停 + 会话级提醒（不再硬锁）
        "turn_max_tool_calls": 40,
        "turn_warn_tool_calls": 30,
        "session_warn_tool_calls": 200,
        "executor_max_tool_calls": 120,
        "executor_warn_tool_calls": 40,
        "pretool_max_consecutive_blocks": 3,
        "contract_summary_max_lines": 30,
        "model_check_stale_days": 7,
        "gate_sub_timeout_sec": 120,
        "debug_hooks": False,
    },
}

# 环境变量覆盖映射（env 优先级高于 .ws/config.yaml，低于 CLI 显式参数）
ENV_MAP = {
    "WS_REPORT_ROOT": ("paths.report_root", str),
    "WS_RAWDATA_ROOT": ("paths.rawdata_root", str),
    "WS_DATABASE_ROOT": ("paths.database_root", str),
    "WS_TMP_ROOT": ("paths.tmp_root", str),
    "WS_DELIVER_SUBDIR": ("paths.deliver_subdir_tpl", str),
    "WS_READONLY_PATHS": ("paths.readonly_prefixes", "list"),
    "WS_ORG_PRESET": ("org.preset", str),
    "WS_REPORT_LANG": ("org.report_lang", str),
    "WS_BOARD_HOST": ("board.host", str),
    "WS_BOARD_PORT": ("board.port", int),
    "WS_BOARD_TIMEOUT": ("board.cmd_timeout_sec", int),
    "WS_PYTHON": ("tools.python", str),
    "WS_RSCRIPT": ("tools.rscript", str),
    "WS_PACK_FORMAT": ("tools.archive_format", str),
    "WS_KB_DIR": ("kb.dir", str),
    "WS_KB_REMOTE": ("kb.git_remote", str),
    "WS_BACKUP_DIR": ("backup.dir", str),
    "WS_BACKUP_KEEP": ("backup.keep", int),
    "WS_HOST_IDE": ("host.ide_type", str),
    "WS_SESSION_GLOBS": ("host.session_jsonl_globs", "list"),
    "WS_MAX_TASK_MB": ("harness.max_task_size_mb", int),
    "WS_PROJECT_WARN_GB": ("harness.project_size_warn_gb", float),
    "WS_MIN_SEAL_GRADE": ("harness.min_seal_grade", float),
    "WS_LOOP_MAX_FAIL": ("harness.loop_guard_max_failures", int),
    "WS_LOOP_MAX_EDIT": ("harness.loop_guard_max_script_edits", int),
    # Fuse v3（§6.4）：单轮/会话预算阈值 env 覆写（测试与临时调参用）
    "WS_TURN_MAX": ("harness.turn_max_tool_calls", int),
    "WS_TURN_WARN": ("harness.turn_warn_tool_calls", int),
    "WS_SESSION_WARN": ("harness.session_warn_tool_calls", int),
    "WS_REPORTER_PKG": ("paths.reporter_pkg_dir", str),
    "KB_HOOK_DEBUG": ("harness.debug_hooks", "bool"),
}


def _deep_merge(base, over):
    """dict 深合并：over 覆写 base；嵌套 dict 递归，其余整体替换。"""
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _parse_scalar(tok):
    t = tok.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        return t[1:-1]
    low = t.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "~", ""):
        return None
    for cast in (int, float):
        try:
            return cast(t)
        except ValueError:
            pass
    return t


def _minimal_yaml(text):
    """纯标准库兜底解析：支持本配置子集（嵌套 dict / '- ' 列表 / 标量）。
    复杂 YAML 请安装 PyYAML（优先走 yaml.safe_load）。

    BUG-V37-3 修复：`key:` 空值占位 dict 带 _pend_list 标记——写入首个子键时摘除标记
    （是映射）；首个 '- ' 列表项到达时把占位 dict 原地替换为 list（是列表）；
    收尾 _resolve_pendings 只把"标记且无任何子键"的空块转 {}，绝不误转 []。
    旧版无条件 return [] 曾把全部 section 清空（无 PyYAML 环境配置 100% 丢失）。"""
    root = {}
    # 栈元素 (indent, container, parent, key_in_parent)；parent/key 供列表原地替换用
    stack = [(-1, root, None, None)]
    for raw in text.splitlines():
        line = _strip_inline_comment(raw).rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        s = line.strip()
        is_item = s.startswith("- ")
        # 弹栈：更深缩进留在当前容器；同缩进的 '- ' 且栈顶已是 list 则继续追加；
        # 其余同缩进/更浅缩进（兄弟键或父级）一律弹到父容器
        while len(stack) > 1:
            top_indent = stack[-1][0]
            if indent > top_indent:
                break
            if indent == top_indent and is_item and isinstance(stack[-1][1], list):
                break
            stack.pop()
        parent = stack[-1][1]
        if is_item:
            if isinstance(parent, list):
                parent.append(_parse_scalar(s[2:]))
                continue
            if (isinstance(parent, dict) and parent.get("_pend_list")
                    and len(parent) == 1 and stack[-1][2] is not None):
                # 占位确认是列表：在父 dict 中原地替换为 list，栈顶容器同步换入（保留键缩进）
                lst = []
                stack[-1] = (stack[-1][0], lst, stack[-1][2], stack[-1][3])
                stack[-1][2][stack[-1][3]] = lst
                lst.append(_parse_scalar(s[2:]))
            continue                      # 孤儿列表项（本子集不含），忽略
        m = re.match(r"^([^:]+):\s*(.*)$", s)
        if not m:
            continue
        key, val = m.group(1).strip(), m.group(2).strip()
        if val == "":
            child = {"_pend_list": True}  # 待定：后续写入子键→映射；'- '→列表
            parent[key] = child
            stack.append((indent, child, parent, key))
        else:
            if not isinstance(parent, dict):
                continue              # 列表容器下出现键值行（非法子集），忽略
            parent[key] = _parse_scalar(val)
            parent.pop("_pend_list", None)   # 已确认是映射，摘除待定标记
    return _resolve_pendings(root)


def _resolve_pendings(node):
    if isinstance(node, dict):
        node.pop("_pend_list", None)
        return {k: _resolve_pendings(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve_pendings(v) for v in node]
    return node


def _strip_inline_comment(raw):
    """剥离行尾注释：仅当 # 位于行首或前一个字符是空白符时视为注释。
    值内紧贴字符的 #（如 URL 片段 http://x/#frag）不受影响；引号内含"空格+#"
    属本配置子集之外的已知限制（PyYAML 路径不受影响）。"""
    i = raw.find("#")
    while i != -1:
        if i == 0 or raw[i - 1] in (" ", "\t"):
            return raw[:i]
        i = raw.find("#", i + 1)
    return raw


def _load_yaml_file(path):
    try:
        import yaml
        with open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    except ImportError:
        with open(path, encoding="utf-8") as fh:
            return _minimal_yaml(fh.read())


def load_config(root=None, use_env=True):
    """加载合并后配置：内建默认 ← .ws/config.yaml ← 环境变量覆盖。fail-open。"""
    cfg_path = CONFIG_PATH if root is None else os.path.join(root, ".ws", "config.yaml")
    merged = json.loads(json.dumps(DEFAULTS))    # 深拷贝
    if os.path.isfile(cfg_path):
        try:
            merged = _deep_merge(merged, _load_yaml_file(cfg_path))
        except Exception as e:
            sys.stderr.write("[ws_config] fail-open: %s 解析失败（%s），回落默认\n"
                             % (cfg_path, e))
    elif root is None and os.path.isfile(EXAMPLE_PATH):
        sys.stderr.write("[ws_config] 提示: 无 .ws/config.yaml，使用内建默认"
                         "（模板见 .ws/config.example.yaml）\n")
    if use_env:
        for env, (key, cast) in ENV_MAP.items():
            v = os.environ.get(env)
            if v is None or v == "":
                continue
            try:
                if cast == "list":
                    val = [x.strip() for x in v.split(",") if x.strip()]
                elif cast == "bool":
                    val = v.lower() in ("1", "true", "yes", "on")
                else:
                    val = cast(v)
            except (ValueError, TypeError):
                sys.stderr.write("[ws_config] fail-open: %s=%r 类型转换失败，忽略\n"
                                 % (env, v))
                continue
            merged = _set_path(merged, key, val)
    return merged


def _set_path(cfg, dotted, value):
    keys = dotted.split(".")
    node = cfg
    for k in keys[:-1]:
        node = node.setdefault(k, {})
    node[keys[-1]] = value
    return cfg


def get(key, default=None, root=None, use_env=True):
    cfg = load_config(root=root, use_env=use_env)
    node = cfg
    for part in key.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return default
    return node


def cmd_export_env():
    """输出 export 行（供 _lib.sh eval）。
    优先级保护：已在环境中的变量不覆写（env > config.yaml > 默认）。"""
    cfg = load_config()
    lines = ["# generated by ws_config.py export-env（勿手工编辑；已存在的环境变量不覆写）"]
    for env, (key, _cast) in sorted(ENV_MAP.items()):
        if os.environ.get(env) is not None:
            continue          # env 已设置（含显式空串）→ 保持不动（优先级高于 config）
        v = _walk(cfg, key)
        if v is None:
            continue
        if isinstance(v, list):
            v = ",".join(str(x) for x in v)
        elif isinstance(v, bool):
            v = "true" if v else "false"
        lines.append("export %s='%s'" % (env, str(v).replace("'", "'\\''")))
    print("\n".join(lines))
    return 0


def _walk(cfg, dotted):
    node = cfg
    for part in dotted.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return node


def cmd_self_test():
    """自检：默认回落 / 差量覆写 / 环境变量覆盖优先 / fail-open。"""
    results = []
    # 1) 内建默认（绕过 env）
    v = get("paths.report_root", use_env=False)
    results.append(("内建默认 paths.report_root", v == "/data/Report", repr(v)))
    # 2) 本机 config.yaml 差量覆写（kb.git_remote）
    v = get("kb.git_remote", use_env=False)
    results.append(("config.yaml 差量覆写 kb.git_remote", isinstance(v, str), repr(v)))
    v2 = get("board.port", use_env=False)     # 未覆写字段继承默认
    results.append(("未覆写字段继承默认 board.port", v2 == 8792, repr(v2)))
    # 3) 环境变量覆盖优先
    os.environ["WS_BOARD_PORT"] = "9999"
    v = get("board.port", use_env=True)
    results.append(("环境变量覆盖 board.port", v == 9999, repr(v)))
    os.environ.pop("WS_BOARD_PORT", None)
    # 4) 缺文件 fail-open（指向无配置的临时 root）
    tmp_root = os.path.join(os.environ.get("WS_TMP_ROOT", "/data/tmp"),
                            "ws_config_selftest")
    os.makedirs(tmp_root, exist_ok=True)
    v = get("board.port", root=tmp_root, use_env=False)
    results.append(("缺 config.yaml fail-open", v == 8792, repr(v)))
    # 5) 损坏文件 fail-open
    os.makedirs(os.path.join(tmp_root, ".ws"), exist_ok=True)
    with open(os.path.join(tmp_root, ".ws", "config.yaml"), "w") as fh:
        fh.write("\t:-: broken\n")
    v = get("board.port", root=tmp_root, use_env=False)
    results.append(("损坏 config.yaml fail-open", v == 8792, repr(v)))
    shutil_ignore = tmp_root
    import shutil
    shutil.rmtree(shutil_ignore, ignore_errors=True)
    # 6) BUG-V37-3：_minimal_yaml 兜底解析器全文解析 example（无 PyYAML 环境的唯一生命线）
    try:
        md = _minimal_yaml(open(EXAMPLE_PATH, encoding="utf-8").read())
        p = md.get("paths")
        results.append(("minimal_yaml paths 为映射且 report_root 正确",
                        isinstance(p, dict) and p.get("report_root") == "/data/Report", repr(p)[:60]))
        rp = (p or {}).get("readonly_prefixes")
        results.append(("minimal_yaml readonly_prefixes 列表解析",
                        isinstance(rp, list) and len(rp) == 3, repr(rp)))
        otpl = (md.get("org") or {}).get("product_dir_templates")
        results.append(("minimal_yaml product_dir_templates 列表解析",
                        isinstance(otpl, list) and len(otpl) == 2, repr(otpl)))
        # 反例：值内紧贴字符的 # 不被当注释截断
        md2 = _minimal_yaml('u: http://x/#frag\n')
        results.append(("minimal_yaml 值内 # 不截断",
                        md2.get("u") == "http://x/#frag", repr(md2.get("u"))))
        # 反例：纯空块 `key:` 不误转列表
        md3 = _minimal_yaml("a:\n")
        results.append(("minimal_yaml 空块为映射", md3.get("a") == {}, repr(md3.get("a"))))
    except Exception as e:
        results.append(("minimal_yaml 兜底解析器", False, repr(e)))
    ok = True
    for name, passed, detail in results:
        print("[%s] %s  %s" % ("PASS" if passed else "FAIL", name, detail))
        ok = ok and passed
    print("self-test: %s" % ("ALL PASS" if ok else "FAILED"))
    return 0 if ok else 1


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "get":
        key = argv[1] if len(argv) > 1 else ""
        root = argv[argv.index("--root") + 1] if "--root" in argv else None
        v = get(key, default=None, root=root)
        if isinstance(v, (dict, list)) or v is None:
            print(json.dumps(v, ensure_ascii=False))
        else:
            print(v)
        return 0
    if argv[0] == "export-env":
        return cmd_export_env()
    if argv[0] == "self-test":
        return cmd_self_test()
    print("[error] 未知子命令: %s（get/export-env/self-test）" % argv[0])
    return 2


if __name__ == "__main__":
    sys.exit(main())
