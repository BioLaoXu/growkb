#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_script_snapshot.py — P2 脚本覆写前自动快照（任务卡 20261212_p2-snap-halt）。

职责：在写类工具（write_to_file/replace_in_file/execute_bash）真正覆写任务卡
scripts/ 下已存在的 NN_*.{R,py,sh} 之前，把当前版本复制一份到
<task>/.ws_state/backups/<script>.bak（单份，覆写保留最近一次可运行快照），
使换模型/回滚操作 10 秒可逆（蓝图防线 4 · P2）。

铁律：
- **永不拦截**：任何情况下 exit 0，绝不返回 block / 非零码；
  快照失败只写 stderr 提示，不影响守卫链放行。
- 只覆盖「已存在文件」的覆写（新建文件无快照意义）。
- 只覆盖任务卡 scripts/ 目录（有 .meta.yaml + .ws_state/ 的任务卡），
  workspace 其他位置与卡外路径一律不触发。

用法（由 ws_hooks_dispatch.py 在守卫链全部放行后调用）：
  ws_script_snapshot.py pre-tool-use --tool-name <canonical> --tool-input '<json>'
也支持从 stdin 读 CodeBuddy PreToolUse 原始 JSON（--tool-name/--tool-input 缺省时）。
单跑自检：python3 ws_script_snapshot.py selftest
"""
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime

BIN_DIR = os.path.dirname(os.path.abspath(__file__))
WS_ROOT = os.path.dirname(os.path.dirname(BIN_DIR))

# 写类工具（canonical 名，与 ws_hooks_dispatch.TOOL_NAME_ALIASES 对齐）
WRITE_TOOLS = ("write_to_file", "replace_in_file", "execute_bash")
# 写类工具目标路径候选键（与 DGM 防线 2 同款四键）
PATH_KEYS = ("filePath", "target_file", "file_path", "path")
# 任务卡 scripts/ 下的脚本命名：NN_<domain>_<action>.<ext>
SCRIPT_BASENAME_RE = re.compile(r"^\d{2}_\w+.*\.(R|py|sh)$")
# bash 命令文本里的路径候选（含/不含目录前缀均可）
PATH_TOKEN_RE = re.compile(r"[/\w.-]+\.(?:R|py|sh)\b")
# bash 写动词→目标判定（模板字符串：{TARGET} 注入 re.escape 后的目标 token）。
# 精度取向：快照是纯增益动作（多拍无害、漏拍有损），故 cp/mv 等允许多源段；
# sed -i 允许 ≤3 个中间参数（sed 表达式/备份后缀/-e 块）后再跟目标。
BASH_WRITE_TMPL = (
    r"(?:>>?\s*{TARGET}"
    r"|(?<![-\w])(?:tee|cp|mv|rsync|install)\s+(?:-{1,2}[\w-]+\s+)*[^;\n|&]*\s{TARGET}\b"
    r"|sed\s+(?:-{1,2}[\w.-]+\s+)*-i[\w.]*\s+(?:\S+\s+){0,3}{TARGET}\b"
    r"|dd\s+of={TARGET}\b)")


def _load_stdin_obj() -> dict:
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    except Exception:
        raw = ""
    try:
        obj = json.loads(raw.strip()) if raw.strip() else {}
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _pick_payload(args) -> tuple:
    """返回 (canonical_tool, tool_text)。tool_text = 路径参数或命令文本。"""
    tool = ""
    text = ""
    i = 1
    while i < len(args):
        if args[i] == "--tool-name" and i + 1 < len(args):
            tool = args[i + 1]; i += 2
        elif args[i] == "--tool-input" and i + 1 < len(args):
            text = args[i + 1]; i += 2
        else:
            i += 1
    if not tool or not text or text == "{}":
        obj = _load_stdin_obj()
        if obj:
            if not tool:
                tool = str(obj.get("tool_name") or obj.get("toolName") or "")
            if not text or text == "{}":
                ti = obj.get("tool_input") or obj.get("toolInput") or {}
                text = ti if isinstance(ti, str) else json.dumps(ti, ensure_ascii=False)
    # tool_input 是 JSON 时取出路径/命令键，避免把 content 全文当命令扫
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            if tool in ("write_to_file", "replace_in_file"):
                for k in PATH_KEYS:
                    if obj.get(k):
                        text = str(obj[k]); break
            elif tool in ("execute_bash", "Bash", "execute_command"):
                text = str(obj.get("command") or text)
    except Exception:
        pass
    return tool, text


def _find_task_dir(path: str) -> str:
    """从路径逐级上溯找含 .meta.yaml 的任务卡目录（最多 10 层）。"""
    cur = os.path.dirname(os.path.abspath(path)) if os.path.exists(path) \
        else os.path.abspath(path)
    if os.path.isfile(cur):
        cur = os.path.dirname(cur)
    for _ in range(10):
        if os.path.isfile(os.path.join(cur, ".meta.yaml")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return ""


def _resolve(ws_rel_or_abs: str) -> str:
    """相对路径按 workspace 根解析；绝对路径原样返回。"""
    if os.path.isabs(ws_rel_or_abs):
        return os.path.normpath(ws_rel_or_abs)
    return os.path.normpath(os.path.join(WS_ROOT, ws_rel_or_abs))


def _candidate_paths(tool: str, text: str) -> list:
    """从工具输入提取覆写目标候选（绝对/相对路径列表，去重保序）。"""
    cands = []
    seen = set()

    def _add(tok):
        tok = tok.strip()
        if tok and tok not in seen:
            seen.add(tok)
            cands.append(tok)

    if tool in ("write_to_file", "replace_in_file"):
        if text.strip():
            _add(text)
    elif tool in ("execute_bash", "Bash", "execute_command"):
        # 逐 token 试「写动词后紧跟目标」，只有命中写动词形态才收
        for tok in PATH_TOKEN_RE.findall(text or ""):
            if re.search(BASH_WRITE_TMPL.replace("{TARGET}", re.escape(tok)), text):
                _add(tok)
    return cands


def snapshot(tool: str, text: str, stderr_warn: bool = True) -> int:
    """主入口：命中覆写条件则复制快照；永远返回 0。
    FIX-P1-07：不要求 .ws_state/ 预先存在（有 .meta.yaml 的卡按需建 backups）；
    return 移出循环——单条 Bash 涉及多脚本时全量备份。"""
    try:
        if not tool or tool not in WRITE_TOOLS or not text:
            return 0
        seen_real = set()
        for cand in _candidate_paths(tool, text):
            path = _resolve(cand)
            real = os.path.realpath(path)
            if real in seen_real:
                continue                      # realpath 去重（同文件多写法只拍一次）
            seen_real.add(real)
            base = os.path.basename(path)
            if not SCRIPT_BASENAME_RE.match(base):
                continue
            task_dir = _find_task_dir(path)
            if not task_dir:
                continue
            scripts_dir = os.path.join(task_dir, "scripts")
            if not os.path.isfile(path):
                continue                      # 新建文件，无既有版本可保
            if not real.startswith(os.path.realpath(scripts_dir) + os.sep):
                continue                      # 只保任务卡 scripts/ 下
            # FIX-P1-07：有 .meta.yaml 即视为任务卡，.ws_state/backups 按需创建
            bdir = os.path.join(task_dir, ".ws_state", "backups")
            os.makedirs(bdir, exist_ok=True)
            dst = os.path.join(bdir, base + ".bak")
            shutil.copy2(path, dst)
            sha = hashlib.sha256(open(dst, "rb").read()).hexdigest()[:16]
            with open(os.path.join(bdir, "snapshots.log"), "a", encoding="utf-8") as fh:
                fh.write("%s\t%s\t%s\t%s\n" % (
                    datetime.now().isoformat(timespec="seconds"), tool,
                    os.path.relpath(path, task_dir), sha))
            if stderr_warn:
                sys.stderr.write("[ws_script_snapshot] 已快照 %s → %s\n"
                                 % (os.path.relpath(path, task_dir), dst))
    except Exception as exc:                  # noqa: BLE001 — 永不因快照失败阻断
        if stderr_warn:
            sys.stderr.write("[ws_script_snapshot] 快照失败（忽略，不阻断）：%s\n" % exc)
    return 0


def _selftest() -> int:
    """合成任务卡上直接调 snapshot() 的最小自检（不依赖钩子）。"""
    import tempfile
    # 全局临时区约定：优先 WS_TMP_ROOT / /data/tmp，不落系统 /tmp
    tmp = tempfile.mkdtemp(prefix="ws_snap_selftest_",
                           dir=os.environ.get("WS_TMP_ROOT") or "/data/tmp")
    task = os.path.join(tmp, "t1")
    os.makedirs(os.path.join(task, "scripts"))
    os.makedirs(os.path.join(task, ".ws_state"))
    open(os.path.join(task, ".meta.yaml"), "w").write("task_id: t1\n")
    sp = os.path.join(task, "scripts", "01_qc_stat.R")
    open(sp, "w").write("v1\n")
    rc1 = snapshot("write_to_file", sp, stderr_warn=True)
    bak = os.path.join(task, ".ws_state", "backups", "01_qc_stat.R.bak")
    ok1 = rc1 == 0 and open(bak).read() == "v1\n"
    open(sp, "w").write("v2\n")
    snapshot("write_to_file", sp, stderr_warn=False)
    ok2 = open(bak).read() == "v2\n"          # 单份：覆写保留最近一次
    # 新建文件不触发（PreToolUse 时点文件尚不存在）
    snapshot("replace_in_file", os.path.join(task, "scripts", "02_new_step.R"),
             stderr_warn=False)
    ok3 = not os.path.exists(os.path.join(
        task, ".ws_state", "backups", "02_new_step.R.bak"))
    # 卡外路径不触发
    outside = os.path.join(tmp, "loose_01_x.R")
    open(outside, "w").write("y")
    snapshot("execute_bash", "cat %s > %s" % (sp, outside), stderr_warn=False)
    ok4 = not os.path.exists(os.path.join(
        task, ".ws_state", "backups", "loose_01_x.R.bak"))
    # bash 写动词命中（sed -i 改卡内既有脚本）——用 snapshots.log 行数实断言
    log = os.path.join(task, ".ws_state", "backups", "snapshots.log")
    n0 = len(open(log, encoding="utf-8").read().splitlines())
    snapshot("execute_bash", "sed -i 's/v2/v3/g' %s" % sp, stderr_warn=False)
    lines = open(log, encoding="utf-8").read().splitlines()
    ok5 = (len(lines) == n0 + 1 and lines[-1].split("\t")[1] == "execute_bash")
    # bash 纯读命令不触发
    snapshot("execute_bash", "cat %s | head" % sp, stderr_warn=False)
    ok6 = len(open(log, encoding="utf-8").read().splitlines()) == n0 + 1
    # FIX-P1-07：无 .ws_state/ 的新卡按需建 backups，且单条 Bash 多脚本全量备份
    task2 = os.path.join(tmp, "t2")
    os.makedirs(os.path.join(task2, "scripts"))
    open(os.path.join(task2, ".meta.yaml"), "w").write("task_id: t2\n")
    s1 = os.path.join(task2, "scripts", "01_qc_stat.R")
    s2 = os.path.join(task2, "scripts", "02_align.sh")
    open(s1, "w").write("a\n")
    open(s2, "w").write("b\n")
    snapshot("execute_bash", "cp %s %s.bak && cp %s %s.bak"
             % (s1, s1, s2, s2), stderr_warn=False)
    bdir2 = os.path.join(task2, ".ws_state", "backups")
    ok7 = (os.path.isfile(os.path.join(bdir2, "01_qc_stat.R.bak"))
           and os.path.isfile(os.path.join(bdir2, "02_align.sh.bak")))
    shutil.rmtree(tmp)
    verdict = all((ok1, ok2, ok3, ok4, ok5, ok6, ok7))
    print("selftest %s (v1_bak=%s overwrite=%s newfile_skip=%s outside_skip=%s "
          "bash_sed=%s bash_readonly_skip=%s p1_07_multi=%s)"
          % ("PASS" if verdict else "FAIL", ok1, ok2, ok3, ok4, ok5, ok6, ok7))
    return 0 if verdict else 1


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        return _selftest()
    tool, text = _pick_payload(sys.argv)
    return snapshot(tool, text)               # 永远 exit 0


if __name__ == "__main__":
    sys.exit(main())
