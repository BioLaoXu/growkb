#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_loop_guard.py — PostToolUse 熔断守卫 v2（蓝图 Part III 防线 1/2）。

挂在 .codebuddy/settings.json 的 PostToolUse（matcher 双端命名兼容）。
会话级状态写 $WS_TMP_ROOT/ws_loop_state_<sid>.json（默认 /data/tmp），
fcntl.flock 加锁防并行写坏；任务级证据落 <task>/.ws_state/loop_events.jsonl。

v2 两级熔断（修复 EX-1/EX-2/EX-3/EX-6）：
- Level 1（trip_count=1，软熔断）：连续失败 >=3 / 同脚本连改 >=4 /
  同一错误指纹重复 >=3 → 注入警告，但【不清零计数器】，trip_count 持久累加；
- Level 2（物理硬锁）：trip_count >= 2、或 Fast-Fail 命中（rc 137/-9/139/124、
  stderr 命中 No space left on device / Cannot allocate memory / Read-only
  file system）、或总步数达 harness.executor_max_tool_calls → 写
  <task>/.ws_state/.executor_halted.json（任务级）与会话级
  $WS_TMP_ROOT/ws_executor_halted_<sid>.json；由 ws_hooks_dispatch.py 在
  PreToolUse 见锁即 exit 2 强制逼停。

v2 精准清零（修复 EX-2）：仅当 Bash 命令实际运行了 script_edits 中的该脚本
（命令文本包含脚本 basename）且 rc==0 才清该脚本的编辑计数；ls/head/cat/
ws_table_peek.py 等旁路命令不再误清零。

严格 fail-open：状态读写/解析异常绝不阻塞工具返回。

