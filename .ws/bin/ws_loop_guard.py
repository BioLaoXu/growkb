#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_loop_guard.py — PostToolUse 熔断守卫 v3（Fuse v3，蓝图 §6 Track 2/3 判定器）。

挂在 .codebuddy/settings.json 的 PostToolUse（matcher 双端命名兼容）。
状态后端统一为 ws_fuse（$WS_TMP_ROOT/ws_fuse_<sid>.json + .lock，fcntl.flock）；
任务级证据落 <task>/.ws_state/loop_events.jsonl（幂等追加，根治刷屏）。

v3 分工（修复 EX-3/EX-6，对齐权威文档 §6）：
- Track 1（单轮步数预算）已整体移交 ws_hooks_dispatch.py → ws_fuse turn_bump，
  本文件不再维护 tool_calls 计数，也不再因步数触硬锁；
- Track 2（不收敛）：连续失败 >=MAX_CONSEC_FAIL / 同脚本连改 >=MAX_SCRIPT_EDITS /
  同一错误指纹重复 >=MAX_ERR_FP_REPEAT（含 EX-3：rc==0 但输出命中错误特征、
  即"假成功空转"）→ Level 1 警告 + trip_count 持久累加；trip_count>=MAX_TRIP_FOR_HALT
  → Level 2 Hard Halt（reason_type=non_converging），走 ws_fuse.hard_halt 四落盘；
- Track 3（环境致命 Fast-Fail）：rc 137/-9/139/124 或文本命中 FATAL_PATTERNS
  （rc 拿不到时也扫文本）→ 首次即 Hard Halt（reason_type=env_fatal）；
- v3 精准清零：命令按 &&/||/;/| 拆段逐段判定——READONLY_HEAD_RE 只读命令头
  （ls/head/cat/...）拒绝清零；EXEC_HEAD_RE 真实执行段且引用脚本 basename 才清；
- Progress-Aware 衰减：真实成功（rc==0 且输出无错误特征）清空不收敛计数。

严格 fail-open：状态读写/解析异常绝不阻塞工具返回。
注意：Level 2 的 hard_halt 内部会再次打开 ws_fuse 锁，故必须在本次 fuse_state
上下文之外执行，避免同进程嵌套 flock 死锁。

解锁：python3 ws_loop_guard.py reset --task-dir <任务目录> [--session <sid>]
      或 --all-sessions 全清；无任务锁且未指明会话时仅清扫 hard_halted 遗留。
