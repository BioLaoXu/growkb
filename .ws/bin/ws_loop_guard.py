#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_loop_guard.py — PostToolUse 熔断守卫（防报错死循环与"静默换方法"）。

挂在 .codebuddy/settings.json 的 PostToolUse（matcher 双端命名兼容）。
状态按会话写 $WS_TMP_ROOT/ws_loop_state_<sid>.json（默认 /data/tmp），fcntl.flock 加锁防并行写坏。

触发条件：
- Bash 族工具（bash/execute_bash/execute_command/run_command）非零退出
  连续 >= 3 次 → additionalContext 注入熔断停手指令；
- 同一个 scripts/* 文件连续 Write/Edit >= 4 次且未经成功 Bash 执行验证 → 同样触发。
- 任何一次成功 Bash 执行 → consec_fail 归 0 并清空脚本编辑计数。

严格 fail-open：状态读写/解析异常绝不阻塞工具返回。
"""
import fcntl
import json
import os
import re
import sys

# v3.7 Step2：临时根目录单一参数（env > 配置 paths.tmp_root > /data/tmp，禁写根分区 /tmp）
# BUG-V37-5.2：熔断阈值接配置（env WS_LOOP_MAX_FAIL/WS_LOOP_MAX_EDIT > harness.* > 内建 3/4）
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ws_config as _cfg
    WS_TMP_ROOT = os.environ.get("WS_TMP_ROOT") or _cfg.get("paths.tmp_root",
                                                            default="/data/tmp")
    MAX_CONSEC_FAIL = int(_cfg.get("harness.loop_guard_max_failures",
                                   default=3) or 3)
    MAX_SCRIPT_EDITS = int(_cfg.get("harness.loop_guard_max_script_edits",
                                    default=4) or 4)
except Exception:
    WS_TMP_ROOT = os.environ.get("WS_TMP_ROOT", "/data/tmp")
    MAX_CONSEC_FAIL, MAX_SCRIPT_EDITS = 3, 4

BASH_TOOLS = {"bash", "execute_bash", "execute_command", "run_command"}
WRITE_TOOLS = {"write_to_file", "edit_file", "replace_in_file", "write", "edit"}

LOOP_FAIL_MSG = (
    "⚠️ 连续失败熔断：检测到本会话连续 ≥%d 次命令/脚本退出失败。"
    "严禁继续试错或私自更换分析方法/放宽阈值/删除报错样本，"
    "立即停止并向用户汇报「现象 → 根因 → 候选方案（含回滚方式）」。"
) % MAX_CONSEC_FAIL
LOOP_EDIT_MSG = (
    "⚠️ 返工熔断：检测到对同一脚本连续 ≥%d 次修改仍未经过成功执行验证。"
    "严禁继续盲改碰运气或私自换方法，立即停止并向用户汇报「现象 → 根因 → 候选方案」。"
) % MAX_SCRIPT_EDITS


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
        m = re.search(r"(?:exit[_ ]?code|returncode|rc)\D{0,5}(\d+)", resp, re.I)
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
                m = re.search(r"(?:exit[_ ]?code|returncode|rc)\D{0,5}(\d+)", v, re.I)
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


def _extract_file_path(obj):
    ti = obj.get("tool_input") or obj.get("toolInput") or {}
    if isinstance(ti, dict):
        for key in ("file_path", "filePath", "path"):
            v = ti.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def main():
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

        # flock 加锁读改写状态
        lock_path = state_path + ".lock"
        alert = ""
        with open(lock_path, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                state = _load_state(state_path)
                state.setdefault("consec_fail", 0)
                state.setdefault("script_edits", {})

                if tool_name in BASH_TOOLS:
                    rc = _extract_exit_code(obj)
                    if rc is None:
                        pass  # 拿不到退出码：不计数，fail-open
                    elif rc == 0:
                        state["consec_fail"] = 0
                        state["script_edits"] = {}  # 成功执行验证 → 清空脚本返工计数
                    else:
                        state["consec_fail"] = int(state["consec_fail"]) + 1
                        if int(state["consec_fail"]) >= MAX_CONSEC_FAIL:
                            alert = LOOP_FAIL_MSG
                elif tool_name in WRITE_TOOLS:
                    fp = _extract_file_path(obj)
                    # v3.7 修复（BUG-6.5）：相对路径 "scripts/01_x.R" 也计入（旧版只认 /scripts/）
                    norm = fp.replace("\\", "/")
                    if "/scripts/" in norm or norm.startswith("scripts/"):
                        edits = state["script_edits"]
                        edits[fp] = int(edits.get(fp, 0)) + 1
                        if int(edits[fp]) >= MAX_SCRIPT_EDITS:
                            alert = LOOP_EDIT_MSG

                if alert:
                    state["consec_fail"] = 0  # 熔断后清零，重新计数下一轮
                    state["script_edits"] = {}
                with open(state_path, "w", encoding="utf-8") as fh:
                    json.dump(state, fh)
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    except Exception as e:
        sys.stderr.write("[ws_loop_guard] fail-open: %s\n" % e)
        print(json.dumps({"continue": True}, ensure_ascii=False))
        return 0

    if alert:
        print(json.dumps({
            "continue": True,
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": alert,
            },
        }, ensure_ascii=False))
    else:
        print(json.dumps({"continue": True}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