解锁：python3 ws_loop_guard.py reset --task-dir <任务目录> [--session <sid>]
"""
import argparse
import datetime
import fcntl
import json
import os
import re
import sys
import time

# v3.7 Step2：临时根目录单一参数（env > 配置 paths.tmp_root > /data/tmp，禁写根分区 /tmp）
# v2：熔断阈值接配置（env WS_LOOP_MAX_FAIL/WS_LOOP_MAX_EDIT > harness.* > 内建 3/4）
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ws_config as _cfg
    WS_TMP_ROOT = os.environ.get("WS_TMP_ROOT") or _cfg.get("paths.tmp_root",
                                                            default="/data/tmp")
    MAX_CONSEC_FAIL = int(_cfg.get("harness.loop_guard_max_failures",
                                   default=3) or 3)
    MAX_SCRIPT_EDITS = int(_cfg.get("harness.loop_guard_max_script_edits",
                                    default=4) or 4)
    MAX_TOOL_CALLS = int(_cfg.get("harness.executor_max_tool_calls",
                                  default=50) or 50)
except Exception:
    WS_TMP_ROOT = os.environ.get("WS_TMP_ROOT", "/data/tmp")
    MAX_CONSEC_FAIL, MAX_SCRIPT_EDITS, MAX_TOOL_CALLS = 3, 4, 50

MAX_TRIP_FOR_HALT = 2          # Level 2：第 2 次熔断即物理锁
MAX_ERR_FP_REPEAT = 3          # 同一错误指纹重复 >=3 次 → Level 1

BASH_TOOLS = {"bash", "execute_bash", "execute_command", "run_command"}
WRITE_TOOLS = {"write_to_file", "edit_file", "replace_in_file", "write", "edit"}

FATAL_PATTERNS = (
    "no space left on device",
    "cannot allocate memory",
    "read-only file system",
    "out of memory",
    "input file missing",       # 原始输入断链（fail-fast 语义）
    "no such file or directory: input",
)

LOOP_FAIL_MSG = (
    "⚠️ 连续失败熔断：检测到本会话连续 ≥%d 次命令/脚本退出失败。"
    "严禁继续试错或私自更换分析方法/放宽阈值/删除报错样本，"
    "立即停止并向用户汇报「现象 → 根因 → 候选方案（含回滚方式）」。"
) % MAX_CONSEC_FAIL
LOOP_EDIT_MSG = (
    "⚠️ 返工熔断：检测到对同一脚本连续 ≥%d 次修改仍未经过成功执行验证。"
    "严禁继续盲改碰运气或私自换方法，立即停止并向用户汇报「现象 → 根因 → 候选方案」。"
) % MAX_SCRIPT_EDITS
LOOP_FP_MSG = (
    "⚠️ 重复错误熔断：同一错误指纹已连续重复 ≥%d 次（含退出码 0 但结果异常的空转）。"
    "立即停止并向用户汇报「现象 → 根因 → 候选方案」。"
) % MAX_ERR_FP_REPEAT
HALT_MSG = (
    "🛑 执行已被物理熔断（Level 2）：.executor_halted.json 已落盘，"
    "后续 Write/Edit/Bash 一律被 PreToolUse 拦截（exit 2）。"
    "仅主控升档（bio-executor-pro 接管）或人工确认后执行"
    "「python3 .ws/bin/ws_loop_guard.py reset --task-dir <任务目录>」解锁。"
)


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _load_state(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _extract_exit_code(obj):
    """从 PostToolUse tool_response 中尽力提取退出码；拿不到返回 None（fail-open）。"""
    resp = obj.get("tool_response") or obj.get("toolResponse") or {}
    if isinstance(resp, str):
        m = re.search(r"(?:exit[_ ]?code|returncode|rc)\D{0,5}(-?\d+)", resp, re.I)
        return int(m.group(1)) if m else None
    if isinstance(resp, dict):
        for key in ("exit_code", "exitCode", "returncode", "return_code", "rc", "code"):
            v = resp.get(key)
            if isinstance(v, (int, float)):
                return int(v)
        # v3.7 修复（BUG-6.5）：宿主只传 is_error 布尔（无数字退出码）的形态计入
        if resp.get("is_error") or resp.get("isError"):
            return 1
        # 文本形态（content/stderr/output）里带 exit code 信息的也计入
        for key in ("content", "stderr", "output"):
            v = resp.get(key)
            if isinstance(v, str):
                m = re.search(r"(?:exit[_ ]?code|returncode|rc)\D{0,5}(-?\d+)", v, re.I)
                if m:
                    return int(m.group(1))
        # 嵌套一层
        for v in resp.values():
            if isinstance(v, dict):
                for key in ("exit_code", "exitCode", "returncode", "rc"):
                    iv = v.get(key)
                    if isinstance(iv, (int, float)):
                        return int(iv)
    return None


def _extract_text(obj):
    """提取 tool_response 的文本形态（用于错误指纹与致命错误识别），无则空串。"""
    resp = obj.get("tool_response") or obj.get("toolResponse") or {}
    if isinstance(resp, str):
        return resp
    if isinstance(resp, dict):
        for key in ("stderr", "content", "output", "error", "message"):
            v = resp.get(key)
            if isinstance(v, str) and v.strip():
                return v
        for v in resp.values():
            if isinstance(v, dict):
                for key in ("stderr", "content", "output", "error"):
                    if isinstance(v.get(key), str) and v[key].strip():
                        return v[key]
    return ""


def _extract_file_path(obj):
    ti = obj.get("tool_input") or obj.get("toolInput") or {}
    if isinstance(ti, dict):
        for key in ("file_path", "filePath", "path"):
            v = ti.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def _extract_command(obj):
    ti = obj.get("tool_input") or obj.get("toolInput") or {}
    if isinstance(ti, dict):
        for key in ("command", "cmd", "script"):
            v = ti.get(key)
            if isinstance(v, str):
                return v
    return ""


def _error_fingerprint(text):
    """归一化错误文本为短指纹：取含 error/fail/异常关键字的第一个非空行。"""
    for line in (text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if re.search(r"error|fail|exception|traceback|警告|错误|失败", s, re.I) or len(text.splitlines()) == 1:
            return re.sub(r"\s+", " ", s)[:160]
    return ""


def _infer_task_dir(*texts):
    """从工具输入文本中推断任务目录：找含 .meta.yaml 的祖先目录（最多上溯 8 层）。"""
    cand = []
    for t in texts:
        if not t:
            continue
        cand.extend(re.findall(r"(?:/[\w.-]+){2,}", str(t)))
        cand.extend(re.findall(r"[\w.-]+/[\w.-]+(?:/[\w.-]+)*", str(t)))
    for p in cand:
        p = p.rstrip("/")
        cur = p if p.startswith("/") else None
        # 相对路径锚到工作区根（本脚本位于 <ws>/.ws/bin/）
        ws_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        probes = [cur] if cur else []
        probes.append(os.path.join(ws_root, p))
        for base in probes:
            # 逐级上溯到最近的已存在祖先（路径可能尚未创建），再继续找 .meta.yaml
            cur2 = base
            while cur2 and not os.path.exists(cur2):
                parent = os.path.dirname(cur2)
                if parent == cur2:
                    cur2 = None
                    break
                cur2 = parent
            if not cur2:
                continue
            cur2 = cur2 if os.path.isdir(cur2) else os.path.dirname(cur2)
            for _ in range(8):
                if os.path.isfile(os.path.join(cur2, ".meta.yaml")):
                    return cur2
                parent = os.path.dirname(cur2)
                if parent == cur2:
                    break
                cur2 = parent
    return ""


def _write_event(task_dir, event, detail):
    """熔断事件落任务卡 .ws_state/loop_events.jsonl（任务目录未知时静默跳过）。"""
    if not task_dir:
        return
    try:
        st = os.path.join(task_dir, ".ws_state")
        os.makedirs(st, exist_ok=True)
        with open(os.path.join(st, "loop_events.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": _now(), "event": event, "detail": detail},
                                ensure_ascii=False) + "\n")
    except Exception:
        pass


def _write_halt(task_dir, sid, reason):
    """Level 2 物理锁：任务级 + 会话级双落盘。"""
    payload = {"halted": True, "reason": reason, "ts": _now(), "session": sid}
    if task_dir:
        try:
            st = os.path.join(task_dir, ".ws_state")
            os.makedirs(st, exist_ok=True)
            with open(os.path.join(st, ".executor_halted.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=1)
        except Exception:
            pass
    try:
        os.makedirs(WS_TMP_ROOT, exist_ok=True)
        with open(os.path.join(WS_TMP_ROOT,
                               "ws_executor_halted_%s.json" % sid), "w",
                  encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


def _precise_clear(script_edits, command):
    """v2 精准清零：命令文本实际引用了脚本 basename 才清该脚本计数。"""
    words = set(re.findall(r"[\w.-]+\.[RrPp][yRr]?|[\w.-]+\.(?:sh|R|py|py3)", command or ""))
    cleared = []
    for fp in list(script_edits.keys()):
        base = os.path.basename(fp.replace("\\", "/"))
        if base and re.search(r"(?:^|[\s/'\";])%s(?:[\s/'\";]|$)" % re.escape(base), command or ""):
            del script_edits[fp]
            cleared.append(base)
    return cleared


def _level1(alerts, state, kind, task_dir, sid, detail):
    """Level 1 软熔断：注入警告、trip_count+1、落事件，不清零计数器。"""
    state["trip_count"] = int(state.get("trip_count", 0)) + 1
    alerts.append({"kind": kind, "msg": detail["msg"]})
    _write_event(task_dir, "level1_trip",
                 {"session": sid, "kind": kind, "trip_count": state["trip_count"],
                  **detail})
    if int(state["trip_count"]) >= MAX_TRIP_FOR_HALT:
        return True
    return False


def main():
    # 子命令模式：reset 解锁
    if len(sys.argv) > 1 and sys.argv[1] == "reset":
        ap = argparse.ArgumentParser(prog="ws_loop_guard.py reset")
        ap.add_argument("--task-dir", required=True)
        ap.add_argument("--session", default="")
        a = ap.parse_args(sys.argv[2:])
        removed = []
        tlock = os.path.join(a.task_dir, ".ws_state", ".executor_halted.json")
        if os.path.exists(tlock):
            os.remove(tlock)
            removed.append(tlock)
        for f in os.listdir(WS_TMP_ROOT) if os.path.isdir(WS_TMP_ROOT) else []:
            if not f.endswith(".json"):
                continue
            # 熔断锁 + 步数/熔断计数一并清理（否则解锁后首个写类动作立即再触锁）
            if not (f.startswith("ws_executor_halted_")
                    or f.startswith("ws_toolcalls_")
                    or f.startswith("ws_loop_state_")
                    or f.startswith("ws_blocks_")):
                continue
            if a.session and a.session not in f:
                continue
            os.remove(os.path.join(WS_TMP_ROOT, f))
            removed.append(f)
        print(json.dumps({"ok": True, "removed": removed}, ensure_ascii=False))
        return 0

    alerts = []
    halted = False
    try:
        raw = sys.stdin.read() or ""
        try:
            obj = json.loads(raw) if raw.strip() else {}
        except Exception:
            obj = {}
        if not isinstance(obj, dict):
            obj = {}

        sid = str(obj.get("session_id") or obj.get("sessionId")
                  or obj.get("conversation_id")
                  or os.environ.get("CODEBUDDY_SESSION_ID") or "anonymous")
        safe_sid = re.sub(r"[^\w-]", "", sid)[:80] or "anonymous"
        state_path = os.path.join(WS_TMP_ROOT, "ws_loop_state_%s.json" % safe_sid)
        os.makedirs(WS_TMP_ROOT, exist_ok=True)

        tool_name = str(obj.get("tool_name") or obj.get("toolName") or "").lower()

        # 任务目录推断（写文件路径 / 命令文本）
        task_dir = _infer_task_dir(_extract_file_path(obj), _extract_command(obj))

        # flock 加锁读改写状态
        lock_path = state_path + ".lock"
        with open(lock_path, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                state = _load_state(state_path)
                state.setdefault("consec_fail", 0)
                state.setdefault("script_edits", {})
                state.setdefault("trip_count", 0)
                state.setdefault("tool_calls", 0)
                state.setdefault("err_fp_repeat", 0)
                state.setdefault("last_err_fp", "")

                state["tool_calls"] = int(state["tool_calls"]) + 1

                do_halt_reason = ""

                if tool_name in BASH_TOOLS:
                    rc = _extract_exit_code(obj)
                    text = _extract_text(obj)
                    cmd = _extract_command(obj)
                    if rc is None:
                        pass  # 拿不到退出码：不计数，fail-open
                    elif rc == 0:
                        state["consec_fail"] = 0
                        state["err_fp_repeat"] = 0
                        # v2 精准清零：仅清命令实际运行到的脚本
                        _precise_clear(state["script_edits"], cmd)
                    else:
                        state["consec_fail"] = int(state["consec_fail"]) + 1
                        fp_sig = _error_fingerprint(text)
                        if fp_sig and fp_sig == state.get("last_err_fp"):
                            state["err_fp_repeat"] = int(state["err_fp_repeat"]) + 1
                        elif fp_sig:
                            state["last_err_fp"] = fp_sig
                            state["err_fp_repeat"] = 1
                        # 防线 2：致命意外第 1 次即停（Fast-Fail）
                        low = (text or "").lower()
                        fatal = (rc in (137, 124, 139) or rc < 0
                                 or any(p in low for p in FATAL_PATTERNS))
                        if fatal:
                            do_halt_reason = "fast_fail rc=%s" % rc
                        elif int(state["consec_fail"]) >= MAX_CONSEC_FAIL:
                            if _level1(alerts, state, "consec_fail", task_dir,
                                       safe_sid, {"msg": LOOP_FAIL_MSG,
                                                  "consec_fail": state["consec_fail"]}):
                                do_halt_reason = "trip_count>=%d" % MAX_TRIP_FOR_HALT
                        elif int(state.get("err_fp_repeat", 0)) >= MAX_ERR_FP_REPEAT:
                            if _level1(alerts, state, "error_fingerprint", task_dir,
                                       safe_sid, {"msg": LOOP_FP_MSG,
                                                  "fingerprint": state.get("last_err_fp", "")}):
                                do_halt_reason = "trip_count>=%d" % MAX_TRIP_FOR_HALT
                elif tool_name in WRITE_TOOLS:
                    fp = _extract_file_path(obj)
                    # v3.7 修复（BUG-6.5）：相对路径 "scripts/01_x.R" 也计入（旧版只认 /scripts/）
                    norm = fp.replace("\\", "/")
                    if "/scripts/" in norm or norm.startswith("scripts/"):
                        edits = state["script_edits"]
                        edits[fp] = int(edits.get(fp, 0)) + 1
                        if int(edits[fp]) >= MAX_SCRIPT_EDITS:
                            if _level1(alerts, state, "script_edits", task_dir,
                                       safe_sid, {"msg": LOOP_EDIT_MSG,
                                                  "file": fp, "edits": edits[fp]}):
                                do_halt_reason = "trip_count>=%d" % MAX_TRIP_FOR_HALT

                # 防线 1：步数天花板（达标即物理锁）
                if not do_halt_reason and int(state["tool_calls"]) >= MAX_TOOL_CALLS:
                    do_halt_reason = "tool_calls>=%d" % MAX_TOOL_CALLS

                if do_halt_reason:
                    halted = True
                    _write_halt(task_dir, safe_sid, do_halt_reason)
                    _write_event(task_dir, "level2_halt",
                                 {"session": safe_sid, "reason": do_halt_reason,
                                  "trip_count": state.get("trip_count", 0)})
                    alerts = [{"kind": "halt", "msg": HALT_MSG}]

                with open(state_path, "w", encoding="utf-8") as fh:
                    json.dump(state, fh)
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    except Exception as e:
        sys.stderr.write("[ws_loop_guard] fail-open: %s\n" % e)
        print(json.dumps({"continue": True}, ensure_ascii=False))
        return 0

    if alerts:
        ctx = " | ".join(a["msg"] for a in alerts)
        print(json.dumps({
            "continue": True,
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": ctx,
            },
        }, ensure_ascii=False))
    else:
        print(json.dumps({"continue": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