"""
import argparse
import json
import os
import re
import sys

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ws_fuse as fuse
except Exception as _e:                                   # noqa: BLE001 — fail-open
    sys.stderr.write("[ws_loop_guard] ws_fuse import fail-open: %s\n" % _e)
    fuse = None

BASH_TOOLS = {"bash", "execute_bash", "execute_command", "run_command"}
WRITE_TOOLS = {"write_to_file", "edit_file", "replace_in_file", "write", "edit"}

# EX-3：rc==0 但输出仍是错误文本（假成功空转）识别
ERROR_TEXT_RE = re.compile(r"error|fail|exception|traceback|错误|失败|异常", re.I)
PASS_TEXT_RE = re.compile(
    r"\b(?:ok|pass(?:ed)?|success(?:ful)?|done|complete[d]?|all\s+(?:ok|pass)|"
    r"0\s+(?:fail(?:ed|ures)?|error[s]?)|no\s+(?:fail(?:ed|ures)?|error[s]?))\b", re.I)

# v3 精准清零：段落拆分 + 只读命令头拒绝 + 真实执行段识别
SEG_SPLIT_RE = re.compile(r"&&|\|\||;|\|")
READONLY_HEAD_RE = re.compile(
    r"^\s*(?:[A-Za-z_]\w*=\S+\s+)*(?:sudo\s+)?(?:ls|head|tail|cat|less|more|wc|"
    r"grep|egrep|fgrep|rg|awk|sed\s+-n|cut|sort|uniq|find|file|stat|du|df|"
    r"echo|printf|which|type|env|printenv|pwd|sleep|date|true|false|"
    r"git\s+(?:status|log|diff|show|branch)|ws_table_peek\.py)\b")
EXEC_HEAD_RE = re.compile(
    r"^\s*(?:[A-Za-z_]\w*=\S+\s+)*(?:sudo\s+)?(?:(?:nohup|timeout\s+\S+)\s+)?"
    r"(?:python3?|pypy|Rscript|R\b|bash|sh|zsh|dash|ksh|source|\./|/[\w./~-])")

if fuse:
    MAX_CONSEC_FAIL = fuse.MAX_CONSEC_FAIL
    MAX_SCRIPT_EDITS = fuse.MAX_SCRIPT_EDITS
    MAX_TRIP_FOR_HALT = fuse.MAX_TRIP_FOR_HALT
    MAX_ERR_FP_REPEAT = fuse.MAX_ERR_FP_REPEAT
else:
    MAX_CONSEC_FAIL, MAX_SCRIPT_EDITS = 3, 4
    MAX_TRIP_FOR_HALT, MAX_ERR_FP_REPEAT = 2, 3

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
    "🛑 执行已被物理熔断（Level 2 Hard Halt，reason_type=%s）："
    "后续 Write/Edit/Bash 一律被 PreToolUse 拦截（exit 2）。"
    "仅主控升档（bio-executor-pro 接管）或人工确认后执行"
    "「python3 .ws/bin/ws_loop_guard.py reset --task-dir <任务目录>」解锁。"
)


def _now():
    import datetime
    return datetime.datetime.now().isoformat(timespec="seconds")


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
        for key in ("content", "stderr", "output"):
            v = resp.get(key)
            if isinstance(v, str):
                m = re.search(r"(?:exit[_ ]?code|returncode|rc)\D{0,5}(-?\d+)", v, re.I)
                if m:
                    return int(m.group(1))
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
        if re.search(r"error|fail|exception|traceback|错误|失败|异常", s, re.I) \
                or len(text.splitlines()) == 1:
            return re.sub(r"\s+", " ", s)[:160]
    return ""


def _precise_clear(script_edits, command):
    """v3 精准清零：命令按 &&/||/;/| 拆段逐段判定——只读命令头（ls/head/cat/...）
    拒绝；真实执行段（EXEC_HEAD_RE 命中）且引用脚本 basename 才清该脚本计数。"""
    cmd = command or ""
    cleared = []
    if not cmd.strip():
        return cleared
    exec_bases = set()
    for seg in SEG_SPLIT_RE.split(cmd):
        s = seg.strip()
        if not s or READONLY_HEAD_RE.match(s):
            continue
        if not EXEC_HEAD_RE.match(s):
            continue
        for m in re.finditer(r"[\w.-]+\.(?:py|py3|R|r|sh|bash)\b", s):
            exec_bases.add(m.group(0))
    for fp in list(script_edits.keys()):
        base = os.path.basename(fp.replace("\\", "/"))
        if base and base in exec_bases:
            del script_edits[fp]
            cleared.append(base)
    return cleared


def cmd_reset(argv):
    """v3 解锁（FUSE-FIX-02 三态重构）：显式 mode 代替 None/set() 重载——旧版
    targets=set() 时 bool(set())==False 使 sweep 分支整体不可达（双层死代码，
    fallback 硬锁无法经官方路径解锁）。mode：
      all          --all-sessions：清理全部 5 族状态/锁文件；
      targeted     --session <sid>，或 --task-dir 任务锁内 session 字段命中：
                     仅精准清理该会话文件（并发第三方会话严格保留）；
      sweep_halted --以上均未命中：扫描 ws_fuse_*，仅清 hard_halted=True 的
                     会话及其伴生锁；旧 v2 计数族（ws_loop_state_/ws_blocks_/
                     ws_toolcalls_）顺手清扫；无主 ws_executor_halted_* 不越权。"""
    ap = argparse.ArgumentParser(prog="ws_loop_guard.py reset")
    ap.add_argument("--task-dir", default="")
    ap.add_argument("--session", default="")
    ap.add_argument("--all-sessions", action="store_true")
    a = ap.parse_args(argv)
    if fuse is None:
        print(json.dumps({"ok": False, "error": "ws_fuse unavailable"},
                         ensure_ascii=False))
        return 1

    tmp = fuse.WS_TMP_ROOT
    families = ("ws_executor_halted_", "ws_fuse_", "ws_loop_state_",
                "ws_blocks_", "ws_toolcalls_")
    fam_re = re.compile(r"^(?:%s)(.+)\.json(?:\.lock)?$" % "|".join(families))
    removed = []

    def _rm(path):
        try:
            os.remove(path)
            removed.append(os.path.basename(path))
        except OSError:
            pass

    def _rm_session_files(sid):
        for fam in families:
            _rm(os.path.join(tmp, "%s%s.json" % (fam, sid)))
            _rm(os.path.join(tmp, "%s%s.json.lock" % (fam, sid)))

    target_sid = ""
    if a.session:
        target_sid = fuse.safe_sid(a.session)
    elif a.task_dir:
        tlock = os.path.join(a.task_dir, ".ws_state", ".executor_halted.json")
        if os.path.isfile(tlock):
            try:
                with open(tlock, "r", encoding="utf-8") as fh:
                    target_sid = fuse.safe_sid(json.load(fh).get("session") or "")
            except Exception:
                target_sid = ""
    if a.all_sessions:
        mode = "all"
    elif target_sid:
        mode = "targeted"
    else:
        mode = "sweep_halted"

    if os.path.isdir(tmp):
        if mode == "all":
            for f in sorted(os.listdir(tmp)):
                if fam_re.match(f):
                    _rm(os.path.join(tmp, f))
        elif mode == "targeted":
            _rm_session_files(target_sid)
        else:                                          # sweep_halted
            for f in sorted(os.listdir(tmp)):
                if not f.endswith(".json"):
                    continue
                m = re.match(
                    r"^(ws_fuse_|ws_loop_state_|ws_blocks_|ws_toolcalls_)"
                    r"(.+)\.json$", f)
                if not m:
                    continue                          # 无主任务锁不越权清扫
                fam, fsid = m.group(1), m.group(2)
                if fam == "ws_fuse_":
                    try:
                        with open(os.path.join(tmp, f), "r",
                                  encoding="utf-8") as fh:
                            d = json.load(fh)
                    except Exception:
                        d = {}
                    if not d.get("hard_halted"):
                        continue                      # 健康并发会话严格保留
                    _rm(os.path.join(tmp, f))
                    _rm(os.path.join(tmp, f + ".lock"))
                    _rm_session_files(fsid)           # 硬锁伴生兼容锁一并清
                else:
                    _rm(os.path.join(tmp, f))         # v2 遗留计数族顺手清
                    _rm(os.path.join(tmp, f + ".lock"))

    if a.task_dir:
        _rm(os.path.join(a.task_dir, ".ws_state", ".executor_halted.json"))

    print(json.dumps({"ok": True, "mode": mode, "removed": removed},
                     ensure_ascii=False))
    return 0


def main():
    # 子命令模式：reset 解锁
    if len(sys.argv) > 1 and sys.argv[1] == "reset":
        return cmd_reset(sys.argv[2:])
    if fuse is None:
        print(json.dumps({"continue": True}, ensure_ascii=False))
        return 0

    alerts = []
    try:
        raw = sys.stdin.read() or ""
        try:
            obj = json.loads(raw) if raw.strip() else {}
        except Exception:
            obj = {}
        if not isinstance(obj, dict):
            obj = {}

        safe_sid = fuse.session_id(obj)
        tool_name = str(obj.get("tool_name") or obj.get("toolName") or "").lower()
        task_dir, task_src = fuse.infer_task_dir_ex(
            _extract_file_path(obj), _extract_command(obj))

        do_halt = False
        halt_reason = ""
        reason_type = "non_converging"
        level1_details = []

        with fuse.fuse_state(safe_sid) as st:
            if tool_name in BASH_TOOLS:
                rc = _extract_exit_code(obj)
                text = _extract_text(obj)
                cmd = _extract_command(obj)
                low = (text or "").lower()
                # R-17（EAL v2 事故单）：rc<0 = 进程被信号终止（用户中断会话/宿主强杀，
                # 如 timeout 进程被 SIGTERM）——绝不判环境致命、绝不硬锁，只记警告事件。
                # 历史事故：rc=-1 被判 env_fatal → hard_halted → 被拦调用回喂 rc=-1 → 永续自锁。
                interrupted = False
                if rc is not None and rc < 0:
                    interrupted = True
                    fuse.append_event_idempotent(
                        task_dir, "session_interrupt",
                        {"session": safe_sid, "reason": "rc=%s (signal-terminated, exempt)" % rc,
                         "reason_type": "session_interrupt"})
                    rc = None                        # 按无退出码处理（不计失败、不清零）
                # Track 3 Fast-Fail：致命信号（rc 拿不到时也扫文本；中断豁免不参与）。
                # R-17 事故单（2026-12-13 实录）：rc==0 的真实成功命令也会因输出回显
                # 测试夹具文本（如验证驱动里的 "Killed"）被判 env_fatal 硬锁——
                # 修复：文本致命扫描仅在 rc 非 0 或拿不到 rc 时参与（强度不减：
                # 真实失败路径的判定完全保留）。
                fatal = ((not interrupted and rc is not None and rc in (137, 124, 139))
                         or (not interrupted and rc != 0
                             and any(p in low for p in fuse.FATAL_PATTERNS)))
                if fatal and not st.get("hard_halted"):
                    do_halt = True
                    halt_reason = "fast_fail rc=%s" % rc
                    reason_type = "env_fatal"
                elif rc == 0:
                    # EX-3 先判定：rc==0 但输出命中错误特征且无通过标志 = 假成功空转
                    # （假成功不是有效进展：不衰减 trip/fp 指纹，仅清连续失败计数）
                    fake_success = (ERROR_TEXT_RE.search(text or "")
                                    and not PASS_TEXT_RE.search(text or ""))
                    if not st.get("hard_halted"):
                        st["consec_fail"] = 0
                        if not fake_success:
                            # 真实成功：Progress-Aware 衰减不收敛计数
                            st["trip_count"] = 0
                            st["err_fp_repeat"] = 0
                    # v3 精准清零：仅清命令实际执行到的脚本
                    _precise_clear(st.setdefault("script_edits", {}), cmd)
                    # EX-3：假成功 → 指纹独立累加
                    if fake_success:
                        fp_sig = _error_fingerprint(text)
                        if fp_sig:
                            if fp_sig == st.get("last_err_fp"):
                                st["err_fp_repeat"] = int(st.get("err_fp_repeat", 0)) + 1
                            else:
                                st["last_err_fp"] = fp_sig
                                st["err_fp_repeat"] = 1
                elif rc is None:
                    pass                            # 拿不到退出码且文本无致命信号：fail-open
                elif not st.get("hard_halted"):
                    st["consec_fail"] = int(st.get("consec_fail", 0)) + 1
                    fp_sig = _error_fingerprint(text)
                    if fp_sig and fp_sig == st.get("last_err_fp"):
                        st["err_fp_repeat"] = int(st.get("err_fp_repeat", 0)) + 1
                    elif fp_sig:
                        st["last_err_fp"] = fp_sig
                        st["err_fp_repeat"] = 1
            elif tool_name in WRITE_TOOLS:
                fp = _extract_file_path(obj)
                norm = fp.replace("\\", "/")
                # v3.7 修复（BUG-6.5）：相对路径 "scripts/01_x.R" 也计入
                if "/scripts/" in norm or norm.startswith("scripts/"):
                    edits = st.setdefault("script_edits", {})
                    edits[fp] = int(edits.get(fp, 0)) + 1

            # Track 2 判定（含 EX-3 独立指纹通道；硬锁后不再累加）
            if not do_halt and not st.get("hard_halted"):
                trip = []
                if int(st.get("consec_fail", 0)) >= MAX_CONSEC_FAIL:
                    trip.append({"kind": "consec_fail", "msg": LOOP_FAIL_MSG})
                if int(st.get("err_fp_repeat", 0)) >= MAX_ERR_FP_REPEAT:
                    trip.append({"kind": "error_fingerprint", "msg": LOOP_FP_MSG})
                for _fp, n in (st.get("script_edits") or {}).items():
                    if int(n) >= MAX_SCRIPT_EDITS:
                        trip.append({"kind": "script_edits",
                                     "msg": LOOP_EDIT_MSG, "file": _fp})
                        break
                if trip:
                    st["trip_count"] = int(st.get("trip_count", 0)) + 1
                    for t in trip:
                        fuse.append_event_idempotent(
                            task_dir, "level1_trip",
                            {"session": safe_sid, "kind": t["kind"],
                             "trip_count": st["trip_count"], "msg": t["msg"]})
                    level1_details = trip
                    if int(st["trip_count"]) >= MAX_TRIP_FOR_HALT:
                        do_halt = True
                        halt_reason = ("trip_count>=%d (%s)"
                                       % (MAX_TRIP_FOR_HALT,
                                          ";".join(t["kind"] for t in trip)))
                        reason_type = "non_converging"

        # 锁外执行 Level 2：hard_halt 内部会再开 ws_fuse 锁，避免嵌套 flock 死锁。
        # R-17 provenance：fallback 推断任务不写任务级硬锁，只落会话级锁 + loop_events。
        if do_halt:
            fuse.hard_halt_smart(safe_sid, task_dir, task_src,
                                 halt_reason, reason_type)
            alerts = [{"kind": "halt", "msg": HALT_MSG % reason_type}]
        elif level1_details:
            alerts = level1_details
    except Exception as e:                                # noqa: BLE001 — fail-open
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
